"""Planes de organización: generar, guardar, revisar y exportar (spec `organization-plan`).

Nada de aquí escribe en disco fuera de /config: el plan solo se guarda en `library.db`.
"""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from collections.abc import Callable
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.jobs import JobContext
from nassort.services import Author
from nassort.services.errors import InvalidInputError, NotFoundError
from nassort.services.libraries import LibrariesService
from nassort.services.planner import PlanFile, PlanGroup, build_plan, export_sh

BATCH = 1000
DEFAULT_DEST = "/dest"


def _join(root: str, rel: str) -> str:
    return f"{root.rstrip('/')}/{rel}" if rel else root


LAYOUTS = ("split", "versions")


class PlansService:
    def __init__(
        self,
        db: Database,
        quality: Callable[[list[int]], dict[int, str]] | None = None,
        libraries: LibrariesService | None = None,
    ) -> None:
        self.db = db
        self.quality = quality  # etiquetas de calidad por file_id (media_info), si las hay
        self.libraries = libraries  # carpeta y calificación de cada grupo (D-058, D-061)

    # ------------------------------------------------------------------ entrada

    def _dest_root(self, dest_root_id: int | None) -> dict[str, Any] | None:
        def read(c):
            if dest_root_id:
                return c.execute(
                    "SELECT * FROM roots WHERE id = ? AND kind = 'dest'", (dest_root_id,)
                ).fetchone()
            return c.execute(
                "SELECT * FROM roots WHERE kind = 'dest' ORDER BY id LIMIT 1"
            ).fetchone()

        row = self.db.library.readers.read(read)
        if dest_root_id and row is None:
            raise NotFoundError(f"Raíz de destino {dest_root_id} no encontrada")
        return dict(row) if row else None

    def load_groups(
        self, *, group_ids: list[int] | None = None, root_id: int | None = None
    ) -> tuple[list[PlanGroup], dict[str, int]]:
        where, args = ["g.status != 'ignored'"], []
        if group_ids:
            where.append(f"g.id IN ({','.join('?' * len(group_ids))})")
            args += group_ids
        if root_id:
            where.append("g.root_id = ?")
            args.append(root_id)
        cond = " AND ".join(where)

        def read(c):
            rows = [
                dict(r)
                for r in c.execute(
                    "SELECT g.id, g.label, g.variant_label, g.media_type, g.source_dir,"
                    " r.path AS root_path, i.provider, i.provider_id, i.ordering,"
                    " i.title AS i_title, i.year AS i_year, cs.title AS c_title, cs.year AS c_year"
                    " FROM groups g JOIN identifications i ON i.group_id = g.id"
                    " LEFT JOIN roots r ON r.id = g.root_id"
                    " LEFT JOIN catalog_series cs ON cs.provider = i.provider"
                    "  AND cs.provider_id = i.provider_id AND cs.ordering = i.ordering"
                    f" WHERE {cond} ORDER BY g.id",
                    args,
                )
            ]
            unidentified = c.execute(
                "SELECT count(*) FROM groups g LEFT JOIN identifications i ON i.group_id = g.id"
                f" WHERE i.group_id IS NULL AND {cond}",
                args,
            ).fetchone()[0]
            ignored = 0
            if group_ids:
                marks = ",".join("?" * len(group_ids))
                ignored = c.execute(
                    f"SELECT count(*) FROM groups WHERE status = 'ignored' AND id IN ({marks})",
                    group_ids,
                ).fetchone()[0]
            files: dict[int, list[dict]] = {}
            ids = [r["id"] for r in rows]
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                marks = ",".join("?" * len(chunk))
                for f in c.execute(
                    "SELECT gf.group_id, gf.role, f.id, f.relpath, f.size, f.mtime_ns,"
                    " m.season, m.episode, m.episode_end, m.confidence"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN mappings m ON m.file_id = f.id AND m.group_id = gf.group_id"
                    f" WHERE f.gone = 0 AND gf.group_id IN ({marks}) ORDER BY f.relpath",
                    chunk,
                ):
                    files.setdefault(f["group_id"], []).append(dict(f))
            return rows, files, unidentified, ignored

        rows, files, unidentified, ignored = self.db.library.readers.read(read)
        groups = []
        for r in rows:
            root = r["root_path"] or ""
            g = PlanGroup(
                r["id"], r["label"], r["variant_label"] or "", r["media_type"], r["provider"],
                r["provider_id"], r["c_title"] or r["i_title"] or r["label"],
                r["c_year"] or r["i_year"], r["source_dir"] or "",
            )  # fmt: skip
            for f in files.get(r["id"], []):
                g.files.append(
                    PlanFile(
                        f["id"], f["relpath"], _join(root, f["relpath"]), f["size"], f["mtime_ns"],
                        f["role"], f["season"], f["episode"], f["episode_end"], f["confidence"],
                    )
                )  # fmt: skip
            groups.append(g)
        return groups, {"skipped_unidentified": unidentified, "skipped_ignored": ignored}

    # ------------------------------------------------------------------ generar

    def create(
        self,
        *,
        group_ids: list[int] | None = None,
        root_id: int | None = None,
        dest_root_id: int | None = None,
        layout: str = "split",
        author: Author = Author.USER,
    ) -> dict[str, Any]:
        if layout not in LAYOUTS:
            raise InvalidInputError(f"Layout no válido: {layout}")
        dest = self._dest_root(dest_root_id)
        groups, extra = self.load_groups(group_ids=group_ids, root_id=root_id)
        if not groups:
            raise InvalidInputError(
                "No hay series identificadas en el alcance elegido: identifícalas primero"
            )
        if self.libraries is not None:
            ids = [g.group_id for g in groups]
            folders, ratings = self.libraries.assign(ids), self.libraries.ratings(ids)
            for g in groups:
                g.library = folders.get(g.group_id, "")
                g.rating = ratings.get(g.group_id)
        quality: dict[int, str] = {}
        if layout == "versions" and self.quality is not None:
            quality = self.quality(
                [f.file_id for g in groups for f in g.files if f.kind == "video"]
            )
        plan = build_plan(
            groups, dest_root=dest["path"] if dest else None, layout=layout, quality=quality
        )
        stats = {**plan.stats, **extra, "ops": len(plan.ops)}
        warnings = []
        if dest is None:
            warnings.append(
                "No hay raíz de destino registrada: las rutas son relativas al destino."
            )
        ts = now_iso()
        scope = {"group_ids": group_ids, "root_id": root_id}

        def insert(c) -> int:
            return int(
                c.execute(
                    "INSERT INTO plans(created_at, layout, hash, status, stats_json, author,"
                    " dest_root_id, scope_json, warnings_json) VALUES (?,?,?,?,?,?,?,?,?)",
                    (ts, layout, plan.hash, "blocked" if plan.blocked else "ready",
                     json.dumps(stats), author.value, dest["id"] if dest else None,
                     json.dumps(scope), json.dumps(warnings, ensure_ascii=False)),
                ).lastrowid
            )  # fmt: skip

        plan_id = self.db.library.writer.run(insert)
        rows = [
            (plan_id, seq, o.op, o.src_file_id, o.dst, json.dumps(o.payload, ensure_ascii=False),
             o.conflict, o.warning)
            for seq, o in enumerate(plan.ops, 1)
        ]  # fmt: skip
        for i in range(0, len(rows), BATCH):
            chunk = rows[i : i + BATCH]
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "INSERT INTO plan_ops(plan_id, seq, op, src_file_id, dst_relpath, payload,"
                    " status, conflict, warning) VALUES (?,?,?,?,?,?, 'planned', ?, ?)",
                    chunk,
                )
            )
        return self.get(plan_id)

    def run_job(self, ctx: JobContext) -> None:
        p = ctx.params
        ctx.progress(0.1, "Calculando el plan")
        plan = self.create(
            group_ids=p.get("group_ids"),
            root_id=p.get("root_id"),
            dest_root_id=p.get("dest_root_id"),
            layout=p.get("layout") or "split",
            author=Author(p.get("author", "user")),
        )
        s = plan["stats"]
        ctx.progress(
            1.0,
            f"Plan {plan['id']}: {s.get('symlinks', 0)} enlaces,"
            f" {s.get('conflicts', 0)} conflictos",
        )

    # ------------------------------------------------------------------ consultar

    def _row(self, r) -> dict[str, Any]:
        d = dict(r)
        d["stats"] = json.loads(d.pop("stats_json") or "{}")
        d["scope"] = json.loads(d.pop("scope_json") or "{}")
        d["warnings"] = json.loads(d.pop("warnings_json") or "[]")
        return d

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT p.*, r.path AS dest_path FROM plans p"
                " LEFT JOIN roots r ON r.id = p.dest_root_id ORDER BY p.id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )
        return [self._row(r) for r in rows]

    def get(self, plan_id: int) -> dict[str, Any]:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT p.*, r.path AS dest_path FROM plans p"
                " LEFT JOIN roots r ON r.id = p.dest_root_id WHERE p.id = ?",
                (plan_id,),
            ).fetchone()
        )
        if row is None:
            raise NotFoundError(f"Plan {plan_id} no encontrado")
        return self._row(row)

    def ops(
        self,
        plan_id: int,
        *,
        after_seq: int = 0,
        limit: int = 200,
        conflicts_only: bool = False,
        op: str | None = None,
        prefix: str | None = None,
    ) -> dict[str, Any]:
        self.get(plan_id)
        where, args = ["o.plan_id = ?", "o.seq > ?"], [plan_id, after_seq]
        if conflicts_only:
            where.append("(o.conflict IS NOT NULL OR o.warning IS NOT NULL)")
        if op:
            where.append("o.op = ?")
            args.append(op)
        if prefix:
            where.append("(o.dst_relpath = ? OR substr(o.dst_relpath, 1, ?) = ?)")
            args += [prefix, len(prefix) + 1, prefix + "/"]
        rows = self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    "SELECT o.*, f.relpath AS src_relpath FROM plan_ops o"
                    " LEFT JOIN files f ON f.id = o.src_file_id"
                    f" WHERE {' AND '.join(where)} ORDER BY o.seq LIMIT ?",
                    [*args, limit + 1],
                )
            ]
        )
        more = len(rows) > limit
        rows = rows[:limit]
        for r in rows:
            r["payload"] = json.loads(r["payload"] or "{}")
        return {"items": rows, "next_after": rows[-1]["seq"] if more and rows else None}

    def folders(self, plan_id: int) -> list[dict[str, Any]]:
        """Carpetas de primer nivel (una por serie/variante o película) con sus números."""
        self.get(plan_id)
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT dst_relpath, op, conflict, warning FROM plan_ops WHERE plan_id = ?",
                (plan_id,),
            ).fetchall()
        )
        # La carpeta de cada obra es la de su NFO; la biblioteca puede tener varios tramos (D-058).
        works = {
            r["dst_relpath"].rsplit("/", 1)[0]
            for r in rows
            if r["op"] == "write_nfo" and "/" in r["dst_relpath"]
        }
        agg: dict[str, Counter] = {}
        for r in rows:
            parts = r["dst_relpath"].split("/")
            prefixes = ("/".join(parts[:i]) for i in range(1, len(parts) + 1))
            key = next((p for p in prefixes if p in works), None)
            if key is None:
                if len(parts) < 2 or r["op"] == "mkdir":
                    continue  # la carpeta de una biblioteca
                key = "/".join(parts[:2])
            c = agg.setdefault(key, Counter())
            c[r["op"]] += 1
            c["conflicts"] += 1 if r["conflict"] else 0
            c["warnings"] += 1 if r["warning"] else 0
        return [{"path": k, **dict(v)} for k, v in sorted(agg.items())]

    def _all_ops(self, plan_id: int) -> list[dict[str, Any]]:
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT o.seq, o.op, o.dst_relpath AS dst, o.payload, o.conflict, o.warning,"
                " f.relpath AS src_relpath FROM plan_ops o"
                " LEFT JOIN files f ON f.id = o.src_file_id WHERE o.plan_id = ? ORDER BY o.seq",
                (plan_id,),
            ).fetchall()
        )
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d["payload"] or "{}")
            out.append(d)
        return out

    # ------------------------------------------------------------------ exportar

    def export(self, plan_id: int, fmt: str) -> tuple[str, str, str]:
        """Devuelve (contenido, tipo MIME, nombre de fichero)."""
        plan = self.get(plan_id)
        ops = self._all_ops(plan_id)
        dest = plan.get("dest_path") or DEFAULT_DEST
        if fmt == "json":
            body = json.dumps({"plan": plan, "ops": ops}, ensure_ascii=False, indent=1)
            return body, "application/json", f"nas-sort-plan-{plan_id}.json"
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["seq", "operacion", "destino", "origen", "tamano", "conflicto", "aviso"])
            for o in ops:
                p = o["payload"]
                w.writerow([
                    o["seq"], o["op"], f"{dest.rstrip('/')}/{o['dst']}",
                    p.get("target") or p.get("source") or "", p.get("size") or "",
                    o["conflict"] or "", o["warning"] or "",
                ])  # fmt: skip
            return buf.getvalue(), "text/csv", f"nas-sort-plan-{plan_id}.csv"
        if fmt == "sh":
            return (
                export_sh(plan_id, plan["hash"], ops, dest),
                "text/x-shellscript",
                (f"nas-sort-plan-{plan_id}.sh"),
            )
        raise InvalidInputError(f"Formato no válido: {fmt}")

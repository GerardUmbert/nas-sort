"""Reorganizar los originales (spec `source-reorganization`, D-047..D-049).

- Cada original va a la ruta de su enlace, dentro de su misma raíz de origen, con `rename`.
- Solo en modo `reorganize`. Toda escritura pasa por el FS Guard y queda antes en el journal.
- Los enlaces se reapuntan y los ficheros conservan su `id` en la BD (solo cambia la ruta).
- Aquí solo se lee el disco (`lstat`, `readlink`).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

from nassort.config import Mode, Settings
from nassort.db import Database
from nassort.db.journal import OpRecord, now_iso
from nassort.fsguard import FsGuard
from nassort.fsguard.errors import ConflictError as FsConflictError
from nassort.fsguard.errors import CrossDeviceError, FsGuardError
from nassort.fsguard.guard import OpStatus
from nassort.jobs import JobCancelledError, JobContext, JobManager
from nassort.services import Author
from nassort.services.errors import InvalidInputError, NotFoundError, ServiceError
from nassort.services.execution import (
    CHUNK,
    PAGE,
    PROBE_PREFIX,
    SAMPLE,
    ExecutionService,
    PreflightError,
    _is_link_to,
    _msg,
    norm,
    within,
)
from nassort.services.ingest import parent_of, rebuild_dirs_from_db
from nassort.services.roots import RootsService
from nassort.services.settings import SettingsService

DEFAULT_SUBDIR = "Organizado"
KIND = "reorganize"
MAX_WARNINGS = 200
NOT_BACK = "El fichero no ha vuelto a su sitio"


def clean_subdir(value: str | None) -> str:
    """Subcarpeta relativa dentro de la raíz (puede estar vacía). Sin `..` ni rutas absolutas."""
    s = (value or "").strip().replace("\\", "/").strip("/")
    if not s:
        return ""
    parts = s.split("/")
    if len(s) > 200 or any(p in ("", ".", "..") for p in parts) or ":" in s:
        raise InvalidInputError("La subcarpeta debe ser una ruta relativa simple, sin '..'")
    return s


def _key(path: str) -> str:
    return os.path.normcase(norm(path))


def _path_conflict(root: str, target: str) -> str | None:
    """Algo en el camino hacia `target` que no es una carpeta (o es un enlace)."""
    cur = norm(root)
    for part in os.path.relpath(os.path.dirname(target), cur).split(os.sep):
        if part in ("", "."):
            continue
        cur = os.path.join(cur, part)
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            return None
        except OSError as e:
            return f"No se puede leer {cur} ({e.strerror})"
        if stat.S_ISLNK(st.st_mode):
            return f"El camino atraviesa un enlace simbólico: {cur}"
        if not stat.S_ISDIR(st.st_mode):
            return f"El camino atraviesa algo que no es carpeta: {cur}"
    return None


class ReorganizeService:
    def __init__(
        self,
        db: Database,
        config: Settings,
        roots: RootsService,
        settings: SettingsService,
        execution: ExecutionService,
        jobs: JobManager,
    ) -> None:
        self.db = db
        self.config = config
        self.roots = roots
        self.settings = settings
        self.execution = execution
        self.jobs = jobs
        self.journal = db.journal
        execution.reorganizer = self  # deshacer y recuperar se delegan aquí (D-049)

    # ------------------------------------------------------------------ lecturas

    def _live_entries(self) -> Iterator[dict[str, Any]]:
        """Enlaces y copias aplicados que siguen vivos según el journal, por (run, seq)."""
        after = (0, 0)
        while True:
            rows = self.db.journal_store.readers.read(
                lambda c, after=after: [
                    dict(r)
                    for r in c.execute(
                        "SELECT o.run_id, o.seq, o.op, o.src_path, o.dst_path, o.link_target,"
                        " r.dest_root FROM ops o JOIN runs r ON r.id = o.run_id"
                        " WHERE r.mode = 'apply' AND r.kind = 'links' AND o.state = 'done'"
                        " AND o.op IN ('symlink', 'copy_small_file') AND (o.run_id, o.seq) > (?, ?)"
                        " ORDER BY o.run_id, o.seq LIMIT ?",
                        (*after, PAGE),
                    )
                ]
            )
            if not rows:
                return
            yield from rows
            after = (rows[-1]["run_id"], rows[-1]["seq"])

    def _files_by_relpath(self, root_id: int, rels: list[str]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for i in range(0, len(rels), 500):
            chunk = rels[i : i + 500]
            marks = ",".join("?" * len(chunk))
            rows = self.db.library.readers.read(
                lambda c, chunk=chunk, marks=marks: c.execute(
                    f"SELECT id, relpath, size, mtime_ns FROM files WHERE root_id = ?"
                    f" AND gone = 0 AND relpath IN ({marks})",
                    (root_id, *chunk),
                ).fetchall()
            )
            out.update({r["relpath"]: dict(r) for r in rows})
        return out

    def _source_root(self, root_id: int) -> dict[str, Any]:
        root = self.roots.get(root_id)
        if root["kind"] != "source" or root["origin"] != "mount":
            raise InvalidInputError("Solo se reorganiza una raíz de origen montada")
        return root

    # ------------------------------------------------------------------ plan

    def draft(
        self,
        *,
        root_id: int,
        subdir: str | None = DEFAULT_SUBDIR,
        prefix: str | None = None,
        remove_empty: bool = True,
        author: Author = Author.USER,
    ) -> dict[str, Any]:
        """Calcula y guarda el plan. Solo lee el disco (`lstat`, `readlink`) y escribe en la BD."""
        root = self._source_root(root_id)
        sub = clean_subdir(subdir)
        rpath = norm(root["path"])
        base = norm(os.path.join(rpath, *sub.split("/"))) if sub else rpath
        counts: Counter[str] = Counter()
        warnings: list[str] = []

        entries: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for e in self._live_entries():
            original = norm((e["link_target"] if e["op"] == "symlink" else e["src_path"]) or "")
            droot = norm(e["dest_root"] or "")
            dst = norm(e["dst_path"])
            if not original or not droot or not within(original, rpath) or not within(dst, droot):
                continue
            if os.path.basename(dst).startswith(PROBE_PREFIX):
                continue
            if prefix:
                p = prefix.strip()
                pbase = norm(p) if os.path.isabs(p) else norm(os.path.join(droot, *p.split("/")))
                if not within(dst, pbase):
                    continue
            if e["op"] == "symlink" and not _is_link_to(dst, original):
                counts["links_changed"] += 1
                continue
            info = entries.get(original)
            if info is None:
                target = norm(os.path.join(base, os.path.relpath(dst, droot)))
                info = entries[original] = {"target": target, "links": []}
                order.append(original)
            if e["op"] == "symlink":
                info["links"].append((dst, e["run_id"], e["seq"]))

        rels = {o: os.path.relpath(o, rpath).replace(os.sep, "/") for o in order}
        known = self._files_by_relpath(root_id, list(rels.values()))
        moves: list[dict[str, Any]] = []
        used: dict[str, str] = {}
        for original in order:
            info = entries[original]
            target = info["target"]
            try:
                st = os.lstat(original)
            except OSError:
                counts["missing"] += 1
                continue
            if not stat.S_ISREG(st.st_mode):
                counts["missing"] += 1
                continue
            row = known.get(rels[original])
            if row is None:
                counts["not_scanned"] += 1
                if len(warnings) < MAX_WARNINGS:
                    warnings.append(f"No está en el último escaneo (vuelve a escanear): {original}")
                continue
            if _key(target) == _key(original):
                counts["in_place"] += 1
                continue
            conflict = None
            if _key(target) in used:
                conflict = f"Otro original va a la misma ruta: {used[_key(target)]}"
            elif os.path.lexists(target):
                conflict = "La ruta ya está ocupada por otro fichero"
            else:
                conflict = _path_conflict(rpath, target)
            used.setdefault(_key(target), original)
            moves.append({"file_id": row["id"], "src": original, "dst": target, "st": st,
                          "links": info["links"], "conflict": conflict})  # fmt: skip

        # Carpetas: las que faltan para los destinos y las viejas que pueden quedar vacías.
        needed: set[str] = set()
        keep: set[str] = {_key(rpath)}
        for m in moves:
            d = os.path.dirname(m["dst"])
            while within(d, rpath) and _key(d) != _key(rpath):
                keep.add(_key(d))
                if not os.path.isdir(d):
                    needed.add(d)
                d = os.path.dirname(d)
        old_dirs: dict[str, str] = {}
        if remove_empty:
            for m in moves:
                d = os.path.dirname(m["src"])
                while within(d, rpath) and _key(d) not in keep:
                    old_dirs.setdefault(_key(d), d)
                    d = os.path.dirname(d)

        ops: list[tuple] = []

        def add(op: str, dst: str, **kw: Any) -> None:
            ops.append((op, kw.get("file_id"), kw.get("src"), dst, kw.get("size"),
                        kw.get("mtime_ns"), kw.get("ino"), kw.get("link_run_id"),
                        kw.get("link_seq"), kw.get("conflict")))  # fmt: skip

        for d in sorted(needed, key=lambda x: (x.count(os.sep), x)):
            add("mkdir", d)
        for m in moves:
            st = m["st"]
            add("rename", m["dst"], file_id=m["file_id"], src=m["src"], size=st.st_size,
                mtime_ns=st.st_mtime_ns, ino=st.st_ino, conflict=m["conflict"])  # fmt: skip
            for link, run_id, seq in m["links"]:
                add("relink", link, src=m["src"], link_run_id=run_id, link_seq=seq)
        for d in sorted(old_dirs.values(), key=lambda x: (-x.count(os.sep), x)):
            add("rmdir", d)

        conflicts = sum(1 for o in ops if o[9])
        stats = {
            "renames": len(moves),
            "relinks": sum(len(m["links"]) for m in moves),
            "mkdirs": len(needed),
            "rmdirs": len(old_dirs),
            "conflicts": conflicts,
            "bytes": sum(m["st"].st_size for m in moves),
            "in_place": counts["in_place"],
            "missing": counts["missing"],
            "links_changed": counts["links_changed"],
            "not_scanned": counts["not_scanned"],
        }
        digest = hashlib.sha256(
            json.dumps([(o[0], o[2], o[3], o[6]) for o in ops]).encode()
        ).hexdigest()
        status = "blocked" if conflicts else "ready"
        ts = now_iso()
        plan_id = self.db.library.writer.run(
            lambda c: int(
                c.execute(
                    "INSERT INTO reorg_plans(created_at, root_id, subdir, prefix, remove_empty,"
                    " hash, status, stats_json, warnings_json, author)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (ts, root_id, sub, prefix or None, int(bool(remove_empty)), digest, status,
                     json.dumps(stats), json.dumps(warnings, ensure_ascii=False), author.value),
                ).lastrowid
            )
        )  # fmt: skip
        rows = [(plan_id, seq, *o) for seq, o in enumerate(ops, 1)]
        for i in range(0, len(rows), PAGE):
            chunk = rows[i : i + PAGE]
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "INSERT INTO reorg_ops(plan_id, seq, op, file_id, src, dst, size, mtime_ns,"
                    " ino, link_run_id, link_seq, conflict) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    chunk,
                )
            )
        return self.get(plan_id)

    def _row(self, r) -> dict[str, Any]:
        d = dict(r)
        d["stats"] = json.loads(d.pop("stats_json") or "{}")
        d["warnings"] = json.loads(d.pop("warnings_json") or "[]")
        d["remove_empty"] = bool(d["remove_empty"])
        return d

    def get(self, plan_id: int) -> dict[str, Any]:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT p.*, r.path AS root_path FROM reorg_plans p"
                " JOIN roots r ON r.id = p.root_id WHERE p.id = ?",
                (plan_id,),
            ).fetchone()
        )
        if row is None:
            raise NotFoundError(f"Plan de reorganización {plan_id} no encontrado")
        return self._row(row)

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT p.*, r.path AS root_path FROM reorg_plans p"
                " JOIN roots r ON r.id = p.root_id ORDER BY p.id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )
        return [self._row(r) for r in rows]

    def ops(
        self,
        plan_id: int,
        *,
        after_seq: int = 0,
        limit: int = 200,
        op: str | None = None,
        conflicts_only: bool = False,
    ) -> dict[str, Any]:
        self.get(plan_id)
        where, args = ["plan_id = ?", "seq > ?"], [plan_id, after_seq]
        if op:
            where.append("op = ?")
            args.append(op)
        if conflicts_only:
            where.append("conflict IS NOT NULL")
        rows = self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    f"SELECT * FROM reorg_ops WHERE {' AND '.join(where)} ORDER BY seq LIMIT ?",
                    [*args, limit + 1],
                )
            ]
        )
        more = len(rows) > limit
        rows = rows[:limit]
        return {"items": rows, "next_after": rows[-1]["seq"] if more and rows else None}

    def _iter_ops(self, plan_id: int) -> Iterator[dict[str, Any]]:
        after = 0
        while True:
            page = self.ops(plan_id, after_seq=after, limit=PAGE)
            yield from page["items"]
            if page["next_after"] is None:
                return
            after = page["next_after"]

    # ------------------------------------------------------------------ preflight

    def _mode_error(self) -> PreflightError:
        return PreflightError(
            {"checks": [{"id": "mode", "level": "error", "ok": False,
                         "message": "Para mover los originales arranca con"
                         " NASSORT_MODE=reorganize y monta el origen con escritura (rw)"}]}
        )  # fmt: skip

    def preflight(self, plan_id: int) -> dict[str, Any]:
        plan = self.get(plan_id)
        checks: list[dict[str, Any]] = []

        def add(cid: str, ok: bool, message: str, level: str = "error") -> None:
            checks.append({"id": cid, "ok": bool(ok), "level": level, "message": message})

        if self.config.mode is Mode.REORGANIZE:
            add("mode", True, "Modo reorganizar originales (NASSORT_MODE=reorganize)")
        else:
            add("mode", False, self._mode_error().preflight["checks"][0]["message"])

        roots = self.roots.list()
        root = next((r for r in roots if r["id"] == plan["root_id"]), None)
        if root is None or not root["exists"]:
            add("root", False, "La raíz de origen no está montada en el contenedor")
        elif not root["writable"]:
            add("root", False, f"{root['path']} está en solo lectura: móntala con escritura (rw)")
        else:
            add("root", True, f"{root['path']} se puede escribir")

        stats = plan["stats"]
        if plan["status"] == "applied":
            add("plan", False, "Este plan ya se aplicó: genera uno nuevo")
        elif plan["status"] == "blocked":
            add("plan", False, f"El plan tiene {stats.get('conflicts', 0)} conflicto(s)")
        elif not stats.get("renames"):
            add("plan", False, "No hay nada que mover")
        else:
            add("plan", True, f"{stats['renames']} fichero(s) a mover, sin conflictos")

        dests = [r for r in roots if r["kind"] == "dest"]
        if stats.get("relinks"):
            bad = [r["path"] for r in dests if not r["exists"] or not r["writable"]]
            if bad or not dests:
                add("dest", False, "La librería de enlaces no se puede escribir: " + ", ".join(bad))
            else:
                add("dest", True, f"{stats['relinks']} enlace(s) a reapuntar")

        renames = [o for o in self._iter_ops(plan_id) if o["op"] == "rename"]
        step = max(1, len(renames) // SAMPLE)
        changed = 0
        sample = renames[::step][:SAMPLE]
        for o in sample:
            try:
                st = os.lstat(o["src"])
            except OSError:
                changed += 1
                continue
            if (st.st_size, st.st_mtime_ns, st.st_ino) != (o["size"], o["mtime_ns"], o["ino"]):
                changed += 1
        if changed:
            add("sample", False, f"{changed} de {len(sample)} originales de muestra han cambiado"
                " desde el plan: esos movimientos fallarán. Genera el plan de nuevo",
                level="warning")  # fmt: skip
        elif sample:
            add("sample", True, f"{len(sample)} originales de muestra sin cambios", "warning")

        add("others", True, "Cualquier programa que use las rutas antiguas (otro Jellyfin,"
            " Sonarr, Radarr, un cliente de torrents…) dejará de encontrar esos ficheros. El"
            " Jellyfin que usa la librería de nas-sort no nota nada.", level="warning")  # fmt: skip
        add("rename", True, "Solo se usa rename dentro de la misma raíz: si algún movimiento"
            " cambiara de disco o de share, se para sin copiar nada.", level="info")  # fmt: skip
        ok = all(c["ok"] for c in checks if c["level"] == "error")
        return {"plan_id": plan_id, "hash": plan["hash"], "ok": ok,
                "renames": len(renames), "checks": checks}  # fmt: skip

    # ------------------------------------------------------------------ aplicar

    def execute(
        self, plan_id: int, confirm: int | None, *, author: Author = Author.USER
    ) -> dict[str, Any]:
        if self.config.mode is not Mode.REORGANIZE:
            raise self._mode_error()
        pf = self.preflight(plan_id)
        if not pf["ok"]:
            raise PreflightError(pf)
        if confirm != pf["renames"]:
            raise InvalidInputError(
                f"Para confirmar, escribe el número de ficheros que se moverán ({pf['renames']})"
            )
        job_id = self.jobs.submit(
            "reorganize",
            {"plan_id": plan_id, "hash": pf["hash"], "author": author.value},
            author=author.value,
        )
        return {"job_id": job_id, "renames": pf["renames"]}

    def guard(self) -> FsGuard:
        dests = [r["path"] for r in self.roots.list() if r["kind"] == "dest" and r["exists"]]
        if not dests:
            raise ServiceError("Hace falta la raíz de destino de la librería de enlaces")
        return FsGuard(
            sources=[r["path"] for r in self.execution.mounted_sources()],
            dests=dests,
            mode=self.config.mode,
            writable_probe=self.execution._writable,
        )

    def run_reorganize(self, ctx: JobContext) -> None:
        p = ctx.params
        plan_id = int(p["plan_id"])
        ctx.progress(0.0, "Comprobaciones previas")
        pf = self.preflight(plan_id)
        if not pf["ok"]:
            raise PreflightError(pf)
        if p.get("hash") and p["hash"] != pf["hash"]:
            raise ServiceError("El plan ha cambiado desde la confirmación: revísalo de nuevo")
        plan = self.get(plan_id)
        with self.guard() as guard:
            run_id = self.journal.start_run(
                mode="apply", kind=KIND, plan_id=plan_id, plan_hash=plan["hash"],
                author=p.get("author", "user"), dest_root=norm(plan["root_path"]),
                note="Reorganización de originales",
            )  # fmt: skip
            mover = _Mover(self, ctx, guard, run_id, plan["root_id"], pf["renames"])
            status = "failed"
            try:
                batch: list[dict[str, Any]] = []
                for o in self._iter_ops(plan_id):
                    batch.append(o)
                    if len(batch) >= CHUNK:
                        mover.apply_chunk(batch)
                        batch = []
                if batch:
                    mover.apply_chunk(batch)
                status = "partial" if mover.failed else "done"
            except JobCancelledError:
                status = "cancelled"
                raise
            finally:
                self.journal.finish_run(run_id, status)
                rebuild_dirs_from_db(self.db, plan["root_id"])
                if mover.moved:
                    self.db.library.writer.run(
                        lambda c: c.execute(
                            "UPDATE reorg_plans SET status = 'applied' WHERE id = ?", (plan_id,)
                        )
                    )
                ctx.progress(1.0 if status == "done" else ctx.progress_value, mover.summary())

    # ------------------------------------------------------------------ BD y journal

    def move_files(self, root_id: int, pairs: list[tuple[int, str]]) -> None:
        """El fichero `id` está ahora en `relpath` (posix, relativo a la raíz)."""
        if not pairs:
            return

        def write(c) -> None:
            for fid, rel in pairs:
                # Una fila vieja (de un fichero ya desaparecido) no puede bloquear la ruta.
                c.execute(
                    "UPDATE files SET relpath = relpath || '#gone-' || id, gone = 1"
                    " WHERE root_id = ? AND relpath = ? AND id != ?",
                    (root_id, rel, fid),
                )
                c.execute(
                    "UPDATE files SET relpath = ?, parent = ? WHERE id = ?",
                    (rel, parent_of(rel), fid),
                )

        self.db.library.writer.run(write)

    def file_id_at(self, root_id: int, rel: str) -> int | None:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT id FROM files WHERE root_id = ? AND relpath = ?", (root_id, rel)
            ).fetchone()
        )
        return int(row["id"]) if row else None

    def retarget_copies(self, moved: dict[str, str]) -> None:
        """Las copias de subtítulos e imágenes recuerdan el nuevo sitio de su original."""
        olds = list(moved)
        items: list[tuple[int, int, str, str | None]] = []
        for i in range(0, len(olds), 500):
            chunk = olds[i : i + 500]
            marks = ",".join("?" * len(chunk))
            rows = self.db.journal_store.readers.read(
                lambda c, chunk=chunk, marks=marks: c.execute(
                    "SELECT run_id, seq, src_path FROM ops WHERE op = 'copy_small_file'"
                    f" AND state = 'done' AND src_path IN ({marks})",
                    chunk,
                ).fetchall()
            )
            items += [(r["run_id"], r["seq"], moved[r["src_path"]], None) for r in rows]
        self.journal.retarget(items)

    def link_op_for(self, link: str) -> tuple[int, int] | None:
        """La operación `symlink` viva (de una ejecución de enlaces) que creó `link`."""
        row = self.db.journal_store.readers.read(
            lambda c: c.execute(
                "SELECT o.run_id, o.seq FROM ops o JOIN runs r ON r.id = o.run_id"
                " WHERE o.dst_path = ? AND o.op = 'symlink' AND o.state = 'done'"
                " AND r.mode = 'apply' AND r.kind = 'links' ORDER BY o.run_id DESC LIMIT 1",
                (link,),
            ).fetchone()
        )
        return (row["run_id"], row["seq"]) if row else None

    def _relpath(self, root_path: str, path: str) -> str:
        return os.path.relpath(norm(path), norm(root_path)).replace(os.sep, "/")

    # ------------------------------------------------------------------ deshacer

    def _run(self, run_id: int) -> dict[str, Any]:
        run = self.execution.get_run(run_id)
        if run.get("kind") != KIND or run["mode"] != "apply":
            raise InvalidInputError("No es una reorganización de originales")
        if run["status"] == "running":
            raise InvalidInputError("La ejecución sigue en marcha")
        return run

    def _done_ops(self, run_id: int) -> list[dict[str, Any]]:
        return self.db.journal_store.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM ops WHERE run_id = ? AND state = 'done' ORDER BY seq", (run_id,)
                )
            ]
        )

    @staticmethod
    def _classify(r: dict[str, Any]) -> tuple[str, str | None]:
        """Un fichero movido: ¿puede volver? Solo si sigue en la ruta nueva tal cual."""
        try:
            st = os.lstat(r["dst_path"])
        except FileNotFoundError:
            return "gone", None
        if not stat.S_ISREG(st.st_mode):
            return "keep", "En la ruta nueva ya no hay un fichero normal"
        if st.st_size != r["size"] or (r["mtime_ns"] and st.st_mtime_ns != r["mtime_ns"]):
            return "keep", "El fichero ha cambiado desde que se movió"
        if os.path.lexists(r["src_path"]):
            return "keep", "La ruta original vuelve a estar ocupada"
        return "back", None

    def undo_preview(self, run_id: int, prefix: str | None = None) -> dict[str, Any]:
        self._run(run_id)
        counts = {"back": 0, "gone": 0, "keep": 0}
        kept: list[dict[str, Any]] = []
        for r in self._done_ops(run_id):
            if r["op"] != "rename_source":
                continue
            action, reason = self._classify(r)
            counts[action] += 1
            if action == "keep" and len(kept) < 500:
                kept.append({"seq": r["seq"], "path": r["dst_path"], "reason": reason})
        # `remove` es el número que se confirma, como en deshacer un plan de enlaces.
        return {"run_id": run_id, "kind": KIND, "remove": counts["back"], **counts, "kept": kept}

    def undo(
        self,
        run_id: int,
        *,
        prefix: str | None = None,
        confirm: int | None = None,
        author: Author = Author.USER,
    ) -> dict[str, Any]:
        if self.config.mode is not Mode.REORGANIZE:
            raise self._mode_error()
        preview = self.undo_preview(run_id)
        if confirm != preview["back"]:
            raise InvalidInputError(
                "Para confirmar, escribe el número de ficheros que vuelven a su sitio"
                f" ({preview['back']})"
            )
        job_id = self.jobs.submit(
            "reorganize_undo", {"run_id": run_id, "author": author.value}, author=author.value
        )
        return {"job_id": job_id, **preview}

    def run_undo(self, ctx: JobContext) -> None:
        src_id = int(ctx.params["run_id"])
        run = self._run(src_id)
        root_path = run["dest_root"]
        root_id = self._root_id(root_path)
        rows = self._done_ops(src_id)
        by_op: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_op.setdefault(r["op"], []).append(r)
        relinks: dict[str, list[dict[str, Any]]] = {}
        for r in by_op.get("relink_own_symlink", []):
            relinks.setdefault(_key(r["link_target"]), []).append(r)
        counts = {"back": 0, "kept": 0, "failed": 0}
        with self.guard() as guard:
            uid = self.journal.start_run(
                mode="undo", kind=KIND, plan_id=run["plan_id"], plan_hash=run["plan_hash"],
                author=ctx.params.get("author", "user"), source_run_id=src_id,
                dest_root=root_path, note="Deshacer reorganización",
            )  # fmt: skip
            status = "failed"
            try:
                # 1. Recrear las carpetas que se borraron (de fuera adentro).
                dirs = sorted(by_op.get("rmdir_empty_source", []),
                              key=lambda r: len(r["dst_path"]))  # fmt: skip
                self._undo_simple(ctx, guard, uid, src_id, dirs, "mkdir_source")
                # 2. Cada fichero vuelve; después, sus enlaces.
                moves = list(reversed(by_op.get("rename_source", [])))
                for start in range(0, len(moves), CHUNK):
                    self._undo_moves(ctx, guard, uid, src_id, root_id, root_path,
                                     moves[start : start + CHUNK], relinks, counts)  # fmt: skip
                    done = min(start + CHUNK, len(moves))
                    ctx.progress(done / max(1, len(moves)), f"Devolviendo: {done}/{len(moves)}")
                # 3. Quitar las carpetas creadas si han quedado vacías (de dentro afuera).
                made = sorted(by_op.get("mkdir_source", []),
                              key=lambda r: -len(r["dst_path"]))  # fmt: skip
                self._undo_simple(ctx, guard, uid, src_id, made, "rmdir_empty_source")
                status = "partial" if counts["failed"] or counts["kept"] else "done"
            except JobCancelledError:
                status = "cancelled"
                raise
            finally:
                self.journal.finish_run(uid, status)
                if root_id is not None:
                    rebuild_dirs_from_db(self.db, root_id)
                ctx.progress(
                    1.0 if status == "done" else ctx.progress_value,
                    f"Deshacer reorganización {src_id}: {counts['back']} ficheros en su sitio,"
                    f" {counts['kept']} conservados, {counts['failed']} fallidos",
                )

    def _root_id(self, root_path: str) -> int | None:
        for r in self.roots.list():
            if r["kind"] == "source" and _key(r["path"]) == _key(root_path):
                return int(r["id"])
        return None

    def _undo_simple(
        self,
        ctx: JobContext,
        guard: FsGuard,
        uid: int,
        src_id: int,
        rows: list[dict[str, Any]],
        op: str,
    ) -> None:
        for start in range(0, len(rows), CHUNK):
            chunk = rows[start : start + CHUNK]
            recs = [OpRecord(uid, r["seq"], op, r["dst_path"]) for r in chunk]
            self.journal.record_many(recs)
            finals: list[OpRecord] = []
            for r, rec in zip(chunk, recs, strict=True):
                ctx.checkpoint()
                try:
                    res = guard.execute(op, path=r["dst_path"])
                except FsConflictError as e:
                    finals.append(replace(rec, state="skipped", error=str(e)))
                    continue
                except (FsGuardError, OSError) as e:
                    finals.append(replace(rec, state="failed", error=_msg(e)))
                    continue
                finals.append(replace(rec, state="done" if res.status is OpStatus.DONE
                                      else "skipped"))  # fmt: skip
                finals.append(OpRecord(src_id, r["seq"], r["op"], r["dst_path"], state="undone"))
            self.journal.record_many(finals)

    def _undo_moves(
        self,
        ctx: JobContext,
        guard: FsGuard,
        uid: int,
        src_id: int,
        root_id: int | None,
        root_path: str,
        moves: list[dict[str, Any]],
        relinks: dict[str, list[dict[str, Any]]],
        counts: dict[str, int],
    ) -> None:
        recs: list[OpRecord] = []
        for r in moves:
            recs.append(OpRecord(uid, r["seq"], "rename_source", r["src_path"],
                                 src_path=r["dst_path"], size=r["size"],
                                 mtime_ns=r["mtime_ns"]))  # fmt: skip
            for lk in relinks.get(_key(r["dst_path"]), []):
                recs.append(OpRecord(uid, lk["seq"], "relink_own_symlink", lk["dst_path"],
                                     src_path=lk["link_target"],
                                     link_target=lk["src_path"]))  # fmt: skip
        self.journal.record_many(recs)
        by_seq = {rec.seq: rec for rec in recs}
        finals: list[OpRecord] = []
        files: list[tuple[int, str]] = []
        back: dict[str, str] = {}
        retargets: list[tuple[int, int, str, str | None]] = []
        try:
            for r in moves:
                ctx.checkpoint()
                rec = by_seq[r["seq"]]
                links = relinks.get(_key(r["dst_path"]), [])
                action, reason = self._classify(r)
                if action != "back":
                    state = "skipped" if action == "gone" else "failed"
                    finals.append(replace(rec, state=state, error=reason))
                    finals += [replace(by_seq[lk["seq"]], state="skipped", error=NOT_BACK)
                               for lk in links]  # fmt: skip
                    counts["kept"] += 1
                    continue
                try:
                    guard.execute("rename_source", source=r["dst_path"], path=r["src_path"])
                except (FsGuardError, OSError) as e:
                    finals.append(replace(rec, state="failed", error=_msg(e)))
                    finals += [replace(by_seq[lk["seq"]], state="skipped", error=NOT_BACK)
                               for lk in links]  # fmt: skip
                    counts["failed"] += 1
                    continue
                counts["back"] += 1
                finals.append(replace(rec, state="done"))
                finals.append(OpRecord(src_id, r["seq"], r["op"], r["dst_path"], state="undone"))
                back[r["dst_path"]] = r["src_path"]
                if root_id is not None:
                    fid = self.file_id_at(root_id, self._relpath(root_path, r["dst_path"]))
                    if fid is not None:
                        files.append((fid, self._relpath(root_path, r["src_path"])))
                for lk in links:
                    lrec = by_seq[lk["seq"]]
                    try:
                        guard.execute("relink_own_symlink", path=lk["dst_path"],
                                      old_target=lk["link_target"],
                                      new_target=lk["src_path"])  # fmt: skip
                    except (FsGuardError, OSError) as e:
                        finals.append(replace(lrec, state="failed", error=_msg(e)))
                        continue
                    finals.append(replace(lrec, state="done"))
                    finals.append(OpRecord(src_id, lk["seq"], lk["op"], lk["dst_path"],
                                           state="undone"))  # fmt: skip
                    ref = self.link_op_for(lk["dst_path"])
                    if ref:
                        retargets.append((*ref, lk["src_path"], lk["src_path"]))
        finally:
            closed = {f.seq for f in finals if f.run_id == uid}
            finals += [replace(rec, state="skipped", error="No se llegó a ejecutar: se paró")
                       for rec in recs if rec.seq not in closed]  # fmt: skip
            self.journal.record_many(finals)
            if root_id is not None:
                self.move_files(root_id, files)
            self.journal.retarget(retargets)
            self.retarget_copies(back)

    # ------------------------------------------------------------------ recuperación

    def after_recover(self, rows: list[dict[str, Any]]) -> None:
        """Tras una caída: lo que el disco confirma que se hizo se refleja en la BD (D-049)."""
        by_root: dict[str, list[dict[str, Any]]] = {}
        retargets: list[tuple[int, int, str, str | None]] = []
        moved: dict[str, str] = {}
        for r in rows:
            if r["op"] == "rename_source" and r.get("dest_root"):
                by_root.setdefault(r["dest_root"], []).append(r)
                moved[r["src_path"]] = r["dst_path"]
            elif r["op"] == "relink_own_symlink":
                ref = self.link_op_for(r["dst_path"])
                if ref:
                    retargets.append((*ref, r["link_target"], r["link_target"]))
        for root_path, items in by_root.items():
            root_id = self._root_id(root_path)
            if root_id is None:
                continue
            pairs = []
            for r in items:
                fid = self.file_id_at(root_id, self._relpath(root_path, r["src_path"]))
                if fid is not None:
                    pairs.append((fid, self._relpath(root_path, r["dst_path"])))
            self.move_files(root_id, pairs)
            rebuild_dirs_from_db(self.db, root_id)
        self.journal.retarget(retargets)
        self.retarget_copies(moved)


class _Mover:
    """Aplica un plan de reorganización por lotes: todo `pending` antes de tocar el disco."""

    def __init__(
        self,
        svc: ReorganizeService,
        ctx: JobContext,
        guard: FsGuard,
        run_id: int,
        root_id: int,
        total: int,
    ) -> None:
        self.svc = svc
        self.ctx = ctx
        self.guard = guard
        self.run_id = run_id
        self.root_id = root_id
        self.root_path = norm(svc.roots.get(root_id)["path"])
        self.total = total
        self.journal = svc.journal
        self.seq = 0
        self.moved: dict[str, str] = {}  # original → ruta nueva
        self.not_moved: set[str] = set()
        self.done = self.skipped = self.failed = self.renamed = 0
        pause = svc.settings.get("apply_pause_ms") or 0
        self.pause = int(pause) / 1000

    def next_seq(self) -> int:
        self.seq += 1
        return self.seq

    def summary(self) -> str:
        return (
            f"Reorganización {self.run_id}: {self.renamed} ficheros movidos, {self.done}"
            f" operaciones hechas, {self.skipped} ya estaban o no hacía falta,"
            f" {self.failed} fallidas"
        )

    def _record(self, o: dict[str, Any]) -> OpRecord:
        seq = self.next_seq()
        if o["op"] == "mkdir":
            return OpRecord(self.run_id, seq, "mkdir_source", o["dst"])
        if o["op"] == "rename":
            return OpRecord(self.run_id, seq, "rename_source", o["dst"], src_path=o["src"],
                            size=o["size"], mtime_ns=o["mtime_ns"])  # fmt: skip
        if o["op"] == "relink":
            new = self.moved.get(o["src"]) or self.planned.get(o["src"])
            return OpRecord(self.run_id, seq, "relink_own_symlink", o["dst"], src_path=o["src"],
                            link_target=new)  # fmt: skip
        return OpRecord(self.run_id, seq, "rmdir_empty_source", o["dst"])

    def apply_chunk(self, ops: list[dict[str, Any]]) -> None:
        self.planned = {o["src"]: o["dst"] for o in ops if o["op"] == "rename"}
        items = [(o, self._record(o)) for o in ops]
        self.journal.record_many([rec for _, rec in items])
        self.finals: list[OpRecord] = []
        self.files: list[tuple[int, str]] = []
        self.links: list[tuple[int, int, str, str | None]] = []
        self.batch_moved: dict[str, str] = {}
        try:
            for o, rec in items:
                self.ctx.checkpoint()
                self._one(o, rec)
                if self.pause:
                    self.svc.execution.sleep(self.pause)
        finally:
            closed = {r.seq for r in self.finals}
            rest = [
                replace(rec, state="skipped", error="No se llegó a ejecutar: la ejecución se paró")
                for _, rec in items
                if rec.seq not in closed
            ]
            self.journal.record_many(self.finals + rest)
            self.svc.move_files(self.root_id, self.files)
            self.journal.retarget(self.links)
            self.svc.retarget_copies(self.batch_moved)
        self.ctx.progress(self.renamed / max(1, self.total), f"{self.renamed}/{self.total} movidos")

    def _finish(self, rec: OpRecord, state: str, error: str | None = None) -> None:
        self.finals.append(replace(rec, state=state, error=error))
        if state == "done":
            self.done += 1
        elif state == "skipped":
            self.skipped += 1
        else:
            self.failed += 1

    def _one(self, o: dict[str, Any], rec: OpRecord) -> None:
        op = o["op"]
        if op == "mkdir":
            try:
                res = self.guard.execute("mkdir_source", path=o["dst"])
            except (FsGuardError, OSError) as e:
                self._finish(rec, "failed", _msg(e))
                return
            for path in res.created:
                if _key(path) != _key(o["dst"]):
                    self.finals.append(OpRecord(self.run_id, self.next_seq(), "mkdir_source",
                                                norm(path), state="done"))  # fmt: skip
            created = any(_key(c) == _key(o["dst"]) for c in res.created)
            self._finish(rec, "done" if created else "skipped")
            return
        if op == "rename":
            self._rename(o, rec)
            return
        if op == "relink":
            new = self.moved.get(o["src"])
            if new is None:
                self._finish(rec, "skipped", "El original no se ha movido")
                return
            try:
                res = self.guard.execute("relink_own_symlink", path=o["dst"],
                                         old_target=o["src"], new_target=new)  # fmt: skip
            except (FsGuardError, OSError) as e:
                self._finish(rec, "failed", _msg(e))
                return
            self._finish(replace(rec, link_target=new), "done" if res.status is OpStatus.DONE
                         else "skipped")  # fmt: skip
            if o["link_run_id"]:
                self.links.append((o["link_run_id"], o["link_seq"], new, new))
            return
        try:
            res = self.guard.execute("rmdir_empty_source", path=o["dst"])
        except FsConflictError:
            self._finish(rec, "skipped", "No ha quedado vacía; se conserva")
            return
        except (FsGuardError, OSError) as e:
            self._finish(rec, "failed", _msg(e))
            return
        self._finish(rec, "done" if res.status is OpStatus.DONE else "skipped")

    def _rename(self, o: dict[str, Any], rec: OpRecord) -> None:
        src, dst = o["src"], o["dst"]
        try:
            st = os.lstat(src)
        except FileNotFoundError:
            st = None
        except OSError as e:
            self.not_moved.add(src)
            self._finish(rec, "failed", _msg(e))
            return
        if st is not None and (st.st_size, st.st_mtime_ns) != (o["size"], o["mtime_ns"]):
            self.not_moved.add(src)
            self._finish(rec, "failed", "El original ha cambiado desde el plan: genera uno nuevo")
            return
        try:
            res = self.guard.execute("rename_source", source=src, path=dst, expect_ino=o["ino"])
        except CrossDeviceError as e:
            self.not_moved.add(src)
            self._finish(rec, "failed", str(e))
            raise ServiceError(
                f"{e}. La reorganización se detiene: lo movido hasta ahora está en el journal y"
                " se puede deshacer"
            ) from e
        except (FsGuardError, OSError) as e:
            self.not_moved.add(src)
            self._finish(rec, "failed", _msg(e))
            return
        self.moved[src] = dst
        self.batch_moved[src] = dst
        self.renamed += 1
        if o["file_id"]:
            self.files.append((o["file_id"], self.svc._relpath(self.root_path, dst)))
        self._finish(rec, "done" if res.status is OpStatus.DONE else "skipped")

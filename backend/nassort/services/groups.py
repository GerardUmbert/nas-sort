"""Análisis (parseo + agrupación) persistido y bandeja de series (spec `series-grouping`)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.jobs import JobContext
from nassort.services import Author
from nassort.services.errors import ConflictError, InvalidInputError, NotFoundError
from nassort.services.grouping import FileRow, GroupKey, analyze
from nassort.services.parser import PARSER_VERSION

BATCH = 1000
STATUSES = ("new", "review", "ok", "ignored")

PARSE_UPSERT = (
    "INSERT INTO parses(file_id, parser_version, season, episode, episode_end, absolute,"
    " absolute_end, year, title_guess, episode_title, tags_json, sub_lang, rule, confidence,"
    " media_type, is_sample) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    " ON CONFLICT(file_id) DO UPDATE SET parser_version=excluded.parser_version,"
    " season=excluded.season, episode=excluded.episode, episode_end=excluded.episode_end,"
    " absolute=excluded.absolute, absolute_end=excluded.absolute_end, year=excluded.year,"
    " title_guess=excluded.title_guess, episode_title=excluded.episode_title,"
    " tags_json=excluded.tags_json, sub_lang=excluded.sub_lang, rule=excluded.rule,"
    " confidence=excluded.confidence, media_type=excluded.media_type,"
    " is_sample=excluded.is_sample"
)


def _chunks(rows: list, n: int = BATCH):
    for i in range(0, len(rows), n):
        yield rows[i : i + n]


class GroupsService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.after_analyze: Callable[[int], None] | None = None

    # ------------------------------------------------------------------ análisis

    def _load_files(self, root_id: int) -> list[FileRow]:
        rows: list[FileRow] = []
        last = 0
        while True:

            def page(c, last=last):
                return c.execute(
                    "SELECT id, relpath, parent, kind FROM files"
                    " WHERE root_id = ? AND gone = 0 AND id > ? ORDER BY id LIMIT 5000",
                    (root_id, last),
                ).fetchall()

            got = self.db.library.readers.read(page)
            if not got:
                return rows
            rows.extend(FileRow(r["id"], r["relpath"], r["parent"], r["kind"]) for r in got)
            last = got[-1]["id"]

    def analyze_root(self, root_id: int, ctx: JobContext | None = None) -> dict[str, int]:
        files = self._load_files(root_id)
        if ctx:
            ctx.progress(0.1, f"Analizando {len(files)} ficheros")
        result = analyze(files)  # en memoria, fuera de cualquier transacción

        parse_rows = [
            (fid, PARSER_VERSION, p.season, p.episode, p.episode_end, p.absolute, p.absolute_end,
             p.year, p.title, p.episode_title, json.dumps(p.tags, ensure_ascii=False),
             p.sub_lang, p.rule, p.confidence, p.media_type, int(p.is_sample))
            for fid, p in result.parses.items()
        ]  # fmt: skip
        for chunk in _chunks(parse_rows):
            if ctx:
                ctx.checkpoint()
            self.db.library.writer.run(lambda c, chunk=chunk: c.executemany(PARSE_UPSERT, chunk))
        if ctx:
            ctx.progress(0.5, "Guardando grupos")

        existing = self.db.library.readers.read(
            lambda c: {
                (r["source_dir"], r["series_key"], r["auto_variant"], r["media_type"]): dict(r)
                for r in c.execute("SELECT * FROM groups WHERE root_id = ?", (root_id,))
            }
        )
        ts = now_iso()
        inserts, updates = [], []
        for key, g in result.groups.items():
            ctx_json = json.dumps(g.context, ensure_ascii=False)
            old = existing.get(key)
            if old is None:
                inserts.append(
                    (root_id, g.label, g.source_dir, g.variant, key[1], key[2], g.media_type,
                     g.year, ctx_json, ts)
                )  # fmt: skip
            elif old["edited"]:
                updates.append(("ctx", ctx_json, ts, old["id"]))
            else:
                updates.append(("all", g.label, g.variant, g.year, ctx_json, ts, old["id"]))

        def write_groups(c) -> None:
            c.executemany(
                "INSERT INTO groups(root_id, label, source_dir, variant_label, series_key,"
                " auto_variant, media_type, year, context_json, updated_at, status, author)"
                " VALUES (?,?,?,?,?,?,?,?,?,?, 'new', 'auto')",
                inserts,
            )
            for u in updates:
                if u[0] == "ctx":
                    c.execute(
                        "UPDATE groups SET context_json = ?, updated_at = ? WHERE id = ?", u[1:]
                    )
                else:
                    c.execute(
                        "UPDATE groups SET label = ?, variant_label = ?, year = ?,"
                        " context_json = ?, updated_at = ? WHERE id = ?",
                        u[1:],
                    )

        self.db.library.writer.run(write_groups)
        ids = self.db.library.readers.read(
            lambda c: {
                (r["source_dir"], r["series_key"], r["auto_variant"], r["media_type"]): r["id"]
                for r in c.execute(
                    "SELECT id, source_dir, series_key, auto_variant, media_type FROM groups"
                    " WHERE root_id = ?",
                    (root_id,),
                )
            }
        )

        current = self.db.library.readers.read(
            lambda c: {
                r["file_id"]: (r["group_id"], r["pinned"], r["role"])
                for r in c.execute(
                    "SELECT gf.file_id, gf.group_id, gf.pinned, gf.role FROM group_files gf"
                    " JOIN files f ON f.id = gf.file_id WHERE f.root_id = ?",
                    (root_id,),
                )
            }
        )
        upserts, deletes = [], []
        for fid, (key, role) in result.assignment.items():
            gid = ids[key]
            cur = current.get(fid)
            if cur and cur[1]:  # fijado por el usuario
                continue
            if cur is None or cur[0] != gid or cur[2] != role:
                upserts.append((gid, fid, role))
        live = {f.id for f in files}
        for fid, (_gid, pinned, _role) in current.items():
            if not pinned and (fid not in result.assignment or fid not in live):
                deletes.append((fid,))
        for chunk in _chunks(upserts):
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "INSERT INTO group_files(group_id, file_id, role, pinned) VALUES (?, ?, ?, 0)"
                    " ON CONFLICT(file_id) DO UPDATE SET group_id = excluded.group_id,"
                    " role = excluded.role",
                    chunk,
                )
            )
        for chunk in _chunks(deletes):
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "DELETE FROM group_files WHERE file_id = ? AND pinned = 0", chunk
                )
            )
        removed = self.db.library.writer.run(
            lambda c: (
                c.execute(
                    "DELETE FROM groups WHERE root_id = ? AND edited = 0 AND status = 'new'"
                    " AND NOT EXISTS (SELECT 1 FROM group_files gf WHERE gf.group_id = groups.id)"
                    " AND NOT EXISTS (SELECT 1 FROM identifications i"
                    " WHERE i.group_id = groups.id)",
                    (root_id,),
                ).rowcount
            )
        )
        return {
            "files": len(files),
            "groups": len(result.groups),
            "new_groups": len(inserts),
            "moved_files": len(upserts),
            "removed_groups": removed,
        }

    def run_job(self, ctx: JobContext) -> None:
        root_id = int(ctx.params["root_id"])
        stats = self.analyze_root(root_id, ctx)
        ctx.progress(1.0, f"{stats['groups']} grupos ({stats['new_groups']} nuevos)")
        if self.after_analyze is not None:
            self.after_analyze(root_id)

    def roots_needing_analysis(self) -> list[int]:
        return self.db.library.readers.read(
            lambda c: [
                r[0]
                for r in c.execute(
                    "SELECT DISTINCT f.root_id FROM files f LEFT JOIN parses p ON p.file_id = f.id"
                    " WHERE f.gone = 0 AND (p.file_id IS NULL OR p.parser_version < ?)",
                    (PARSER_VERSION,),
                )
            ]
        )

    # ------------------------------------------------------------------ bandeja

    def list(
        self,
        *,
        status: str | None = None,
        media_type: str | None = None,
        q: str | None = None,
        root_id: int | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        where, args = [], []
        if status:
            where.append("g.status = ?")
            args.append(status)
        if media_type:
            where.append("g.media_type = ?")
            args.append(media_type)
        if root_id:
            where.append("g.root_id = ?")
            args.append(root_id)
        if q:
            where.append("(g.label LIKE ? OR g.source_dir LIKE ? OR g.context_json LIKE ?)")
            args += [f"%{q}%"] * 3
        if cursor:
            key, _, gid = cursor.rpartition("|")
            where.append("(g.series_key, g.id) > (?, ?)")
            args += [key, int(gid)]
        sql = (
            "SELECT g.* FROM groups g"
            + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY g.series_key, g.id LIMIT ?"
        )

        def read(c):
            rows = [dict(r) for r in c.execute(sql, [*args, limit + 1])]
            ids = [r["id"] for r in rows[:limit]]
            stats = {}
            if ids:
                marks = ",".join("?" * len(ids))
                for s in c.execute(
                    "SELECT gf.group_id, count(*) AS videos,"
                    " count(DISTINCT coalesce(p.season, -1) || ':' ||"
                    "   coalesce(p.episode, p.absolute, -1)) AS episodes,"
                    " min(coalesce(p.absolute, p.episode)) AS first_ep,"
                    " max(coalesce(p.absolute_end, p.absolute, p.episode_end, p.episode))"
                    " AS last_ep,"
                    " sum(f.size) AS bytes, count(DISTINCT p.season) AS seasons"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN parses p ON p.file_id = f.id"
                    f" WHERE gf.role = 'video' AND f.gone = 0 AND gf.group_id IN ({marks})"
                    " GROUP BY gf.group_id",
                    ids,
                ):
                    stats[s["group_id"]] = dict(s)
                idents = {
                    r["group_id"]: dict(r)
                    for r in c.execute(
                        f"SELECT * FROM identifications WHERE group_id IN ({marks})", ids
                    )
                }
            else:
                idents = {}
            return rows, stats, idents

        rows, stats, idents = self.db.library.readers.read(read)
        more = len(rows) > limit
        rows = rows[:limit]
        for r in rows:
            r["context"] = json.loads(r.pop("context_json") or "{}")
            r["stats"] = stats.get(r["id"], {"videos": 0, "episodes": 0})
            r["identification"] = idents.get(r["id"])
        last = rows[-1] if rows else None
        return {
            "items": rows,
            "next_cursor": f"{last['series_key']}|{last['id']}" if more and last else None,
        }

    def get(self, group_id: int) -> dict[str, Any]:
        def read(c):
            g = c.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
            if g is None:
                return None
            files = [
                dict(r)
                for r in c.execute(
                    "SELECT f.id, f.relpath, f.size, f.kind, f.ext, f.gone, gf.role, gf.pinned,"
                    " p.season, p.episode, p.episode_end, p.absolute, p.absolute_end, p.year,"
                    " p.title_guess, p.episode_title, p.tags_json, p.sub_lang, p.rule,"
                    " p.confidence, p.media_type"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN parses p ON p.file_id = f.id"
                    " WHERE gf.group_id = ? ORDER BY f.relpath",
                    (group_id,),
                )
            ]
            ident = c.execute(
                "SELECT * FROM identifications WHERE group_id = ?", (group_id,)
            ).fetchone()
            siblings = [
                dict(r)
                for r in c.execute(
                    "SELECT id, label, variant_label, status FROM groups"
                    " WHERE series_key = ? AND id != ? ORDER BY id",
                    (g["series_key"], group_id),
                )
            ]
            return dict(g), files, dict(ident) if ident else None, siblings

        got = self.db.library.readers.read(read)
        if got is None:
            raise NotFoundError(f"Grupo {group_id} no encontrado")
        g, files, ident, siblings = got
        g["context"] = json.loads(g.pop("context_json") or "{}")
        for f in files:
            f["tags"] = json.loads(f.pop("tags_json") or "{}")
        g["files"] = files
        g["identification"] = ident
        g["siblings"] = siblings
        return g

    # ------------------------------------------------------------------ correcciones

    def update(self, group_id: int, changes: dict[str, Any], author: Author) -> dict[str, Any]:
        group = self.get(group_id)
        ts = now_iso()
        allowed = {"label", "variant_label", "status", "merge_into", "split_files", "add_files"}
        unknown = set(changes) - allowed
        if unknown:
            raise InvalidInputError(f"Campos no admitidos: {sorted(unknown)}")
        if "status" in changes and changes["status"] not in STATUSES:
            raise InvalidInputError(f"Estado no válido: {changes['status']}")
        if "label" in changes and not str(changes["label"]).strip():
            raise InvalidInputError("El nombre no puede estar vacío")

        if "merge_into" in changes:
            target = int(changes["merge_into"])
            if target == group_id:
                raise InvalidInputError("No se puede unir un grupo consigo mismo")
            self.get(target)

            def merge(c) -> None:
                c.execute(
                    "UPDATE group_files SET group_id = ?, pinned = 1 WHERE group_id = ?",
                    (target, group_id),
                )
                c.execute(
                    "UPDATE groups SET edited = 1, author = ?, updated_at = ? WHERE id = ?",
                    (author.value, ts, target),
                )
                c.execute("DELETE FROM identifications WHERE group_id = ?", (group_id,))
                c.execute("DELETE FROM mappings WHERE group_id = ?", (group_id,))
                c.execute("DELETE FROM groups WHERE id = ?", (group_id,))

            self.db.library.writer.run(merge)
            return self.get(target)

        if "split_files" in changes:
            file_ids = [int(x) for x in changes["split_files"]]
            own = {f["id"] for f in group["files"]}
            if not file_ids or not set(file_ids) <= own:
                raise InvalidInputError("Los ficheros a separar deben ser de este grupo")
            label = str(changes.get("label") or group["label"])
            variant = str(changes.get("variant_label") or f"{group['variant_label'] or ''} (2)")

            def split(c) -> int:
                new_id = int(
                    c.execute(
                        "INSERT INTO groups(root_id, label, source_dir, variant_label, series_key,"
                        " auto_variant, media_type, year, context_json, status, author, edited,"
                        " updated_at) SELECT root_id, ?, source_dir, ?, series_key, ?, media_type,"
                        " year, context_json, 'new', ?, 1, ? FROM groups WHERE id = ?",
                        (label, variant.strip(), f"user-{uuid.uuid4().hex[:8]}", author.value,
                         ts, group_id),
                    ).lastrowid
                )  # fmt: skip
                c.executemany(
                    "UPDATE group_files SET group_id = ?, pinned = 1 WHERE file_id = ?",
                    [(new_id, fid) for fid in file_ids],
                )
                c.execute(
                    "UPDATE groups SET edited = 1, updated_at = ? WHERE id = ?", (ts, group_id)
                )
                return new_id

            return self.get(self.db.library.writer.run(split))

        if "add_files" in changes:
            file_ids = [int(x) for x in changes["add_files"]]

            def add(c) -> None:
                for fid in file_ids:
                    row = c.execute("SELECT role FROM group_files WHERE file_id = ?", (fid,))
                    r = row.fetchone()
                    if r is None:
                        kind = c.execute("SELECT kind FROM files WHERE id = ?", (fid,)).fetchone()
                        if kind is None:
                            raise ConflictError(f"Fichero {fid} no encontrado")
                        c.execute(
                            "INSERT INTO group_files(group_id, file_id, role, pinned)"
                            " VALUES (?, ?, ?, 1)",
                            (group_id, fid, kind[0] if kind[0] != "other" else "video"),
                        )
                    else:
                        c.execute(
                            "UPDATE group_files SET group_id = ?, pinned = 1 WHERE file_id = ?",
                            (group_id, fid),
                        )

            self.db.library.writer.run(add)

        sets, args = [], []
        for col in ("label", "variant_label", "status"):
            if col in changes:
                sets.append(f"{col} = ?")
                args.append(str(changes[col]).strip())
        if sets or "add_files" in changes:
            sets += ["edited = 1", "author = ?", "updated_at = ?"]
            args += [author.value, ts, group_id]
            self.db.library.writer.run(
                lambda c: c.execute(f"UPDATE groups SET {', '.join(sets)} WHERE id = ?", args)
            )
        return self.get(group_id)

    def unassigned(self, root_id: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
        sql = (
            "SELECT f.id, f.root_id, f.relpath, f.size, f.kind FROM files f"
            " LEFT JOIN group_files gf ON gf.file_id = f.id"
            " WHERE gf.file_id IS NULL AND f.gone = 0 AND f.kind = 'video'"
            + (" AND f.root_id = ?" if root_id else "")
            + " ORDER BY f.id LIMIT ?"
        )
        args = [root_id, limit] if root_id else [limit]
        return self.db.library.readers.read(lambda c: [dict(r) for r in c.execute(sql, args)])


def group_key(row: dict[str, Any]) -> GroupKey:
    return (row["source_dir"], row["series_key"], row["auto_variant"], row["media_type"])

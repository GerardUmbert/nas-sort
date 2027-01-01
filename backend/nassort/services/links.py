"""Salud de los enlaces creados y su reparación (spec `link-health`, D-038).

Comprobar los enlaces hace `stat` de los originales: puede despertar discos del array.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Any

from nassort.db import Database
from nassort.db.journal import OpRecord, now_iso
from nassort.fsguard.errors import FsGuardError
from nassort.fsguard.guard import read_link
from nassort.jobs import JobCancelledError, JobContext, JobManager
from nassort.services import Author
from nassort.services.errors import InvalidInputError, ServiceError
from nassort.services.execution import (
    PROBE_PREFIX,
    ExecutionService,
    PreflightError,
    _is_link_to,
    _msg,
    norm,
    within,
)
from nassort.services.roots import RootsService

BATCH = 1000
STATES = ("ok", "broken", "changed", "missing", "repaired")


def link_state(dst: str, target: str) -> str:
    if not os.path.lexists(dst):
        return "missing"
    if not os.path.islink(dst) or norm(read_link(dst)) != norm(target):
        return "changed"
    if not os.path.exists(dst):  # sigue el enlace: el original ya no está
        return "broken"
    return "ok"


class LinksService:
    def __init__(
        self, db: Database, execution: ExecutionService, roots: RootsService, jobs: JobManager
    ) -> None:
        self.db = db
        self.execution = execution
        self.roots = roots
        self.jobs = jobs
        self.journal = db.journal

    # ------------------------------------------------------------------ comprobar

    def _created_links(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        after = 0
        while True:
            rows = self.db.journal_store.readers.read(
                lambda c, after=after: c.execute(
                    "SELECT o.id, o.run_id, o.seq, o.dst_path, o.link_target, o.size"
                    " FROM ops o JOIN runs r ON r.id = o.run_id"
                    " WHERE r.mode = 'apply' AND o.op = 'symlink' AND o.state = 'done'"
                    " AND o.id > ? ORDER BY o.id LIMIT ?",
                    (after, BATCH),
                ).fetchall()
            )
            if not rows:
                return out
            out += [
                dict(r)
                for r in rows
                if not os.path.basename(r["dst_path"]).startswith(PROBE_PREFIX)
            ]
            after = rows[-1]["id"]

    def check(self, ctx: JobContext | None = None) -> dict[str, int]:
        links = self._created_links()
        sources = [r for r in self.roots.list() if r["kind"] == "source" and r["origin"] == "mount"]
        ts = now_iso()
        rows: list[tuple] = []
        counts = dict.fromkeys(STATES, 0)
        for i, link in enumerate(links, 1):
            if ctx is not None and i % 200 == 0:
                ctx.checkpoint()
                ctx.progress(i / len(links), f"Comprobando enlaces: {i}/{len(links)}")
            state = link_state(link["dst_path"], link["link_target"])
            cand_id, cand_path = None, None
            if state == "broken":
                cand_id, cand_path = self._candidate(link["link_target"], link["size"], sources)
            counts[state] += 1
            rows.append((link["run_id"], link["seq"], link["dst_path"], link["link_target"],
                         state, cand_id, cand_path, ts))  # fmt: skip
        self.db.library.writer.run(lambda c: c.execute("DELETE FROM link_health"))
        for i in range(0, len(rows), BATCH):
            chunk = rows[i : i + BATCH]
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "INSERT INTO link_health(run_id, seq, dst_path, target, state,"
                    " candidate_file_id, candidate_path, checked_at) VALUES (?,?,?,?,?,?,?,?)",
                    chunk,
                )
            )
        return counts

    def run_check(self, ctx: JobContext) -> None:
        counts = self.check(ctx)
        ctx.progress(
            1.0,
            f"{counts['ok']} bien, {counts['broken']} rotos, {counts['changed']} cambiados,"
            f" {counts['missing']} desaparecidos",
        )

    def _candidate(
        self, target: str, size: int | None, sources: list[dict[str, Any]]
    ) -> tuple[int | None, str | None]:
        """Busca en el último escaneo el fichero al que se movió el original."""
        root = next((r for r in sources if within(target, r["path"])), None)
        name = os.path.basename(norm(target))
        old = None
        if root is not None:
            rel = os.path.relpath(norm(target), norm(root["path"])).replace(os.sep, "/")
            old = self.db.library.readers.read(
                lambda c: c.execute(
                    "SELECT id, size, dev, ino FROM files WHERE root_id = ? AND relpath = ?",
                    (root["id"], rel),
                ).fetchone()
            )
        if old is not None and old["ino"]:
            hits = self.db.library.readers.read(
                lambda c: c.execute(
                    "SELECT f.id, f.relpath, r.path FROM files f JOIN roots r ON r.id = f.root_id"
                    " WHERE f.ino = ? AND f.gone = 0 AND f.id != ? AND r.origin = 'mount'"
                    " AND r.kind = 'source' AND (? IS NULL OR f.dev = ?) LIMIT 2",
                    (old["ino"], old["id"], old["dev"], old["dev"]),
                ).fetchall()
            )
            if len(hits) == 1:
                return hits[0]["id"], _abs(hits[0]["path"], hits[0]["relpath"])
        want = old["size"] if old is not None else size
        if want is None:
            return None, None
        hits = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT f.id, f.relpath, r.path FROM files f JOIN roots r ON r.id = f.root_id"
                " WHERE f.size = ? AND f.gone = 0 AND r.origin = 'mount' AND r.kind = 'source'",
                (want,),
            ).fetchall()
        )
        same = [
            h
            for h in hits
            if h["relpath"].rsplit("/", 1)[-1] == name
            and norm(_abs(h["path"], h["relpath"])) != norm(target)
        ]
        if len(same) == 1:
            return same[0]["id"], _abs(same[0]["path"], same[0]["relpath"])
        return None, None

    # ------------------------------------------------------------------ consultar

    def summary(self) -> dict[str, Any]:
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT state, count(*) AS n, max(checked_at) AS at FROM link_health GROUP BY state"
            ).fetchall()
        )
        counts = dict.fromkeys(STATES, 0)
        checked = None
        for r in rows:
            counts[r["state"]] = r["n"]
            checked = max(checked or "", r["at"] or "") or None
        return {"counts": counts, "checked_at": checked}

    def alert(self) -> str | None:
        """Aviso para la cabecera si la última comprobación encontró enlaces rotos o quitados."""
        s = self.summary()
        broken, missing = s["counts"]["broken"], s["counts"]["missing"]
        if not broken and not missing:
            return None
        when = (s["checked_at"] or "")[:16].replace("T", " ")
        parts = [f"{broken} roto(s)"] if broken else []
        parts += [f"{missing} desaparecido(s)"] if missing else []
        return (
            f"La comprobación de enlaces del {when} encontró {' y '.join(parts)}."
            " Revisa Salud de enlaces."
        )

    def list(
        self, *, state: str | None = None, after: tuple[int, int] = (0, 0), limit: int = 200
    ) -> dict[str, Any]:
        where, args = ["(run_id, seq) > (?, ?)"], [after[0], after[1]]
        if state:
            if state not in STATES:
                raise InvalidInputError(f"Estado no válido: {state}")
            where.append("state = ?")
            args.append(state)
        rows = self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    f"SELECT * FROM link_health WHERE {' AND '.join(where)}"
                    " ORDER BY run_id, seq LIMIT ?",
                    [*args, limit + 1],
                )
            ]
        )
        more = len(rows) > limit
        rows = rows[:limit]
        nxt = [rows[-1]["run_id"], rows[-1]["seq"]] if more and rows else None
        return {"items": rows, "next_after": nxt}

    # ------------------------------------------------------------------ reparar

    def repair(self, items: list[dict[str, Any]], *, author: Author = Author.USER) -> dict:
        if not self.execution.config.mode.writes:
            raise PreflightError(
                {"checks": [{"level": "error", "ok": False,
                             "message": "nas-sort está en modo solo lectura"}]}
            )  # fmt: skip
        if not items:
            raise InvalidInputError("No hay enlaces que reparar")
        clean = []
        for it in items:
            try:
                clean.append({"run_id": int(it["run_id"]), "seq": int(it["seq"]),
                              "path": it.get("path") or None})  # fmt: skip
            except (KeyError, TypeError, ValueError) as e:
                raise InvalidInputError("Cada enlace necesita run_id y seq") from e
        job_id = self.jobs.submit(
            "repair", {"items": clean, "author": author.value}, author=author.value
        )
        return {"job_id": job_id, "items": len(clean)}

    def run_repair(self, ctx: JobContext) -> None:
        items = ctx.params["items"]
        author = ctx.params.get("author", "user")
        dests = [
            r["path"]
            for r in self.roots.list()
            if r["kind"] == "dest" and r["origin"] == "mount" and r["exists"]
        ]
        if not dests:
            raise ServiceError("No hay ninguna raíz de destino montada")
        work = []
        for it in items:
            health = self.db.library.readers.read(
                lambda c, it=it: c.execute(
                    "SELECT * FROM link_health WHERE run_id = ? AND seq = ?",
                    (it["run_id"], it["seq"]),
                ).fetchone()
            )
            new = it.get("path") or (health["candidate_path"] if health else None)
            op = self.db.journal_store.readers.read(
                lambda c, it=it: c.execute(
                    "SELECT * FROM ops WHERE run_id = ? AND seq = ? AND op = 'symlink'",
                    (it["run_id"], it["seq"]),
                ).fetchone()
            )
            if op is None or op["state"] != "done" or not new:
                continue
            root = next((d for d in dests if within(op["dst_path"], d)), None)
            if root is not None:
                work.append((root, dict(op), norm(new)))
        if not work:
            raise ServiceError("Ningún enlace se puede reparar (sin candidato o ya reparado)")
        by_root: dict[str, list] = {}
        for root, op, new in work:
            by_root.setdefault(root, []).append((op, new))
        fixed = failed = 0
        with self.execution.guard(list(by_root)) as guard:
            for root, group in by_root.items():
                rid = self.journal.start_run(
                    mode="apply", plan_id=None, plan_hash=None, author=author,
                    dest_root=norm(root), note="Reparación de enlaces",
                )  # fmt: skip
                status = "failed"
                seq = 0
                try:
                    for op, new in group:
                        ctx.checkpoint()
                        ok = self._repair_one(guard, rid, seq, op, new)
                        seq += 2
                        fixed += ok
                        failed += not ok
                    status = "partial" if failed else "done"
                except JobCancelledError:
                    status = "cancelled"
                    raise
                finally:
                    self.journal.finish_run(rid, status)
        ctx.progress(1.0, f"{fixed} enlaces reparados, {failed} no")

    def _repair_one(self, guard, rid: int, seq: int, op: dict[str, Any], new: str) -> bool:
        dst, old = op["dst_path"], op["link_target"]
        rm = OpRecord(rid, seq + 1, "remove_own_symlink", dst, link_target=old)
        self.journal.record(rm)
        try:
            guard.remove_own_symlink(dst, old)
        except (FsGuardError, OSError) as e:
            self.journal.record(replace(rm, state="failed", error=_msg(e)))
            return False
        self.journal.record(replace(rm, state="done"))
        self.journal.record(OpRecord(op["run_id"], op["seq"], "symlink", dst, state="undone"))
        try:
            st = os.lstat(new)
            size, mtime = st.st_size, st.st_mtime_ns
        except OSError:
            size = mtime = None
        mk = OpRecord(rid, seq + 2, "symlink", dst, src_path=new, link_target=new,
                      size=size, mtime_ns=mtime)  # fmt: skip
        self.journal.record(mk)
        try:
            guard.symlink(dst, new)
            if not _is_link_to(dst, new):
                raise ServiceError("El enlace no apunta al nuevo original")
        except (FsGuardError, OSError, ServiceError) as e:
            self.journal.record(replace(mk, state="failed", error=_msg(e)))
            return False
        self.journal.record(replace(mk, state="done"))
        self.db.library.writer.run(
            lambda c: c.execute(
                "UPDATE link_health SET state = 'repaired', candidate_path = ?"
                " WHERE run_id = ? AND seq = ?",
                (new, op["run_id"], op["seq"]),
            )
        )
        return True


def _abs(root: str, rel: str) -> str:
    return norm(os.path.join(root, *rel.split("/")))

"""Aplicar, deshacer y recuperar planes (spec `link-execution`, D-037..D-039).

Reglas:
- Toda escritura fuera de /config pasa por el FS Guard, y cada operación queda `pending` en el
  journal antes de tocar el disco.
- Aquí solo se lee el disco (`lstat`, `readlink`, leer ficheros pequeños para el hash).
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from nassort.config import Mode, Settings
from nassort.db import Database
from nassort.db.journal import OpRecord
from nassort.fsguard import FsGuard
from nassort.fsguard.errors import FsGuardError
from nassort.fsguard.guard import OpResult, OpStatus, read_link
from nassort.jobs import JobCancelledError, JobContext, JobManager
from nassort.roots import is_writable
from nassort.services import Author
from nassort.services.errors import InvalidInputError, NotFoundError, ServiceError
from nassort.services.plans import PlansService
from nassort.services.roots import RootsService
from nassort.services.settings import SettingsService

PAGE = 1000
CHUNK = 100  # operaciones por lote del journal (un fsync para dejarlas `pending`)
SAMPLE = 20
ENTRY_BYTES = 4096
MAX_CONSECUTIVE_FAILURES = 50
CREATES = ("mkdir", "symlink", "copy_small_file", "write_nfo")
UNDO_OP = {
    "symlink": "remove_own_symlink",
    "copy_small_file": "remove_own_file",
    "write_nfo": "remove_own_file",
    "mkdir": "rmdir_own_empty",
}
PROBE_PREFIX = ".nassort-preflight-"
NO_SPACE = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}


class PreflightError(ServiceError):
    status = 409

    def __init__(self, preflight: dict[str, Any]) -> None:
        self.preflight = preflight
        bad = [c["message"] for c in preflight["checks"] if c["level"] == "error" and not c["ok"]]
        super().__init__("No se puede aplicar: " + "; ".join(bad))


class _OpFailure(Exception):
    """Fallo de una operación concreta: se registra y la ejecución sigue."""


class _NoSpace(ServiceError):
    status = 507


# ---------------------------------------------------------------------- utilidades de lectura


def norm(path: str) -> str:
    return os.path.normpath(path)


def dest_path(root: str, rel: str) -> str:
    return norm(os.path.join(root, *rel.split("/")))


def within(path: str, root: str) -> bool:
    p, r = os.path.normcase(norm(path)), os.path.normcase(norm(root))
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def hash_file(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            while chunk := fh.read(1 << 20):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def default_free(path: str) -> int | None:
    statvfs = getattr(os, "statvfs", None)
    if statvfs is None:
        return None
    try:
        st = statvfs(path)
    except OSError:
        return None
    return st.f_bavail * st.f_frsize


def stale_reason(payload: dict[str, Any]) -> str | None:
    """Motivo por el que un original ya no es el del plan, o None si coincide."""
    src = payload.get("target") or payload.get("source")
    if not src:
        return None
    try:
        st = os.lstat(src)
    except FileNotFoundError:
        return "El original ya no existe: vuelve a escanear y genera el plan de nuevo"
    except OSError as e:
        return f"No se puede leer el original ({e.strerror or type(e).__name__})"
    size, mtime = payload.get("size"), payload.get("mtime_ns")
    if (size is not None and st.st_size != size) or (mtime is not None and st.st_mtime_ns != mtime):
        return "El original ha cambiado desde el escaneo: vuelve a escanear y genera el plan"
    return None


def _is_link_to(path: str, target: str | None) -> bool:
    return bool(target) and os.path.islink(path) and norm(read_link(path)) == norm(target)


def _lexists(path: str) -> bool:
    return os.path.lexists(path)


def _human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


# ---------------------------------------------------------------------- servicio


class ExecutionService:
    def __init__(
        self,
        db: Database,
        config: Settings,
        roots: RootsService,
        settings: SettingsService,
        plans: PlansService,
        jobs: JobManager,
        *,
        disk_free: Callable[[str], int | None] = default_free,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.db = db
        self.config = config
        self.roots = roots
        self.settings = settings
        self.plans = plans
        self.jobs = jobs
        self.journal = db.journal
        self.disk_free = disk_free
        self.sleep = sleep
        # La reorganización de originales (D-049) se registra aquí para deshacer y recuperar.
        self.reorganizer: Any = None

    # ------------------------------------------------------------------ FS Guard

    def _writable(self, path: Path) -> bool:
        return is_writable(path, **self.roots.probe)

    def mounted_sources(self) -> list[dict[str, Any]]:
        return [
            r
            for r in self.roots.list()
            if r["kind"] == "source" and r["origin"] == "mount" and r["exists"]
        ]

    def guard(self, dests: list[str]) -> FsGuard:
        return FsGuard(
            sources=[r["path"] for r in self.mounted_sources()],
            dests=dests,
            mode=self.config.mode,
            writable_probe=self._writable,
        )

    # ------------------------------------------------------------------ plan

    def _iter_ops(self, plan_id: int) -> Iterator[dict[str, Any]]:
        after = 0
        while True:
            rows = self.db.library.readers.read(
                lambda c, after=after: c.execute(
                    "SELECT seq, op, dst_relpath, payload, conflict FROM plan_ops"
                    " WHERE plan_id = ? AND seq > ? ORDER BY seq LIMIT ?",
                    (plan_id, after, PAGE),
                ).fetchall()
            )
            if not rows:
                return
            for r in rows:
                d = dict(r)
                d["payload"] = json.loads(d["payload"] or "{}")
                yield d
            after = rows[-1]["seq"]

    # ------------------------------------------------------------------ preflight

    def preflight(self, plan_id: int) -> dict[str, Any]:
        plan = self.plans.get(plan_id)
        checks: list[dict[str, Any]] = []

        def add(cid: str, ok: bool, message: str, level: str = "error") -> None:
            checks.append({"id": cid, "ok": bool(ok), "level": level, "message": message})

        if self.config.mode.writes:
            add("mode", True, f"Modo escritura (NASSORT_MODE={self.config.mode.value})")
        else:
            add(
                "mode",
                False,
                "nas-sort está en modo solo lectura: arranca el contenedor con"
                " NASSORT_MODE=write para aplicar",
            )

        roots = self.roots.list()
        sources = [r for r in roots if r["kind"] == "source" and r["origin"] == "mount"]
        present = [r for r in sources if r["exists"]]
        writable = [r["path"] for r in present if r["writable"]]
        if not present:
            add("sources", False, "No hay ningún origen montado en el contenedor")
        elif writable and self.config.mode is Mode.REORGANIZE:
            add(
                "sources",
                True,
                "Orígenes con escritura (modo reorganizar): el plan de enlaces no los toca",
                level="warning",
            )
        elif writable:
            add(
                "sources",
                False,
                "Origen montado con escritura: "
                + ", ".join(writable)
                + ". Móntalo en solo lectura (ro) para aplicar",
            )
        else:
            add("sources", True, f"{len(present)} origen(es) montado(s) en solo lectura")

        if plan["status"] == "blocked":
            add("plan", False, "El plan tiene conflictos: resuélvelos y genera el plan de nuevo")
        else:
            add("plan", True, "El plan no tiene conflictos")

        dest = next((r for r in roots if r["id"] == plan.get("dest_root_id")), None)
        if dest is None:
            add(
                "dest",
                False,
                "El plan no tiene raíz de destino: registra una en Orígenes y genera el plan",
            )
        elif not dest["exists"]:
            add("dest", False, f"La raíz de destino {dest['path']} no existe en el contenedor")
        elif not dest["writable"]:
            add("dest", False, f"La raíz de destino {dest['path']} no es escribible")
        else:
            add("dest", True, f"Destino {dest['path']} escribible")

        total, outside, need = 0, 0, 0
        sample: list[dict[str, Any]] = []
        first_target: str | None = None
        step = max(1, int(plan["stats"].get("ops") or 1) // SAMPLE)
        src_roots = [r["path"] for r in present]
        for o in self._iter_ops(plan_id):
            total += 1
            p = o["payload"]
            need += ENTRY_BYTES
            if o["op"] == "copy_small_file":
                need += int(p.get("size") or 0)
            elif o["op"] == "write_nfo":
                need += len((p.get("content") or "").encode("utf-8"))
            src = p.get("target") or p.get("source")
            if not src:
                continue
            if not any(within(src, r) for r in src_roots):
                outside += 1
                continue
            if first_target is None and o["op"] == "symlink":
                first_target = src
            if o["seq"] % step == 0 and len(sample) < SAMPLE:
                sample.append(o)

        if total == 0:
            add("targets", False, "El plan no tiene operaciones")
        elif outside:
            add(
                "targets",
                False,
                f"{outside} original(es) fuera de los orígenes montados"
                " (¿el plan viene de un inventario? Monta la carpeta y vuelve a escanear)",
            )
        else:
            add("targets", True, "Todos los originales están en orígenes montados")

        if dest is not None and dest["exists"]:
            free = self.disk_free(dest["path"])
            if free is None:
                add("space", True, "No se ha podido medir el espacio libre", level="warning")
            elif free < need:
                add(
                    "space",
                    False,
                    f"Hace falta unos {_human(need)} y quedan {_human(free)} en el destino",
                )
            else:
                add(
                    "space", True, f"Espacio: hace falta unos {_human(need)}, quedan {_human(free)}"
                )

        changed = [o for o in sample if stale_reason(o["payload"])]
        if changed:
            add(
                "sample",
                False,
                f"{len(changed)} de {len(sample)} originales de muestra han cambiado desde el"
                " escaneo: esas operaciones fallarán. Vuelve a escanear y genera el plan",
                level="warning",
            )
        elif sample:
            add("sample", True, f"{len(sample)} originales de muestra sin cambios", level="warning")

        add(
            "probe",
            True,
            "Al empezar se creará, se comprobará y se quitará un enlace de prueba en el destino",
            level="info",
        )
        ok = all(c["ok"] for c in checks if c["level"] == "error")
        return {
            "plan_id": plan_id,
            "hash": plan["hash"],
            "dest": dest["path"] if dest else None,
            "ops": total,
            "ok": ok,
            "checks": checks,
            "probe_target": first_target,
        }

    # ------------------------------------------------------------------ aplicar

    def execute(
        self, plan_id: int, confirm: int | None, *, author: Author = Author.USER
    ) -> dict[str, Any]:
        # Modo y orígenes primero: en solo lectura se responde 409 aunque el plan no exista.
        if not self.config.mode.writes:
            raise PreflightError(
                {"checks": [{"id": "mode", "level": "error", "ok": False,
                             "message": "nas-sort está en modo solo lectura"}]}
            )  # fmt: skip
        writable = [r["path"] for r in self.mounted_sources() if r["writable"]]
        if writable and self.config.mode is Mode.WRITE:
            raise PreflightError(
                {"checks": [{"id": "sources", "level": "error", "ok": False,
                             "message": "Origen montado con escritura: " + ", ".join(writable)}]}
            )  # fmt: skip
        pf = self.preflight(plan_id)
        if not pf["ok"]:
            raise PreflightError(pf)
        if confirm != pf["ops"]:
            raise InvalidInputError(
                f"Para confirmar, escribe el número de operaciones del plan ({pf['ops']})"
            )
        job_id = self.jobs.submit(
            "apply",
            {"plan_id": plan_id, "hash": pf["hash"], "author": author.value},
            author=author.value,
        )
        return {"job_id": job_id, "ops": pf["ops"]}

    def run_apply(self, ctx: JobContext) -> None:
        p = ctx.params
        plan_id = int(p["plan_id"])
        ctx.progress(0.0, "Comprobaciones previas")
        pf = self.preflight(plan_id)
        if not pf["ok"]:
            raise PreflightError(pf)
        if p.get("hash") and p["hash"] != pf["hash"]:
            raise ServiceError("El plan ha cambiado desde la confirmación: revísalo de nuevo")
        dest = pf["dest"]
        with self.guard([dest]) as guard:
            run_id = self.journal.start_run(
                mode="apply", plan_id=plan_id, plan_hash=pf["hash"],
                author=p.get("author", "user"), dest_root=norm(dest),
            )  # fmt: skip
            runner = _Runner(self, ctx, guard, run_id, pf["ops"])
            status = "failed"
            try:
                if pf["probe_target"]:
                    runner.probe(dest, pf["probe_target"])
                chunk: list[dict[str, Any]] = []
                for o in self._iter_ops(plan_id):
                    chunk.append(o)
                    if len(chunk) >= CHUNK:
                        runner.apply_chunk(chunk, dest)
                        chunk = []
                if chunk:
                    runner.apply_chunk(chunk, dest)
                status = "partial" if runner.failed else "done"
            except JobCancelledError:
                status = "cancelled"
                raise
            finally:
                self.journal.finish_run(run_id, status)
                ctx.progress(1.0 if status == "done" else ctx.progress_value, runner.summary())

    # ------------------------------------------------------------------ consultas

    def _run_row(self, r) -> dict[str, Any]:
        return dict(r)

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        def read(c):
            rows = c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["counts"] = {
                    s: n
                    for s, n in c.execute(
                        "SELECT state, count(*) FROM ops WHERE run_id = ? GROUP BY state",
                        (r["id"],),
                    )
                }
                out.append(d)
            return out

        return self.db.journal_store.readers.read(read)

    def get_run(self, run_id: int) -> dict[str, Any]:
        def read(c):
            r = c.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if r is None:
                return None
            d = dict(r)
            d["counts"] = {
                s: n
                for s, n in c.execute(
                    "SELECT state, count(*) FROM ops WHERE run_id = ? GROUP BY state", (run_id,)
                )
            }
            return d

        run = self.db.journal_store.readers.read(read)
        if run is None:
            raise NotFoundError(f"Ejecución {run_id} no encontrada")
        return run

    def run_ops(
        self, run_id: int, *, after_seq: int = 0, limit: int = 200, state: str | None = None
    ) -> dict[str, Any]:
        self.get_run(run_id)
        where, args = ["run_id = ?", "seq > ?"], [run_id, after_seq]
        if state:
            where.append("state = ?")
            args.append(state)
        rows = self.db.journal_store.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    f"SELECT * FROM ops WHERE {' AND '.join(where)} ORDER BY seq LIMIT ?",
                    [*args, limit + 1],
                )
            ]
        )
        more = len(rows) > limit
        rows = rows[:limit]
        return {"items": rows, "next_after": rows[-1]["seq"] if more and rows else None}

    # ------------------------------------------------------------------ deshacer

    def _is_reorganization(self, run_id: int) -> bool:
        return self.reorganizer is not None and self.get_run(run_id).get("kind") == "reorganize"

    def _undo_rows(self, run_id: int, prefix: str | None) -> tuple[dict, list[dict[str, Any]]]:
        run = self.get_run(run_id)
        if run.get("kind", "links") != "links":
            raise InvalidInputError("Esta ejecución es una reorganización de originales")
        if run["mode"] != "apply":
            raise InvalidInputError("Solo se deshacen ejecuciones de aplicar")
        if run["status"] == "running":
            raise InvalidInputError("La ejecución sigue en marcha")
        marks = ",".join("?" * len(CREATES))
        rows = self.db.journal_store.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    f"SELECT * FROM ops WHERE run_id = ? AND state = 'done' AND op IN ({marks})"
                    " ORDER BY seq DESC",
                    (run_id, *CREATES),
                )
            ]
        )
        if prefix:
            root = run.get("dest_root") or ""
            base = prefix if os.path.isabs(prefix) else dest_path(root, prefix.strip("/"))
            rows = [r for r in rows if within(r["dst_path"], base)]
        return run, rows

    def undo_preview(self, run_id: int, prefix: str | None = None) -> dict[str, Any]:
        if self._is_reorganization(run_id):
            _whole(prefix)
            return self.reorganizer.undo_preview(run_id)
        _run, rows = self._undo_rows(run_id, prefix)
        removing: set[str] = set()
        counts = {"remove": 0, "gone": 0, "keep": 0}
        kept: list[dict[str, Any]] = []
        for r in rows:
            action, reason = self._classify(r, removing)
            counts[action] += 1
            if action == "remove":
                removing.add(os.path.normcase(norm(r["dst_path"])))
            elif action == "keep" and len(kept) < 500:
                kept.append(
                    {"seq": r["seq"], "op": r["op"], "path": r["dst_path"], "reason": reason}
                )
        return {"run_id": run_id, "prefix": prefix, **counts, "kept": kept}

    def _classify(self, r: dict[str, Any], removing: set[str]) -> tuple[str, str | None]:
        dst = r["dst_path"]
        try:
            st = os.lstat(dst)
        except FileNotFoundError:
            return "gone", None
        if r["op"] == "symlink":
            if not stat.S_ISLNK(st.st_mode):
                return "keep", "Ya no es un enlace: alguien lo ha cambiado"
            if norm(read_link(dst)) != norm(r["link_target"] or ""):
                return "keep", "El enlace apunta a otro sitio"
            return "remove", None
        if r["op"] in ("copy_small_file", "write_nfo"):
            if not stat.S_ISREG(st.st_mode):
                return "keep", "Ya no es un fichero normal"
            if hash_file(dst) != r["content_hash"]:
                return "keep", "El fichero ha cambiado desde que se creó"
            return "remove", None
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            return "keep", "Ya no es una carpeta"
        try:
            entries = os.listdir(dst)
        except OSError as e:
            return "keep", f"No se puede leer la carpeta ({e.strerror})"
        foreign = [
            e for e in entries if os.path.normcase(norm(os.path.join(dst, e))) not in removing
        ]
        if foreign:
            return (
                "keep",
                f"La carpeta no quedará vacía ({len(foreign)} entradas que no son nuestras)",
            )
        return "remove", None

    def undo(
        self,
        run_id: int,
        *,
        prefix: str | None = None,
        confirm: int | None = None,
        author: Author = Author.USER,
    ) -> dict[str, Any]:
        if self._is_reorganization(run_id):
            _whole(prefix)
            return self.reorganizer.undo(run_id, confirm=confirm, author=author)
        if not self.config.mode.writes:
            raise PreflightError(
                {"checks": [{"level": "error", "ok": False,
                             "message": "nas-sort está en modo solo lectura"}]}
            )  # fmt: skip
        preview = self.undo_preview(run_id, prefix)
        if confirm != preview["remove"]:
            raise InvalidInputError(
                "Para confirmar, escribe el número de entradas que se quitarán"
                f" ({preview['remove']})"
            )
        job_id = self.jobs.submit(
            "undo",
            {"run_id": run_id, "prefix": prefix, "author": author.value},
            author=author.value,
        )
        return {"job_id": job_id, **preview}

    def run_undo(self, ctx: JobContext) -> None:
        p = ctx.params
        src_id = int(p["run_id"])
        run, rows = self._undo_rows(src_id, p.get("prefix"))
        dest = run.get("dest_root")
        if not dest:
            raise ServiceError("La ejecución no tiene raíz de destino registrada")
        counts = {"done": 0, "skipped": 0, "failed": 0}
        with self.guard([dest]) as guard:
            uid = self.journal.start_run(
                mode="undo", plan_id=run["plan_id"], plan_hash=run["plan_hash"],
                author=p.get("author", "user"), source_run_id=src_id, dest_root=dest,
                note=f"Deshacer {p['prefix']}" if p.get("prefix") else None,
            )  # fmt: skip
            status = "failed"
            try:
                for start in range(0, len(rows), CHUNK):
                    self._undo_chunk(ctx, guard, uid, src_id, rows[start : start + CHUNK], counts)
                    i = min(start + CHUNK, len(rows))
                    ctx.progress(i / max(1, len(rows)), f"Deshaciendo: {i}/{len(rows)}")
                status = "partial" if counts["failed"] else "done"
            except JobCancelledError:
                status = "cancelled"
                raise
            finally:
                self.journal.finish_run(uid, status)
                ctx.progress(
                    1.0 if status == "done" else ctx.progress_value,
                    f"Deshacer {src_id}: {counts['done']} quitadas, {counts['skipped']} ya no"
                    f" estaban, {counts['failed']} conservadas",
                )

    def _undo_chunk(
        self,
        ctx: JobContext,
        guard: FsGuard,
        uid: int,
        src_id: int,
        rows: list[dict[str, Any]],
        counts: dict[str, int],
    ) -> None:
        recs = [
            OpRecord(uid, r["seq"], UNDO_OP[r["op"]], r["dst_path"], link_target=r["link_target"],
                     content_hash=r["content_hash"])
            for r in rows
        ]  # fmt: skip
        self.journal.record_many(recs)
        finals: list[OpRecord] = []
        try:
            for r, rec in zip(rows, recs, strict=True):
                ctx.checkpoint()
                kw: dict[str, Any] = {"path": r["dst_path"]}
                if rec.op == "remove_own_symlink":
                    kw["target"] = r["link_target"]
                elif rec.op == "remove_own_file":
                    kw["sha256"] = r["content_hash"]
                try:
                    res = guard.execute(rec.op, **kw)
                except (FsGuardError, OSError) as e:
                    finals.append(replace(rec, state="failed", error=_msg(e)))
                    counts["failed"] += 1
                    continue
                state = "done" if res.status is OpStatus.DONE else "skipped"
                counts[state] += 1
                finals.append(replace(rec, state=state))
                finals.append(OpRecord(src_id, r["seq"], r["op"], r["dst_path"], state="undone"))
        except BaseException:
            closed = {f.seq for f in finals if f.run_id == uid}
            finals += [
                replace(rec, state="skipped", error="No se llegó a ejecutar: se paró")
                for rec in recs
                if rec.seq not in closed
            ]
            self.journal.record_many(finals)
            raise
        self.journal.record_many(finals)

    # ------------------------------------------------------------------ recuperación

    def recover(self) -> dict[str, int]:
        """Cierra lo que quedó `pending` tras una caída, mirando el disco (D-039)."""
        rows = self.db.journal_store.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    "SELECT o.*, r.mode, r.kind, r.dest_root, r.source_run_id FROM ops o"
                    " JOIN runs r ON r.id = o.run_id WHERE o.state = 'pending'"
                    " ORDER BY o.run_id, o.seq"
                )
            ]
        )
        counts = {"done": 0, "skipped": 0, "failed": 0, "runs": 0}
        finals: list[OpRecord] = []
        moved: list[dict[str, Any]] = []
        for r in rows:
            state, error, digest = self._recover_one(r)
            counts[state] += 1
            if state == "done" and r["op"] in ("rename_source", "relink_own_symlink"):
                moved.append(r)
            finals.append(
                OpRecord(r["run_id"], r["seq"], r["op"], r["dst_path"], state=state,
                         error=error, content_hash=digest)
            )  # fmt: skip
            if state == "done" and r["mode"] == "undo" and r["source_run_id"]:
                src = self.db.journal_store.readers.read(
                    lambda c, r=r: c.execute(
                        "SELECT op FROM ops WHERE run_id = ? AND seq = ?",
                        (r["source_run_id"], r["seq"]),
                    ).fetchone()
                )
                if src is not None:
                    finals.append(
                        OpRecord(r["source_run_id"], r["seq"], src["op"], r["dst_path"],
                                 state="undone")
                    )  # fmt: skip
        for i in range(0, len(finals), PAGE):
            self.journal.record_many(finals[i : i + PAGE])
        if moved and self.reorganizer is not None:
            self.reorganizer.after_recover(moved)
        running = self.db.journal_store.readers.read(
            lambda c: [r["id"] for r in c.execute("SELECT id FROM runs WHERE status = 'running'")]
        )
        for run_id in running:
            self.journal.finish_run(run_id, "interrupted")
        counts["runs"] = len(running)
        return counts

    def _recover_one(self, r: dict[str, Any]) -> tuple[str, str | None, str | None]:
        dst, op = r["dst_path"], r["op"]
        lost = "Interrumpida por un reinicio"
        if op == "symlink":
            if _is_link_to(dst, r["link_target"]):
                return "done", None, None
            return "failed", f"{lost}: el enlace no llegó a crearse", None
        if op in ("copy_small_file", "write_nfo"):
            if not os.path.isfile(dst) or os.path.islink(dst):
                return "failed", f"{lost}: el fichero no llegó a crearse", None
            digest = hash_file(dst)
            expected = r["content_hash"] or (hash_file(r["src_path"]) if r["src_path"] else None)
            if digest and digest == expected:
                return "done", None, digest
            return "failed", f"{lost}: el fichero no coincide con el esperado; se conserva", None
        if op in ("mkdir", "mkdir_source"):
            if os.path.isdir(dst) and not os.path.islink(dst):
                return "skipped", f"{lost}: la carpeta existe pero no se sabe si la creamos", None
            return "failed", f"{lost}: la carpeta no llegó a crearse", None
        if op == "rename_source":  # D-049: hecho si está en la ruta nueva y no en la vieja
            src = r["src_path"] or ""
            if _lexists(dst) and not _lexists(src):
                return "done", None, None
            if _lexists(src) and not _lexists(dst):
                return "failed", f"{lost}: el fichero no llegó a moverse", None
            return "failed", f"{lost}: el fichero está en las dos rutas o en ninguna", None
        if op == "relink_own_symlink":
            if _is_link_to(dst, r["link_target"]):
                return "done", None, None
            return "failed", f"{lost}: el enlace sigue apuntando al sitio anterior", None
        # Operaciones de quitar (deshacer, reparar).
        if not _lexists(dst):
            return "done", None, None
        return "failed", f"{lost}: sigue en disco", None


# ---------------------------------------------------------------------- aplicar, paso a paso


def _msg(e: BaseException) -> str:
    if isinstance(e, OSError) and not isinstance(e, FsGuardError):
        return f"{e.strerror or type(e).__name__}" + (f": {e.filename}" if e.filename else "")
    return str(e)


class _Runner:
    def __init__(
        self, svc: ExecutionService, ctx: JobContext, guard: FsGuard, run_id: int, total: int
    ) -> None:
        self.svc = svc
        self.journal = svc.journal
        self.ctx = ctx
        self.guard = guard
        self.run_id = run_id
        self.total = total
        self.seq = 0
        self.seen = 0
        self.done = 0
        self.skipped = 0
        self.failed = 0
        self.consecutive = 0
        pause = svc.settings.get("apply_pause_ms") or 0
        self.pause = int(pause) / 1000

    def next_seq(self) -> int:
        self.seq += 1
        return self.seq

    def summary(self) -> str:
        return (
            f"Ejecución {self.run_id}: {self.done} hechas, {self.skipped} ya estaban,"
            f" {self.failed} fallidas"
        )

    # -------------------------------------------------------------- enlace de prueba

    def probe(self, dest: str, target: str) -> None:
        link = norm(os.path.join(dest, f"{PROBE_PREFIX}{uuid.uuid4().hex[:12]}"))
        tgt = norm(target)
        rec = OpRecord(self.run_id, self.next_seq(), "symlink", link, src_path=tgt, link_target=tgt)
        self.journal.record(rec)
        try:
            self.guard.symlink(link, tgt)
            ok = _is_link_to(link, tgt) and os.path.exists(link)
        except (FsGuardError, OSError) as e:
            self.journal.record(replace(rec, state="failed", error=f"Enlace de prueba: {_msg(e)}"))
            raise ServiceError(
                f"No se ha podido crear el enlace de prueba en el destino: {_msg(e)}"
            ) from e
        self.journal.record(replace(rec, state="done"))
        rm = OpRecord(self.run_id, self.next_seq(), "remove_own_symlink", link, link_target=tgt)
        self.journal.record(rm)
        self.guard.remove_own_symlink(link, tgt)
        self.journal.record(replace(rm, state="done"))
        self.journal.record(replace(rec, state="undone"))
        if not ok:
            raise ServiceError(
                "El enlace de prueba no llega al original: el destino y los originales deben"
                " verse con las mismas rutas"
            )

    # -------------------------------------------------------------- operaciones del plan

    def _record_for(self, o: dict[str, Any], dst: str) -> OpRecord:
        op, p, seq = o["op"], o["payload"], self.next_seq()
        if op == "mkdir":
            return OpRecord(self.run_id, seq, op, dst)
        if op == "symlink":
            tgt = norm(p["target"])
            return OpRecord(self.run_id, seq, op, dst, src_path=tgt, link_target=tgt,
                            size=p.get("size"), mtime_ns=p.get("mtime_ns"))  # fmt: skip
        if op == "copy_small_file":
            return OpRecord(self.run_id, seq, op, dst, src_path=norm(p["source"]),
                            size=p.get("size"), mtime_ns=p.get("mtime_ns"))  # fmt: skip
        if op == "write_nfo":
            data = (p.get("content") or "").encode("utf-8")
            return OpRecord(self.run_id, seq, op, dst, size=len(data),
                            content_hash=p.get("sha256"))  # fmt: skip
        raise ServiceError(f"Operación desconocida en el plan: {op}")

    def _do(self, o: dict[str, Any], rec: OpRecord) -> OpResult:
        op, p = o["op"], o["payload"]
        if op == "mkdir":
            return self.guard.execute("mkdir", path=rec.dst_path)
        if op in ("symlink", "copy_small_file"):
            reason = stale_reason(p)
            if reason:
                raise _OpFailure(reason)
        if op == "symlink":
            res = self.guard.symlink(rec.dst_path, rec.link_target)
            if not _is_link_to(rec.dst_path, rec.link_target):
                raise _OpFailure("El enlace no apunta al original después de crearlo")
            return res
        if op == "copy_small_file":
            res = self.guard.copy_small_file(rec.dst_path, rec.src_path)
            if hash_file(rec.dst_path) != res.sha256:
                raise _OpFailure("La copia no coincide con el original después de crearla")
            return res
        res = self.guard.write_nfo(rec.dst_path, p.get("content") or "")
        if p.get("sha256") and res.sha256 != p["sha256"]:
            raise _OpFailure("El NFO escrito no coincide con el del plan")
        return res

    def apply_chunk(self, ops: list[dict[str, Any]], dest: str) -> None:
        """Un lote: todas `pending` (un fsync), se ejecutan, y se cierran (otro fsync)."""
        items = [(o, self._record_for(o, dest_path(dest, o["dst_relpath"]))) for o in ops]
        self.journal.record_many([rec for _, rec in items])
        self.finals: list[OpRecord] = []
        try:
            for o, rec in items:
                self.ctx.checkpoint()
                self._apply_one(o, rec)
                self.seen += 1
                if self.pause:
                    self.svc.sleep(self.pause)
        except BaseException:
            closed = {r.seq for r in self.finals}
            rest = [
                replace(rec, state="skipped", error="No se llegó a ejecutar: la ejecución se paró")
                for _, rec in items
                if rec.seq not in closed
            ]
            self.journal.record_many(self.finals + rest)
            raise
        self.journal.record_many(self.finals)
        self.ctx.progress(self.seen / max(1, self.total), f"{self.seen}/{self.total} operaciones")

    def _apply_one(self, o: dict[str, Any], rec: OpRecord) -> None:
        try:
            res = self._do(o, rec)
        except OSError as e:
            if e.errno in NO_SPACE:
                self.finals.append(replace(rec, state="failed", error="No queda espacio"))
                self.failed += 1
                raise _NoSpace(
                    "No queda espacio en el destino: la ejecución se detiene. Lo hecho queda"
                    " en el journal y se puede deshacer"
                ) from e
            self._fail(rec, _msg(e))
            return
        except (FsGuardError, _OpFailure) as e:
            self._fail(rec, _msg(e))
            return
        self.consecutive = 0
        if o["op"] == "mkdir":
            for path in res.created:  # carpetas intermedias que no estaban en el plan
                if norm(path) != rec.dst_path:
                    self.finals.append(
                        OpRecord(self.run_id, self.next_seq(), "mkdir", norm(path), state="done")
                    )
            created = any(norm(c) == rec.dst_path for c in res.created)
            state = "done" if created else "skipped"
        else:
            state = "done" if res.status is OpStatus.DONE else "skipped"
        self.finals.append(replace(rec, state=state, content_hash=res.sha256))
        if state == "done":
            self.done += 1
        else:
            self.skipped += 1

    def _fail(self, rec: OpRecord, error: str) -> None:
        self.finals.append(replace(rec, state="failed", error=error))
        self.failed += 1
        self.consecutive += 1
        if self.consecutive >= MAX_CONSECUTIVE_FAILURES:
            raise ServiceError(
                f"{MAX_CONSECUTIVE_FAILURES} fallos seguidos: la ejecución se detiene."
                f" Último error: {error}"
            )


def _whole(prefix: str | None) -> None:
    if prefix:
        raise InvalidInputError("Una reorganización se deshace entera: no admite carpeta")

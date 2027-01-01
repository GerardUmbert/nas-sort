"""Gestor de trabajos de fondo (spec `background-jobs`).

- Cada trabajo corre en su propio hilo y guarda su estado en `library.db` (tabla `jobs`).
- Límite de concurrencia por categoría: como mucho 1 trabajo que escribe en disco.
- Cancelar marca una bandera; el trabajo para en su siguiente punto seguro (`ctx.checkpoint()`),
  siempre entre lotes, nunca dentro de una transacción.
- Al arrancar, lo que quedó `running` o `queued` se marca `failed` y no se reanuda.
"""

from __future__ import annotations

import logging
import threading
import time
import traceback
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.jobs.events import EventBus

log = logging.getLogger(__name__)

PROGRESS_FLUSH_S = 0.5


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Category(StrEnum):
    READ = "read"  # escanear, identificar: solo lee el origen
    DISK_WRITE = "disk_write"  # aplicar o deshacer: escribe en el destino


DEFAULT_LIMITS = {Category.READ: 2, Category.DISK_WRITE: 1}


class JobCancelledError(Exception):
    pass


class UnknownJobKindError(KeyError):
    pass


@dataclass
class JobContext:
    job_id: int
    params: dict[str, Any]
    db: Database
    _manager: JobManager
    _cancel: threading.Event
    _last_flush: float = 0.0
    progress_value: float = 0.0
    message: str | None = None

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def checkpoint(self) -> None:
        """Punto seguro: si se pidió cancelar, para aquí."""
        if self._cancel.is_set():
            raise JobCancelledError

    def progress(self, value: float, message: str | None = None) -> None:
        self.progress_value = max(0.0, min(1.0, value))
        self.message = message
        self._manager._emit(self.job_id, JobStatus.RUNNING, self.progress_value, message)
        now = time.monotonic()
        if now - self._last_flush >= PROGRESS_FLUSH_S:
            self._last_flush = now
            self._manager._persist_progress(self.job_id, self.progress_value, message)


JobFn = Callable[[JobContext], Any]


@dataclass(frozen=True)
class JobKind:
    name: str
    category: Category
    fn: JobFn


@dataclass
class _Pending:
    job_id: int
    kind: JobKind
    params: dict[str, Any]
    cancel: threading.Event = field(default_factory=threading.Event)


class JobManager:
    def __init__(
        self,
        db: Database,
        bus: EventBus | None = None,
        limits: dict[Category, int] | None = None,
    ) -> None:
        self.db = db
        self.bus = bus or EventBus()
        self.limits = dict(limits or DEFAULT_LIMITS)
        self._kinds: dict[str, JobKind] = {}
        self._lock = threading.Lock()  # solo estado en memoria; nunca alrededor de la BD
        self._running: dict[Category, int] = dict.fromkeys(Category, 0)
        self._waiting: dict[Category, deque[_Pending]] = {c: deque() for c in Category}
        self._active: dict[int, _Pending] = {}
        self._threads: dict[int, threading.Thread] = {}

    # ------------------------------------------------------------------ registro

    def register(self, name: str, category: Category, fn: JobFn) -> None:
        self._kinds[name] = JobKind(name, category, fn)

    # ------------------------------------------------------------------ arranque

    def recover_interrupted(self) -> int:
        """Marca como fallidos los trabajos que el último proceso dejó a medias."""

        def job(c) -> int:
            cur = c.execute(
                "UPDATE jobs SET status = 'failed', finished_at = ?,"
                " error = 'Interrumpido por un reinicio; no se reanuda'"
                " WHERE status IN ('running', 'queued')",
                (now_iso(),),
            )
            return cur.rowcount

        return self.db.library.writer.run(job)

    # ------------------------------------------------------------------ API

    def submit(self, kind: str, params: dict[str, Any] | None = None, author: str = "user") -> int:
        if kind not in self._kinds:
            raise UnknownJobKindError(kind)
        k = self._kinds[kind]
        ts = now_iso()
        job_id = self.db.library.writer.run(
            lambda c: int(
                c.execute(
                    "INSERT INTO jobs(kind, status, created_at, author) VALUES (?, 'queued', ?, ?)",
                    (kind, ts, author),
                ).lastrowid
            )
        )
        pending = _Pending(job_id, k, dict(params or {}))
        with self._lock:
            self._active[job_id] = pending
            self._waiting[k.category].append(pending)
        self._emit(job_id, JobStatus.QUEUED, 0.0, None, kind=kind)
        self._pump()
        return job_id

    def cancel(self, job_id: int) -> bool:
        with self._lock:
            pending = self._active.get(job_id)
            if pending is None:
                return False
            pending.cancel.set()
            was_waiting = pending in self._waiting[pending.kind.category]
            if was_waiting:
                self._waiting[pending.kind.category].remove(pending)
                del self._active[job_id]
        if was_waiting:
            self._finish(job_id, JobStatus.CANCELLED, None)
        return True

    def is_active(self, kind: str) -> bool:
        """¿Hay un trabajo de ese tipo en cola o en marcha?"""
        with self._lock:
            return any(p.kind.name == kind for p in self._active.values())

    def latest(self, kind: str, author: str | None = None) -> dict[str, Any] | None:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT * FROM jobs WHERE kind = ? AND (? IS NULL OR author = ?)"
                " ORDER BY id DESC LIMIT 1",
                (kind, author, author),
            ).fetchone()
        )
        return dict(row) if row else None

    def get(self, job_id: int) -> dict[str, Any] | None:
        row = self.db.library.readers.read(
            lambda c: c.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        )
        return dict(row) if row else None

    def list(self, *, after_id: int = 0, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT * FROM jobs WHERE id > ? ORDER BY id LIMIT ?", (after_id, limit)
            ).fetchall()
        )
        return [dict(r) for r in rows]

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.library.readers.read(
            lambda c: c.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        )
        return [dict(r) for r in rows]

    def wait(self, job_id: int, timeout: float = 30.0) -> None:
        """Espera a que el trabajo termine (para tests y para el apagado)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            t = self._threads.get(job_id)
            if t is not None:
                t.join(max(0.0, deadline - time.monotonic()))
            with self._lock:
                if job_id not in self._active and (t is None or not t.is_alive()):
                    return
            time.sleep(0.01)
        raise TimeoutError(f"El trabajo {job_id} no terminó en {timeout} s")

    def shutdown(self, timeout: float = 30.0) -> None:
        with self._lock:
            active = list(self._active.values())
        for p in active:
            self.cancel(p.job_id)
        for t in list(self._threads.values()):
            t.join(timeout)

    # ------------------------------------------------------------------ internos

    def _pump(self) -> None:
        to_start: list[_Pending] = []
        with self._lock:
            for cat, waiting in self._waiting.items():
                while waiting and self._running[cat] < self.limits.get(cat, 1):
                    p = waiting.popleft()
                    self._running[cat] += 1
                    to_start.append(p)
        for p in to_start:
            t = threading.Thread(target=self._run, args=(p,), name=f"job-{p.job_id}", daemon=True)
            self._threads[p.job_id] = t
            t.start()

    def _run(self, p: _Pending) -> None:
        status, error = JobStatus.DONE, None
        ctx: JobContext | None = None
        try:
            ts = now_iso()
            self.db.library.writer.run(
                lambda c: c.execute(
                    "UPDATE jobs SET status = 'running', started_at = ? WHERE id = ?",
                    (ts, p.job_id),
                )
            )
            self._emit(p.job_id, JobStatus.RUNNING, 0.0, None)
            ctx = JobContext(p.job_id, p.params, self.db, self, p.cancel)
            ctx.checkpoint()
            p.kind.fn(ctx)
        except JobCancelledError:
            status = JobStatus.CANCELLED
        except BaseException as e:
            status, error = JobStatus.FAILED, f"{type(e).__name__}: {e}"
            log.error("Trabajo %s falló:\n%s", p.job_id, traceback.format_exc())
        finally:
            with self._lock:
                self._running[p.kind.category] -= 1
                self._active.pop(p.job_id, None)
            self._finish(p.job_id, status, error, ctx.message if ctx else None)
            self._pump()

    def _finish(
        self, job_id: int, status: JobStatus, error: str | None, message: str | None = None
    ) -> None:
        ts = now_iso()
        progress_sql = ", progress = 1" if status is JobStatus.DONE else ""
        # El último mensaje de progreso se guarda siempre (el guardado periódico puede saltarlo).
        self.db.library.writer.run(
            lambda c: c.execute(
                "UPDATE jobs SET status = ?, finished_at = ?, error = ?,"
                f" message = coalesce(?, message){progress_sql} WHERE id = ?",
                (status.value, ts, error, message, job_id),
            )
        )
        self._emit(job_id, status, 1.0 if status is JobStatus.DONE else None, error or message)

    def _persist_progress(self, job_id: int, value: float, message: str | None) -> None:
        # Sin esperar: el progreso no debe frenar al trabajo.
        self.db.library.writer.submit(
            lambda c: c.execute(
                "UPDATE jobs SET progress = ?, message = ? WHERE id = ?", (value, message, job_id)
            )
        )

    def _emit(
        self,
        job_id: int,
        status: JobStatus,
        progress: float | None,
        message: str | None,
        **extra: Any,
    ) -> None:
        self.bus.publish(
            {
                "type": "job",
                "id": job_id,
                "status": status.value,
                "progress": progress,
                "message": message,
                **extra,
            }
        )

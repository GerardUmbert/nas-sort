"""Hilo escritor: el único dueño de la conexión que escribe en una BD (PLAN §6.2).

El resto del código envía *trabajos* (funciones que reciben la conexión) y recibe un `Future`.
Varios trabajos pequeños se agrupan en una sola transacción `BEGIN IMMEDIATE` (group commit),
cada uno dentro de su propio SAVEPOINT: si uno falla, solo se deshace ese y los demás se confirman.

Reglas para quien escribe un trabajo:
- Nada de E/S (HTTP, stat, ffprobe, esperas) dentro del trabajo: se calcula todo antes.
- Lotes cortos (~1000 filas). Un trabajo no debería tardar más de 50 ms.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import queue
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from nassort.db.connection import Synchronous, open_connection

log = logging.getLogger(__name__)

T = TypeVar("T")
Job = Callable[[sqlite3.Connection], T]

SLOW_TXN_MS = 200.0
QUEUE_WARN = 1000
_STOP = object()


@dataclass
class _Item:
    job: Job[Any]
    future: Future[Any]
    enqueued: float


class WriterClosedError(RuntimeError):
    pass


class Writer:
    def __init__(
        self,
        path: Path,
        *,
        name: str,
        synchronous: Synchronous = Synchronous.NORMAL,
        init: Callable[[sqlite3.Connection], None] | None = None,
        max_batch_jobs: int = 64,
        max_batch_ms: float = 20.0,
        idle_checkpoint_s: float = 5.0,
        passive_checkpoint_every: int = 200,
    ) -> None:
        self.path = path
        self.name = name
        self._synchronous = synchronous
        self._init = init
        self._max_jobs = max_batch_jobs
        self._max_ms = max_batch_ms
        self._idle_checkpoint_s = idle_checkpoint_s
        self._passive_every = passive_checkpoint_every
        self._queue: queue.SimpleQueue[_Item | object] = queue.SimpleQueue()
        self._closed = False
        self._started: Future[None] = Future()
        # métricas (solo las escribe el hilo escritor; leerlas sin lock es aceptable)
        self.commits = 0
        self.jobs_done = 0
        self.jobs_failed = 0
        self.slow_txns = 0
        self.max_txn_ms = 0.0
        self._txn_ms: deque[float] = deque(maxlen=2048)
        self._wait_ms: deque[float] = deque(maxlen=2048)
        self._pending = 0
        self._pending_lock = threading.Lock()  # solo para el contador; nunca alrededor de la BD
        self._thread = threading.Thread(target=self._run, name=f"db-writer-{name}", daemon=True)
        self._thread.start()
        self._started.result()  # propaga errores de apertura o migración

    # ------------------------------------------------------------------ API

    def submit(self, job: Job[T]) -> Future[T]:
        if self._closed:
            raise WriterClosedError(f"El escritor {self.name} está cerrado")
        fut: Future[T] = Future()
        with self._pending_lock:
            self._pending += 1
            depth = self._pending
        if depth == QUEUE_WARN:
            log.warning("Cola del escritor %s con %d trabajos", self.name, depth)
        self._queue.put(_Item(job, fut, time.perf_counter()))
        return fut

    def run(self, job: Job[T], timeout: float | None = 30.0) -> T:
        """Versión síncrona: para hilos de trabajo, nunca desde el bucle asíncrono."""
        return self.submit(job).result(timeout)

    async def arun(self, job: Job[T]) -> T:
        """Versión asíncrona: no bloquea el bucle mientras espera."""
        return await asyncio.wrap_future(self.submit(job))

    def close(self, timeout: float = 30.0) -> None:
        if self._closed:
            return
        self._closed = True
        self._queue.put(_STOP)
        self._thread.join(timeout)

    @property
    def queue_depth(self) -> int:
        return self._pending

    def metrics(self) -> dict[str, Any]:
        txn = sorted(self._txn_ms)
        wait = sorted(self._wait_ms)

        def p(values: list[float], q: float) -> float:
            return round(values[min(len(values) - 1, int(len(values) * q))], 3) if values else 0.0

        wal = self.path.with_name(self.path.name + "-wal")
        return {
            "name": self.name,
            "queue_depth": self.queue_depth,
            "commits": self.commits,
            "jobs_done": self.jobs_done,
            "jobs_failed": self.jobs_failed,
            "slow_txns": self.slow_txns,
            "txn_ms_p50": p(txn, 0.50),
            "txn_ms_p99": p(txn, 0.99),
            "txn_ms_max": round(self.max_txn_ms, 3),
            "queue_wait_ms_p99": p(wait, 0.99),
            "wal_bytes": wal.stat().st_size if wal.exists() else 0,
        }

    # ------------------------------------------------------------------ hilo

    def _run(self) -> None:
        try:
            conn = open_connection(self.path, synchronous=self._synchronous)
            if self._init is not None:
                self._init(conn)
        except BaseException as e:
            self._started.set_exception(e)
            return
        self._started.set_result(None)
        try:
            self._loop(conn)
        finally:
            with contextlib.suppress(sqlite3.Error):
                conn.execute("PRAGMA optimize")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.close()

    def _loop(self, conn: sqlite3.Connection) -> None:
        since_checkpoint = 0
        idle_done = True
        while True:
            try:
                first = self._queue.get(timeout=self._idle_checkpoint_s)
            except queue.Empty:
                if not idle_done:
                    self._checkpoint(conn, "TRUNCATE")
                    idle_done = True
                continue
            if first is _STOP:
                self._drain_on_stop()
                return
            batch: list[_Item] = [first]  # type: ignore[list-item]
            stop_after = False
            deadline = time.perf_counter() + self._max_ms / 1000
            while len(batch) < self._max_jobs:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    break
                try:
                    nxt = self._queue.get(timeout=remaining)
                except queue.Empty:
                    break
                if nxt is _STOP:
                    stop_after = True
                    break
                batch.append(nxt)  # type: ignore[arg-type]
            self._commit_batch(conn, batch)
            idle_done = False
            since_checkpoint += 1
            if since_checkpoint >= self._passive_every:
                self._checkpoint(conn, "PASSIVE")
                since_checkpoint = 0
            if stop_after:
                self._drain_on_stop()
                return

    def _drain_on_stop(self) -> None:
        # Trabajos que llegaron después de cerrar: se rechazan sin ejecutarse.
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            if isinstance(item, _Item):
                self._finish(item, exc=WriterClosedError(f"El escritor {self.name} se cerró"))

    def _commit_batch(self, conn: sqlite3.Connection, batch: list[_Item]) -> None:
        started = time.perf_counter()
        outcomes: list[tuple[_Item, Any, BaseException | None]] = []
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as e:
            for item in batch:
                self._finish(item, exc=e)
            return
        for i, item in enumerate(batch):
            self._wait_ms.append((started - item.enqueued) * 1000)
            sp = f"j{i}"
            conn.execute(f"SAVEPOINT {sp}")
            try:
                result = item.job(conn)
            except BaseException as e:
                conn.execute(f"ROLLBACK TO {sp}")
                conn.execute(f"RELEASE {sp}")
                outcomes.append((item, None, e))
            else:
                conn.execute(f"RELEASE {sp}")
                outcomes.append((item, result, None))
        try:
            conn.execute("COMMIT")
        except sqlite3.Error as e:
            with contextlib.suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
            for item, _, _ in outcomes:
                self._finish(item, exc=e)
            return
        elapsed = (time.perf_counter() - started) * 1000
        self.commits += 1
        self._txn_ms.append(elapsed)
        self.max_txn_ms = max(self.max_txn_ms, elapsed)
        if elapsed > SLOW_TXN_MS:
            self.slow_txns += 1
            log.warning(
                "Transacción lenta en %s: %.1f ms (%d trabajos)", self.name, elapsed, len(batch)
            )
        # Los Future se resuelven después del COMMIT: quien espera ve datos ya confirmados.
        for item, result, exc in outcomes:
            self._finish(item, result=result, exc=exc)

    def _finish(self, item: _Item, *, result: Any = None, exc: BaseException | None = None) -> None:
        with self._pending_lock:
            self._pending -= 1
        if exc is None:
            self.jobs_done += 1
            item.future.set_result(result)
        else:
            self.jobs_failed += 1
            item.future.set_exception(exc)

    def _checkpoint(self, conn: sqlite3.Connection, mode: str) -> None:
        try:
            conn.execute(f"PRAGMA wal_checkpoint({mode})").fetchall()
        except sqlite3.Error as e:  # un checkpoint fallido no es grave: se reintenta luego
            log.info("Checkpoint %s de %s no completado: %s", mode, self.name, e)

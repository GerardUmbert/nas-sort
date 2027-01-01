"""Lectores: una conexión `query_only` por hilo, desde un pool acotado de hilos (PLAN §6.2).

Las funciones de lectura deben materializar el resultado (listas, dicts) y devolverlo: nunca
devolver cursores abiertos. En WAL una lectura no bloquea al escritor, pero un cursor que sigue
abierto impide que el checkpoint recorte el WAL.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import anyio
import anyio.to_thread

from nassort.db.connection import Synchronous, open_connection

T = TypeVar("T")
Read = Callable[[sqlite3.Connection], T]

SLOW_READ_MS = 50.0


class ReaderPool:
    def __init__(
        self,
        path: Path,
        *,
        name: str,
        synchronous: Synchronous = Synchronous.NORMAL,
        max_threads: int = 8,
    ) -> None:
        self.path = path
        self.name = name
        self._synchronous = synchronous
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._all_lock = threading.Lock()  # solo protege la lista, nunca se usa con la BD
        self._closed = False
        self.limiter = anyio.CapacityLimiter(max_threads)
        self.slow_reads = 0
        self._read_ms: deque[float] = deque(maxlen=4096)

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            if self._closed:
                raise RuntimeError(f"El pool de lectura {self.name} está cerrado")
            # Cada conexión la usa solo su hilo; check_same_thread=False es para poder cerrarlas
            # todas desde el hilo que apaga la aplicación.
            conn = open_connection(
                self.path, synchronous=self._synchronous, readonly=True, check_same_thread=False
            )
            self._local.conn = conn
            with self._all_lock:
                self._all.append(conn)
        return conn

    def read(self, fn: Read[T]) -> T:
        """Lectura síncrona en el hilo actual (para hilos de trabajo)."""
        conn = self._conn()
        started = time.perf_counter()
        try:
            return fn(conn)
        finally:
            if conn.in_transaction:  # nunca dejar una lectura abierta
                conn.execute("ROLLBACK")
            elapsed = (time.perf_counter() - started) * 1000
            self._read_ms.append(elapsed)
            if elapsed > SLOW_READ_MS:
                self.slow_reads += 1

    async def aread(self, fn: Read[T]) -> T:
        """Lectura desde el bucle asíncrono: se ejecuta en un hilo del pool."""
        return await anyio.to_thread.run_sync(self.read, fn, limiter=self.limiter)

    def metrics(self) -> dict[str, object]:
        values = sorted(self._read_ms)
        p99 = values[min(len(values) - 1, int(len(values) * 0.99))] if values else 0.0
        return {
            "name": self.name,
            "connections": len(self._all),
            "read_ms_p99": round(p99, 3),
            "slow_reads": self.slow_reads,
        }

    def close(self) -> None:
        self._closed = True
        with self._all_lock:
            conns, self._all = self._all, []
        for c in conns:
            c.close()

"""Apertura de conexiones SQLite. Único sitio del proyecto que llama a `sqlite3.connect`."""

from __future__ import annotations

import sqlite3
from enum import StrEnum
from pathlib import Path


class Synchronous(StrEnum):
    NORMAL = "NORMAL"
    FULL = "FULL"


# PLAN §6.3. journal_mode se fija una vez por fichero; el resto, por conexión.
COMMON_PRAGMAS: tuple[tuple[str, str], ...] = (
    ("busy_timeout", "5000"),
    ("foreign_keys", "ON"),
    ("temp_store", "MEMORY"),
    ("cache_size", "-65536"),
    ("mmap_size", "268435456"),
)
WRITER_PRAGMAS: tuple[tuple[str, str], ...] = (
    ("wal_autocheckpoint", "1000"),
    ("journal_size_limit", "67108864"),
)


def open_connection(
    path: Path,
    *,
    synchronous: Synchronous = Synchronous.NORMAL,
    readonly: bool = False,
    check_same_thread: bool = True,
) -> sqlite3.Connection:
    """Abre una conexión en autocommit (`isolation_level=None`): las transacciones son explícitas.

    Una conexión de lectura lleva `query_only=ON`: aunque alguien lo intente, no puede escribir.
    """
    conn = sqlite3.connect(
        path,
        isolation_level=None,
        check_same_thread=check_same_thread,
        timeout=5.0,
        cached_statements=256,
    )
    conn.row_factory = sqlite3.Row
    if not readonly:
        mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if str(mode).lower() != "wal":
            conn.close()
            raise RuntimeError(f"No se pudo activar WAL en {path} (modo {mode})")
    for name, value in COMMON_PRAGMAS:
        conn.execute(f"PRAGMA {name}={value}")
    conn.execute(f"PRAGMA synchronous={synchronous.value}")
    if readonly:
        conn.execute("PRAGMA query_only=ON")
    else:
        for name, value in WRITER_PRAGMAS:
            conn.execute(f"PRAGMA {name}={value}")
    return conn


def effective_pragmas(conn: sqlite3.Connection) -> dict[str, object]:
    names = [n for n, _ in COMMON_PRAGMAS + WRITER_PRAGMAS] + [
        "journal_mode",
        "synchronous",
        "query_only",
    ]
    return {n: conn.execute(f"PRAGMA {n}").fetchone()[0] for n in names}

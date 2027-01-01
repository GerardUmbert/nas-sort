"""Persistencia. Único paquete que abre conexiones SQLite (AGENTS.md, «Base de datos»).

Tres BD en /config (D-009): library.db y cache.db con synchronous=NORMAL; journal.db con FULL.
Cada una tiene un hilo escritor y un pool de lectores.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from nassort.db.connection import Synchronous
from nassort.db.journal import Journal
from nassort.db.migrations import CACHE, JOURNAL, LIBRARY, FutureSchemaError, migrate
from nassort.db.readers import ReaderPool
from nassort.db.writer import Writer

log = logging.getLogger(__name__)

__all__ = ["Database", "FutureSchemaError", "Store"]


@dataclass
class Store:
    name: str
    writer: Writer
    readers: ReaderPool

    def close(self) -> None:
        self.readers.close()
        self.writer.close()

    def metrics(self) -> dict[str, object]:
        return {**self.writer.metrics(), **self.readers.metrics()}


def _open_store(config_dir: Path, name: str, steps, sync: Synchronous, **writer_kw) -> Store:
    path = config_dir / f"{name}.db"

    def init(conn) -> None:
        migrate(conn, steps, name=f"{name}.db")

    writer = Writer(path, name=name, synchronous=sync, init=init, **writer_kw)
    return Store(name, writer, ReaderPool(path, name=name, synchronous=sync))


@dataclass
class Database:
    config_dir: Path
    library: Store
    cache: Store
    journal_store: Store
    journal: Journal
    _closed: bool = field(default=False, repr=False)

    @classmethod
    def open(cls, config_dir: Path, **writer_kw) -> Database:
        config_dir.mkdir(parents=True, exist_ok=True)
        opened: list[Store] = []
        try:
            library = _open_store(config_dir, "library", LIBRARY, Synchronous.NORMAL, **writer_kw)
            opened.append(library)
            cache = _open_store(config_dir, "cache", CACHE, Synchronous.NORMAL, **writer_kw)
            opened.append(cache)
            jstore = _open_store(config_dir, "journal", JOURNAL, Synchronous.FULL, **writer_kw)
            opened.append(jstore)
        except BaseException:
            for s in opened:
                s.close()
            raise
        journal = Journal(jstore.writer, config_dir / "journal.jsonl")
        return cls(config_dir, library, cache, jstore, journal)

    def stores(self) -> tuple[Store, ...]:
        return (self.library, self.cache, self.journal_store)

    def metrics(self) -> dict[str, object]:
        return {s.name: s.metrics() for s in self.stores()}

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.journal.close()
        for s in self.stores():
            s.close()

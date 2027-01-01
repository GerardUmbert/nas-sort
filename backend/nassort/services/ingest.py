"""Ingesta de ficheros en `library.db`, común al escaneo y a la importación de inventario.

Todo lo que sea E/S (leer el disco o el TSV) ocurre antes; aquí solo se preparan lotes y se
envían al escritor (D-025). Cada lote es una transacción corta.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.services.media_types import kind_of, split_ext
from nassort.services.util import to_i64

BATCH = 1000

UPSERT = (
    "INSERT INTO files(root_id, relpath, parent, size, mtime_ns, dev, ino, nlink, ext, kind,"
    " last_scan_id, gone) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)"
    " ON CONFLICT(root_id, relpath) DO UPDATE SET size = excluded.size,"
    " mtime_ns = excluded.mtime_ns, dev = excluded.dev, ino = excluded.ino,"
    " nlink = excluded.nlink, last_scan_id = excluded.last_scan_id, gone = 0"
)


def parent_of(relpath: str) -> str:
    i = relpath.rfind("/")
    return relpath[:i] if i >= 0 else ""


@dataclass
class Known:
    id: int
    size: int
    mtime_ns: int
    gone: int


@dataclass
class IngestStats:
    added: int = 0
    changed: int = 0
    unchanged: int = 0
    gone: int = 0
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "added": self.added,
            "changed": self.changed,
            "unchanged": self.unchanged,
            "gone": self.gone,
            "warnings": self.warnings[:200],
            "warnings_total": len(self.warnings),
        }


class Ingest:
    def __init__(self, db: Database, root_id: int, origin: str) -> None:
        self.db = db
        self.root_id = root_id
        self.stats = IngestStats()
        self._pending: list[tuple] = []
        self._seen: set[str] = set()
        self._current: dict[str, tuple[int, str]] = {}  # relpath → (size, kind)
        self.known = self._load_known()
        ts = now_iso()
        self.scan_id = db.library.writer.run(
            lambda c: int(
                c.execute(
                    "INSERT INTO scans(root_id, started_at, status, origin)"
                    " VALUES (?, ?, 'running', ?)",
                    (root_id, ts, origin),
                ).lastrowid
            )
        )

    def _load_known(self) -> dict[str, Known]:
        """Carga lo ya conocido con lecturas cortas paginadas por id."""
        known: dict[str, Known] = {}
        last = 0
        while True:

            def page(c, last=last):
                return c.execute(
                    "SELECT id, relpath, size, mtime_ns, gone FROM files"
                    " WHERE root_id = ? AND id > ? ORDER BY id LIMIT 5000",
                    (self.root_id, last),
                ).fetchall()

            rows = self.db.library.readers.read(page)
            if not rows:
                return known
            for r in rows:
                known[r["relpath"]] = Known(r["id"], r["size"], r["mtime_ns"], r["gone"])
            last = rows[-1]["id"]

    def add(
        self,
        relpath: str,
        *,
        size: int,
        mtime_ns: int,
        dev: int | None = None,
        ino: int | None = None,
        nlink: int | None = None,
    ) -> None:
        if relpath in self._seen:
            self.stats.warnings.append(f"Ruta repetida: {relpath}")
            return
        self._seen.add(relpath)
        name = relpath.rsplit("/", 1)[-1]
        ext = split_ext(name)
        kind = kind_of(ext)
        self._current[relpath] = (size, kind)
        k = self.known.get(relpath)
        if k is not None and k.size == size and k.mtime_ns == mtime_ns and not k.gone:
            self.stats.unchanged += 1
            return
        if k is None:
            self.stats.added += 1
        else:
            self.stats.changed += 1
        self._pending.append(
            (self.root_id, relpath, parent_of(relpath), size, mtime_ns, to_i64(dev),
             to_i64(ino), nlink, ext, kind, self.scan_id)
        )  # fmt: skip
        if len(self._pending) >= BATCH:
            self.flush()

    def warn(self, message: str) -> None:
        self.stats.warnings.append(message)

    def flush(self) -> None:
        if not self._pending:
            return
        rows, self._pending = self._pending, []
        self.db.library.writer.run(lambda c: c.executemany(UPSERT, rows))

    def finish(self, status: str = "done") -> IngestStats:
        self.flush()
        if status == "done":
            gone_ids = [k.id for p, k in self.known.items() if p not in self._seen and not k.gone]
            self.stats.gone = len(gone_ids)
            for i in range(0, len(gone_ids), BATCH):
                chunk = [(x,) for x in gone_ids[i : i + BATCH]]
                self.db.library.writer.run(
                    lambda c, chunk=chunk: c.executemany(
                        "UPDATE files SET gone = 1 WHERE id = ?", chunk
                    )
                )
            self._rebuild_dirs()
        ts = now_iso()
        seen = len(self._seen)
        warnings = json.dumps(self.stats.as_dict(), ensure_ascii=False)
        self.db.library.writer.run(
            lambda c: c.execute(
                "UPDATE scans SET status = ?, finished_at = ?, files_seen = ?, warnings_json = ?"
                " WHERE id = ?",
                (status, ts, seen, warnings, self.scan_id),
            )
        )
        return self.stats

    def _rebuild_dirs(self) -> None:
        rebuild_dirs(self.db, self.root_id, self._current)


def rebuild_dirs(db: Database, root_id: int, current: dict[str, tuple[int, str]]) -> None:
    """Rehace la tabla `dirs` de una raíz a partir de `relpath → (tamaño, tipo)`."""
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])  # ficheros, vídeos, bytes
    for relpath, (size, kind) in current.items():
        d = parent_of(relpath)
        while True:
            a = agg[d]
            a[0] += 1
            a[1] += kind == "video"
            a[2] += size
            if d == "":
                break
            d = parent_of(d)
    rows = [
        (root_id, d, parent_of(d) if d else "", d.rsplit("/", 1)[-1] if d else "", a[0], a[1],
         a[2])
        for d, a in agg.items()
    ]  # fmt: skip
    db.library.writer.run(lambda c: c.execute("DELETE FROM dirs WHERE root_id = ?", (root_id,)))
    for i in range(0, len(rows), BATCH):
        chunk = rows[i : i + BATCH]
        db.library.writer.run(
            lambda c, chunk=chunk: c.executemany(
                "INSERT INTO dirs(root_id, relpath, parent, name, file_count, video_count,"
                " total_bytes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                chunk,
            )
        )


def rebuild_dirs_from_db(db: Database, root_id: int) -> None:
    """Igual, pero leyendo los ficheros de la BD (sin tocar el disco), en páginas por id."""
    current: dict[str, tuple[int, str]] = {}
    last = 0
    while True:
        rows = db.library.readers.read(
            lambda c, last=last: c.execute(
                "SELECT id, relpath, size, kind FROM files"
                " WHERE root_id = ? AND gone = 0 AND id > ? ORDER BY id LIMIT 5000",
                (root_id, last),
            ).fetchall()
        )
        if not rows:
            break
        for r in rows:
            current[r["relpath"]] = (r["size"], r["kind"])
        last = rows[-1]["id"]
    rebuild_dirs(db, root_id, current)


def ingest_all(ingest: Ingest, items: Iterable[dict[str, Any]]) -> IngestStats:
    for it in items:
        ingest.add(**it)
    return ingest.finish()

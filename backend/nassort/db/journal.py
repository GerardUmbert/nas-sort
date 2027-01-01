"""Journal de operaciones de disco: `journal.db` (synchronous=FULL) + `journal.jsonl` con fsync.

Orden de escritura de cada evento (spec `persistence`):
1. Se añade una línea a `journal.jsonl` y se hace `fsync` (fuera de cualquier transacción).
2. Se registra en `journal.db` a través de su escritor.

Así, si `journal.db` se pierde o se corrompe, el `.jsonl` basta para saber qué se hizo y deshacerlo.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nassort.db.writer import Writer

OP_STATES = ("pending", "done", "failed", "undone", "skipped")


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class OpRecord:
    run_id: int
    seq: int
    op: str
    dst_path: str
    state: str = "pending"
    src_path: str | None = None
    link_target: str | None = None
    size: int | None = None
    mtime_ns: int | None = None
    content_hash: str | None = None
    error: str | None = None


class JsonlLog:
    """Fichero de solo añadir. Cada línea es un evento; una última línea a medias se ignora."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()  # serializa append+fsync; nunca se mantiene durante la BD
        self._fd = os.open(
            path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
        )

    def append(self, event: dict[str, Any]) -> None:
        self.append_many([event])

    def append_many(self, events: list[dict[str, Any]]) -> None:
        """Añade varias líneas con un solo fsync."""
        data = b"".join(
            (json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            for e in events
        )
        with self._lock:
            view = memoryview(data)
            while view:
                view = view[os.write(self._fd, view) :]
            os.fsync(self._fd)

    def close(self) -> None:
        with self._lock:
            os.close(self._fd)

    @staticmethod
    def read(path: Path) -> Iterator[dict[str, Any]]:
        if not path.exists():
            return
        with open(path, "rb") as fh:
            for raw in fh:
                if not raw.endswith(b"\n"):
                    return  # última línea interrumpida por una caída
                try:
                    yield json.loads(raw)
                except json.JSONDecodeError:
                    return


class Journal:
    def __init__(self, writer: Writer, jsonl_path: Path) -> None:
        self.writer = writer
        self.log = JsonlLog(jsonl_path)

    def start_run(
        self,
        *,
        mode: str,
        plan_id: int | None,
        plan_hash: str | None,
        author: str,
        source_run_id: int | None = None,
        dest_root: str | None = None,
        note: str | None = None,
        kind: str = "links",
    ) -> int:
        ts = now_iso()

        def job(conn: sqlite3.Connection) -> int:
            cur = conn.execute(
                "INSERT INTO runs(plan_id, plan_hash, mode, started_at, status, author,"
                " source_run_id, dest_root, note, kind)"
                " VALUES (?, ?, ?, ?, 'running', ?, ?, ?, ?, ?)",
                (plan_id, plan_hash, mode, ts, author, source_run_id, dest_root, note, kind),
            )
            return int(cur.lastrowid)

        run_id = self.writer.run(job)
        self.log.append(
            {
                "ev": "run",
                "run_id": run_id,
                "mode": mode,
                "kind": kind,
                "plan_id": plan_id,
                "plan_hash": plan_hash,
                "author": author,
                "source_run_id": source_run_id,
                "dest_root": dest_root,
                "note": note,
                "status": "running",
                "ts": ts,
            }
        )
        return run_id

    def finish_run(self, run_id: int, status: str) -> None:
        ts = now_iso()
        self.log.append({"ev": "run_end", "run_id": run_id, "status": status, "ts": ts})
        self.writer.run(
            lambda c: c.execute(
                "UPDATE runs SET status = ?, finished_at = ? WHERE id = ?", (status, ts, run_id)
            )
        )

    def record(self, rec: OpRecord) -> None:
        """Registra una operación (normalmente `pending` antes de tocar el disco)."""
        self.record_many([rec])

    def record_many(self, recs: list[OpRecord]) -> None:
        """Registra un lote: un fsync del `.jsonl` y una transacción en `journal.db`.

        Vuelve cuando el lote es durable en los dos sitios, así que se puede tocar el disco.
        """
        if not recs:
            return
        for rec in recs:
            if rec.state not in OP_STATES:
                raise ValueError(f"Estado no válido: {rec.state}")
        ts = now_iso()
        self.log.append_many([{"ev": "op", **asdict(rec), "ts": ts} for rec in recs])
        rows = [
            (rec.run_id, rec.seq, rec.op, rec.src_path, rec.dst_path, rec.link_target, rec.size,
             rec.mtime_ns, rec.content_hash, rec.state, rec.error, ts)
            for rec in recs
        ]  # fmt: skip
        self.writer.run(
            lambda c: c.executemany(
                "INSERT INTO ops(run_id, seq, op, src_path, dst_path, link_target, size, mtime_ns,"
                " content_hash, state, error, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(run_id, seq) DO UPDATE SET state = excluded.state,"
                " error = excluded.error, content_hash = COALESCE(excluded.content_hash,"
                " ops.content_hash), ts = excluded.ts",
                rows,
            )
        )

    def retarget(self, items: list[tuple[int, int, str, str | None]]) -> None:
        """El original de unas operaciones se ha movido (D-049): `(run_id, seq, src_path,
        link_target)`. Con `link_target` None solo cambia `src_path` (copias)."""
        if not items:
            return
        ts = now_iso()
        events = []
        for run_id, seq, src, link in items:
            ev = {"ev": "op", "run_id": run_id, "seq": seq, "src_path": src, "ts": ts}
            if link is not None:
                ev["link_target"] = link
            events.append(ev)
        self.log.append_many(events)
        self.writer.run(
            lambda c: c.executemany(
                "UPDATE ops SET src_path = ?, link_target = COALESCE(?, link_target), ts = ?"
                " WHERE run_id = ? AND seq = ?",
                [(src, link, ts, run_id, seq) for run_id, seq, src, link in items],
            )
        )

    def close(self) -> None:
        self.log.close()


def replay_jsonl(path: Path) -> dict[tuple[int, int], dict[str, Any]]:
    """Reconstruye el último estado de cada operación solo con el `.jsonl`."""
    ops: dict[tuple[int, int], dict[str, Any]] = {}
    for ev in JsonlLog.read(path):
        if ev.get("ev") == "op":
            key = (int(ev["run_id"]), int(ev["seq"]))
            merged = {**ops.get(key, {}), **{k: v for k, v in ev.items() if v is not None}}
            ops[key] = merged
    return ops

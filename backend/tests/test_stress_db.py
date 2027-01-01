"""Prueba de estrés de PLAN §6.6. Se lanza con `python -m pytest -m stress`.

8 hilos lectores con consultas de la UI + escaneo sintético de 200 000 filas + escrituras de caché
+ checkpoints, durante NASSORT_STRESS_SECONDS (60 por defecto). Se exige: cero `database is
locked`/`SQLITE_BUSY`, p99 de lectura < 50 ms y ninguna transacción > NASSORT_STRESS_TXN_MS
(250 por defecto; el CI le da margen porque sus runners compartidos dan picos sueltos).
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time

import pytest

from nassort.db import Database

pytestmark = pytest.mark.stress

ROWS = int(os.environ.get("NASSORT_STRESS_ROWS", "200000"))
SECONDS = float(os.environ.get("NASSORT_STRESS_SECONDS", "60"))
BATCH = 1000
READERS = 8
TXN_MS = float(os.environ.get("NASSORT_STRESS_TXN_MS", "250"))


def test_estres_sin_bloqueos(tmp_path):
    db = Database.open(tmp_path)
    db.library.writer.run(
        lambda c: c.execute("INSERT INTO roots(path, kind) VALUES ('/mnt/user/media', 'source')")
    )
    errors: list[BaseException] = []
    read_ms: list[float] = []
    read_lock = threading.Lock()
    stop = threading.Event()

    def scan() -> None:
        try:
            n = 0
            while n < ROWS and not stop.is_set():
                rows = [
                    (1, f"anime catala/serie {i // 500}/ep {i:06d}.mkv", 10**9, i, "mkv", "video")
                    for i in range(n, min(n + BATCH, ROWS))
                ]  # se calcula fuera de la transacción

                def job(c, rows=rows):
                    c.executemany(
                        "INSERT INTO files(root_id, relpath, size, mtime_ns, ext, kind)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        rows,
                    )

                db.library.writer.run(job)
                n += len(rows)
        except BaseException as e:
            errors.append(e)

    def cache_writes() -> None:
        try:
            i = 0
            while not stop.is_set():
                i += 1
                db.cache.writer.run(
                    lambda c, i=i: c.execute(
                        "INSERT OR REPLACE INTO http_cache(key, provider, url, status, body,"
                        " fetched_at) VALUES (?, 'tmdb', ?, 200, ?, 'now')",
                        (f"k{i % 5000}", f"https://example.invalid/{i}", b"x" * 2048),
                    )
                )
        except BaseException as e:
            errors.append(e)

    def reader(seed: int) -> None:
        try:
            last = 0
            local: list[float] = []
            while not stop.is_set():
                t0 = time.perf_counter()

                def page(c, last=last):
                    return c.execute(
                        "SELECT id, relpath, size FROM files WHERE id > ? AND kind = 'video'"
                        " ORDER BY id LIMIT 100",
                        (last,),
                    ).fetchall()

                rows = db.library.readers.read(page)
                if seed % 2:
                    db.library.readers.read(
                        lambda c: c.execute(
                            "SELECT count(*) FROM files WHERE kind='video'"
                        ).fetchone()[0]
                    )
                local.append((time.perf_counter() - t0) * 1000)
                last = rows[-1]["id"] if rows else 0
            with read_lock:
                read_ms.extend(local)
        except BaseException as e:
            errors.append(e)

    threads = [threading.Thread(target=scan), threading.Thread(target=cache_writes)]
    threads += [threading.Thread(target=reader, args=(i,)) for i in range(READERS)]
    started = time.perf_counter()
    for t in threads:
        t.start()
    deadline = started + SECONDS
    while time.perf_counter() < deadline and threads[0].is_alive():
        time.sleep(0.2)
    # Tras el escaneo, seguir leyendo y escribiendo caché hasta completar el tiempo.
    while time.perf_counter() < deadline:
        time.sleep(0.2)
    stop.set()
    for t in threads:
        t.join(60)

    lib = db.library.writer.metrics()
    cache = db.cache.writer.metrics()
    count = db.library.readers.read(lambda c: c.execute("SELECT count(*) FROM files").fetchone()[0])
    db.close()

    locked = [e for e in errors if isinstance(e, sqlite3.OperationalError)]
    assert not locked, f"errores de bloqueo: {locked[:3]}"
    assert not errors, errors[:3]
    assert count == ROWS
    read_ms.sort()
    p99 = read_ms[int(len(read_ms) * 0.99)]
    print(
        f"\nlecturas={len(read_ms)} p99={p99:.1f}ms txn_max lib={lib['txn_ms_max']}ms"
        f" cache={cache['txn_ms_max']}ms commits lib={lib['commits']} cache={cache['commits']}"
    )
    assert p99 < 50, f"p99 de lectura {p99:.1f} ms"
    assert lib["txn_ms_max"] < TXN_MS, f"transacción de {lib['txn_ms_max']} ms"
    assert cache["txn_ms_max"] < TXN_MS, f"transacción de {cache['txn_ms_max']} ms"

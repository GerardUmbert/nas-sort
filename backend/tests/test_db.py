import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path, PurePosixPath

import anyio
import pytest

from nassort.db import Database
from nassort.db.connection import Synchronous, effective_pragmas, open_connection
from nassort.db.journal import OpRecord, replay_jsonl
from nassort.db.location import config_location_warning, mount_for
from nassort.db.migrations import LIBRARY, FutureSchemaError, current_version, migrate
from nassort.db.readers import ReaderPool
from nassort.db.writer import Writer, WriterClosedError

BACKEND = Path(__file__).resolve().parents[1]


def _init_kv(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS kv (k INTEGER PRIMARY KEY, v TEXT)")


@pytest.fixture
def writer(tmp_path):
    w = Writer(tmp_path / "t.db", name="t", init=_init_kv, idle_checkpoint_s=0.2)
    yield w
    w.close()


def test_pragmas_efectivos(tmp_path):
    w = Writer(tmp_path / "p.db", name="p", synchronous=Synchronous.FULL)
    w.close()
    conn = open_connection(tmp_path / "p.db", synchronous=Synchronous.FULL)
    p = effective_pragmas(conn)
    conn.close()
    assert p["journal_mode"] == "wal"
    assert p["busy_timeout"] == 5000
    assert p["foreign_keys"] == 1
    assert p["synchronous"] == 2  # FULL
    assert p["cache_size"] == -65536
    assert p["temp_store"] == 2  # MEMORY
    assert p["wal_autocheckpoint"] == 1000
    assert p["journal_size_limit"] == 67108864
    reader = open_connection(tmp_path / "p.db", readonly=True)
    assert effective_pragmas(reader)["query_only"] == 1
    with pytest.raises(sqlite3.OperationalError):
        reader.execute("CREATE TABLE x (a)")
    reader.close()


def test_orden_de_los_trabajos(writer):
    futures = [
        writer.submit(lambda c, i=i: c.execute("INSERT INTO kv VALUES (?, ?)", (i, str(i))))
        for i in range(500)
    ]
    for f in futures:
        f.result(5)
    rows = writer.run(lambda c: [r[0] for r in c.execute("SELECT k FROM kv ORDER BY rowid")])
    assert rows == list(range(500))
    assert writer.commits < 500  # hubo agrupaciÃ³n (group commit)


def test_error_aislado_en_un_lote(writer):
    gate = threading.Event()
    writer.submit(lambda c: gate.wait(2))  # retiene el hilo para que se acumulen trabajos
    ok1 = writer.submit(lambda c: c.execute("INSERT INTO kv VALUES (1, 'a')"))
    bad = writer.submit(lambda c: (c.execute("INSERT INTO kv VALUES (2, 'b')"), 1 / 0))
    ok2 = writer.submit(lambda c: c.execute("INSERT INTO kv VALUES (3, 'c')"))
    gate.set()
    ok1.result(5)
    ok2.result(5)
    with pytest.raises(ZeroDivisionError):
        bad.result(5)
    rows = writer.run(lambda c: [r[0] for r in c.execute("SELECT k FROM kv ORDER BY k")])
    assert rows == [1, 3]


def test_cierre_ordenado(tmp_path):
    w = Writer(tmp_path / "c.db", name="c", init=_init_kv)
    futures = [
        w.submit(lambda c, i=i: c.execute("INSERT INTO kv VALUES (?, 'x')", (i,)))
        for i in range(200)
    ]
    w.close()
    for f in futures:
        f.result(5)
    with pytest.raises(WriterClosedError):
        w.submit(lambda c: None)
    conn = open_connection(tmp_path / "c.db", readonly=True)
    assert conn.execute("SELECT count(*) FROM kv").fetchone()[0] == 200
    conn.close()


def test_lectura_concurrente_con_escritura_en_curso(writer, tmp_path):
    writer.run(lambda c: c.execute("INSERT INTO kv VALUES (1, 'antes')"))
    pool = ReaderPool(tmp_path / "t.db", name="t")
    inside = threading.Event()
    release = threading.Event()

    def long_write(c):
        c.execute("UPDATE kv SET v = 'despuÃ©s' WHERE k = 1")
        inside.set()
        release.wait(5)

    fut = writer.submit(long_write)
    assert inside.wait(5)
    started = time.perf_counter()
    value = pool.read(lambda c: c.execute("SELECT v FROM kv WHERE k = 1").fetchone()[0])
    elapsed = time.perf_counter() - started
    release.set()
    fut.result(5)
    assert value == "antes"  # lee la Ãºltima versiÃ³n confirmada sin esperar al escritor
    assert elapsed < 0.5
    assert pool.read(lambda c: c.execute("SELECT v FROM kv").fetchone()[0]) == "despuÃ©s"
    pool.close()


def test_lectura_asincrona(writer, tmp_path):
    writer.run(lambda c: c.execute("INSERT INTO kv VALUES (7, 'siete')"))
    pool = ReaderPool(tmp_path / "t.db", name="t", max_threads=2)

    async def main():
        results = []
        async with anyio.create_task_group() as tg:
            for _ in range(10):

                async def one():
                    results.append(
                        await pool.aread(lambda c: c.execute("SELECT v FROM kv").fetchone()[0])
                    )

                tg.start_soon(one)
        return results

    assert anyio.run(main) == ["siete"] * 10
    pool.close()


# ---------------------------------------------------------------- migraciones


def test_migracion_bd_vacia_y_al_dia(tmp_path):
    db = Database.open(tmp_path)
    tables = db.library.readers.read(
        lambda c: {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    )
    assert {"roots", "files", "proposals", "plans", "jobs"} <= tables
    db.close()
    db = Database.open(tmp_path)  # segunda vez: no hace nada
    assert db.library.readers.read(current_version) == len(LIBRARY)
    db.close()


def test_migracion_desde_version_2_conserva_datos(tmp_path):
    conn = open_connection(tmp_path / "library.db")
    migrate(conn, LIBRARY[:2], name="library.db")
    conn.execute("INSERT INTO roots (path, kind, origin) VALUES ('/mnt/user/x', 'source', 'mount')")
    conn.execute(
        "INSERT INTO groups (label, source_dir, status, author)"
        " VALUES ('Serie', 'Serie', 'new', 'auto')"
    )
    conn.commit()
    conn.close()
    db = Database.open(tmp_path)
    info = db.library.readers.read(
        lambda c: (
            current_version(c),
            {r[1] for r in c.execute("PRAGMA table_info(groups)")},
            {r[1] for r in c.execute("PRAGMA index_list(groups)")},
            {r[1] for r in c.execute("PRAGMA table_info(group_files)")},
            [tuple(r) for r in c.execute("SELECT label, edited FROM groups")],
        )
    )
    db.close()
    assert info[0] == len(LIBRARY)
    assert {"series_key", "root_id", "media_type", "edited", "context_json"} <= info[1]
    assert "groups_natural" in info[2]
    assert {"pinned", "role"} <= info[3]
    assert info[4] == [("Serie", 0)]


def test_bd_de_version_futura_no_arranca_ni_se_modifica(tmp_path):
    path = tmp_path / "library.db"
    conn = open_connection(path)
    conn.execute("PRAGMA user_version = 99")
    conn.close()
    before = path.read_bytes()
    with pytest.raises(FutureSchemaError, match="99"):
        Database.open(tmp_path)
    conn = open_connection(path, readonly=True)
    assert current_version(conn) == 99
    assert conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0
    conn.close()
    assert path.read_bytes() == before


def test_migracion_fallida_no_deja_medias(tmp_path):
    conn = open_connection(tmp_path / "m.db")
    steps = [["CREATE TABLE a (x)"], ["CREATE TABLE b (x)", "ESTO NO ES SQL"]]
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, steps, name="m.db")
    assert current_version(conn) == 1
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert names == {"a"}
    conn.close()


# ---------------------------------------------------------------- journal


def test_journal_registra_en_bd_y_jsonl(tmp_path):
    db = Database.open(tmp_path)
    run = db.journal.start_run(mode="apply", plan_id=1, plan_hash="abc", author="user")
    db.journal.record(OpRecord(run, 1, "symlink", "/dest/a.mkv", link_target="/mnt/user/m/a.mkv"))
    db.journal.record(OpRecord(run, 1, "symlink", "/dest/a.mkv", state="done"))
    db.journal.finish_run(run, "done")
    rows = db.journal_store.readers.read(
        lambda c: [tuple(r) for r in c.execute("SELECT seq, state, link_target FROM ops")]
    )
    db.close()
    assert rows == [(1, "done", "/mnt/user/m/a.mkv")]
    replay = replay_jsonl(tmp_path / "journal.jsonl")
    assert replay[(run, 1)]["state"] == "done"
    assert replay[(run, 1)]["link_target"] == "/mnt/user/m/a.mkv"


CRASH_SCRIPT = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from nassort.db import Database
    from nassort.db.journal import OpRecord

    db = Database.open(Path(sys.argv[1]))
    run = db.journal.start_run(mode="apply", plan_id=1, plan_hash="h", author="user")
    i = 0
    while True:
        i += 1
        db.journal.record(OpRecord(run, i, "symlink", f"/dest/{i}.mkv", state="done"))
        print(i, flush=True)
    """
)


def test_caida_simulada_y_recuperacion_sin_journal_db(tmp_path):
    proc = subprocess.Popen(
        [sys.executable, "-c", CRASH_SCRIPT, str(tmp_path)],
        cwd=BACKEND,
        stdout=subprocess.PIPE,
        text=True,
    )
    acked = 0
    try:
        for line in proc.stdout:
            acked = int(line)
            if acked >= 60:
                break
    finally:
        proc.kill()  # caÃ­da brusca: sin cierre ordenado
        proc.wait(10)
    assert acked >= 60

    # 1) journal.db sigue Ã­ntegro y tiene todo lo confirmado.
    conn = open_connection(tmp_path / "journal.db", readonly=True)
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    in_db = conn.execute("SELECT count(*) FROM ops WHERE state = 'done'").fetchone()[0]
    conn.close()
    assert in_db >= acked

    # 2) Sin journal.db, el .jsonl basta para saber quÃ© se hizo.
    alone = tmp_path / "solo-jsonl"
    alone.mkdir()
    (alone / "journal.jsonl").write_bytes((tmp_path / "journal.jsonl").read_bytes())
    assert not (alone / "journal.db").exists()
    replay = replay_jsonl(alone / "journal.jsonl")
    assert len(replay) >= acked
    assert all(op["state"] == "done" for op in replay.values())


# ---------------------------------------------------------------- mÃ©tricas y ubicaciÃ³n


def test_metricas_y_aviso_de_transaccion_lenta(writer, caplog):
    caplog.set_level("WARNING")
    writer.run(lambda c: time.sleep(0.25))
    m = writer.metrics()
    assert m["slow_txns"] == 1
    assert m["txn_ms_max"] >= 200
    assert "lenta" in caplog.text
    assert {"queue_depth", "txn_ms_p99", "wal_bytes"} <= set(m)


MOUNTS = """\
rootfs / rootfs rw 0 0
/dev/nvme0n1p1 /config xfs rw,noatime 0 0
shfs /mnt/user fuse.shfs rw,nosuid,nodev 0 0
//nas/share /mnt/remote cifs rw 0 0
"""


def test_config_en_pool_no_avisa(tmp_path):
    mounts = tmp_path / "mounts"
    mounts.write_text(MOUNTS)
    assert config_location_warning(Path("/config"), mounts) is None


@pytest.mark.parametrize("path", ["/mnt/user/appdata/nas-sort", "/mnt/remote/x"])
def test_config_en_fuse_o_red_avisa(tmp_path, path):
    mounts = tmp_path / "mounts"
    mounts.write_text(MOUNTS)
    warning = config_location_warning(Path(path), mounts)
    assert warning and "/mnt/cache/appdata" in warning


def test_mount_mas_largo():
    assert mount_for(PurePosixPath("/mnt/user/x"), MOUNTS) == ("/mnt/user", "fuse.shfs")

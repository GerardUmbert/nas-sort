"""Fase 1 (`library-inventory`): raíces, escaneo, inventario y explorador. Todo en `tmp_path`."""

import os
import time

import pytest
from fastapi.testclient import TestClient

from devtools.synth import load_yaml, materialize
from nassort.app import create_app
from nassort.config import Mode, Settings
from nassort.db import Database
from nassort.db.connection import open_connection
from nassort.db.migrations import LIBRARY, migrate
from nassort.jobs import JobManager
from nassort.services.container import build_services
from nassort.services.errors import ConflictError, InvalidInputError
from nassort.services.ingest import Ingest
from nassort.services.inventory import parse_tsv
from nassort.services.scan import scan_tree
from tests.conftest import TREES, snapshot


@pytest.fixture
def svc(tmp_path):
    config = Settings(
        mode=Mode.READONLY,
        config_dir=tmp_path / "config",
        default_source=None,
        default_dest=None,
        proc_mounts=tmp_path / "no-mounts",
    )
    db = Database.open(config.config_dir)
    jobs = JobManager(db)
    services = build_services(config, db, jobs)
    yield services
    jobs.shutdown()
    db.close()


@pytest.fixture
def media(tmp_path):
    root = tmp_path / "media" / "anime catala"
    materialize(load_yaml(TREES / "dragon-ball.yaml"), root)
    return root


def _files(svc, root_id):
    return svc.db.library.readers.read(
        lambda c: {
            r["relpath"]: dict(r)
            for r in c.execute("SELECT * FROM files WHERE root_id = ?", (root_id,))
        }
    )


# ---------------------------------------------------------------- migración


def test_migracion_desde_la_version_1_con_datos(tmp_path):
    path = tmp_path / "library.db"
    conn = open_connection(path)
    migrate(conn, LIBRARY[:1], name="library.db")
    conn.execute("INSERT INTO roots(path, kind) VALUES ('/mnt/user/media', 'source')")
    conn.execute(
        "INSERT INTO files(root_id, relpath, size, mtime_ns, ext, kind)"
        " VALUES (1, 'a/b.mkv', 1, 1, 'mkv', 'video')"
    )
    migrate(conn, LIBRARY, name="library.db")
    root = conn.execute("SELECT * FROM roots").fetchone()
    assert root["origin"] == "mount"
    assert conn.execute("SELECT count(*) FROM files").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


# ---------------------------------------------------------------- raíces


def test_registrar_raices_y_solapamiento(svc, tmp_path, media):
    src = svc.roots.register(str(tmp_path / "media"), "source")
    assert src["origin"] == "mount"
    with pytest.raises(ConflictError, match="solapan"):
        svc.roots.register(str(tmp_path / "media" / "ordenado"), "dest")
    with pytest.raises(ConflictError, match="solapan"):
        svc.roots.register(str(tmp_path), "dest")
    with pytest.raises(ConflictError, match="ya está"):
        svc.roots.register(str(tmp_path / "media"), "source")
    with pytest.raises(InvalidInputError):
        svc.roots.register("relativa/x", "source")
    (tmp_path / "dest").mkdir()
    dst = svc.roots.register(str(tmp_path / "dest"), "dest")
    assert {r["id"] for r in svc.roots.list()} == {src["id"], dst["id"]}


# ---------------------------------------------------------------- escaneo


def test_escaneo_de_arbol_sintetico_sin_tocarlo(svc, tmp_path, media):
    root = svc.roots.register(str(tmp_path / "media"), "source")
    os.symlink(tmp_path, media / "enlace-fuera", target_is_directory=True)
    before = snapshot(tmp_path / "media")
    ingest = Ingest(svc.db, root["id"], "mount")
    stats = scan_tree(tmp_path / "media", ingest)
    assert snapshot(tmp_path / "media") == before
    files = _files(svc, root["id"])
    assert len(files) == 119 + 1 + 153 + 1 + 5 + 5 + 10 + 1 + 15 + 1
    f = files["anime catala/dragon ball/Dragon Ball Z/SD/Bola de Drac Z 001 [SD].avi"]
    assert f["kind"] == "video"
    assert f["ext"] == "avi"
    assert f["parent"] == "anime catala/dragon ball/Dragon Ball Z/SD"
    assert files["anime catala/dragon ball/Dragon Ball Z/SD/Thumbs.db"]["kind"] == "other"
    assert any("enlace-fuera" in w for w in stats.warnings)
    assert not any("enlace-fuera/" in p for p in files)


def test_reescaneo_incremental(svc, tmp_path, media):
    root = svc.roots.register(str(tmp_path / "media"), "source")
    scan_tree(tmp_path / "media", Ingest(svc.db, root["id"], "mount"))
    first = _files(svc, root["id"])
    hd = media / "dragon ball" / "Dragon Ball Z" / "HD"
    gone = hd / "Bola de Drac Z 001 [HD].mkv"
    gone_rel = "anime catala/dragon ball/Dragon Ball Z/HD/Bola de Drac Z 001 [HD].mkv"
    new_rel = "anime catala/dragon ball/Dragon Ball Z/HD/Bola de Drac Z 041 [HD].mkv"
    # Preparar el árbol sintético para el reescaneo (solo tmp_path, nunca un original real).
    gone.unlink()
    (hd / "Bola de Drac Z 041 [HD].mkv").write_bytes(b"nuevo")
    changed = hd / "Bola de Drac Z 002 [HD].mkv"
    changed.write_bytes(b"cambiado y mas largo")
    os.utime(changed, ns=(time.time_ns(), time.time_ns() + 10**9))

    stats = scan_tree(tmp_path / "media", Ingest(svc.db, root["id"], "mount"))
    after = _files(svc, root["id"])
    assert (stats.added, stats.changed, stats.gone) == (1, 1, 1)
    assert after[gone_rel]["gone"] == 1
    assert after[new_rel]["gone"] == 0
    untouched = "anime catala/dragonball SD/Bola de Drac 003.avi"
    assert after[untouched]["id"] == first[untouched]["id"]
    assert after[untouched]["last_scan_id"] == first[untouched]["last_scan_id"]


def test_resumen_de_carpetas_y_explorador(svc, tmp_path, media):
    root = svc.roots.register(str(tmp_path / "media"), "source")
    scan_tree(tmp_path / "media", Ingest(svc.db, root["id"], "mount"))
    top = svc.explorer.tree(root["id"], "anime catala/dragon ball")
    names = [d["name"] for d in top["dirs"]]
    assert names == ["Dragon Ball Kai", "Dragon Ball Z"]
    z = next(d for d in top["dirs"] if d["name"] == "Dragon Ball Z")
    assert z["file_count"] == 119 + 1 + 153 + 1
    assert z["video_count"] == 119 + 153
    page = svc.explorer.tree(root["id"], "anime catala/dragon ball/Dragon Ball Z/SD", limit=50)
    assert len(page["files"]) == 50
    assert page["next_file_cursor"]
    rest = svc.explorer.tree(
        root["id"],
        "anime catala/dragon ball/Dragon Ball Z/SD",
        after_file=page["next_file_cursor"],
        limit=500,
    )
    assert len(page["files"]) + len(rest["files"]) == 154
    assert rest["next_file_cursor"] is None


def test_escaneo_cancelado_no_marca_gone(svc, tmp_path, media):
    from nassort.jobs import Category

    root = svc.roots.register(str(tmp_path / "media"), "source")
    scan_tree(tmp_path / "media", Ingest(svc.db, root["id"], "mount"))

    def cancel_fast(ctx):
        ctx._cancel.set()
        svc.scans.run_job(ctx)

    svc.jobs.register("scan-cancel", Category.READ, cancel_fast)
    job = svc.jobs.submit("scan-cancel", {"root_id": root["id"]})
    svc.jobs.wait(job)
    assert svc.jobs.get(job)["status"] == "cancelled"
    assert not any(f["gone"] for f in _files(svc, root["id"]).values())


# ---------------------------------------------------------------- inventario

TSV = (
    "1288490188\t1700000000.5\t101\t1\t/mnt/user/media/anime catala/DBZ/HD/01.mkv\n"
    "367001600\t1700000000.0\t102\t1\t/mnt/user/media/anime catala/DBZ/SD/01.avi\n"
    "40960\t1700000000.0\t103\t1\t/mnt/user/media/anime catala/DBZ/SD/01.ca.srt\n"
)


def test_importar_inventario(svc):
    root, lines = svc.inventory.prepare(TSV)
    assert root == "/mnt/user/media/anime catala/DBZ"
    root_id, stats = svc.inventory.import_lines(root, lines)
    assert stats.added == 3
    files = _files(svc, root_id)
    assert files["HD/01.mkv"]["size"] == 1288490188
    assert files["HD/01.mkv"]["mtime_ns"] == 1700000000500000000
    assert svc.roots.get(root_id)["origin"] == "inventory"
    # Reimportar sin cambios no añade nada.
    _, again = svc.inventory.import_lines(root, lines)
    assert (again.added, again.changed, again.unchanged) == (0, 0, 3)


def test_inventario_mal_formado_no_importa_nada(svc):
    bad = TSV + "esto no es una línea\n" + "12\tx\t1\t1\t/a/b\n"
    with pytest.raises(InvalidInputError, match="línea 4") as e:
        parse_tsv(bad)
    assert "línea 5" in str(e.value)
    assert svc.roots.list() == []


def test_inventario_con_raiz_indicada(svc):
    root, _ = svc.inventory.prepare(TSV, "/mnt/user/media")
    assert root == "/mnt/user/media"
    with pytest.raises(InvalidInputError, match="fuera"):
        svc.inventory.prepare(TSV, "/mnt/user/otra")


# ---------------------------------------------------------------- API


@pytest.fixture
def client(tmp_path, media):
    (tmp_path / "dest").mkdir()
    config = Settings(
        mode=Mode.READONLY,
        config_dir=tmp_path / "config",
        default_source=tmp_path / "media",
        default_dest=tmp_path / "dest",
        proc_mounts=tmp_path / "no-mounts",
    )
    with TestClient(create_app(config)) as c:
        yield c


def test_api_raices_escaneo_y_arbol(client, tmp_path):
    roots = client.get("/api/roots").json()
    assert {r["kind"] for r in roots} == {"source", "dest"}  # registradas solas al arrancar
    src = next(r for r in roots if r["kind"] == "source")
    r = client.post("/api/roots", json={"path": str(tmp_path / "media" / "x"), "kind": "dest"})
    assert r.status_code in (409, 422)
    job = client.post("/api/scans", json={"root_id": src["id"]}).json()["job_id"]
    client.app.state.jobs.wait(job)
    assert client.get(f"/api/jobs/{job}").json()["status"] == "done"
    tree = client.get(f"/api/roots/{src['id']}/tree", params={"path": "anime catala"}).json()
    assert [d["name"] for d in tree["dirs"]] == ["dragon ball", "dragonball HD", "dragonball SD"]
    scans = client.get(f"/api/roots/{src['id']}/scans").json()
    assert scans[0]["status"] == "done"
    dst = next(r for r in roots if r["kind"] == "dest")
    assert client.post("/api/scans", json={"root_id": dst["id"]}).status_code == 409
    assert client.get("/api/roots/999/tree").status_code == 404


def test_api_propuestas_desde_los_montajes(tmp_path):
    base = tmp_path.resolve()
    for d in ("movies", "anime", "descargas", "dest", "config"):
        (base / d).mkdir()
    lines = [f"shfs {(base / d).as_posix()} fuse.shfs ro 0 0" for d in ("movies", "anime")]
    lines += [
        f"shfs {(base / 'descargas').as_posix()} fuse.shfs ro 0 0",
        f"/dev/x {(base / 'dest').as_posix()} btrfs rw 0 0",
        f"/dev/x {(base / 'config').as_posix()} btrfs rw 0 0",
        "proc /proc proc rw 0 0",
    ]
    (base / "mounts").write_text("\n".join(lines) + "\n", encoding="utf-8")
    config = Settings(
        mode=Mode.READONLY,
        config_dir=base / "config",
        default_source=None,
        default_dest=None,
        proc_mounts=base / "mounts",
    )
    with TestClient(create_app(config)) as c:
        got = {s["path"]: s for s in c.get("/api/roots/suggestions").json()}
        p = {d: (base / d).as_posix() for d in ("movies", "anime", "descargas", "dest")}
        assert set(got) == set(p.values())  # ni /config ni /proc
        assert got[p["anime"]]["kind"] == "source" and got[p["anime"]]["read_only"]
        assert got[p["dest"]]["kind"] == "dest"
        assert c.get("/api/roots").json() == []  # proponer no registra nada

        assert c.post("/api/roots", json={"path": p["anime"], "kind": "source"}).status_code == 201
        assert p["anime"] not in {s["path"] for s in c.get("/api/roots/suggestions").json()}


def test_propuesta_dentro_de_una_raiz_registrada(svc, tmp_path):
    base = tmp_path.resolve()
    (base / "user" / "anime").mkdir(parents=True)
    svc.roots.register(str(base / "user"), "source")
    mounts = base / "mounts"
    mounts.write_text(f"shfs {(base / 'user' / 'anime').as_posix()} fuse.shfs ro 0 0\n", "utf-8")
    svc.roots.proc_mounts = mounts
    (s,) = svc.roots.suggestions()
    assert s["overlaps"] == (base / "user").as_posix()


def test_api_inventario(client):
    r = client.post("/api/inventory", content=TSV.encode())
    assert r.status_code == 202
    body = r.json()
    assert body["lines"] == 3
    client.app.state.jobs.wait(body["job_id"])
    roots = client.get("/api/roots").json()
    inv = next(r for r in roots if r["origin"] == "inventory")
    assert client.post("/api/scans", json={"root_id": inv["id"]}).status_code == 409
    bad = client.post("/api/inventory", content=b"mal\n")
    assert bad.status_code == 422
    assert "línea 1" in bad.json()["detail"]


def test_api_ajustes_sin_exponer_claves(client):
    r = client.put("/api/settings", json={"tmdb_api_key": "secreto-123", "scan_pause_ms": 5})
    assert r.status_code == 200
    body = client.get("/api/settings").json()
    assert body["tmdb_api_key"] == {"set": True}
    assert body["scan_pause_ms"] == 5
    assert "secreto-123" not in client.get("/api/settings").text
    assert client.put("/api/settings", json={"nada": 1}).status_code == 422
    assert client.put("/api/settings", json={"scan_pause_ms": -1}).status_code == 422


# ---------------------------------------------------------------- estrés


@pytest.mark.stress
def test_escaneo_de_200k_sin_bloqueos(svc, tmp_path):
    import threading

    n = int(os.environ.get("NASSORT_STRESS_SCAN_FILES", "200000"))
    root_dir = tmp_path / "grande"
    for d in range(n // 500):
        sub = root_dir / f"serie {d:04d}"
        sub.mkdir(parents=True)
        for i in range(500):
            (sub / f"ep {i:04d}.mkv").touch()
    root = svc.roots.register(str(root_dir), "source")
    stop = threading.Event()
    errors = []
    reads = []

    def reader():
        while not stop.is_set():
            t0 = time.perf_counter()
            try:
                svc.explorer.tree(root["id"], "")
            except Exception as e:
                errors.append(e)
            reads.append((time.perf_counter() - t0) * 1000)

    threads = [threading.Thread(target=reader) for _ in range(4)]
    for t in threads:
        t.start()
    stats = scan_tree(root_dir, Ingest(svc.db, root["id"], "mount"))
    stop.set()
    for t in threads:
        t.join()
    assert not errors
    assert stats.added == n
    # Mismo límite que test_stress_db: 250 ms en local, con margen en los runners del CI.
    txn_ms = svc.db.library.writer.metrics()["txn_ms_max"]
    limit = float(os.environ.get("NASSORT_STRESS_TXN_MS", "250"))
    assert txn_ms < limit, f"transacción de {txn_ms} ms"
    reads.sort()
    print(f"\nlecturas={len(reads)} p99={reads[int(len(reads) * 0.99)]:.1f}ms")

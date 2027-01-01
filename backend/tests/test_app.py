import json
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from nassort.app import create_app
from nassort.config import Mode, Settings
from nassort.jobs import Category
from nassort.roots import ST_RDONLY


def _settings(tmp_path, **kw) -> Settings:
    source = tmp_path / "media"
    dest = tmp_path / "dest"
    source.mkdir(exist_ok=True)
    dest.mkdir(exist_ok=True)
    base = {
        "mode": Mode.READONLY,
        "config_dir": tmp_path / "config",
        "default_source": source,
        "default_dest": dest,
        "proc_mounts": tmp_path / "no-mounts",
    }
    base.update(kw)
    return Settings(**base)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(_settings(tmp_path))) as c:
        yield c


def _listing(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_health_y_raiz(client):
    t0 = time.perf_counter()
    assert client.get("/health").json() == {"status": "ok"}
    assert time.perf_counter() - t0 < 0.2
    r = client.get("/")
    assert r.status_code == 200
    assert "nas-sort" in r.text


def test_sirve_el_frontend_compilado(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>interfaz nas-sort</html>")
    with TestClient(create_app(_settings(tmp_path, frontend_dir=dist))) as c:
        assert "interfaz nas-sort" in c.get("/").text
        assert c.get("/health").status_code == 200


def test_status_por_defecto_solo_lectura(client, tmp_path):
    body = client.get("/api/status").json()
    assert body["mode"] == "readonly"
    assert body["can_apply"] is False
    kinds = {r["kind"]: r for r in body["roots"]}
    assert set(kinds) == {"source", "dest"}
    for r in body["roots"]:
        assert {"path", "kind", "writable", "dev", "exists"} <= set(r)


def test_status_con_origen_ro(tmp_path):
    settings = _settings(tmp_path, mode=Mode.WRITE)
    source = settings.default_source
    (source / "x.mkv").write_bytes(b"x")
    before = _listing(source)
    with TestClient(create_app(settings)) as c:

        def fake_statvfs(p):
            return SimpleNamespace(f_flag=ST_RDONLY if p == str(source) else 0)

        c.app.state.status.probe = {"statvfs": fake_statvfs}
        body = c.get("/api/status").json()
    src = next(r for r in body["roots"] if r["kind"] == "source")
    dst = next(r for r in body["roots"] if r["kind"] == "dest")
    assert src["writable"] is False
    assert dst["writable"] is True
    assert body["can_apply"] is True
    assert _listing(source) == before


def test_ejecutar_en_solo_lectura_responde_409_sin_tocar_nada(client, tmp_path):
    before = _listing(tmp_path / "media"), _listing(tmp_path / "dest")
    r = client.post("/api/plans/1/execute")
    assert r.status_code == 409
    assert (_listing(tmp_path / "media"), _listing(tmp_path / "dest")) == before


def test_origen_escribible_bloquea_aplicar(tmp_path):
    with TestClient(create_app(_settings(tmp_path, mode=Mode.WRITE))) as c:
        c.app.state.status.probe = {"statvfs": lambda p: SimpleNamespace(f_flag=0)}
        body = c.get("/api/status").json()
        assert body["can_apply"] is False
        assert any("Origen montado con escritura" in w for w in body["warnings"])
        assert c.post("/api/plans/1/execute").status_code == 409


def test_valor_de_modo_desconocido_avisa(tmp_path):
    s = Settings.from_env(
        {
            "NASSORT_MODE": "rw",
            "NASSORT_CONFIG_DIR": str(tmp_path / "config"),
            "NASSORT_SOURCE": "",
            "NASSORT_DEST": "",
        }
    )
    with TestClient(create_app(s)) as c:
        body = c.get("/api/status").json()
    assert body["mode"] == "readonly"
    assert any("solo lectura" in w for w in body["warnings"])


def test_varios_workers_no_arranca(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    with (
        pytest.raises(RuntimeError, match="un worker"),
        TestClient(create_app(_settings(tmp_path))),
    ):
        pass


def test_sse_y_api_de_trabajos(client):
    jobs = client.app.state.jobs
    jobs.register("demo", Category.READ, lambda ctx: ctx.progress(0.5, "mitad"))
    submitted = []

    def submit_when_subscribed():
        for _ in range(500):
            if jobs.bus.subscriber_count:
                break
            time.sleep(0.01)
        submitted.append(jobs.submit("demo"))

    t = threading.Thread(target=submit_when_subscribed)
    t.start()
    r = client.get("/api/events?limit=4")
    t.join()
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert [e["status"] for e in events] == ["queued", "running", "running", "done"]
    assert events[2]["message"] == "mitad"
    job_id = submitted[0]
    jobs.wait(job_id)
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "done"
    assert client.get("/api/jobs").json()[0]["id"] == job_id
    assert client.get("/api/jobs/999").status_code == 404
    assert client.delete(f"/api/jobs/{job_id}").status_code == 409


def test_diagnostico(client):
    body = client.get("/api/diagnostics").json()
    assert set(body["db"]) == {"library", "cache", "journal"}
    assert "txn_ms_p99" in body["db"]["library"]

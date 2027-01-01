"""Identificación y mapeo de extremo a extremo sobre árboles sintéticos y proveedores falsos."""

import json

import pytest
from fastapi.testclient import TestClient

from devtools.synth import load_yaml, materialize, walk_tree
from nassort.app import create_app
from nassort.config import Mode, Settings
from nassort.db import Database
from nassort.jobs import JobManager
from nassort.services import Author
from nassort.services.container import build_services
from nassort.services.ingest import Ingest
from nassort.services.scan import scan_tree
from tests import fakes
from tests.conftest import TREES


def _config(tmp_path):
    return Settings(
        mode=Mode.READONLY,
        config_dir=tmp_path / "config",
        default_source=None,
        default_dest=None,
        proc_mounts=tmp_path / "no-mounts",
    )


@pytest.fixture
def net():
    return fakes.transports()


@pytest.fixture
def svc(tmp_path, net):
    db = Database.open(tmp_path / "config")
    jobs = JobManager(db)
    services = build_services(
        _config(tmp_path), db, jobs, transport_factory=fakes.factory(net), sleep=lambda _s: None
    )
    yield services
    jobs.shutdown()
    services.identify.close()
    db.close()


def _load(svc, tmp_path, tree: dict | str = "dragon-ball"):
    base = tmp_path / "media"
    files = load_yaml(TREES / f"{tree}.yaml") if isinstance(tree, str) else list(walk_tree(tree))
    materialize(files, base)
    root = svc.roots.register(str(base), "source")
    scan_tree(base, Ingest(svc.db, root["id"], "mount"))
    svc.groups.analyze_root(root["id"])
    return root, base


def _run(svc, kind, params):
    job = svc.jobs.submit(kind, params)
    svc.jobs.wait(job, timeout=60)
    row = svc.jobs.get(job)
    assert row["status"] == "done", row["error"]
    return row


def _group(svc, label, variant):
    items = svc.groups.list(limit=200)["items"]
    return next(g for g in items if g["label"] == label and g["variant_label"] == variant)


def test_sin_claves_falla_con_mensaje(svc, tmp_path):
    root, _ = _load(svc, tmp_path)
    job = svc.jobs.submit("identify", {"root_id": root["id"]})
    svc.jobs.wait(job)
    row = svc.jobs.get(job)
    assert row["status"] == "failed" and "Ajustes" in row["error"]


def test_identifica_variantes_y_mapea(svc, tmp_path, net):
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, _ = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})

    z_hd = _group(svc, "Dragon Ball Z", "HD")
    z_sd = _group(svc, "Dragon Ball Z", "SD")
    for g in (z_hd, z_sd):  # una sola identificación para las dos variantes
        assert g["identification"]["provider_id"] == "1001"
        assert g["identification"]["source"] == "auto"
        assert g["identification"]["title"] == "Bola de Drac Z"  # idioma principal: ca-ES
    dbz_searches = [
        r
        for r in net["tmdb"].calls
        if r.url.path == "/3/search/tv" and r.url.params["query"] == "Dragon Ball Z"
    ]
    assert len(dbz_searches) == 1  # fmt: skip
    assert _group(svc, "dragonball", "HD")["identification"]["provider_id"] == "1000"
    assert _group(svc, "Dragon Ball Kai", "2009 · 1080p")["identification"]["provider_id"] == (
        "1002"
    )

    m = svc.identify.matrix(z_hd["id"])
    assert [c["variant_label"] for c in m["columns"]] == ["HD", "SD"]
    rows = {(r["season"], r["episode"]): r for r in m["rows"]}
    hd, sd = str(z_hd["id"]), str(z_sd["id"])
    # Absoluto 41 = S02E02: falta en HD y está en SD.
    assert rows[(2, 2)]["cells"][hd]["state"] == "missing"
    assert rows[(2, 2)]["cells"][sd]["state"] == "present"
    assert rows[(4, 46)]["cells"][sd]["state"] == "present"
    assert m["summary"][hd]["present"] == 119 and m["summary"][sd]["present"] == 153
    assert rows[(2, 3)]["title"] == "El retorn de Goku"
    assert m["unmapped"] == []
    # Los especiales van al final.
    assert m["rows"][-1]["season"] == 0


def test_catalan_solo_por_titulos_alternativos(svc, tmp_path):
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY, "metadata_languages": "en-US"})
    _load(svc, tmp_path, {"Bola de Drac Z": {"Bola de Drac Z {001..003}.mkv": 1}})
    _run(svc, "identify", {})
    g = _group(svc, "Bola de Drac Z", "")
    assert g["identification"]["provider_id"] == "1001"


def test_empate_crea_propuesta_y_aceptarla(svc, tmp_path):
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    _load(svc, tmp_path, {"The Office": {"The Office S01E0{1..3}.mkv": 1}})
    _run(svc, "identify", {})
    g = _group(svc, "The Office", "")
    assert g["identification"] is None and g["status"] == "review"
    props = svc.proposals.list()["items"]
    assert len(props) == 1
    cands = props[0]["payload"]["candidates"]
    assert {c["provider_id"] for c in cands} == {"2001", "2002"}

    _run(svc, "identify", {"force": True})  # no duplica la propuesta
    assert len(svc.proposals.list()["items"]) == 1

    choice = next(i for i, c in enumerate(cands) if c["provider_id"] == "2002")
    res = svc.proposals.accept(props[0]["id"], choice)
    svc.jobs.wait(res["job_id"])
    after = svc.groups.get(g["id"])
    assert after["identification"]["provider_id"] == "2002"
    assert after["identification"]["author"] == "user"
    assert after["status"] == "new"
    assert svc.proposals.get(props[0]["id"])["status"] == "accepted"
    m = svc.identify.matrix(g["id"])
    assert m["summary"][str(g["id"])]["present"] == 3

    # Reidentificar no pisa la decisión del usuario.
    _run(svc, "identify", {"force": True})
    assert svc.groups.get(g["id"])["identification"]["provider_id"] == "2002"
    assert svc.proposals.list()["items"] == []


def test_manual_orden_y_mapeo_manual(svc, tmp_path):
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    _load(svc, tmp_path)
    z_sd = _group(svc, "Dragon Ball Z", "SD")
    orderings = svc.identify.orderings("tmdb", "1001")
    assert [o["ordering"] for o in orderings] == ["aired", f"group:{fakes.EPISODE_GROUP}"]

    res = svc.identify.set_manual(
        z_sd["id"], provider="tmdb", provider_id="1001", ordering=orderings[1]["ordering"]
    )
    assert _group(svc, "Dragon Ball Z", "HD")["id"] in res["group_ids"]
    svc.jobs.wait(res["job_id"])
    m = svc.identify.matrix(z_sd["id"])
    assert len(m["rows"]) == 153 and {r["season"] for r in m["rows"]} == {1}

    f = next(f for f in svc.groups.get(z_sd["id"])["files"] if f["absolute"] == 10)
    svc.identify.set_mapping(f["id"], 1, 99, None, Author.USER)
    # Cambiar el orden recalcula los automáticos pero respeta el manual.
    res = svc.identify.set_manual(z_sd["id"], provider="tmdb", provider_id="1001", ordering="aired")
    svc.jobs.wait(res["job_id"])
    m = svc.identify.matrix(z_sd["id"])
    assert m["mappings"][str(f["id"])]["method"] == "manual"
    # S01E99 no existe en el orden de emisión: se conserva y se lista como huérfano.
    assert f["id"] in m["orphans"][z_sd["id"]]
    svc.identify.clear_mapping(f["id"])
    m = svc.identify.matrix(z_sd["id"])
    assert m["mappings"][str(f["id"])]["method"] == "absolute"


def test_pista_de_jellyfin(svc, tmp_path, net):
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    _load(svc, tmp_path)
    items = svc.identify.jellyfin_prepare({"Items": fakes.jellyfin_items("/media")})
    svc.identify.store_jellyfin(items, "import")
    _run(svc, "identify", {})
    # Jellyfin decía Doraemon para «dragonball HD»: no se le hace caso.
    assert _group(svc, "dragonball", "HD")["identification"]["provider_id"] == "1000"
    # Y confirma Dragon Ball Z por la ruta de un episodio.
    z = _group(svc, "Dragon Ball Z", "SD")["identification"]
    assert (z["provider_id"], z["source"]) == ("1001", "jellyfin")


def test_sincronizar_jellyfin_solo_lee(svc, net):
    svc.settings.update({"jellyfin_url": "http://jellyfin.local:8096",
                         "jellyfin_api_key": fakes.JELLYFIN_TOKEN})  # fmt: skip
    _run(svc, "jellyfin_sync", {})
    status = svc.identify.jellyfin_status()
    assert status["configured"]
    assert {r["type"]: r["n"] for r in status["counts"]} == {"Series": 2, "Episode": 1, "Movie": 1}
    assert {r.method for r in net["jellyfin"].calls} == {"GET"}
    assert {r.url.path for r in net["jellyfin"].calls} == {"/Items"}


# ---------------------------------------------------------------- API


@pytest.fixture
def client(tmp_path, net):
    app = create_app(_config(tmp_path), transport_factory=fakes.factory(net))
    with TestClient(app) as c:
        yield c


def test_api_busqueda_identificacion_y_jellyfin(client, tmp_path):
    assert client.post("/api/identify", json={}).status_code == 422  # sin claves
    assert client.put("/api/settings", json={"tmdb_api_key": fakes.TMDB_KEY}).status_code == 200
    settings = client.get("/api/settings").json()
    assert settings["tmdb_api_key"] == {"set": True}
    assert fakes.TMDB_KEY not in json.dumps(settings)

    found = client.get("/api/metadata/search", params={"q": "Dragon Ball Z"}).json()
    assert found[0]["provider_id"] == "1001" and found[0]["score"] == 100

    r = client.post("/api/jellyfin/import", content=b'{"nada": 1}')
    assert r.status_code == 422
    body = json.dumps({"Items": fakes.jellyfin_items()}).encode()
    r = client.post("/api/jellyfin/import", content=body)
    assert r.status_code == 202 and r.json()["items"] == 4 and r.json()["with_path"] == 3

    base = tmp_path / "media"
    materialize(list(walk_tree({"Akira (1988)": {"Akira (1988).mkv": 1}})), base)
    root = client.post("/api/roots", json={"path": str(base), "kind": "source"}).json()
    job = client.post("/api/scans", json={"root_id": root["id"]}).json()["job_id"]
    svc = client.app.state.services
    svc.jobs.wait(job)
    # Escaneo → análisis → identificación encadenados.
    for kind in ("analyze", "identify"):
        for _ in range(200):
            js = [j for j in svc.jobs.list(limit=500) if j["kind"] == kind]
            if js:
                svc.jobs.wait(js[-1]["id"], timeout=60)
                break
            import time

            time.sleep(0.05)
    groups = client.get("/api/groups", params={"media_type": "movie"}).json()["items"]
    assert groups[0]["identification"]["provider_id"] == "7001"
    gid = groups[0]["id"]
    assert client.get(f"/api/groups/{gid}/matrix").status_code == 200

    r = client.put(f"/api/groups/{gid}/identification",
                   json={"provider": "tmdb", "provider_id": "../etc"})  # fmt: skip
    assert r.status_code == 422
    assert client.delete(f"/api/groups/{gid}/identification").status_code == 204
    assert client.get(f"/api/groups/{gid}/matrix").status_code == 409
    assert client.get("/api/proposals").json()["items"] == []

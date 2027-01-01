"""Servidor MCP (spec `mcp-server`): token, protocolo, herramientas de lectura y propuestas.

La IA nunca aplica nada: las propuestas quedan pendientes y solo el usuario las acepta.
Árbol sintético en `tmp_path` y red falsa.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from nassort.app import create_app
from nassort.mcp.tools import TOOLS
from tests import fakes
from tests.conftest import snapshot
from tests.test_identify import _config, _group, _load, _run, net  # noqa: F401

TOKEN = "token-de-prueba-0123456789"
READ_TOOLS = {
    "get_status", "list_roots", "list_series", "get_series", "get_episode_matrix",
    "get_versions", "list_unassigned_files", "search_metadata", "list_proposals", "list_plans",
    "get_plan", "get_plan_ops", "list_runs", "get_run_ops", "get_link_health",
}  # fmt: skip
PROPOSE_TOOLS = {"propose_identification", "propose_mapping", "propose_group_change", "draft_plan"}


@pytest.fixture
def client(tmp_path, net):  # noqa: F811
    app = create_app(_config(tmp_path), transport_factory=fakes.factory(net))
    with TestClient(app) as c:
        yield c


def _auth(token: str = TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def rpc(c, method, params=None, *, msg_id=1, headers=None):
    body = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        body["params"] = params
    r = c.post("/mcp", json=body, headers=_auth() if headers is None else headers)
    assert r.status_code == 200, r.text
    return r.json()


def call(c, name, **args):
    out = rpc(c, "tools/call", {"name": name, "arguments": args})["result"]
    text = out["content"][0]["text"]
    if out["isError"]:
        return {"error": text}
    return json.loads(text)


def _ready(c, tmp_path):
    svc = c.app.state.services
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY, "mcp_token": TOKEN})
    root, base = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    return svc, root, base


# ------------------------------------------------------------------ transporte y token


def test_apagado_sin_token_y_token_obligatorio(client):
    msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    r = client.post("/mcp", json=msg, headers=_auth())
    assert r.status_code == 403 and "apagado" in r.json()["detail"]

    client.app.state.services.settings.update({"mcp_token": TOKEN})
    assert client.post("/mcp", json=msg).status_code == 401
    r = client.post("/mcp", json=msg, headers=_auth("otro"))
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    bad_origin = {**_auth(), "Origin": "http://evil.example"}
    assert client.post("/mcp", json=msg, headers=bad_origin).status_code == 403

    init = rpc(client, "initialize", {"protocolVersion": "2025-03-26"})["result"]
    assert init["protocolVersion"] == "2025-03-26"
    assert init["serverInfo"]["name"] == "nas-sort" and "tools" in init["capabilities"]
    assert (
        rpc(client, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"]
        == "2025-06-18"
    )
    assert rpc(client, "ping")["result"] == {}

    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert client.post("/mcp", json=note, headers=_auth()).status_code == 202
    assert client.get("/mcp", headers=_auth()).status_code == 405
    assert client.get("/mcp").status_code == 401
    r = client.post("/mcp", content=b"{no", headers=_auth())
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700
    assert client.post("/mcp", json=[msg], headers=_auth()).status_code == 400
    assert rpc(client, "resources/list")["error"]["code"] == -32601


def test_el_token_nunca_sale_por_la_api(client):
    svc = client.app.state.services
    svc.settings.update({"mcp_token": TOKEN})
    assert TOKEN not in client.get("/api/settings").text
    assert TOKEN not in json.dumps(call(client, "get_status"))


# ------------------------------------------------------------------ lista cerrada


def test_lista_cerrada_sin_herramientas_de_escritura(client):
    client.app.state.services.settings.update({"mcp_token": TOKEN})
    tools = rpc(client, "tools/list")["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == READ_TOOLS | PROPOSE_TOOLS
    banned = ("apply", "execute", "undo", "repair", "delete", "setting", "mode", "write", "scan")
    assert not [n for n in names if any(b in n for b in banned)]
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
        assert t["annotations"]["destructiveHint"] is False
        assert t["annotations"]["readOnlyHint"] == (t["name"] in READ_TOOLS)
    assert len(TOOLS) == len(names)


def test_errores_de_herramienta(client):
    client.app.state.services.settings.update({"mcp_token": TOKEN})
    out = rpc(client, "tools/call", {"name": "apply_plan", "arguments": {}})
    assert out["error"]["code"] == -32602
    assert "no admitidos" in call(client, "list_series", nope=1)["error"]
    assert "entero" in call(client, "get_series", group_id="x")["error"]
    assert "no encontrado" in call(client, "get_series", group_id=999_999)["error"]
    assert "Falta" in call(client, "get_series")["error"]


# ------------------------------------------------------------------ lectura


def test_herramientas_de_lectura(client, tmp_path):
    svc, root, base = _ready(client, tmp_path)
    before = snapshot(base)

    status = call(client, "get_status")
    assert status["mode"] == "readonly"
    assert [r["id"] for r in call(client, "list_roots")["items"]] == [root["id"]]

    page = call(client, "list_series", query="Dragon Ball Z", limit=5)
    assert page["items"] and all("Dragon Ball Z" in g["label"] for g in page["items"])
    gid = _group(svc, "Dragon Ball Z", "HD")["id"]
    series = call(client, "get_series", group_id=gid)
    assert series["files"] and series["identification"]["provider"] == "tmdb"
    matrix = call(client, "get_episode_matrix", group_id=gid)
    assert matrix["rows"]
    assert "error" in call(client, "get_versions", group_id=999_999)
    assert isinstance(call(client, "list_unassigned_files")["items"], list)

    found = call(client, "search_metadata", query="Dragon Ball")
    assert found["items"] and found["items"][0]["provider"] == "tmdb"
    assert "provider" in call(client, "search_metadata", query="x", provider="imdb")["error"]

    for name in ("list_proposals", "list_plans", "list_runs", "get_link_health"):
        assert "error" not in call(client, name), name

    # Ninguna respuesta lleva claves.
    dump = json.dumps([status, series, matrix, found])
    assert fakes.TMDB_KEY not in dump and TOKEN not in dump
    assert snapshot(base) == before


# ------------------------------------------------------------------ propuestas


def _mapping(svc, file_id):
    row = svc.db.library.readers.read(
        lambda c: c.execute(
            "SELECT season, episode, author FROM mappings WHERE file_id = ?", (file_id,)
        ).fetchone()
    )
    return dict(row) if row else None


def test_propuesta_de_episodio_pendiente_hasta_aceptar(client, tmp_path):
    svc, _root, base = _ready(client, tmp_path)
    before = snapshot(base)
    gid = _group(svc, "Dragon Ball Z", "HD")["id"]
    fid = next(f["id"] for f in svc.groups.get(gid)["files"] if f["role"] == "video")
    old = _mapping(svc, fid)

    p = call(client, "propose_mapping", file_id=fid, season=7, episode=99, reason="Título")
    assert p["status"] == "pending" and p["author"] == "ai" and p["kind"] == "mapping"
    assert p["payload"]["group_id"] == gid and p["payload"]["reason"] == "Título"
    assert _mapping(svc, fid) == old  # nada cambia hasta que el usuario acepta
    assert "entero" in call(client, "propose_mapping", file_id=fid, season=-1, episode=1)["error"]

    listed = call(client, "list_proposals", kind="mapping")["items"]
    assert [x["id"] for x in listed] == [p["id"]]

    r = client.post(f"/api/proposals/{p['id']}/accept", json={})
    assert r.status_code == 200, r.text
    assert r.json()["proposal"]["status"] == "accepted"
    assert _mapping(svc, fid) == {"season": 7, "episode": 99, "author": "user"}
    assert client.post(f"/api/proposals/{p['id']}/accept", json={}).status_code == 409
    assert snapshot(base) == before


def test_propuesta_de_grupo_y_rechazo(client, tmp_path):
    svc, _root, _base = _ready(client, tmp_path)
    gid = _group(svc, "Dragon Ball Z", "HD")["id"]
    label = svc.groups.get(gid)["label"]

    assert "Indica" in call(client, "propose_group_change", group_id=gid)["error"]
    assert "no encontrados" in call(client, "propose_group_change", group_id=gid,
                                    merge_into=999_999)["error"]  # fmt: skip
    p = call(client, "propose_group_change", group_id=gid, label="Bola de Drac Z",
             reason="Nombre catalán")  # fmt: skip
    assert p["payload"]["changes"] == {"label": "Bola de Drac Z"}
    assert svc.groups.get(gid)["label"] == label

    r = client.post(f"/api/proposals/{p['id']}/accept", json={}).json()
    assert r["group"]["label"] == "Bola de Drac Z" and r["group"]["author"] == "user"

    q = call(client, "propose_group_change", group_id=gid, status="ignored")
    assert client.post(f"/api/proposals/{q['id']}/reject").json()["status"] == "rejected"
    assert svc.groups.get(gid)["status"] != "ignored"


def test_propuesta_de_identificacion(client, tmp_path):
    svc, _root, _base = _ready(client, tmp_path)
    gid = _group(svc, "Dragon Ball Z", "HD")["id"]
    ident = svc.identify.identification(gid)
    svc.identify.clear(gid)

    bad = call(client, "propose_identification", group_ids=[gid], provider="imdb", provider_id="1")
    assert "tmdb" in bad["error"]
    pid = ident["provider_id"]
    p = call(client, "propose_identification", group_ids=[gid], provider="tmdb",
             provider_id=pid, title="Dragon Ball Z", reason="Coincide")  # fmt: skip
    assert p["author"] == "ai" and p["payload"]["candidates"][0]["score"] is None
    assert svc.identify.identification(gid) is None

    r = client.post(f"/api/proposals/{p['id']}/accept", json={"choice": 0})
    assert r.status_code == 200, r.text
    now = svc.identify.identification(gid)
    assert now["provider_id"] == ident["provider_id"] and now["author"] == "user"


def test_plan_borrador_solo_en_bd(client, tmp_path):
    svc, _root, base = _ready(client, tmp_path)
    dest = tmp_path / "dest"
    dest.mkdir()
    svc.roots.register(str(dest), "dest")
    before = snapshot(base)
    gid = _group(svc, "Dragon Ball Z", "HD")["id"]

    plan = call(client, "draft_plan", group_ids=[gid])
    assert plan["author"] == "ai" and "usuario" in plan["note"]
    detail = call(client, "get_plan", plan_id=plan["id"])
    assert detail["folders"]
    ops = call(client, "get_plan_ops", plan_id=plan["id"], limit=5)
    assert len(ops["items"]) == 5
    assert "layout" in call(client, "draft_plan", group_ids=[gid], layout="raro")["error"].lower()

    assert list(dest.iterdir()) == []  # nada en disco
    assert snapshot(base) == before

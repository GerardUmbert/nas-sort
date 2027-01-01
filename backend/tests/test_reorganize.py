"""Reorganizar los originales (spec `source-reorganization`, D-047..D-049).

Siempre sobre un árbol sintético en `tmp_path`: el "origen" es una carpeta temporal.
"""

from __future__ import annotations

import errno
import os
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nassort.app import create_app
from nassort.config import Mode
from nassort.db import Database
from nassort.db.journal import OpRecord
from nassort.fsguard.guard import read_link
from nassort.jobs import JobManager
from nassort.services.container import build_services
from nassort.services.errors import InvalidInputError
from nassort.services.execution import PreflightError
from tests import fakes
from tests.test_execution import _ready
from tests.test_identify import _config, _group, net  # noqa: F401


@pytest.fixture
def rsvc(tmp_path, net):  # noqa: F811
    db = Database.open(tmp_path / "config")
    jobs = JobManager(db)
    config = replace(_config(tmp_path), mode=Mode.REORGANIZE)
    services = build_services(
        config, db, jobs, transport_factory=fakes.factory(net), sleep=lambda _s: None
    )
    yield services
    jobs.shutdown()
    services.identify.close()
    db.close()


def _files(root: Path) -> dict[str, tuple[int, bytes]]:
    """Ficheros de un árbol: ruta relativa → (inode, contenido). Las carpetas no cuentan."""
    out = {}
    for p in root.rglob("*"):
        if p.is_file() and not p.is_symlink():
            out[p.relative_to(root).as_posix()] = (os.lstat(p).st_ino, p.read_bytes())
    return out


def _wait_ok(svc, job_id):
    svc.jobs.wait(job_id, timeout=120)
    job = svc.jobs.get(job_id)
    assert job["status"] == "done", job
    return job


def _linked(svc, tmp_path):
    """Librería de enlaces aplicada para una serie; devuelve (plan, raíz, origen, destino)."""
    plan, root, base, dest = _ready(svc, tmp_path)
    res = svc.execution.execute(plan["id"], plan["stats"]["ops"])
    _wait_ok(svc, res["job_id"])
    return plan, root, base, dest


def _links(dest: Path) -> dict[str, str]:
    return {
        p.relative_to(dest).as_posix(): os.path.normpath(read_link(p))
        for p in dest.rglob("*")
        if p.is_symlink()
    }


def _reorganize(svc, plan):
    pf = svc.reorganize.preflight(plan["id"])
    assert pf["ok"], pf["checks"]
    res = svc.reorganize.execute(plan["id"], pf["renames"])
    svc.jobs.wait(res["job_id"], timeout=120)
    return svc.jobs.get(res["job_id"]), svc.execution.list_runs(1)[0]


def test_reorganiza_como_los_enlaces_y_se_deshace(rsvc, tmp_path):
    _plan, root, base, dest = _linked(rsvc, tmp_path)
    before_files = _files(base)
    before_links = _links(dest)
    gid = _group(rsvc, "dragonball", "SD")["id"]
    matrix = rsvc.identify.matrix(gid)

    plan = rsvc.reorganize.draft(root_id=root["id"], subdir="Organizado")
    s = plan["stats"]
    assert plan["status"] == "ready" and s["conflicts"] == 0
    assert s["renames"] > 0 and s["relinks"] == len(before_links)
    assert s["relinks"] <= s["renames"]  # también se mueven los subtítulos copiados

    with pytest.raises(InvalidInputError):
        rsvc.reorganize.execute(plan["id"], 1)
    job, run = _reorganize(rsvc, plan)
    assert job["status"] == "done", job
    assert run["kind"] == "reorganize" and run["status"] == "done"

    # Cada original está donde dice su enlace, con el mismo inode y contenido.
    org = base / "Organizado"
    after_files = _files(base)
    assert sorted(v for v in after_files.values()) == sorted(before_files.values())
    links = _links(dest)
    assert set(links) == set(before_links)
    for rel, target in links.items():
        assert os.path.normcase(target) == os.path.normcase(os.path.normpath(org / rel))
        assert (dest / rel).read_bytes() == Path(target).read_bytes()
    # Lo que no tenía enlace sigue donde estaba; las carpetas vaciadas desaparecen.
    moved = {k for k in before_files if k not in after_files}
    assert moved and all(not (base / k).exists() for k in moved)

    # La BD sigue a los ficheros: mismos ids, rutas nuevas, episodios intactos.
    assert rsvc.identify.matrix(gid) == matrix
    rows = rsvc.db.library.readers.read(
        lambda c: c.execute(
            "SELECT relpath FROM files WHERE root_id = ? AND gone = 0", (root["id"],)
        ).fetchall()
    )
    assert {r["relpath"] for r in rows} == set(after_files)
    rsvc.links.run_check(_Ctx())
    assert rsvc.links.summary()["counts"]["broken"] == 0

    # El plan ya aplicado no se puede repetir.
    assert not rsvc.reorganize.preflight(plan["id"])["ok"]

    # Deshacer: todo vuelve a su sitio.
    pv = rsvc.execution.undo_preview(run["id"])
    assert pv["back"] == s["renames"] and pv["remove"] == pv["back"]
    with pytest.raises(InvalidInputError):
        rsvc.execution.undo(run["id"], confirm=0)
    res = rsvc.execution.undo(run["id"], confirm=pv["back"])
    _wait_ok(rsvc, res["job_id"])
    assert _files(base) == before_files
    assert _links(dest) == before_links
    assert not org.exists()
    rows = rsvc.db.library.readers.read(
        lambda c: c.execute(
            "SELECT relpath FROM files WHERE root_id = ? AND gone = 0", (root["id"],)
        ).fetchall()
    )
    assert {r["relpath"] for r in rows} == set(before_files)
    assert rsvc.identify.matrix(gid) == matrix


class _Ctx:
    """Contexto mínimo para llamar a un trabajo de lectura sin el gestor."""

    params: dict = {}  # noqa: RUF012
    progress_value = 0.0

    def progress(self, *_a):
        pass

    def checkpoint(self):
        pass


def test_solo_en_modo_reorganize(tmp_path, net):  # noqa: F811
    from tests.test_execution import _ro_probe

    db = Database.open(tmp_path / "config")
    jobs = JobManager(db)
    svc = build_services(replace(_config(tmp_path), mode=Mode.WRITE), db, jobs,
                         transport_factory=fakes.factory(net), sleep=lambda _s: None)  # fmt: skip
    try:
        (tmp_path / "media").mkdir()
        svc.roots.probe = _ro_probe(tmp_path / "media")
        _plan, root, base, _dest = _linked(svc, tmp_path)
        before = _files(base)
        plan = svc.reorganize.draft(root_id=root["id"])
        pf = svc.reorganize.preflight(plan["id"])
        assert not pf["ok"] and not next(c for c in pf["checks"] if c["id"] == "mode")["ok"]
        with pytest.raises(PreflightError):
            svc.reorganize.execute(plan["id"], plan["stats"]["renames"])
        assert _files(base) == before
    finally:
        jobs.shutdown()
        svc.identify.close()
        db.close()


def test_conflicto_si_el_destino_esta_ocupado(rsvc, tmp_path):
    _plan, root, base, dest = _linked(rsvc, tmp_path)
    rel = next(iter(_links(dest)))
    taken = base / "Organizado" / rel
    taken.parent.mkdir(parents=True)
    taken.write_bytes(b"otra cosa")
    plan = rsvc.reorganize.draft(root_id=root["id"])
    assert plan["status"] == "blocked" and plan["stats"]["conflicts"] == 1
    bad = rsvc.reorganize.ops(plan["id"], conflicts_only=True)["items"]
    assert len(bad) == 1 and "ocupada" in bad[0]["conflict"]
    assert not rsvc.reorganize.preflight(plan["id"])["ok"]
    assert taken.read_bytes() == b"otra cosa"


def test_una_sola_carpeta(rsvc, tmp_path):
    plan, root, _base, dest = _ready(rsvc, tmp_path, full=True)
    _wait_ok(rsvc, rsvc.execution.execute(plan["id"], plan["stats"]["ops"])["job_id"])
    links = _links(dest)
    folder = "/".join(next(iter(links)).split("/")[:2])  # Series/<serie>
    inside = [k for k in links if k.startswith(folder + "/")]
    plan = rsvc.reorganize.draft(root_id=root["id"], subdir="", prefix=folder)
    assert plan["stats"]["relinks"] == len(inside) < len(links)


def test_otro_disco_para_sin_copiar(rsvc, tmp_path, monkeypatch):
    from nassort.fsguard import guard as guard_mod

    _plan, root, base, dest = _linked(rsvc, tmp_path)
    before, links = _files(base), _links(dest)
    plan = rsvc.reorganize.draft(root_id=root["id"])

    def cross(*_a, **_k):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(guard_mod.os, "rename", cross)
    job, run = _reorganize(rsvc, plan)
    assert job["status"] == "failed" and "disco" in job["error"]
    assert run["status"] == "failed"
    assert _files(base) == before and _links(dest) == links


def test_original_cambiado_falla_y_sigue(rsvc, tmp_path):
    _plan, root, base, _dest = _linked(rsvc, tmp_path)
    plan = rsvc.reorganize.draft(root_id=root["id"])
    first = next(o for o in rsvc.reorganize.ops(plan["id"], op="rename")["items"])
    with open(first["src"], "ab") as fh:
        fh.write(b"cambio")
    _job, run = _reorganize(rsvc, plan)
    assert run["status"] == "partial" and run["counts"]["failed"] >= 1
    assert Path(first["src"]).exists() and not Path(first["dst"]).exists()
    ops = rsvc.execution.run_ops(run["id"], state="failed")["items"]
    assert any("ha cambiado" in (o["error"] or "") for o in ops)
    assert (base / "Organizado").exists()


def test_recupera_un_movimiento_pendiente(rsvc, tmp_path):
    _plan, root, base, _dest = _linked(rsvc, tmp_path)
    plan = rsvc.reorganize.draft(root_id=root["id"])
    o = next(x for x in rsvc.reorganize.ops(plan["id"], op="rename")["items"])
    journal = rsvc.db.journal
    run_id = journal.start_run(
        mode="apply", kind="reorganize", plan_id=plan["id"], plan_hash=plan["hash"],
        author="user", dest_root=str(base),
    )  # fmt: skip
    journal.record(OpRecord(run_id, 1, "rename_source", o["dst"], src_path=o["src"],
                            size=o["size"], mtime_ns=o["mtime_ns"]))  # fmt: skip
    # La caída llegó después del rename: el disco ya lo refleja.
    Path(o["dst"]).parent.mkdir(parents=True, exist_ok=True)
    os.rename(o["src"], o["dst"])
    rec = rsvc.execution.recover()
    assert rec["done"] == 1 and rec["runs"] == 1
    state = rsvc.execution.run_ops(run_id)["items"][0]["state"]
    assert state == "done"
    rel = os.path.relpath(o["dst"], base).replace(os.sep, "/")
    row = rsvc.db.library.readers.read(
        lambda c: c.execute("SELECT relpath FROM files WHERE id = ?", (o["file_id"],)).fetchone()
    )
    assert row["relpath"] == rel


def test_api_reorganizar(tmp_path, net):  # noqa: F811
    app = create_app(replace(_config(tmp_path), mode=Mode.REORGANIZE),
                     transport_factory=fakes.factory(net))  # fmt: skip
    with TestClient(app) as c:
        svc = c.app.state.services
        _plan, root, base, _dest = _linked(svc, tmp_path)
        before = _files(base)
        assert c.get("/api/status").json()["can_reorganize"] is True
        r = c.post("/api/reorganize/plans", json={"root_id": root["id"], "subdir": "../x"})
        assert r.status_code == 422
        r = c.post("/api/reorganize/plans", json={"root_id": root["id"]})
        assert r.status_code == 201, r.text
        plan = r.json()
        pid = plan["id"]
        assert c.get("/api/reorganize/plans").json()[0]["id"] == pid
        page = c.get(f"/api/reorganize/plans/{pid}/ops", params={"op": "rename", "limit": 2})
        assert len(page.json()["items"]) == 2
        pf = c.post(f"/api/reorganize/plans/{pid}/preflight").json()
        assert pf["ok"] and pf["renames"] == plan["stats"]["renames"]
        assert (
            c.post(f"/api/reorganize/plans/{pid}/execute", json={"confirm": 0}).status_code == 422
        )
        r = c.post(f"/api/reorganize/plans/{pid}/execute", json={"confirm": pf["renames"]})
        assert r.status_code == 202
        _wait_ok(svc, r.json()["job_id"])
        run = c.get("/api/runs").json()[0]
        assert run["kind"] == "reorganize"
        pv = c.post(f"/api/runs/{run['id']}/undo/preview", json={}).json()
        r = c.post(f"/api/runs/{run['id']}/undo", json={"confirm": pv["remove"]})
        assert r.status_code == 202, r.text
        _wait_ok(svc, r.json()["job_id"])
        assert _files(base) == before


def test_agente_reorganiza_por_mcp(tmp_path, net):  # noqa: F811
    from tests.test_mcp import TOKEN, call

    app = create_app(replace(_config(tmp_path), mode=Mode.REORGANIZE),
                     transport_factory=fakes.factory(net))  # fmt: skip
    with TestClient(app) as c:
        svc = c.app.state.services
        _plan, root, base, _dest = _linked(svc, tmp_path)
        svc.settings.update({"mcp_token": TOKEN})
        before = _files(base)

        # Calcular y mirar el plan no necesita permisos; moverlo, sí.
        plan = call(c, "draft_reorganization", root_id=root["id"])
        assert plan["author"] == "ai" and plan["stats"]["renames"] > 0
        page = call(c, "get_reorganization_ops", plan_id=plan["id"], op="rename", limit=1)
        assert len(page["items"]) == 1
        pf = call(c, "reorganization_preflight", plan_id=plan["id"])
        assert pf["ok"]
        out = call(c, "apply_reorganization", plan_id=plan["id"], confirm=pf["renames"])
        assert "mover los ficheros originales" in out["error"]
        assert _files(base) == before

        svc.settings.update({"mcp_allow_reorganize": True})
        res = call(c, "apply_reorganization", plan_id=plan["id"], confirm=pf["renames"])
        job = _wait_ok(svc, res["job_id"])
        assert job["author"] == "ai"
        run = svc.execution.list_runs(1)[0]
        assert run["kind"] == "reorganize" and run["author"] == "ai"
        assert _files(base) != before

        # Deshacer una reorganización pide también su permiso, y se deshace entera.
        svc.settings.update({"mcp_allow_apply": True, "mcp_allow_reorganize": False})
        pv = call(c, "undo_preview", run_id=run["id"])
        out = call(c, "undo_run", run_id=run["id"], confirm=pv["remove"])
        assert "reorganización" in out["error"]
        svc.settings.update({"mcp_allow_reorganize": True})
        assert "entera" in call(c, "undo_run", run_id=run["id"], prefix="x", confirm=1)["error"]
        _wait_ok(svc, call(c, "undo_run", run_id=run["id"], confirm=pv["remove"])["job_id"])
        assert _files(base) == before

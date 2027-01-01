"""Aplicar, deshacer, recuperar y reparar (specs `link-execution` y `link-health`).

Todo ocurre en `tmp_path`. El origen sintético es escribible en disco: el sondeo de escritura
(`roots.probe`) simula que está montado en solo lectura, como en Unraid.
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
from nassort.jobs import JobManager
from nassort.services.container import build_services
from nassort.services.errors import InvalidInputError
from nassort.services.execution import PROBE_PREFIX, PreflightError
from nassort.services.ingest import Ingest
from nassort.services.scan import scan_tree
from tests import fakes
from tests.conftest import snapshot
from tests.test_identify import _config, _group, _load, _run, net, svc  # noqa: F401


def _ro_probe(media: Path):
    media = media.resolve()

    def access(path, mode):
        p = Path(path).resolve()
        if p == media or p.is_relative_to(media):
            return False  # origen "montado en solo lectura"
        return os.access(path, mode)

    return {"access": access}


@pytest.fixture
def wsvc(tmp_path, net):  # noqa: F811
    db = Database.open(tmp_path / "config")
    jobs = JobManager(db)
    config = replace(_config(tmp_path), mode=Mode.WRITE)
    services = build_services(
        config, db, jobs, transport_factory=fakes.factory(net), sleep=lambda _s: None
    )
    (tmp_path / "media").mkdir()
    services.roots.probe = _ro_probe(tmp_path / "media")
    yield services
    jobs.shutdown()
    services.identify.close()
    db.close()


def _ready(svc, tmp_path, *, full: bool = False):  # noqa: F811
    """Plan listo para aplicar. Por defecto, una sola serie (el fsync del journal es lento)."""
    dest = tmp_path / "dest"
    dest.mkdir()
    svc.roots.register(str(dest), "dest")
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, base = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    if full:
        plan = svc.plans.create(root_id=root["id"])
    else:
        plan = svc.plans.create(group_ids=[_group(svc, "dragonball", "SD")["id"]])
    assert plan["status"] == "ready"
    return plan, root, base, dest


def _all_plan_ops(svc, plan_id):  # noqa: F811
    ops, after = [], 0
    while True:
        page = svc.plans.ops(plan_id, after_seq=after, limit=2000)
        ops += page["items"]
        if page["next_after"] is None:
            return ops
        after = page["next_after"]


def _apply(svc, plan):  # noqa: F811
    res = svc.execution.execute(plan["id"], plan["stats"]["ops"])
    svc.jobs.wait(res["job_id"], timeout=120)
    return svc.jobs.get(res["job_id"]), svc.execution.list_runs()[0]


def _entries(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


# ---------------------------------------------------------------- preflight


def test_preflight_en_modo_lectura(svc, tmp_path):  # noqa: F811
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, _ = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    plan = svc.plans.create(root_id=root["id"])
    pf = svc.execution.preflight(plan["id"])
    failed = {c["id"] for c in pf["checks"] if not c["ok"] and c["level"] == "error"}
    assert not pf["ok"] and {"mode", "dest"} <= failed
    with pytest.raises(PreflightError):
        svc.execution.execute(plan["id"], pf["ops"])


def test_origen_escribible_bloquea(wsvc, tmp_path):
    plan, *_ = _ready(wsvc, tmp_path)
    wsvc.roots.probe = {"access": os.access}  # el origen se ve escribible
    pf = wsvc.execution.preflight(plan["id"])
    bad = next(c for c in pf["checks"] if c["id"] == "sources")
    assert not pf["ok"] and not bad["ok"] and "solo lectura" in bad["message"]


def test_plan_de_inventario_no_se_aplica(wsvc, tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    wsvc.roots.register(str(dest), "dest")
    wsvc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, _base = _load(wsvc, tmp_path)
    _run(wsvc, "identify", {"root_id": root["id"]})
    # Simula que los originales ya no están montados: la raíz pasa a ser de inventario.
    wsvc.db.library.writer.run(
        lambda c: c.execute(
            "UPDATE roots SET origin = 'inventory', path = '/mnt/user/media' WHERE id = ?",
            (root["id"],),
        )
    )
    plan = wsvc.plans.create(root_id=root["id"])
    pf = wsvc.execution.preflight(plan["id"])
    targets = next(c for c in pf["checks"] if c["id"] == "targets")
    assert not pf["ok"] and not targets["ok"]


# ---------------------------------------------------------------- aplicar y deshacer


def test_aplicar_verificar_repetir_y_deshacer(wsvc, tmp_path):
    plan, _root, base, dest = _ready(wsvc, tmp_path, full=True)
    before = snapshot(base)
    n = plan["stats"]["ops"]

    with pytest.raises(InvalidInputError):
        wsvc.execution.execute(plan["id"], n - 1)
    assert _entries(dest) == []

    job, run = _apply(wsvc, plan)
    assert job["status"] == "done", job["error"]
    assert run["status"] == "done" and run["mode"] == "apply"
    assert run["counts"].get("failed", 0) == 0 and run["counts"].get("pending", 0) == 0

    # Cada operación del plan está en disco tal cual.
    ops = _all_plan_ops(wsvc, plan["id"])
    assert len(ops) == n
    for o in ops:
        p = dest / o["dst_relpath"]
        if o["op"] == "mkdir":
            assert p.is_dir() and not p.is_symlink()
        elif o["op"] == "symlink":
            assert p.is_symlink()
            assert os.path.normpath(os.readlink(p)).removeprefix("\\\\?\\") == os.path.normpath(
                o["payload"]["target"]
            )
            assert p.exists()
        elif o["op"] == "write_nfo":
            assert p.read_text(encoding="utf-8") == o["payload"]["content"]
        else:
            assert p.read_bytes() == Path(o["payload"]["source"]).read_bytes()
    assert len(_entries(dest)) == n
    assert not any(e.startswith(PROBE_PREFIX) for e in os.listdir(dest))
    assert snapshot(base) == before  # originales intactos: listado, stat y contenido

    # Repetir no cambia nada.
    job2, run2 = _apply(wsvc, plan)
    assert job2["status"] == "done"
    assert run2["counts"]["skipped"] == n and run2["counts"].get("failed", 0) == 0

    # Deshacer la primera ejecución deja el destino vacío.
    preview = wsvc.execution.undo_preview(run["id"])
    assert preview["remove"] == n and preview["keep"] == 0
    with pytest.raises(InvalidInputError):
        wsvc.execution.undo(run["id"], confirm=n + 1)
    res = wsvc.execution.undo(run["id"], confirm=n)
    wsvc.jobs.wait(res["job_id"], timeout=120)
    assert wsvc.jobs.get(res["job_id"])["status"] == "done"
    assert _entries(dest) == []
    assert snapshot(base) == before
    undo_run = wsvc.execution.list_runs()[0]
    assert undo_run["mode"] == "undo" and undo_run["source_run_id"] == run["id"]
    assert wsvc.execution.get_run(run["id"])["counts"]["undone"] >= n


def test_fichero_ajeno_original_cambiado_y_enlace_sustituido(wsvc, tmp_path):
    plan, _root, _base, dest = _ready(wsvc, tmp_path)
    links = [o for o in _all_plan_ops(wsvc, plan["id"]) if o["op"] == "symlink"]
    foreign = dest / links[0]["dst_relpath"]
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(b"del usuario")
    changed = Path(links[5]["payload"]["target"])
    with changed.open("ab") as fh:
        fh.write(b"+")

    job, run = _apply(wsvc, plan)
    assert job["status"] == "done" and run["status"] == "partial"
    failed = wsvc.execution.run_ops(run["id"], state="failed", limit=50)["items"]
    reasons = {Path(f["dst_path"]).name: f["error"] for f in failed}
    assert len(failed) == 2
    assert "ha cambiado" in reasons[Path(links[5]["dst_relpath"]).name]
    assert "ocupada" in reasons[foreign.name]
    assert foreign.read_bytes() == b"del usuario"

    # El usuario cambia un enlace nuestro por un fichero suyo: deshacer lo conserva.
    swapped = dest / links[10]["dst_relpath"]
    swapped.unlink()
    swapped.write_bytes(b"mio")
    preview = wsvc.execution.undo_preview(run["id"])
    kept = {Path(k["path"]).name: k["reason"] for k in preview["kept"]}
    assert swapped.name in kept and "enlace" in kept[swapped.name]
    res = wsvc.execution.undo(run["id"], confirm=preview["remove"])
    wsvc.jobs.wait(res["job_id"], timeout=120)
    assert swapped.read_bytes() == b"mio" and foreign.read_bytes() == b"del usuario"
    left = [e for e in _entries(dest) if (dest / e).is_file() and not (dest / e).is_symlink()]
    assert sorted(left) == sorted([links[0]["dst_relpath"], links[10]["dst_relpath"]])
    assert not any((dest / e).is_symlink() for e in _entries(dest))


def test_sin_espacio_detiene_y_se_puede_deshacer(wsvc, tmp_path, monkeypatch):
    plan, _root, _base, dest = _ready(wsvc, tmp_path)
    real = os.symlink
    calls = {"n": 0}

    def full(src, dst, *a, **kw):
        calls["n"] += 1
        if calls["n"] > 12:
            raise OSError(errno.ENOSPC, "No space left on device", str(dst))
        return real(src, dst, *a, **kw)

    monkeypatch.setattr(os, "symlink", full)
    job, run = _apply(wsvc, plan)
    monkeypatch.setattr(os, "symlink", real)
    assert job["status"] == "failed" and "espacio" in job["error"]
    assert run["status"] == "failed"
    assert run["counts"]["failed"] == 1 and run["counts"]["done"] > 10
    preview = wsvc.execution.undo_preview(run["id"])
    res = wsvc.execution.undo(run["id"], confirm=preview["remove"])
    wsvc.jobs.wait(res["job_id"], timeout=120)
    assert _entries(dest) == []


def test_permiso_denegado_falla_solo_esa_operacion(wsvc, tmp_path, monkeypatch):
    plan, *_ = _ready(wsvc, tmp_path)
    real = os.symlink
    victim = {"done": False}

    def deny_one(src, dst, *a, **kw):
        if not victim["done"] and not Path(dst).name.startswith(PROBE_PREFIX):
            victim["done"] = True
            raise PermissionError(errno.EACCES, "Permission denied", str(dst))
        return real(src, dst, *a, **kw)

    monkeypatch.setattr(os, "symlink", deny_one)
    job, run = _apply(wsvc, plan)
    assert job["status"] == "done" and run["status"] == "partial"
    failed = wsvc.execution.run_ops(run["id"], state="failed")["items"]
    assert len(failed) == 1 and "Permission denied" in failed[0]["error"]


def test_cancelar_a_mitad_no_deja_pendientes(wsvc, tmp_path):
    plan, _root, _base, dest = _ready(wsvc, tmp_path)
    wsvc.settings.update({"apply_pause_ms": 1})
    pauses = {"n": 0}

    def sleep(_s):
        pauses["n"] += 1
        if pauses["n"] == 5:
            job = max((j for j in wsvc.jobs.list(limit=500) if j["kind"] == "apply"),
                      key=lambda j: j["id"])  # fmt: skip
            wsvc.jobs.cancel(job["id"])

    wsvc.execution.sleep = sleep
    job, run = _apply(wsvc, plan)
    assert job["status"] == "cancelled" and run["status"] == "cancelled"
    counts = run["counts"]
    assert "pending" not in counts and counts["done"] == 5 + 1  # 5 del plan + quitar la prueba
    assert counts["skipped"] == plan["stats"]["ops"] - 5
    preview = wsvc.execution.undo_preview(run["id"])
    res = wsvc.execution.undo(run["id"], confirm=preview["remove"])
    wsvc.jobs.wait(res["job_id"], timeout=60)
    assert _entries(dest) == []


# ---------------------------------------------------------------- recuperación


def test_recuperacion_de_pendientes(wsvc, tmp_path):
    _plan, _root, base, dest = _ready(wsvc, tmp_path)
    target = next(p for p in base.rglob("*.mkv"))
    j = wsvc.db.journal
    rid = j.start_run(mode="apply", plan_id=None, plan_hash=None, author="user",
                      dest_root=str(dest))  # fmt: skip
    made = dest / "hecho.mkv"
    os.symlink(target, made)  # la caída llegó después de crear el enlace
    j.record(OpRecord(rid, 1, "symlink", str(made), src_path=str(target), link_target=str(target)))
    j.record(OpRecord(rid, 2, "symlink", str(dest / "nunca.mkv"), link_target=str(target)))
    (dest / "Carpeta").mkdir()
    j.record(OpRecord(rid, 3, "mkdir", str(dest / "Carpeta")))

    rec = wsvc.execution.recover()
    assert rec == {"done": 1, "skipped": 1, "failed": 1, "runs": 1}
    run = wsvc.execution.get_run(rid)
    assert run["status"] == "interrupted"
    assert run["counts"] == {"done": 1, "failed": 1, "skipped": 1}
    # Nada se repite: el enlace que faltaba sigue sin existir.
    assert not (dest / "nunca.mkv").exists()
    # Deshacer solo quita lo que sabemos nuestro; la carpeta sin atribuir se queda.
    preview = wsvc.execution.undo_preview(rid)
    assert preview["remove"] == 1
    res = wsvc.execution.undo(rid, confirm=1)
    wsvc.jobs.wait(res["job_id"], timeout=60)
    assert _entries(dest) == ["Carpeta"]


# ---------------------------------------------------------------- salud de enlaces


def test_original_movido_se_detecta_y_se_repara(wsvc, tmp_path):
    plan, root, base, _dest = _ready(wsvc, tmp_path)
    _job, run = _apply(wsvc, plan)
    assert run["status"] == "done"
    links = [o for o in _all_plan_ops(wsvc, plan["id"]) if o["op"] == "symlink"]
    moved_from = Path(links[3]["payload"]["target"])
    moved_to = base / "movidos" / moved_from.name
    moved_to.parent.mkdir()
    moved_from.rename(moved_to)  # el usuario mueve un original fuera de nas-sort
    scan_tree(base, Ingest(wsvc.db, root["id"], "mount"))

    _run(wsvc, "link_check", {})
    summary = wsvc.links.summary()["counts"]
    assert summary["broken"] == 1 and summary["ok"] == len(links) - 1
    assert "1 roto(s)" in " ".join(wsvc.status.status()["warnings"])  # aviso en la cabecera
    broken = wsvc.links.list(state="broken")["items"][0]
    assert os.path.normpath(broken["candidate_path"]) == os.path.normpath(str(moved_to))

    res = wsvc.links.repair([{"run_id": broken["run_id"], "seq": broken["seq"]}])
    wsvc.jobs.wait(res["job_id"], timeout=60)
    assert wsvc.jobs.get(res["job_id"])["status"] == "done"
    link = Path(broken["dst_path"])
    assert link.is_symlink() and link.exists()
    assert os.path.normpath(os.readlink(link)).removeprefix("\\\\?\\") == os.path.normpath(
        str(moved_to)
    )
    _run(wsvc, "link_check", {})
    assert wsvc.links.summary()["counts"]["broken"] == 0
    assert not any("roto" in w for w in wsvc.status.status()["warnings"])

    # La reparación es una ejecución más y se puede deshacer.
    repair_run = wsvc.execution.list_runs()[0]
    assert repair_run["note"] == "Reparación de enlaces"
    preview = wsvc.execution.undo_preview(repair_run["id"])
    assert preview["remove"] == 1
    res = wsvc.execution.undo(repair_run["id"], confirm=1)
    wsvc.jobs.wait(res["job_id"], timeout=60)
    assert not os.path.lexists(link)


@pytest.mark.skipif(
    os.name == "nt", reason="En Windows os.scandir no da el inodo; el contenedor es Linux"
)
def test_original_renombrado_con_otro_nombre_se_encuentra_por_inodo(wsvc, tmp_path):
    plan, root, base, _dest = _ready(wsvc, tmp_path)
    _job, run = _apply(wsvc, plan)
    assert run["status"] == "done"
    links = [o for o in _all_plan_ops(wsvc, plan["id"]) if o["op"] == "symlink"]
    old = Path(links[2]["payload"]["target"])
    new = base / "English" / f"Dragon Ball - renamed in English{old.suffix}"
    new.parent.mkdir()
    old.rename(new)  # mismo disco: el inodo se conserva, el nombre no se parece en nada
    scan_tree(base, Ingest(wsvc.db, root["id"], "mount"))

    _run(wsvc, "link_check", {})
    broken = wsvc.links.list(state="broken")["items"]
    assert len(broken) == 1
    assert os.path.normpath(broken[0]["candidate_path"]) == os.path.normpath(str(new))
    assert "1 roto(s)" in " ".join(wsvc.status.status()["warnings"])

    res = wsvc.links.repair([{"run_id": broken[0]["run_id"], "seq": broken[0]["seq"]}])
    wsvc.jobs.wait(res["job_id"], timeout=60)
    link = Path(broken[0]["dst_path"])
    assert link.name == Path(links[2]["dst_relpath"]).name  # el enlace conserva su nombre
    assert link.exists()
    _run(wsvc, "link_check", {})
    assert not any("roto" in w for w in wsvc.status.status()["warnings"])


# ---------------------------------------------------------------- API


def test_api_ejecucion(tmp_path, net):  # noqa: F811
    config = replace(_config(tmp_path), mode=Mode.WRITE)
    app = create_app(config, transport_factory=fakes.factory(net))
    with TestClient(app) as c:
        svc = c.app.state.services
        (tmp_path / "media").mkdir()
        svc.roots.probe = _ro_probe(tmp_path / "media")
        plan, _root, _base, dest = _ready(svc, tmp_path)
        pid, n = plan["id"], plan["stats"]["ops"]
        pf = c.post(f"/api/plans/{pid}/preflight").json()
        assert pf["ok"] and pf["ops"] == n
        assert c.post(f"/api/plans/{pid}/execute").status_code == 422
        assert c.post(f"/api/plans/{pid}/execute", json={"confirm": 1}).status_code == 422
        r = c.post(f"/api/plans/{pid}/execute", json={"confirm": n})
        assert r.status_code == 202
        svc.jobs.wait(r.json()["job_id"], timeout=120)
        runs = c.get("/api/runs").json()
        rid = runs[0]["id"]
        assert runs[0]["status"] == "done"
        assert c.get(f"/api/runs/{rid}").json()["counts"]["done"] > 0
        page = c.get(f"/api/runs/{rid}/ops", params={"limit": 5}).json()
        assert len(page["items"]) == 5 and page["next_after"] == 5
        assert c.get("/api/runs/999").status_code == 404
        pv = c.post(f"/api/runs/{rid}/undo/preview", json={}).json()
        assert pv["remove"] == n
        folder = next(o["dst_relpath"] for o in _all_plan_ops(svc, pid) if o["op"] == "mkdir"
                      and o["dst_relpath"].count("/") == 1)  # fmt: skip
        part = c.post(f"/api/runs/{rid}/undo/preview", json={"prefix": folder}).json()
        assert 0 < part["remove"] < n
        r = c.post("/api/links/check")
        assert r.status_code == 202
        svc.jobs.wait(r.json()["job_id"], timeout=60)
        links = c.get("/api/links", params={"state": "ok", "limit": 3}).json()
        assert len(links["items"]) == 3 and links["counts"]["ok"] > 3
        r = c.post(f"/api/runs/{rid}/undo", json={"prefix": folder, "confirm": part["remove"]})
        assert r.status_code == 202
        svc.jobs.wait(r.json()["job_id"], timeout=60)
        assert not (dest / folder).exists()
        assert (dest / "Series").is_dir()  # lo que queda fuera de la carpeta sigue

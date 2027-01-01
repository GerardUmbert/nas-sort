"""Plan de organización (spec `organization-plan`)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nassort.app import create_app
from nassort.services.planner import (
    NAME_MAX,
    PlanFile,
    PlanGroup,
    build_plan,
    fit,
    sanitize,
)
from tests import fakes
from tests.test_identify import _config, _group, _load, _run, net, svc  # noqa: F401


def _f(fid, rel, kind="video", s=None, e=None, conf=1.0, end=None, size=100):
    return PlanFile(fid, rel, f"/mnt/user/media/{rel}", size, 1_700_000_000_000_000_000 + fid,
                    kind, s, e, end, conf)  # fmt: skip


def _g(gid, variant, files, *, title="Dragon Ball Z", media="series", pid="1001", year=1989):
    return PlanGroup(gid, "Dragon Ball Z", variant, media, "tmdb", pid, title, year,
                     f"DBZ/{variant}" if variant else "DBZ", files)  # fmt: skip


# ---------------------------------------------------------------- nombres


def test_saneado():
    assert sanitize("Star Trek: Voyager") == "Star Trek Voyager"
    assert sanitize('a<b>c"d/e\\f|g?h*i\x01.') == "a b c d e f g h i"
    assert sanitize(" .. ") == "_"


def test_limite_de_bytes_con_acentos():
    title = "Càpítol " * 60
    name, cut = fit(title, " S01E01.mkv")
    assert cut and len(name.encode()) <= NAME_MAX and name.endswith(" S01E01.mkv")
    name.encode().decode("utf-8")  # no corta un carácter por la mitad


# ---------------------------------------------------------------- layout


def test_extras_en_su_carpeta_con_subtitulos():
    g = _g(1, "", [
        _f(10, "DBZ/Season 01/Bola S01E01.mkv", s=1, e=1),
        _f(11, "DBZ/Extras/[DB]Bola_-_NCOP01_.mkv", "extra"),
        _f(12, "DBZ/Extras/[DB]Bola_-_NCOP01_.en.ass", "subtitle"),
        _f(13, "DBZ/Extras/Bola: la pel·lícula.mkv", "extra"),
    ])  # fmt: skip
    plan = build_plan([g])
    dsts = {o.dst: o for o in plan.ops}
    base = "Series/Dragon Ball Z (1989) [tmdbid-1001]"
    link = dsts[f"{base}/extras/[DB]Bola_-_NCOP01_.mkv"]
    assert link.op == "symlink" and link.payload["target"].endswith("NCOP01_.mkv")
    assert dsts[f"{base}/extras/[DB]Bola_-_NCOP01_.en.ass"].op == "copy_small_file"
    assert f"{base}/extras/Bola la pel·lícula.mkv" in dsts  # nombre saneado
    assert dsts[f"{base}/extras"].op == "mkdir"
    assert not [d for d in dsts if "/Season 00" in d]
    assert plan.stats["extras"] == 2 and "subtitles_unmatched" not in plan.stats
    assert not plan.blocked


def test_dos_variantes_subtitulos_caratulas_y_nfo():
    hd = _g(1, "HD", [
        _f(10, "DBZ/HD/Bola 001 [HD].mkv", s=1, e=1),
        _f(11, "DBZ/HD/Bola 001 [HD].ca.srt", "subtitle"),
        _f(12, "DBZ/HD/folder.jpg", "image"),
        _f(13, "DBZ/HD/captura.jpg", "image"),
        _f(14, "DBZ/HD/Bola 002-003 [HD].mkv", s=1, e=2, end=3),
        _f(15, "DBZ/HD/Bola 004 [HD].mkv", s=1, e=4, conf=0.6),
        _f(16, "DBZ/HD/Bola extra.mkv"),
    ])  # fmt: skip
    sd = _g(2, "SD", [_f(20, "DBZ/SD/Bola 001.avi", s=1, e=1)])
    plan = build_plan([sd, hd])
    dsts = {o.dst: o for o in plan.ops}
    base = "Series/Dragon Ball Z (1989) [tmdbid-1001]"
    assert f"{base} - HD/Season 01/Dragon Ball Z S01E01.mkv" in dsts
    assert f"{base} - SD/Season 01/Dragon Ball Z S01E01.avi" in dsts
    assert f"{base} - HD/Season 01/Dragon Ball Z S01E02-E03.mkv" in dsts
    sub = dsts[f"{base} - HD/Season 01/Dragon Ball Z S01E01.ca.srt"]
    assert sub.op == "copy_small_file" and sub.payload["source"].endswith(".ca.srt")
    assert dsts[f"{base} - HD/poster.jpg"].op == "copy_small_file"
    nfo = dsts[f"{base} - HD/tvshow.nfo"].payload["content"]
    assert "<title>Dragon Ball Z [HD]</title>" in nfo
    assert '<uniqueid type="tmdb" default="true">1001</uniqueid>' in nfo
    link = dsts[f"{base} - HD/Season 01/Dragon Ball Z S01E01.mkv"]
    assert link.op == "symlink"
    assert link.payload["target"] == "/mnt/user/media/DBZ/HD/Bola 001 [HD].mkv"
    assert plan.stats["skipped_low"] == 1 and plan.stats["skipped_unmapped"] == 1
    assert plan.stats["images_skipped"] == 1
    assert not plan.blocked
    # Las carpetas van antes que su contenido.
    seen: set[str] = set()
    for o in plan.ops:
        parent = o.dst.rsplit("/", 1)[0] if "/" in o.dst else ""
        assert not parent or parent in seen, o.dst
        if o.op == "mkdir":
            seen.add(o.dst)


def test_una_variante_sin_sufijo_y_pelicula():
    serie = _g(1, "HD", [_f(1, "DBZ/HD/1.mkv", s=1, e=1)])
    peli = _g(2, "1080p", [_f(2, "Akira/Akira.mkv")], title="Akira", media="movie", pid="7001",
              year=1988)  # fmt: skip
    peli2 = _g(3, "DVD", [_f(3, "Akira DVD/Akira.avi")], title="Akira", media="movie",
               pid="7001", year=1988)  # fmt: skip
    dsts = {o.dst for o in build_plan([serie, peli, peli2]).ops}
    assert "Series/Dragon Ball Z (1989) [tmdbid-1001]/Season 01/Dragon Ball Z S01E01.mkv" in dsts
    assert "Movies/Akira (1988) [tmdbid-7001]/Akira (1988) - 1080p.mkv" in dsts
    assert "Movies/Akira (1988) [tmdbid-7001]/Akira (1988) - DVD.avi" in dsts
    assert "Movies/Akira (1988) [tmdbid-7001]/movie.nfo" in dsts


def test_duplicado_bloquea_y_determinismo():
    g = _g(1, "", [_f(1, "DBZ/a.mkv", s=1, e=1), _f(2, "DBZ/b.mkv", s=1, e=1)])
    plan = build_plan([g])
    assert plan.blocked
    assert sum(1 for o in plan.ops if o.conflict) == 2
    again = build_plan([_g(1, "", [_f(2, "DBZ/b.mkv", s=1, e=1), _f(1, "DBZ/a.mkv", s=1, e=1)])])
    assert again.hash == plan.hash
    ok = build_plan([_g(1, "", [_f(1, "DBZ/a.mkv", s=1, e=1)])])
    assert ok.hash != plan.hash and not ok.blocked


def test_ruta_demasiado_larga_es_conflicto():
    g = _g(1, "", [_f(1, "DBZ/a.mkv", s=1, e=1)])
    plan = build_plan([g], dest_root="/" + "x" * 4090)
    assert plan.blocked and all(o.conflict for o in plan.ops)


# ---------------------------------------------------------------- de extremo a extremo


def _planned(svc, tmp_path):  # noqa: F811
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, base = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    return root, base


def test_plan_de_la_libreria(svc, tmp_path):  # noqa: F811
    root, base = _planned(svc, tmp_path)
    before = sorted((p.relative_to(base).as_posix(), p.stat().st_mtime_ns) for p in base.rglob("*"))
    job = _run(svc, "plan", {"root_id": root["id"]})
    plan = svc.plans.list()[0]
    assert plan["status"] == "ready" and job["message"].startswith(f"Plan {plan['id']}")
    assert plan["warnings"]  # sin raíz de destino: rutas relativas
    s = plan["stats"]
    assert s["symlinks"] == 119 + 153 + 5 + 5 + 10 + 15
    assert s["series"] == 3
    folders = {f["path"] for f in svc.plans.folders(plan["id"])}
    assert "Series/Bola de Drac Z (1989) [tmdbid-1001] - HD" in folders
    assert "Series/Bola de Drac (1986) [tmdbid-1000] - HD" in folders
    subs = svc.plans.ops(plan["id"], op="copy_small_file")["items"]
    dsts = {o["dst_relpath"] for o in subs}
    assert ("Series/Bola de Drac Z (1989) [tmdbid-1001] - HD/Season 01/"
            "Bola de Drac Z S01E01.ca.srt") in dsts  # fmt: skip
    # Mismo estado → mismo hash.
    _run(svc, "plan", {"root_id": root["id"]})
    assert svc.plans.list()[0]["hash"] == plan["hash"]
    # Generar un plan no toca el origen ni crea un destino.
    after = sorted((p.relative_to(base).as_posix(), p.stat().st_mtime_ns) for p in base.rglob("*"))
    assert before == after
    assert not (tmp_path / "dest").exists()

    # Paginación y filtro por carpeta.
    page = svc.plans.ops(plan["id"], limit=10)
    assert len(page["items"]) == 10 and page["next_after"] == 10
    pref = "Series/Bola de Drac (1986) [tmdbid-1000] - SD"
    only = svc.plans.ops(plan["id"], prefix=pref, limit=2000)["items"]
    assert all(o["dst_relpath"].startswith(pref) for o in only) and len(only) > 15


def test_plan_de_una_sola_serie_para_el_piloto(svc, tmp_path):  # noqa: F811
    _planned(svc, tmp_path)
    hd = _group(svc, "dragonball", "HD")
    plan = svc.plans.create(group_ids=[hd["id"]])
    assert plan["stats"]["symlinks"] == 10
    # Con una sola variante en el plan, la carpeta no lleva sufijo.
    assert {f["path"] for f in svc.plans.folders(plan["id"])} == {
        "Series/Bola de Drac (1986) [tmdbid-1000]"
    }


def test_exportar(svc, tmp_path):  # noqa: F811
    root, _base = _planned(svc, tmp_path)
    plan = svc.plans.create(root_id=root["id"])
    csv_body, mime, _ = svc.plans.export(plan["id"], "csv")
    assert mime == "text/csv" and csv_body.count("\n") == plan["stats"]["ops"] + 1
    data = json.loads(svc.plans.export(plan["id"], "json")[0])
    assert len(data["ops"]) == plan["stats"]["ops"]
    sh, _, _ = svc.plans.export(plan["id"], "sh")
    assert "set -C" in sh and "ln -s -f" not in sh and "rm " not in sh and "mv " not in sh
    assert sh.count("\nln -s ") == plan["stats"]["symlinks"]


@pytest.mark.skipif(os.name == "nt" or not shutil.which("sh"), reason="necesita sh y symlinks")
def test_script_sh_equivalente(svc, tmp_path):  # noqa: F811
    root, _base = _planned(svc, tmp_path)
    plan = svc.plans.create(root_id=root["id"])
    sh, _, _ = svc.plans.export(plan["id"], "sh")
    script = tmp_path / "plan.sh"
    script.write_text(sh, encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    env = {**os.environ, "DEST": str(dest)}
    subprocess.run(["sh", str(script)], check=True, env=env)
    ops = svc.plans.ops(plan["id"], limit=2000)["items"]
    while len(ops) < plan["stats"]["ops"]:
        ops += svc.plans.ops(plan["id"], after_seq=ops[-1]["seq"], limit=2000)["items"]
    for o in ops:
        p = dest / o["dst_relpath"]
        if o["op"] == "mkdir":
            assert p.is_dir() and not p.is_symlink()
        elif o["op"] == "symlink":
            assert p.is_symlink() and os.readlink(p) == o["payload"]["target"]
        elif o["op"] == "write_nfo":
            assert p.read_text(encoding="utf-8") == o["payload"]["content"]
        else:
            assert p.read_bytes() == Path(o["payload"]["source"]).read_bytes()
    n = sum(1 for _ in dest.rglob("*"))
    assert n == len(ops)
    # Volver a ejecutarlo falla en vez de sobrescribir.
    assert subprocess.run(["sh", str(script)], env=env, capture_output=True).returncode != 0


def test_api_planes(tmp_path, net):  # noqa: F811
    app = create_app(_config(tmp_path), transport_factory=fakes.factory(net))
    with TestClient(app) as c:
        svc = c.app.state.services
        assert c.post("/api/plans", json={}).status_code == 202  # falla en el trabajo: sin series
        root, _ = _planned(svc, tmp_path)
        r = c.post("/api/plans", json={"root_id": root["id"]})
        svc.jobs.wait(r.json()["job_id"], timeout=60)
        plans = c.get("/api/plans").json()
        pid = plans[0]["id"]
        assert c.get(f"/api/plans/{pid}").json()["status"] == "ready"
        assert c.get(f"/api/plans/{pid}/ops", params={"limit": 5}).json()["next_after"] == 5
        assert c.get(f"/api/plans/{pid}/folders").status_code == 200
        r = c.get(f"/api/plans/{pid}/export", params={"fmt": "sh"})
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        assert c.get(f"/api/plans/{pid}/export", params={"fmt": "exe"}).status_code == 422
        assert c.get("/api/plans/999").status_code == 404
        # Aplicar sigue sin estar disponible en modo solo lectura.
        assert c.post(f"/api/plans/{pid}/execute").status_code == 409

"""Calidad con ffprobe y layout `versions` (specs `media-quality` y `organization-plan`).

`ffprobe` es falso: devuelve JSON grabado según la ruta. Nunca se analizan ficheros reales.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from nassort.services.mediainfo import parse_ffprobe, quality_label, run_ffprobe
from nassort.services.planner import PlanFile, PlanGroup, build_plan
from tests import fakes
from tests.conftest import snapshot
from tests.test_execution import _all_plan_ops, _apply, _entries, wsvc  # noqa: F401
from tests.test_identify import _group, _load, _run, net, svc  # noqa: F401


def _probe_json(width, height, codec, bitrate, langs):
    streams = [{"codec_type": "video", "codec_name": codec, "width": width, "height": height}]
    streams += [{"codec_type": "audio", "codec_name": "aac", "channels": 2,
                 "tags": {"language": lang}} for lang in langs]  # fmt: skip
    streams.append({"codec_type": "video", "codec_name": "mjpeg", "width": 300, "height": 300,
                    "disposition": {"attached_pic": 1}})  # fmt: skip
    return {"streams": streams, "format": {"duration": "1420.5", "bit_rate": str(bitrate)}}


class FakeProbe:
    def __init__(self):
        self.calls: list[str] = []

    def __call__(self, path: str):
        self.calls.append(path)
        if "HD" in path:
            return _probe_json(1920, 1080, "hevc", 4_000_000, ["cat", "jpn"])
        return _probe_json(640, 480, "h264", 1_000_000, ["cat"])


def _identified(svc, tmp_path):  # noqa: F811
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, base = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    svc.media.runner = FakeProbe()
    return root, base


# ---------------------------------------------------------------- puro


def test_parseo_y_etiquetas():
    info = parse_ffprobe(_probe_json(1920, 800, "hevc", 3_000_000, ["cat", "jpn"]))
    assert info["width"] == 1920 and info["height"] == 800 and info["vcodec"] == "hevc"
    assert info["bitrate"] == 3_000_000 and info["duration"] == pytest.approx(1420.5)
    assert [a["lang"] for a in info["audio"]] == ["cat", "jpn"]
    assert quality_label(1920, 800) == "1080p"  # panorámico
    assert quality_label(3840, 1600) == "2160p"
    assert quality_label(1280, 720) == "720p"
    assert quality_label(720, 576) == "576p"
    assert quality_label(640, 480) == "480p"
    assert quality_label(320, 240) == "240p"
    assert quality_label(None, None) is None


def _pf(fid, rel, kind="video", s=1, e=1):
    return PlanFile(fid, rel, f"/mnt/user/media/{rel}", 100, 1, kind, s, e, None, 1.0)


def test_versiones_sin_colisiones():
    hd = PlanGroup(1, "Serie", "HD", "series", "tmdb", "9", "Serie", 2000, "Serie HD")
    hd.files = [_pf(1, "Serie HD/e01.mkv"), _pf(2, "Serie HD/e01.ca.srt", "subtitle", None, None)]
    sd = PlanGroup(2, "Serie", "SD", "series", "tmdb", "9", "Serie", 2000, "Serie SD")
    sd.files = [_pf(3, "Serie SD/e01.mkv"), _pf(4, "Serie SD/e02.mkv", e=2)]
    plan = build_plan([hd, sd], layout="versions", quality={1: "1080p", 3: "1080p", 4: "480p"})
    names = sorted(o.dst for o in plan.ops if o.op in ("symlink", "copy_small_file"))
    folder = "Series/Serie (2000) [tmdbid-9]/Season 01"
    assert names == [
        f"{folder}/Serie S01E01 - 1080p HD.ca.srt",
        f"{folder}/Serie S01E01 - 1080p HD.mkv",
        f"{folder}/Serie S01E01 - 1080p SD.mkv",
        f"{folder}/Serie S01E02 - 480p.mkv",
    ]
    assert sum(1 for o in plan.ops if o.op == "write_nfo") == 1
    assert not plan.blocked
    # El layout split de lo mismo sigue igual que antes: una carpeta por variante.
    split = build_plan([hd, sd])
    assert {o.dst.split("/")[1] for o in split.ops if o.op == "symlink"} == {
        "Serie (2000) [tmdbid-9] - HD",
        "Serie (2000) [tmdbid-9] - SD",
    }


# ---------------------------------------------------------------- ffprobe


def test_analizar_una_serie_y_no_repetir(svc, tmp_path):  # noqa: F811
    _root, base = _identified(svc, tmp_path)
    before = snapshot(base)
    z_hd = _group(svc, "Dragon Ball Z", "HD")
    job = _run(svc, "probe", {"group_id": z_hd["id"]})
    calls = len(svc.media.runner.calls)
    assert calls >= 119 + 153  # las dos variantes de la obra
    assert job["message"].startswith(f"{calls} vídeos analizados")
    assert all(p.startswith(str(base)) or os.path.normpath(p).startswith(str(base))
               for p in svc.media.runner.calls)  # fmt: skip
    job = _run(svc, "probe", {"group_id": z_hd["id"]})
    assert len(svc.media.runner.calls) == calls  # sin cambios: no se repite
    assert f"{calls} ya estaban" in job["message"]
    assert snapshot(base) == before


def test_sin_ffprobe_falla_claro(svc, tmp_path, monkeypatch):  # noqa: F811
    _identified(svc, tmp_path)
    svc.media.runner = run_ffprobe

    def missing(*a, **kw):
        raise FileNotFoundError("ffprobe")

    monkeypatch.setattr(subprocess, "run", missing)
    job = svc.jobs.submit("probe", {"group_id": _group(svc, "dragonball", "HD")["id"]})
    svc.jobs.wait(job)
    row = svc.jobs.get(job)
    assert row["status"] == "failed" and "ffprobe no está instalado" in row["error"]


def test_comparacion_de_variantes(svc, tmp_path):  # noqa: F811
    _identified(svc, tmp_path)
    z_hd = _group(svc, "Dragon Ball Z", "HD")
    z_sd = _group(svc, "Dragon Ball Z", "SD")
    _run(svc, "probe", {"group_id": z_hd["id"]})
    v = svc.media.versions(z_sd["id"])
    assert [c["id"] for c in v["columns"]] == sorted([z_hd["id"], z_sd["id"]])
    hd, sd = v["summary"][str(z_hd["id"])], v["summary"][str(z_sd["id"])]
    assert hd["labels"] == {"1080p": hd["probed"]} and sd["labels"] == {"480p": sd["probed"]}
    assert hd["audio"] == ["cat", "jpn"] and sd["audio"] == ["cat"]
    assert sd["only_here"] > 0  # SD tiene episodios que no están en HD
    both = [r for r in v["rows"] if len(r["cells"]) == 2]
    assert both
    for r in both:
        hd_ids = {c["file_id"] for c in r["cells"][str(z_hd["id"])]}
        assert r["best"] in hd_ids


def test_plan_versions_junta_variantes_de_la_misma_obra(svc, tmp_path):  # noqa: F811
    root, _ = _identified(svc, tmp_path)
    z = [_group(svc, "Dragon Ball Z", v)["id"] for v in ("HD", "SD")]

    # Sin análisis: la etiqueta es la de la variante.
    plan = svc.plans.create(group_ids=z, layout="versions")
    assert plan["layout"] == "versions" and plan["status"] == "ready"
    folders = {f["path"] for f in svc.plans.folders(plan["id"])}
    assert folders == {"Series/Bola de Drac Z (1989) [tmdbid-1001]"}
    links = [o["dst_relpath"] for o in _all_plan_ops(svc, plan["id"]) if o["op"] == "symlink"]
    assert any(n.endswith("S01E01 - HD.mkv") for n in links)
    assert any(n.endswith("S01E01 - SD.avi") for n in links)  # las SD del árbol son .avi

    # Con análisis: la etiqueta es la calidad; los subtítulos siguen a su versión.
    _run(svc, "probe", {"group_id": z[0]})
    plan = svc.plans.create(group_ids=z, layout="versions")
    ops = _all_plan_ops(svc, plan["id"])
    names = [o["dst_relpath"] for o in ops]
    assert any(n.endswith("Bola de Drac Z S01E01 - 1080p.mkv") for n in names)
    assert any(n.endswith("Bola de Drac Z S01E01 - 480p.avi") for n in names)
    assert any(n.endswith("Bola de Drac Z S01E01 - 1080p.ca.srt") for n in names)
    assert sum(1 for o in ops if o["op"] == "write_nfo") == 1

    # Obras distintas (Dragon Ball y Z, Kai…) siguen en carpetas distintas y sin sufijo.
    plan = svc.plans.create(root_id=root["id"], layout="versions")
    folders = {f["path"] for f in svc.plans.folders(plan["id"])}
    assert "Series/Bola de Drac (1986) [tmdbid-1000]" in folders
    assert "Series/Bola de Drac Z (1989) [tmdbid-1001]" in folders
    assert not any(" - HD" in f or " - SD" in f for f in folders)


def test_api_calidad_y_layout(tmp_path, net):  # noqa: F811
    from fastapi.testclient import TestClient

    from nassort.app import create_app
    from tests.test_identify import _config

    app = create_app(_config(tmp_path), transport_factory=fakes.factory(net))
    with TestClient(app) as c:
        svc = c.app.state.services
        _identified(svc, tmp_path)
        gid = _group(svc, "Dragon Ball Z", "HD")["id"]
        assert c.post("/api/quality/probe", json={}).status_code == 422
        r = c.post("/api/quality/probe", json={"group_id": gid})
        assert r.status_code == 202
        svc.jobs.wait(r.json()["job_id"], timeout=60)
        v = c.get(f"/api/groups/{gid}/versions").json()
        assert len(v["columns"]) == 2 and v["rows"]
        assert c.post("/api/plans", json={"group_ids": [gid], "layout": "raro"}).status_code == 422
        r = c.post("/api/plans", json={"group_ids": [gid], "layout": "versions"})
        svc.jobs.wait(r.json()["job_id"], timeout=60)
        assert c.get("/api/plans").json()[0]["layout"] == "versions"


def test_aplicar_un_plan_versions(wsvc, tmp_path):  # noqa: F811
    dest = tmp_path / "dest"
    dest.mkdir()
    wsvc.roots.register(str(dest), "dest")
    _identified(wsvc, tmp_path)
    ids = [_group(wsvc, "dragonball", v)["id"] for v in ("HD", "SD")]
    _run(wsvc, "probe", {"group_id": ids[0]})
    plan = wsvc.plans.create(group_ids=ids, layout="versions")
    job, run = _apply(wsvc, plan)
    assert job["status"] == "done" and run["status"] == "done", job["error"]
    assert os.listdir(dest / "Series") == ["Bola de Drac (1986) [tmdbid-1000]"]
    season = dest / "Series" / "Bola de Drac (1986) [tmdbid-1000]" / "Season 01"
    videos = sorted(p.name for p in season.iterdir() if p.suffix in (".mkv", ".avi", ".mp4"))
    assert any(" - 1080p." in n for n in videos)
    assert any(" - 480p." in n for n in videos)
    assert all((season / n).is_symlink() and (season / n).exists() for n in videos)
    assert len(_entries(dest)) == plan["stats"]["ops"]

"""Bibliotecas de destino y calificación por edades (add-destination-libraries, D-058..D-061)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from nassort.app import create_app
from nassort.services.errors import InvalidInputError
from nassort.services.libraries import (
    GroupFacts,
    band_from_size,
    band_from_tag,
    check_folders,
    choose,
    group_resolution,
    parse_rules,
    pick_rating,
    to_rules,
)
from nassort.services.planner import build_plan
from tests import fakes
from tests.test_identify import _config, _group, _load, _run, net, svc  # noqa: F401
from tests.test_plan import _f, _g

# ---------------------------------------------------------------- reglas


def test_sin_reglas_nada_cambia():
    assert parse_rules([]) == [] and parse_rules("") == []
    assert choose([], GroupFacts(1, "series", 1, "")) == (None, "Series")
    assert choose([], GroupFacts(1, "movie", 1, "")) == (None, "Movies")


def test_carpetas_saneadas_y_relativas():
    rules = parse_rules([{"folder": " Películas\\4K: UHD ", "media_type": "movie"}])
    assert rules[0]["folder"] == "Películas/4K UHD"
    for bad in ("/mnt/dest", "Series/../x", "./Series", "", None):
        with pytest.raises(InvalidInputError):
            parse_rules([{"folder": bad, "media_type": "series"}])
    with pytest.raises(InvalidInputError):
        parse_rules([{"folder": "x", "media_type": "anime"}])
    with pytest.raises(InvalidInputError):
        parse_rules([{"folder": "x", "media_type": "movie", "resolution": "8k"}])


def test_carpetas_anidadas():
    # Del mismo tipo, se guardan con aviso.
    rules = to_rules(
        [
            {"folder": "Películas/4K", "media_type": "movie", "resolution": "4k"},
            {"folder": "Películas", "media_type": "movie"},
        ]
    )
    warnings = check_folders(rules)
    assert any("«Películas»" in w and "«Películas/4K»" in w for w in warnings)
    # De tipos distintos, no.
    with pytest.raises(InvalidInputError):
        parse_rules([{"folder": "Series/Pelis", "media_type": "movie"}])  # dentro de Series
    with pytest.raises(InvalidInputError):
        parse_rules([{"folder": "movies", "media_type": "series"}])  # la misma que Movies
    # Dos reglas con la misma carpeta y tipo hacen una «o».
    both = [
        {"folder": "Anime", "media_type": "series", "anime": True},
        {"folder": "Anime", "media_type": "series", "sources": [3]},
    ]
    assert len(parse_rules(both)) == 2


def test_primera_regla_que_encaja():
    rules = to_rules(
        [
            {"folder": "Películas 4K", "media_type": "movie", "resolution": "4k"},
            {"folder": "Anime", "media_type": "series", "anime": True},
            {"folder": "Catalán", "media_type": "series", "variant_tag": "ca"},
            {"folder": "Series/Kids", "media_type": "series", "sources": [7]},
        ]
    )
    assert choose(rules, GroupFacts(1, "movie", 1, "", "4k"))[1] == "Películas 4K"
    assert choose(rules, GroupFacts(1, "movie", 1, "", "hd"))[1] == "Movies"
    assert choose(rules, GroupFacts(1, "movie", 1, "", None))[1] == "Movies"  # sin resolución
    assert choose(rules, GroupFacts(1, "series", 7, "ca", anime=True)) == (1, "Anime")
    assert choose(rules, GroupFacts(1, "series", 7, "HD · ca")) == (2, "Catalán")
    assert choose(rules, GroupFacts(1, "series", 7, "cast")) == (3, "Series/Kids")
    assert choose(rules, GroupFacts(1, "series", 2, "")) == (None, "Series")


def test_bandas_de_resolucion():
    assert band_from_size(3840, 2160) == "4k" and band_from_size(3840, 1600) == "4k"
    assert band_from_size(1920, 800) == "hd" and band_from_size(1280, 536) == "hd"
    assert band_from_size(720, 576) == "sd" and band_from_size(None, None) is None
    assert [band_from_tag(t) for t in ("2160p", "1080p", "720p", "576p", "HD", "SD", "x")] == [
        "4k", "hd", "hd", "sd", "hd", "sd", None
    ]  # fmt: skip
    assert group_resolution(["hd", "hd", "sd", None]) == "hd"
    assert group_resolution(["hd", "4k"]) == "4k"  # empate: la mayor
    assert group_resolution([None]) is None


def test_calificacion_del_pais_con_respaldo():
    assert pick_rating({"ES": "7", "US": "TV-Y7"}, "ES") == "ES-7"
    assert pick_rating({"ES": "7", "US": "TV-Y7"}, "fr") == "US-TV-Y7"
    assert pick_rating({"US": "TV-14"}, "ES") == "US-TV-14"
    assert pick_rating({"ES": "A/i"}, "ES") == "A/i"  # Jellyfin no lee prefijos con «/»
    assert pick_rating({}, "ES") is None and pick_rating({"ES": " "}, "ES") is None


# ---------------------------------------------------------------- plan


def test_variantes_en_bibliotecas_distintas_no_se_juntan():
    uhd = _g(1, "2160p", [_f(10, "Akira/2160p/Akira.mkv")], title="Akira", media="movie",
             pid="7001", year=1988)  # fmt: skip
    hd = _g(2, "1080p", [_f(20, "Akira/1080p/Akira.mkv")], title="Akira", media="movie",
            pid="7001", year=1988)  # fmt: skip
    uhd.library = "Películas 4K"
    plan = build_plan([uhd, hd], layout="versions")
    links = sorted(o.dst for o in plan.ops if o.op == "symlink")
    assert links == [
        "Movies/Akira (1988) [tmdbid-7001]/Akira (1988).mkv",
        "Películas 4K/Akira (1988) [tmdbid-7001]/Akira (1988).mkv",
    ]
    assert plan.stats.get("merged_works", 0) == 0
    # En la misma biblioteca, sí.
    uhd.library = ""
    plan = build_plan([uhd, hd], layout="versions")
    assert plan.stats["merged_works"] == 1


def test_mpaa_en_el_nfo():
    g = _g(1, "", [_f(10, "DBZ/Bola S01E01.mkv", s=1, e=1)])
    g.library, g.rating = "Series/Anime", "ES-7"
    plan = build_plan([g])
    nfo = next(o for o in plan.ops if o.op == "write_nfo")
    assert nfo.dst == "Series/Anime/Dragon Ball Z (1989) [tmdbid-1001]/tvshow.nfo"
    assert "<mpaa>ES-7</mpaa>" in nfo.payload["content"]
    g.rating = None
    nfo = next(o for o in build_plan([g]).ops if o.op == "write_nfo")
    assert "<mpaa>" not in nfo.payload["content"]


# ---------------------------------------------------------------- de extremo a extremo


def test_identificar_guarda_la_clasificacion(svc, tmp_path, net):  # noqa: F811
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, _ = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    info = svc.identify.work_info("tmdb", "1001", "series")
    assert info["genres"] == ["Animation"] and info["original_language"] == "ja"
    assert info["anime"] is True and info["ratings"] == {"ES": "7", "US": "TV-Y7"}

    # El trabajo rellena lo que falta y la caché evita repetir las peticiones.
    svc.db.library.writer.run(lambda c: c.execute("DELETE FROM work_info"))
    calls = len(net["tmdb"].calls)
    job = _run(svc, "classify", {})
    assert svc.identify.work_info("tmdb", "1001", "series")["anime"] is True
    assert len(net["tmdb"].calls) == calls
    assert job["message"].startswith("3 de 3")


def test_plan_con_bibliotecas_y_calificacion(svc, tmp_path):  # noqa: F811
    svc.settings.update({"tmdb_api_key": fakes.TMDB_KEY})
    root, _ = _load(svc, tmp_path)
    _run(svc, "identify", {"root_id": root["id"]})
    svc.libraries.save(
        [
            {"folder": "Anime HD", "media_type": "series", "anime": True, "resolution": "hd"},
            {"folder": "Anime", "media_type": "series", "sources": [root["id"]]},
        ]
    )
    prev = svc.libraries.preview()
    counts = {r["folder"]: r["groups"] for r in prev["libraries"]}
    assert counts["Anime HD"] == 3 and counts["Series"] == 0
    assert counts["Anime"] == prev["groups"] - 3 > 0
    hd = next(r for r in prev["libraries"] if r["folder"] == "Anime HD")
    assert {s["resolution"] for s in hd["sample"]} == {"hd"}

    plan = svc.plans.create(root_id=root["id"])
    folders = {f["path"] for f in svc.plans.folders(plan["id"])}
    assert "Anime HD/Bola de Drac Z (1989) [tmdbid-1001]" in folders
    assert "Anime/Bola de Drac Z (1989) [tmdbid-1001]" in folders
    nfo = svc.plans.ops(plan["id"], op="write_nfo", prefix="Anime/Bola de Drac Z (1989)"
                        " [tmdbid-1001]")["items"][0]  # fmt: skip
    assert "<mpaa>ES-7</mpaa>" in nfo["payload"]["content"]

    # Con otro país sin calificación propia, la de EE. UU.
    svc.libraries.save([], "FR")
    plan = svc.plans.create(root_id=root["id"])
    nfos = svc.plans.ops(plan["id"], op="write_nfo", prefix="Series")["items"]
    dbz = next(o for o in nfos if "tmdbid-1001" in o["dst_relpath"])
    assert "<mpaa>US-TV-Y7</mpaa>" in dbz["payload"]["content"]
    assert svc.libraries.library_of(_group(svc, "Dragon Ball Z", "HD")["id"])["folder"] == "Series"


def test_api_de_bibliotecas(tmp_path, net):  # noqa: F811
    app = create_app(_config(tmp_path), transport_factory=fakes.factory(net))
    with TestClient(app) as client:
        r = client.get("/api/libraries")
        assert r.status_code == 200 and r.json()["rules"] == []
        assert r.json()["rating_country"] == "ES"
        bad = client.put("/api/libraries", json={"rules": [{"folder": "../x",
                                                            "media_type": "series"}]})  # fmt: skip
        assert bad.status_code == 422
        bad = client.put("/api/libraries", json={"rules": [{"folder": "x", "media_type": "series",
                                                            "sources": [999]}]})  # fmt: skip
        assert bad.status_code == 422
        ok = client.put(
            "/api/libraries",
            json={"rules": [{"folder": "Movies/4K", "media_type": "movie", "resolution": "4k"}],
                  "rating_country": "us"},
        )  # fmt: skip
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["rating_country"] == "US" and body["warnings"]
        assert client.get("/api/settings").json()["libraries"][0]["folder"] == "Movies/4K"
        prev = client.post("/api/libraries/preview", json={"rules": []})
        assert prev.status_code == 200 and prev.json()["groups"] == 0
        assert client.post("/api/classify", json={}).status_code == 202

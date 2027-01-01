"""Agrupación (spec `series-grouping`): reglas genéricas, no atadas a ningún árbol concreto."""

import string
from collections import Counter

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from devtools.synth import load_yaml, materialize
from nassort.config import Mode, Settings
from nassort.db import Database
from nassort.jobs import JobManager
from nassort.services import Author
from nassort.services.container import build_services
from nassort.services.grouping import FileRow, analyze
from nassort.services.ingest import Ingest
from nassort.services.media_types import kind_of, split_ext
from nassort.services.scan import scan_tree
from tests.conftest import TREES


def _rows(tree: str) -> list[FileRow]:
    rows = []
    for i, f in enumerate(load_yaml(TREES / f"{tree}.yaml"), 1):
        rel = str(f.path)
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        rows.append(FileRow(i, rel, parent, kind_of(split_ext(rel))))
    return rows


def _summary(tree: str) -> dict[tuple[str, str, str], int]:
    a = analyze(_rows(tree))
    return {(g.media_type, g.label, g.variant): len(g.files) for g in a.groups.values()}


def test_variantes_en_subcarpetas_y_hermanas():
    s = _summary("dragon-ball")
    assert s[("series", "Dragon Ball Z", "HD")] == 120  # 119 vídeos + 1 subtítulo
    assert s[("series", "Dragon Ball Z", "SD")] == 153
    assert ("series", "Dragon Ball Kai", "2009 · 1080p") in s
    assert ("series", "Dragon Ball Kai", "2014 · Remaster") in s
    assert ("series", "dragonball", "HD") in s
    assert ("series", "dragonball", "SD") in s
    a = analyze(_rows("dragon-ball"))
    keys = {g.variant: g.key[1] for g in a.groups.values() if g.label == "dragonball"}
    assert keys["HD"] == keys["SD"]  # misma clave de serie


def test_arbol_desordenado_generico():
    s = _summary("messy")
    # Vídeos sueltos en la raíz: una serie por título.
    assert s[("series", "Els Simpson", "")] == 2
    assert s[("series", "Futurama", "")] == 2
    assert ("movie", "Matrix", "") in s
    # Carpeta cajón de sastre: se separa por título.
    assert s[("series", "Naruto", "")] == 3
    assert s[("series", "Bleach", "")] == 2
    assert ("movie", "Pel·lícula rara", "") in s
    # Variante dentro de la temporada.
    assert s[("series", "Breaking Bad", "1080p")] == 3
    assert s[("series", "Breaking Bad", "720p")] == 3
    # Carpetas genéricas: el nombre sale de los ficheros.
    assert s[("series", "Cowboy Bebop", "")] == 4
    # Temporadas con nombres raros y especiales en la misma serie.
    assert s[("series", "Les tres bessones", "")] == 10
    assert s[("series", "Doctor Who", "")] == 4


def test_temporadas_de_carpeta():
    a = analyze(_rows("messy"))
    bessones = next(g for g in a.groups.values() if g.label == "Les tres bessones")
    seasons = sorted({a.parses[fid].season for fid, _ in bessones.files})
    assert seasons == [0, 1, 2]


def _by_label(a, label):
    return [g for g in a.groups.values() if g.label == label]


def _episodes(a, g):
    return sorted(
        (a.parses[fid].season, a.parses[fid].episode) for fid, role in g.files if role == "video"
    )


def test_libreria_ordenada_numero_inicial_por_consenso():
    a = analyze(_rows("organized"))
    (robots,) = _by_label(a, "Robots del Demà")
    assert _episodes(a, robots) == [(1, n) for n in range(1, 13)]
    assert {a.parses[fid].rule for fid, r in robots.files if r == "video"} <= {
        "numero-inicial+carpeta"
    }
    # Título que empieza por un número: no es la numeración.
    (vuitanta,) = _by_label(a, "86 Vuitanta")
    assert _episodes(a, vuitanta) == [(1, 1), (1, 2), (1, 3)]
    (fantasma,) = _by_label(a, "07 Fantasma")
    assert sorted(a.parses[fid].absolute for fid, _ in fantasma.files) == [1, 2, 3]


def test_libreria_ordenada_especiales_de_la_secuela_en_la_serie():
    a = analyze(_rows("organized"))
    (ciutat,) = _by_label(a, "Ciutat Nocturna")
    assert _episodes(a, ciutat) == [(0, None)] * 3 + [(1, 1), (1, 2), (1, 12)]
    assert not [g for g in a.groups.values() if "x2" in g.label]


def test_libreria_ordenada_extras():
    a = analyze(_rows("organized"))
    (fortalesa,) = _by_label(a, "Fortalesa de Ferro")
    roles = Counter(role for _, role in fortalesa.files)
    assert roles == {"video": 3, "extra": 4, "subtitle": 1}
    assert _episodes(a, fortalesa) == [(1, 1), (1, 2), (1, 3)]
    assert not [g for g in a.groups.values() if g.media_type == "movie"]


def test_libreria_ordenada_temporada_doblada_es_variante():
    a = analyze(_rows("organized"))
    groups = {g.variant: g for g in _by_label(a, "Abril Mentider")}
    assert set(groups) == {"", "ca"}
    for g in groups.values():
        assert _episodes(a, g) == [(1, 1), (1, 2)]
        assert sum(1 for _, r in g.files if r == "subtitle") == 1
    rows = {r.id: r.relpath for r in _rows("organized")}
    ca_sub = next(rows[fid] for fid, r in groups["ca"].files if r == "subtitle")
    assert ca_sub.endswith(".ca.srt") and "Season 01 Catala" in ca_sub


def test_temporada_sola_con_etiqueta_no_crea_variante():
    rows = [
        FileRow(1, "Serie/Season 1/Serie S01E01.mkv", "Serie/Season 1", "video"),
        FileRow(2, "Serie/Season 2 [720p]/Serie S02E01.mkv", "Serie/Season 2 [720p]", "video"),
    ]
    (g,) = analyze(rows).groups.values()
    assert g.variant == "" and len(g.files) == 2


def test_extra_sin_serie_sigue_siendo_pelicula():
    rows = [FileRow(1, "Cosa/Extras/Making of.mkv", "Cosa/Extras", "video")]
    a = analyze(rows)
    (g,) = a.groups.values()
    assert g.media_type == "movie" and a.assignment[1][1] == "video"


def test_peliculas():
    s = _summary("flat-movies")
    assert {k[1] for k in s if k[0] == "movie"} == {
        "Akira",
        "El Viatge de Chihiro",
        "La Princesa Mononoke",
    }


names = st.text(alphabet=string.ascii_letters + string.digits + " ._-[]()'", min_size=1,
                max_size=40)  # fmt: skip


@settings(max_examples=200)
@given(
    st.lists(
        st.tuples(st.lists(names, max_size=3), names, st.sampled_from(["mkv", "avi", "srt"])),
        min_size=1,
        max_size=30,
    )
)
def test_nombres_arbitrarios_no_rompen_y_cada_video_va_a_un_grupo(entries):
    rows = []
    seen = set()
    for i, (dirs, name, ext) in enumerate(entries, 1):
        dirs = [d.strip() or "x" for d in dirs]
        rel = "/".join([*dirs, f"{name.strip() or 'y'}.{ext}"])
        if rel in seen:
            continue
        seen.add(rel)
        rows.append(FileRow(i, rel, "/".join(dirs), kind_of(ext)))
    a = analyze(rows)
    in_groups = [fid for g in a.groups.values() for fid, _ in g.files]
    assert len(in_groups) == len(set(in_groups))
    for r in rows:
        if r.kind == "video" and not a.parses[r.id].is_sample:
            assert r.id in a.assignment


# ---------------------------------------------------------------- persistencia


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


def _scan(svc, tmp_path, tree="dragon-ball"):
    base = tmp_path / "media"
    if not base.exists():
        materialize(load_yaml(TREES / f"{tree}.yaml"), base)
    root = svc.roots.find(base.resolve().as_posix(), "mount") or svc.roots.register(
        str(base), "source"
    )
    scan_tree(base, Ingest(svc.db, root["id"], "mount"))
    return root, base


def test_analizar_y_listar(svc, tmp_path):
    root, _ = _scan(svc, tmp_path)
    stats = svc.groups.analyze_root(root["id"])
    assert stats["groups"] == 6
    page = svc.groups.list(limit=4)
    assert len(page["items"]) == 4 and page["next_cursor"]
    rest = svc.groups.list(cursor=page["next_cursor"])
    assert len(page["items"]) + len(rest["items"]) == 6
    z_sd = next(
        g for g in page["items"] + rest["items"]
        if g["label"] == "Dragon Ball Z" and g["variant_label"] == "SD"
    )  # fmt: skip
    assert z_sd["stats"]["videos"] == 153
    assert z_sd["stats"]["episodes"] == 153
    assert svc.groups.list(status="ok")["items"] == []
    assert len(svc.groups.list(q="Kai")["items"]) == 2
    detail = svc.groups.get(z_sd["id"])
    assert detail["files"][0]["rule"] in ("absoluto", "absoluto-ambiguo")
    assert any(s["variant_label"] == "HD" for s in detail["siblings"])


def test_correcciones_sobreviven_al_reanalisis(svc, tmp_path):
    root, base = _scan(svc, tmp_path)
    svc.groups.analyze_root(root["id"])
    items = svc.groups.list(limit=200)["items"]
    hd = next(g for g in items if g["label"] == "dragonball" and g["variant_label"] == "HD")
    sd = next(g for g in items if g["label"] == "dragonball" and g["variant_label"] == "SD")
    svc.groups.update(hd["id"], {"label": "Bola de Drac", "status": "review"}, Author.USER)
    moved = svc.groups.get(sd["id"])["files"][0]["id"]
    svc.groups.update(hd["id"], {"add_files": [moved]}, Author.USER)

    # Reescaneo con un fichero nuevo y reanálisis.
    (base / "dragonball HD" / "Bola de Drac 011.mkv").write_bytes(b"nuevo")
    _scan(svc, tmp_path)
    svc.groups.analyze_root(root["id"])
    after = svc.groups.get(hd["id"])
    assert after["label"] == "Bola de Drac"
    assert after["status"] == "review"
    assert after["author"] == "user"
    assert moved in {f["id"] for f in after["files"]}
    assert any(f["relpath"].endswith("Bola de Drac 011.mkv") for f in after["files"])


def test_unir_y_separar(svc, tmp_path):
    root, _ = _scan(svc, tmp_path)
    svc.groups.analyze_root(root["id"])
    items = svc.groups.list(limit=200)["items"]
    hd = next(g for g in items if g["label"] == "dragonball" and g["variant_label"] == "HD")
    sd = next(g for g in items if g["label"] == "dragonball" and g["variant_label"] == "SD")
    merged = svc.groups.update(sd["id"], {"merge_into": hd["id"]}, Author.USER)
    assert merged["id"] == hd["id"]
    videos = [f for f in merged["files"] if f["role"] == "video"]
    assert len(videos) == 10 + 15
    split = svc.groups.update(
        hd["id"], {"split_files": [f["id"] for f in videos[:3]], "variant_label": "extra"},
        Author.USER,
    )  # fmt: skip
    assert split["id"] != hd["id"]
    assert len(split["files"]) == 3
    assert split["variant_label"] == "extra"
    # Reanalizar no deshace la unión ni la separación.
    svc.groups.analyze_root(root["id"])
    assert len(svc.groups.get(split["id"])["files"]) == 3
    auto_sd = [
        g for g in svc.groups.list(limit=200)["items"]
        if g["label"] == "dragonball" and g["variant_label"] == "SD"
    ]  # fmt: skip
    assert auto_sd == []  # no reaparece: sus ficheros siguen fijados en el grupo unido


def test_analisis_encadenado_tras_escaneo(svc, tmp_path):
    base = tmp_path / "media"
    materialize(load_yaml(TREES / "messy.yaml"), base)
    root = svc.roots.register(str(base), "source")
    job = svc.jobs.submit("scan", {"root_id": root["id"]})
    svc.jobs.wait(job)
    for _ in range(300):
        jobs = [j for j in svc.jobs.list(limit=500) if j["kind"] == "analyze"]
        if jobs and jobs[-1]["status"] in ("done", "failed"):
            break
        svc.jobs.wait(jobs[-1]["id"]) if jobs else None
    assert jobs[-1]["status"] == "done"
    labels = {g["label"] for g in svc.groups.list(limit=200)["items"]}
    assert {"Breaking Bad", "Cowboy Bebop", "Naruto"} <= labels

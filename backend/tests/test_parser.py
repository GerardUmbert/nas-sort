"""Parser (spec `media-parsing`). Nombres inventados que imitan los patrones reales."""

import pytest

from nassort.services.parser import (
    norm_key,
    parse_filename,
    parse_folder,
    resolve_with_context,
    variant_label,
)

# (nombre, campos esperados). Solo se comprueban los campos indicados.
CORPUS = [
    ("Bola de Drac Z 001 [SD].avi", {"absolute": 1, "title": "Bola de Drac Z"}),
    ("Bola de Drac Z 153 [SD].avi", {"absolute": 153, "title": "Bola de Drac Z"}),
    ("Bola de Drac Z 041 [HD].mkv", {"absolute": 41, "title": "Bola de Drac Z"}),
    ("Bola de Drac - Capítol 12.avi", {"absolute": 12, "title": "Bola de Drac", "season": None}),
    ("Bola de Drac - Capitol 013.avi", {"absolute": 13}),
    (
        "Bola de Drac Super - Episodi 05 [Català].mkv",
        {"absolute": 5, "title": "Bola de Drac Super"},
    ),
    ("Dragon Ball Kai - 01 [1080p].mkv", {"absolute": 1, "title": "Dragon Ball Kai"}),
    ("DBKai 05.mkv", {"absolute": 5, "title": "DBKai"}),
    ("Dragon Ball Z S01E01.mkv", {"season": 1, "episode": 1, "title": "Dragon Ball Z"}),
    (
        "Dragon.Ball.Z.S02E15.720p.BluRay.x264.mkv",
        {"season": 2, "episode": 15, "title": "Dragon Ball Z"},
    ),
    ("dragon_ball_z_s03e07_sd.avi", {"season": 3, "episode": 7}),
    ("Shin Chan S01E01-E02.mkv", {"season": 1, "episode": 1, "episode_end": 2}),
    ("Shin Chan S01E01E02E03.mkv", {"season": 1, "episode": 1, "episode_end": 3}),
    (
        "L'Ofici d'Assassí 1x01-1x02 [Català].mkv",
        {"season": 1, "episode": 1, "episode_end": 2, "title": "L'Ofici d'Assassí"},
    ),
    (
        "Els Simpson 3x12 - El pare de Bart.mkv",
        {"season": 3, "episode": 12, "title": "Els Simpson", "episode_title": "El pare de Bart"},
    ),
    ("Els Simpson 10x05.avi", {"season": 10, "episode": 5}),
    ("Doraemon 1x101.avi", {"season": 1, "episode": 101}),
    ("Doraemon T1 Cap 12.avi", {"season": 1, "episode": 12, "title": "Doraemon"}),
    ("Doraemon Temporada 2 Capitulo 3.avi", {"season": 2, "episode": 3}),
    ("Doraemon Temporada 2 - Capítol 4.avi", {"season": 2, "episode": 4}),
    (
        "Los Caballeros del Zodiaco - Capitulo 25 [DVD].avi",
        {"absolute": 25, "title": "Los Caballeros del Zodiaco"},
    ),
    ("Los Caballeros del Zodiaco - Cap. 26.avi", {"absolute": 26}),
    ("Los Caballeros del Zodiaco Ep 27.avi", {"absolute": 27}),
    ("Los Caballeros del Zodiaco Ep.28.avi", {"absolute": 28}),
    ("Los Caballeros del Zodiaco E29.avi", {"absolute": 29}),
    ("[Fansub] Naruto - 045 [720p][A1B2C3D4].mkv", {"absolute": 45, "title": "Naruto"}),
    (
        "[Fansub] Naruto Shippuden - 120v2 [1080p].mkv",
        {"absolute": 120, "title": "Naruto Shippuden"},
    ),
    ("[Grupo] One Piece 1000 [1080p].mkv", {"absolute": 1000, "title": "One Piece"}),
    ("One Piece - 0999.mkv", {"absolute": 999}),
    ("Detective Conan 001-002.avi", {"absolute": 1, "absolute_end": 2}),
    (
        "Inuyasha 01 - La chica que viajó.avi",
        {"absolute": 1, "title": "Inuyasha", "episode_title": "La chica que viajó"},
    ),
    ("01 - El comienzo.mkv", {"absolute": 1, "episode_title": "El comienzo"}),
    ("05.mkv", {"absolute": 5}),
    ("Episodi 07.avi", {"absolute": 7}),
    ("Capítulo 08.avi", {"absolute": 8}),
    ("E09.mkv", {"absolute": 9}),
    (
        "Oliver y Benji 2x05 [Castellano].avi",
        {"season": 2, "episode": 5, "title": "Oliver y Benji"},
    ),
    ("Campions 105.avi", {"absolute": 105, "title": "Campions"}),
    ("Bola de Drac GT 64 [TV].avi", {"absolute": 64, "title": "Bola de Drac GT"}),
    ("Sailor Moon R - 12 (DVD) [Català].mkv", {"absolute": 12, "title": "Sailor Moon R"}),
    ("Sailor Moon S 2x12.mkv", {"season": 2, "episode": 12, "title": "Sailor Moon S"}),
    ("Kimetsu no Yaiba S01E26 1080p WEB-DL x265 10bit.mkv", {"season": 1, "episode": 26}),
    ("Attack on Titan S04E28 (2160p).mkv", {"season": 4, "episode": 28}),
    ("Shingeki no Kyojin - 75 [Dual][1080p].mkv", {"absolute": 75}),
    ("Dr. Slump 12.avi", {"absolute": 12, "title": "Dr Slump"}),
    ("Mazinger Z 45.avi", {"absolute": 45, "title": "Mazinger Z"}),
    ("Comando G 2 (1978) 05.avi", {"absolute": 5, "year": 1978}),
    ("Heidi (1974) - 12.avi", {"absolute": 12, "year": 1974, "title": "Heidi"}),
    ("Marco 1976 - 33 [Català].avi", {"absolute": 33, "year": 1976}),
    ("Dragon Ball Kai (2014) 01 [1080p].mkv", {"absolute": 1, "year": 2014}),
    ("Pokémon 3x10 La Lliga.mkv", {"season": 3, "episode": 10, "title": "Pokémon"}),
    ("Pokemon S03E10.mkv", {"season": 3, "episode": 10}),
    ("Digimon Adventure 02 - 15.avi", {"absolute": 15}),
    ("Les tres bessones 1x05.avi", {"season": 1, "episode": 5}),
    (
        "Les tres bessones - 1x06 - La bruixa avorrida.avi",
        {"season": 1, "episode": 6, "episode_title": "La bruixa avorrida"},
    ),
    ("Club Super3 Especial Nadal.mkv", {"media_type": "movie"}),
    ("Akira.1988.1080p.BluRay.x264.mkv", {"media_type": "movie", "year": 1988, "title": "Akira"}),
    (
        "El Viatge de Chihiro (2001) [Català].mkv",
        {"media_type": "movie", "year": 2001, "title": "El Viatge de Chihiro"},
    ),
    (
        "La Princesa Mononoke 1997 DVDRip.avi",
        {"media_type": "movie", "year": 1997, "title": "La Princesa Mononoke"},
    ),
    ("Akira.1988.1080p.BluRay.x264-sample.mkv", {"is_sample": True}),
    ("Perfect Blue (1997) [BD 1080p].mkv", {"media_type": "movie", "year": 1997}),
    ("Nausicaä del Valle del Viento (1984).mkv", {"media_type": "movie", "year": 1984}),
    ("2001 A Space Odyssey (1968).mkv", {"media_type": "movie", "year": 1968}),
    ("Bola de Drac Z 001 [HD].ca.srt", {"absolute": 1, "sub_lang": "ca"}),
    ("Bola de Drac 001.cat.srt", {"absolute": 1, "sub_lang": "ca"}),
    ("Dragon Ball Z S01E01.es.forced.srt", {"season": 1, "episode": 1, "sub_lang": "es"}),
    ("Dragon Ball Z S01E01.en.ass", {"sub_lang": "en"}),
    ("Dragon Ball Z S01E01.srt", {"sub_lang": None, "episode": 1}),
    ("Show.Name.S2024E01.mkv", {"media_type": "episode"}),
    ("Serie 1x01x02.mkv", {"season": 1, "episode": 1}),
    ("Ranma 1-2 - 15.avi", {"absolute": 15}),
    ("City Hunter 2 - 05 [DVD].avi", {"absolute": 5, "title": "City Hunter 2"}),
    ("Lupin III - 123.avi", {"absolute": 123, "title": "Lupin III"}),
    ("Bleach 366 [720p].mkv", {"absolute": 366, "title": "Bleach"}),
    ("Fullmetal Alchemist Brotherhood - 64 [BD 1080p] [FLAC].mkv", {"absolute": 64}),
    ("Evangelion 26 (Remaster).mkv", {"absolute": 26, "title": "Evangelion"}),
    ("Ghost in the Shell SAC 2x26.mkv", {"season": 2, "episode": 26}),
    ("Mortadelo y Filemón 12 [TV].avi", {"absolute": 12, "title": "Mortadelo y Filemón"}),
    ("Los Fruittis - 01x07.avi", {"season": 1, "episode": 7}),
    ("D'Artacan i els tres gossos mosqueters 05.avi", {"absolute": 5}),
    ("Willy Fog 26 [Català] [DVD].avi", {"absolute": 26, "title": "Willy Fog"}),
    ("Espinete S01 E05.avi", {"season": 1, "episode": 5}),
    ("Espinete s1e6.avi", {"season": 1, "episode": 6}),
    ("Bob Esponja 5x20a.avi", {"season": 5, "episode": 20}),
    # Librería ordenada (D-052, D-053, D-054).
    ("10 Submarinista [1080p] (1).mkv", {"absolute": 10, "rule": "numero-inicial"}),
    ("08 Arriba la Nora [1080p]_2.mkv", {"absolute": 8, "rule": "numero-inicial"}),
    ("08 Arriba la Nora [1080p]_2.ca.srt", {"absolute": 8, "sub_lang": "ca"}),
    ("Serie_2.mkv", {"absolute": 2}),
    (
        "[Grup] Ciutat Nocturna - 12.5 (BD 1280x720 x265 10bit AAC).mp4",
        {"season": 0, "episode": None, "rule": "decimal", "title": "Ciutat Nocturna"},
    ),
    ("[DB]Fortalesa de Ferro_-_NCOP01_(10bit_BD1080p_x265).mkv", {"media_type": "extra"}),
    ("[DB]Fortalesa de Ferro_-_NCED_(10bit_BD1080p_x265).mkv", {"media_type": "extra"}),
    ("Fortalesa de Ferro - Creditless Opening.mkv", {"media_type": "extra"}),
]


def _check(name, expected):
    p = parse_filename(name).as_dict()
    return all(p.get(k) == v for k, v in expected.items()), p


def test_corpus_al_menos_95_por_ciento():
    failures = []
    for name, expected in CORPUS:
        ok, got = _check(name, expected)
        if not ok:
            failures.append((name, expected, {k: got.get(k) for k in expected}))
    rate = 1 - len(failures) / len(CORPUS)
    assert len(CORPUS) >= 80
    detail = "\n".join(f"  {n}\n    esperado {e}\n    obtenido {g}" for n, e, g in failures)
    assert rate >= 0.95, f"acierto {rate:.1%}\n{detail}"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("L'Ofici d'Assassí 1x01-1x02 [Català].mkv",
         {"season": 1, "episode": 1, "episode_end": 2, "rule": "NxNN"}),
        ("Bola de Drac - Capítol 12.avi", {"absolute": 12, "season": None, "rule": "palabra"}),
        ("Bola de Drac Z 153 [SD].avi", {"absolute": 153, "title": "Bola de Drac Z"}),
        ("Akira.1988.1080p.BluRay.x264.mkv", {"episode": None, "absolute": None, "year": 1988}),
        ("Bola de Drac Z 001 [HD].ca.srt", {"sub_lang": "ca"}),
    ],
)  # fmt: skip
def test_escenarios_de_la_spec(name, expected):
    ok, got = _check(name, expected)
    assert ok, got


def test_etiquetas():
    p = parse_filename("Kimetsu no Yaiba S01E26 1080p WEB-DL x265 10bit [Català].mkv")
    assert p.tags["resolution"] == ["1080p"]
    assert p.tags["source"] == ["WEB"]
    assert "h265" in p.tags["codec"]
    assert p.tags["language"] == ["ca"]
    assert parse_filename("Akira.1988.1080p.BluRay.x264.mkv").tags["resolution"] == ["1080p"]


def test_tokens_ambiguos_en_minusculas_no_son_etiqueta():
    p = parse_filename("El cat i el gos tv 05.avi")
    assert "language" not in p.tags
    assert "source" not in p.tags
    assert p.title == "El cat i el gos tv"


def test_carpetas():
    assert parse_folder("Temporada 2").season == 2
    assert parse_folder("Season 01").is_season
    assert parse_folder("S03").season == 3
    assert parse_folder("Especials").season == 0
    hd = parse_folder("HD")
    assert hd.is_variant_only and hd.tags["resolution"] == ["HD"]
    kai = parse_folder("Kai 2009 (1080p)")
    assert kai.words == ["kai"] and kai.year == 2009
    assert variant_label(kai.tags, kai.year) == "2009 · 1080p"
    rem = parse_folder("Kai 2014 remaster")
    assert variant_label(rem.tags, rem.year) == "2014 · Remaster"
    ctx = parse_folder("anime catala")
    assert ctx.tags["language"] == ["ca"] and ctx.words == ["anime"]


def test_temporada_de_la_carpeta():
    p = resolve_with_context(
        parse_filename("05.mkv"), [parse_folder("Serie"), parse_folder("Temporada 2")]
    )
    assert (p.season, p.episode, p.absolute) == (2, 5, None)


def test_numero_inicial_preferido():
    name = "06 La batalla de Ciutat-3 - Part II [1080p].mkv"
    assert parse_filename(name).absolute == 3  # sin contexto, gana el del guion
    p = parse_filename(name, prefer_leading=True)
    assert (p.absolute, p.rule) == (6, "numero-inicial")
    p = parse_filename("11 El dia que Ciutat 3 es va aturar [1080p].mkv", prefer_leading=True)
    assert p.absolute == 11
    # Sin número inicial no cambia nada.
    assert parse_filename("Naruto - 045 [720p].mkv", prefer_leading=True).absolute == 45


def test_carpeta_de_extras():
    extras = parse_folder("Extras")
    assert extras.is_extras and not extras.is_season
    assert parse_folder("Behind the Scenes").is_extras
    assert parse_folder("Specials").season == 0 and not parse_folder("Specials").is_extras
    p = resolve_with_context(
        parse_filename("[DB]Fortalesa de Ferro Movie 1 Llum_-_01_(10bit_BD1080p_x265).mkv"),
        [parse_folder("Fortalesa de Ferro (2016)"), extras],
    )
    assert (p.media_type, p.season, p.episode, p.absolute) == ("extra", None, None, None)
    assert p.rule == "carpeta-extras"


def test_claves():
    assert norm_key("Dragon Ball") == norm_key("dragonball") == "dragonball"
    assert norm_key("Bola de Drac") == "boladedrac"

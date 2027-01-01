"""Cliente HTTP, proveedores, puntuación, mapeo y Jellyfin (specs de add-metadata-identification).

Ningún test sale a la red: todo pasa por los servidores falsos de `tests/fakes.py`.
"""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from nassort.db import Database
from nassort.services.errors import InvalidInputError
from nassort.services.mapping import FileParse, build_matrix, map_files
from nassort.services.metadata import jellyfin as jf
from nassort.services.metadata.http import (
    HttpClient,
    ProviderAuthError,
    ProviderError,
    RateLimiter,
)
from nassort.services.metadata.models import Candidate, CatalogEpisode, fill_absolute
from nassort.services.metadata.tmdb import Tmdb, is_read_token
from nassort.services.metadata.tvdb import Tvdb
from nassort.services.scoring import Subject, decide, score, title_similarity
from tests import fakes


@pytest.fixture
def db(tmp_path):
    d = Database.open(tmp_path / "config")
    yield d
    d.close()


def _client(db, transport, provider="tmdb", base="https://api.themoviedb.org/3", **kw):
    sleeps: list[float] = []
    limiter = RateLimiter(lambda: 1000, sleep=sleeps.append)
    c = HttpClient(db, provider, base, limiter=limiter, transport=transport,
                   sleep=sleeps.append, **kw)  # fmt: skip
    return c, sleeps


# ---------------------------------------------------------------- HTTP


def test_cache_evita_la_red_y_no_guarda_la_clave(db):
    t = fakes.FakeTmdb()
    c, _ = _client(db, t)
    tmdb = Tmdb(c, fakes.TMDB_KEY)
    first = tmdb.search("Dragon Ball Z", "series", "ca-ES")
    again = tmdb.search("Dragon Ball Z", "series", "ca-ES")
    assert [x.provider_id for x in first] == [x.provider_id for x in again]
    assert len(t.calls) == 1
    assert t.calls[0].url.params["api_key"] == fakes.TMDB_KEY  # se envía…
    rows = db.cache.readers.read(lambda conn: conn.execute("SELECT * FROM http_cache").fetchall())
    for r in rows:  # …pero nunca se guarda
        assert fakes.TMDB_KEY not in r["key"] and fakes.TMDB_KEY not in r["url"]
        assert fakes.TMDB_KEY.encode() not in (r["body"] or b"")
    c.close()


def test_la_clave_no_sale_en_los_logs(db, caplog):
    import logging

    caplog.set_level(logging.DEBUG, logger="nassort")
    logging.getLogger().setLevel(logging.INFO)
    t = fakes.FakeTmdb()
    c, _ = _client(db, t)
    Tmdb(c, fakes.TMDB_KEY).search("Akira", "movie", "en-US")
    with pytest.raises(ProviderAuthError):
        Tmdb(c, "otra-clave-secreta").search("Akira", "movie", "ca-ES")
    c.close()
    assert caplog.records == [] or all(
        fakes.TMDB_KEY not in r.getMessage() and "otra-clave-secreta" not in r.getMessage()
        for r in caplog.records
    )
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_cache_caduca(db):
    t = fakes.FakeTmdb()
    now = [datetime(2027, 1, 1, tzinfo=UTC)]
    c, _ = _client(db, t, now=lambda: now[0])
    tmdb = Tmdb(c, fakes.TMDB_KEY)
    tmdb.search("Akira", "movie", "en-US")
    now[0] += timedelta(days=2)  # las búsquedas caducan en un día
    tmdb.search("Akira", "movie", "en-US")
    assert len(t.calls) == 2
    c.close()


def test_token_de_lectura_va_en_cabecera(db):
    token = "eyJhbGciOiJIUzI1NiJ9." + "a" * 60 + ".firma"
    assert is_read_token(token) and not is_read_token(fakes.TMDB_KEY)
    t = fakes.FakeTmdb()
    c, _ = _client(db, t)
    Tmdb(c, token).search("Akira", "movie", "en-US")
    req = t.calls[0]
    assert "api_key" not in req.url.params
    assert req.headers["Authorization"] == f"Bearer {token}"
    c.close()


def test_429_espera_retry_after_y_repite(db):
    t = fakes.FakeTmdb()
    t.script = [httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(503)]
    c, sleeps = _client(db, t)
    assert Tmdb(c, fakes.TMDB_KEY).search("Akira", "movie", "en-US")
    assert len(t.calls) == 3
    assert 1.0 in sleeps
    c.close()


def test_401_no_muestra_la_clave(db):
    c, _ = _client(db, fakes.FakeTmdb())
    with pytest.raises(ProviderAuthError) as e:
        Tmdb(c, "clave-mala-123").search("Akira", "movie", "en-US")
    assert "clave-mala-123" not in str(e.value)
    c.close()


def test_error_de_red_no_muestra_la_url(db):
    class Down(httpx.BaseTransport):
        def handle_request(self, request):
            raise httpx.ConnectError(f"no route to {request.url}")

    c, _ = _client(db, Down(), max_retries=1)
    with pytest.raises(ProviderError) as e:
        Tmdb(c, fakes.TMDB_KEY).search("Akira", "movie", "en-US")
    assert fakes.TMDB_KEY not in str(e.value) and "ConnectError" in str(e.value)
    c.close()


def test_limite_de_ritmo():
    clock = [0.0]
    sleeps: list[float] = []

    def sleep(s):
        sleeps.append(s)
        clock[0] += s

    lim = RateLimiter(lambda: 2, clock=lambda: clock[0], sleep=sleep)
    for _ in range(3):
        lim.acquire()
    assert sleeps == [0.5, 0.5]


# ---------------------------------------------------------------- proveedores


def test_tmdb_catalogo_con_absoluto_y_especiales(db):
    c, _ = _client(db, fakes.FakeTmdb())
    cat = Tmdb(c, fakes.TMDB_KEY).catalog("1001", "aired", ["ca-ES", "en-US"])
    by = {(e.season, e.episode): e for e in cat.episodes}
    assert by[(1, 39)].absolute == 39 and by[(2, 1)].absolute == 40
    assert by[(4, 46)].absolute == 153
    assert by[(0, 1)].absolute is None
    assert by[(2, 3)].titles == {"ca-ES": "El retorn de Goku", "en-US": "Goku returns"}
    c.close()


def test_tmdb_grupo_de_episodios(db):
    c, _ = _client(db, fakes.FakeTmdb())
    tmdb = Tmdb(c, fakes.TMDB_KEY)
    groups = tmdb.episode_groups("1001")
    assert groups[0]["type"] == "absoluto"
    cat = tmdb.catalog("1001", groups[0]["ordering"], ["ca-ES"])
    assert len(cat.episodes) == 153
    assert {e.season for e in cat.episodes} == {1}
    last = max(cat.episodes, key=lambda e: e.episode)
    assert (last.episode, last.absolute) == (153, 153)
    # Los títulos vienen del orden de emisión en cada idioma.
    assert cat.episodes[39 + 2].titles["ca-ES"] == "El retorn de Goku"
    c.close()


def test_tvdb_login_busqueda_y_paginas(db):
    t = fakes.FakeTvdb()
    c, _ = _client(db, t, "tvdb", "https://api4.thetvdb.com/v4")
    tv = Tvdb(c, fakes.TVDB_KEY)
    found = tv.search("Dragon Ball Z", "series", "cat")
    dbz = next(x for x in found if x.title == "Dragon Ball Z")
    assert dbz.provider_id == "81001" and "Bola de Drac Z" in dbz.titles
    cat = tv.catalog("81001", "absolute", ["ca-ES"])
    assert len(cat.episodes) == 155  # 2 especiales + 153, en dos páginas de 100
    assert sum(1 for p in t.paths() if p.endswith("/absolute")) == 3  # hasta una página vacía
    assert t.paths().count("/v4/login") == 1
    c.close()


# ---------------------------------------------------------------- puntuación


def test_similitud_de_titulos():
    assert title_similarity(["dragonball"], ["Dragon Ball"]) == 100
    assert title_similarity(["Bola de Drac"], ["Bola de Drac Z"]) < 95
    assert title_similarity(["Bola de Dràc"], ["bola de drac"]) == 100


def test_empate_crea_propuesta():
    subj = Subject(["The Office"], "series")
    a = Candidate("tmdb", "1", "series", "The Office", year=2001)
    b = Candidate("tmdb", "2", "series", "The Office", year=2005)
    assert decide(subj, [a, b], 80).action == "propose"
    assert decide(Subject(["The Office"], "series", 2005), [a, b], 80).action == "identify"


def test_misma_obra_en_dos_proveedores_no_es_ambigua():
    subj = Subject(["Akira"], "movie", 1988)
    a = Candidate("tmdb", "1", "movie", "Akira", year=1988)
    b = Candidate("tvdb", "9", "movie", "Akira", year=1988)
    assert decide(subj, [a, b], 80).action == "identify"


def test_pista_de_jellyfin_no_basta_sola():
    subj = Subject(["dragonball"], "series")
    wrong = Candidate("tmdb", "5001", "series", "Doraemon", hinted=True)
    right = Candidate("tmdb", "1000", "series", "Dragon Ball")
    assert score(subj, wrong) < 80  # la ventaja sola no llega al umbral
    d = decide(subj, [wrong, right], 80)
    assert d.action == "identify" and d.best[0].provider_id == "1000"


def test_demasiados_episodios_penaliza():
    subj = Subject(["Dragon Ball Z"], "series", episodes=153)
    kai = Candidate("tmdb", "1002", "series", "Dragon Ball Z", episode_count=5)
    assert score(subj, kai) == 80


# ---------------------------------------------------------------- mapeo


def _dbz():
    eps = []
    for s, n in {0: 2, 1: 39, 2: 35, 3: 33, 4: 46}.items():
        for e in range(1, n + 1):
            t = {"ca-ES": "El retorn de Goku"} if (s, e) == (2, 3) else {"ca-ES": f"Cap {s}-{e}"}
            eps.append(CatalogEpisode(s, e, titles=t))
    return fill_absolute(eps)


def test_mapeo_absoluto_numero_y_titulo():
    files = [
        FileParse(1, absolute=153),
        FileParse(2, season=2, episode=3),
        FileParse(3, season=2, title_guess="El retorn"),  # solo título: no llega a 85
        FileParse(4, season=2, title_guess="El retorn de Goku"),
        FileParse(5, season=1, episode=153),  # S01E153: en realidad es absoluto
        FileParse(6, season=2, episode=5, episode_title="El retorn de Goku"),  # discrepan
        FileParse(7, absolute=200),  # fuera del catálogo
        FileParse(8, absolute=41, absolute_end=42),
    ]
    m = map_files(files, _dbz())
    assert (m[1].season, m[1].episode, m[1].method) == (4, 46, "absolute")
    assert (m[2].season, m[2].episode, m[2].method, m[2].confidence) == (2, 3, "number", 1.0)
    assert 3 not in m
    assert (m[4].season, m[4].episode, m[4].method) == (2, 3, "title")
    assert (m[5].season, m[5].episode, m[5].method) == (4, 46, "absolute")
    assert (m[6].season, m[6].episode) == (2, 5) and m[6].confidence < 0.8
    assert 7 not in m
    assert (m[8].season, m[8].episode, m[8].episode_end) == (2, 2, 3)


def test_matriz_estados():
    eps = [CatalogEpisode(1, n, absolute=n) for n in range(1, 5)]
    maps = [
        {"group_id": 10, "file_id": 1, "season": 1, "episode": 1, "episode_end": None,
         "confidence": 1.0},
        {"group_id": 10, "file_id": 2, "season": 1, "episode": 2, "episode_end": 3,
         "confidence": 1.0},
        {"group_id": 10, "file_id": 3, "season": 1, "episode": 3, "episode_end": None,
         "confidence": 1.0},
        {"group_id": 20, "file_id": 4, "season": 1, "episode": 1, "episode_end": None,
         "confidence": 0.5},
        {"group_id": 20, "file_id": 5, "season": 1, "episode": 2, "episode_end": None,
         "confidence": 1.0},
        {"group_id": 20, "file_id": 6, "season": 1, "episode": 2, "episode_end": None,
         "confidence": 1.0},
        {"group_id": 20, "file_id": 7, "season": 9, "episode": 1, "episode_end": None,
         "confidence": 1.0},
    ]  # fmt: skip
    m = build_matrix(eps, [10, 20], maps, "ca-ES")
    states = [(r["cells"]["10"]["state"], r["cells"]["20"]["state"]) for r in m["rows"]]
    assert states == [
        ("present", "low"),
        ("present", "duplicate"),
        ("conflict", "missing"),
        ("missing", "missing"),
    ]
    assert m["orphans"] == {20: [7]}
    assert m["summary"]["10"]["missing"] == 1


# ---------------------------------------------------------------- Jellyfin


def test_jellyfin_parse_con_y_sin_rutas():
    items = jf.parse_items({"Items": fakes.jellyfin_items(), "TotalRecordCount": 5})
    assert [i.type for i in items] == ["Series", "Series", "Episode", "Movie"]  # sin Folder
    akira = items[-1]
    assert (akira.tmdb, akira.path, akira.year) == ("7001", None, 1988)
    assert jf.parse_items([{"Id": "x", "Type": "Series", "Name": "X"}])[0].path is None


@pytest.mark.parametrize(
    "bad", [{"foo": 1}, "texto", [{"Type": "Series"}], {"Items": [{"Id": "a"}]}]
)
def test_jellyfin_json_no_valido(bad):
    with pytest.raises(InvalidInputError):
        jf.parse_items(bad)


def _rows(items):
    return [dict(zip(
        ["item_id", "type", "name", "original_title", "series_id", "series_name", "path",
         "year", "season", "episode", "episode_end", "tmdb", "tvdb"],
        i.row("import", "t")[:13], strict=True,
    )) for i in items]  # fmt: skip


def test_jellyfin_empareja_por_cola_de_ruta_y_nombre():
    h = jf.Hints.build(_rows(jf.parse_items(fakes.jellyfin_items("/media"))))
    # Otra raíz: se empareja por la carpeta de la serie.
    assert h.match("/mnt/user/media/dragonball HD", [], ["dragonball"], "series") == {
        ("tmdb", "5001")
    }
    # Por un episodio: carpeta + fichero.
    z_sd = "/mnt/user/media/dragon ball/Dragon Ball Z/SD"
    assert h.match(z_sd, [f"{z_sd}/Bola de Drac Z 001 [SD].avi"], [], "series") == {
        ("tmdb", "1001")
    }
    # Una carpeta de variante sola («HD») no basta.
    assert h.match("/otra/cosa/HD", [], [], "series") == set()
    # Sin rutas: por nombre; y el tipo tiene que coincidir.
    assert h.match("/x/Akira (1988)", [], ["Akira"], "movie") == {("tmdb", "7001")}
    assert h.match("/x/Akira (1988)", [], ["Akira"], "series") == set()

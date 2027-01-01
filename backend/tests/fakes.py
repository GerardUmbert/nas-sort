"""Servidores falsos de TMDB, TheTVDB y Jellyfin para los tests (ninguno sale a la red).

Las respuestas son sintéticas pero con la forma documentada (ver el design de
add-metadata-identification). Cualquier petición que no reconozcan hace fallar el test.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import httpx

TMDB_KEY = "0123456789abcdef0123456789abcdef"
TVDB_KEY = "tvdb-secret-key-0000"
JELLYFIN_TOKEN = "jellyfin-session-token-0000"


def _words(text: str) -> list[str]:
    t = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return [w for w in re.split(r"[^a-z0-9]+", t.lower()) if w]


@dataclass
class Show:
    id: int
    names: dict[str, str]  # idioma → nombre ("en-US" obligatorio)
    original: str
    first_air: str
    seasons: dict[int, int]  # temporada → nº de episodios
    alt: list[str] = field(default_factory=list)
    episode_titles: dict[tuple[int, int, str], str] = field(default_factory=dict)
    popularity: float = 10.0
    movie: bool = False
    genres: tuple[int, ...] = (16,)  # 16 = Animation
    language: str = "ja"
    ratings: dict[str, str] = field(default_factory=dict)  # país → calificación

    def name(self, lang: str) -> str:
        return self.names.get(lang) or self.names["en-US"]

    def all_titles(self) -> list[str]:
        return [*self.names.values(), self.original, *self.alt]


SHOWS = [
    Show(
        1000,
        {"en-US": "Dragon Ball", "ca-ES": "Bola de Drac", "es-ES": "Dragon Ball"},
        "ドラゴンボール",
        "1986-02-26",
        {1: 20},
        alt=["Bola de Drac"],
        popularity=50,
    ),
    Show(
        1001,
        {"en-US": "Dragon Ball Z", "ca-ES": "Bola de Drac Z", "es-ES": "Dragon Ball Z"},
        "ドラゴンボールZ",
        "1989-04-26",
        {0: 2, 1: 39, 2: 35, 3: 33, 4: 46},
        alt=["Bola de Drac Z", "Dragon Ball Z (1989)"],
        popularity=80,
        ratings={"ES": "7", "US": "TV-Y7"},
        episode_titles={(2, 3, "ca-ES"): "El retorn de Goku", (2, 3, "en-US"): "Goku returns"},
    ),
    Show(
        1002,
        {"en-US": "Dragon Ball Z Kai", "ca-ES": "Bola de Drac Z Kai"},
        "ドラゴンボール改",
        "2009-04-05",
        {1: 5},
        alt=["Dragon Ball Kai"],
        popularity=40,
    ),
    Show(1003, {"en-US": "Dragon Ball GT"}, "ドラゴンボールGT", "1996-02-07", {1: 64}),
    Show(1004, {"en-US": "Dragon Ball Super"}, "ドラゴンボール超", "2015-07-05", {1: 131}),
    Show(
        2001,
        {"en-US": "The Office"},
        "The Office",
        "2001-07-09",
        {1: 6, 2: 6},
        genres=(35,),
        language="en",
        ratings={"GB": "15", "US": "TV-14"},
    ),
    Show(
        2002,
        {"en-US": "The Office"},
        "The Office",
        "2001-03-24",
        {1: 6, 2: 22},
        genres=(35,),
        language="en",
        ratings={"US": "TV-14"},
    ),
    Show(5001, {"en-US": "Doraemon"}, "ドラえもん", "1979-04-02", {1: 30}, ratings={"ES": "A/i"}),
    Show(
        7001,
        {"en-US": "Akira", "ca-ES": "Akira"},
        "AKIRA",
        "1988-07-16",
        {},
        movie=True,
        ratings={"US": "R", "ES": "18"},
    ),
]
BY_ID = {s.id: s for s in SHOWS}
GENRE_NAMES = {16: "Animation", 35: "Comedy"}
EPISODE_GROUP = "absgroup1001"


def _match(show: Show, query: str) -> bool:
    q = _words(query)
    qc = "".join(q)
    for t in show.all_titles():
        w = _words(t)
        if (q and all(x in w for x in q)) or (qc and qc in "".join(w)):
            return True
    return False


def _genres(s: Show) -> list[dict[str, Any]]:
    return [{"id": g, "name": GENRE_NAMES[g]} for g in s.genres]


def _c3(country: str) -> str:
    return {"US": "usa", "ES": "esp", "GB": "gbr"}[country]


def _json(data: Any, status: int = 200, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=data, headers=headers)


class Recorder(httpx.BaseTransport):
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.script: list[httpx.Response] = []  # respuestas forzadas (p. ej. 429), en orden

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.script:
            return self.script.pop(0)
        return self.route(request)

    def route(self, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Petición no grabada: {request.method} {request.url.path}")

    def paths(self) -> list[str]:
        return [r.url.path for r in self.calls]


class FakeTmdb(Recorder):
    def route(self, request: httpx.Request) -> httpx.Response:
        p = dict(request.url.params)
        auth = request.headers.get("Authorization", "")
        if p.get("api_key") != TMDB_KEY and not auth.startswith("Bearer eyJ"):
            return _json({"status_message": "Invalid API key"}, 401)
        path = request.url.path.removeprefix("/3")
        lang = p.get("language", "en-US")
        if path in ("/search/tv", "/search/movie"):
            movie = path.endswith("movie")
            res = []
            for s in SHOWS:
                if s.movie == movie and _match(s, p["query"]):
                    if movie:
                        res.append({"id": s.id, "title": s.name(lang),
                                    "original_title": s.original, "release_date": s.first_air,
                                    "popularity": s.popularity})  # fmt: skip
                    else:
                        res.append({"id": s.id, "name": s.name(lang), "original_name": s.original,
                                    "first_air_date": s.first_air, "popularity": s.popularity,
                                    "origin_country": ["JP"]})  # fmt: skip
            return _json({"page": 1, "results": res, "total_pages": 1, "total_results": len(res)})
        if m := re.fullmatch(r"/movie/(\d+)", path):
            s = BY_ID.get(int(m[1]))
            if not s or not s.movie:
                return _json({"status_message": "not found"}, 404)
            return _json({"id": s.id, "title": s.name(lang), "original_title": s.original,
                          "release_date": s.first_air, "runtime": 124,
                          "genres": _genres(s), "original_language": s.language})  # fmt: skip
        if m := re.fullmatch(r"/movie/(\d+)/release_dates", path):
            s = BY_ID[int(m[1])]
            res = [{"iso_3166_1": c, "release_dates": [
                {"certification": "", "type": 1, "release_date": s.first_air},
                {"certification": r, "type": 3, "release_date": s.first_air}]}
                   for c, r in s.ratings.items()]  # fmt: skip
            return _json({"id": s.id, "results": res})
        if m := re.fullmatch(r"/tv/(\d+)/content_ratings", path):
            s = BY_ID[int(m[1])]
            res = [{"iso_3166_1": c, "rating": r, "descriptors": []} for c, r in s.ratings.items()]
            return _json({"id": s.id, "results": res})
        if m := re.fullmatch(r"/movie/(\d+)/alternative_titles", path):
            s = BY_ID[int(m[1])]
            return _json({"id": s.id, "titles": [{"iso_3166_1": "ES", "title": t} for t in s.alt]})
        if m := re.fullmatch(r"/tv/(\d+)", path):
            s = BY_ID.get(int(m[1]))
            if not s or s.movie:
                return _json({"status_message": "not found"}, 404)
            seasons = [{"season_number": n, "episode_count": c, "name": f"Season {n}"}
                       for n, c in sorted(s.seasons.items())]  # fmt: skip
            return _json({
                "id": s.id, "name": s.name(lang), "original_name": s.original,
                "first_air_date": s.first_air, "seasons": seasons, "genres": _genres(s),
                "original_language": s.language,
                "number_of_seasons": len([n for n in s.seasons if n]),
                "number_of_episodes": sum(c for n, c in s.seasons.items() if n),
            })  # fmt: skip
        if m := re.fullmatch(r"/tv/(\d+)/season/(\d+)", path):
            s, n = BY_ID[int(m[1])], int(m[2])
            eps = []
            for e in range(1, s.seasons.get(n, 0) + 1):
                name = s.episode_titles.get((n, e, lang)) or f"{lang[:2]} {n}x{e:02d}"
                eps.append({"episode_number": e, "season_number": n, "name": name,
                            "air_date": f"{s.first_air[:4]}-01-01",
                            "id": s.id * 10000 + e})  # fmt: skip
            return _json({"_id": "x", "air_date": s.first_air, "episodes": eps})
        if m := re.fullmatch(r"/tv/(\d+)/alternative_titles", path):
            s = BY_ID[int(m[1])]
            return _json({"id": s.id, "results": [{"iso_3166_1": "ES", "title": t, "type": ""}
                                                   for t in s.alt]})  # fmt: skip
        if m := re.fullmatch(r"/tv/(\d+)/episode_groups", path):
            res = []
            if int(m[1]) == 1001:
                res = [{"id": EPISODE_GROUP, "name": "Absolute", "type": 2, "episode_count": 153,
                        "group_count": 1, "description": ""}]  # fmt: skip
            return _json({"id": int(m[1]), "results": res})
        if path == f"/tv/episode_group/{EPISODE_GROUP}":
            s = BY_ID[1001]
            eps, order = [], 0
            for n in sorted(x for x in s.seasons if x):
                for e in range(1, s.seasons[n] + 1):
                    eps.append({"order": order, "season_number": n, "episode_number": e,
                                "name": f"abs {order + 1}"})  # fmt: skip
                    order += 1
            return _json({"id": EPISODE_GROUP, "name": "Absolute", "type": 2,
                          "groups": [{"id": "g1", "name": "Season 1", "order": 1,
                                      "episodes": eps}]})  # fmt: skip
        return super().route(request)


class FakeTvdb(Recorder):
    def route(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v4")
        if path == "/login" and request.method == "POST":
            import json

            body = json.loads(request.content)
            if body.get("apikey") != TVDB_KEY:
                return _json({"status": "failure"}, 401)
            return _json({"status": "success", "data": {"token": "tvdb-token"}})
        if request.headers.get("Authorization") != "Bearer tvdb-token":
            return _json({"status": "failure"}, 401)
        p = dict(request.url.params)
        if path == "/search":
            res = [{"tvdb_id": str(s.id + 80000), "name": s.name("en-US"),
                    "year": s.first_air[:4], "aliases": s.alt,
                    "translations": {"spa": s.names.get("es-ES", s.name("en-US"))}}
                   for s in SHOWS if not s.movie and _match(s, p["query"])]  # fmt: skip
            return _json({"status": "success", "data": res})
        if m := re.fullmatch(r"/series/(\d+)/extended", path):
            s = BY_ID[int(m[1]) - 80000]
            return _json(
                {
                    "data": {
                        "name": s.name("en-US"),
                        "year": s.first_air[:4],
                        "aliases": [{"language": "spa", "name": a} for a in s.alt],
                        "genres": [{"id": g, "name": GENRE_NAMES[g]} for g in s.genres],
                        "originalLanguage": {"ja": "jpn", "en": "eng"}[s.language],
                        "contentRatings": [
                            {"name": r, "country": _c3(c)} for c, r in s.ratings.items()
                        ],
                    }
                }
            )
        if m := re.fullmatch(r"/series/(\d+)/episodes/(\w+)", path):
            s = BY_ID[int(m[1]) - 80000]
            page = int(p.get("page", 0))
            eps, absn = [], 0
            for n in sorted(s.seasons):
                for e in range(1, s.seasons[n] + 1):
                    if n:
                        absn += 1
                    eps.append({"seasonNumber": n, "number": e,
                                "absoluteNumber": absn if n else None,
                                "name": f"tvdb {n}x{e}", "aired": s.first_air})  # fmt: skip
            chunk = eps[page * 100 : (page + 1) * 100]
            return _json({"status": "success", "data": {"series": {"name": s.name("en-US")},
                                                         "episodes": chunk}})  # fmt: skip
        return super().route(request)


class FakeJellyfin(Recorder):
    def __init__(self, items: list[dict[str, Any]]) -> None:
        super().__init__()
        self.items = items

    def route(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            raise AssertionError("Jellyfin solo admite GET desde nas-sort")
        if f'Token="{JELLYFIN_TOKEN}"' not in request.headers.get("Authorization", ""):
            return _json({}, 401)
        if request.url.path != "/Items":
            return super().route(request)
        p = dict(request.url.params)
        start, limit = int(p.get("startIndex", 0)), int(p.get("limit", 100))
        return _json({"Items": self.items[start : start + limit],
                      "TotalRecordCount": len(self.items), "StartIndex": start})  # fmt: skip


class Deny(Recorder):
    pass


def jellyfin_items(prefix: str = "/media") -> list[dict[str, Any]]:
    """Lo que vería Jellyfin de la librería: mal identificada a propósito."""
    return [
        {"Id": "s1", "Type": "Series", "Name": "dragonball HD", "Path": f"{prefix}/dragonball HD",
         "ProviderIds": {"Tmdb": "5001"}},  # equivocado: Doraemon
        {"Id": "s2", "Type": "Series", "Name": "Dragon Ball Z",
         "Path": f"{prefix}/dragon ball/Dragon Ball Z", "ProviderIds": {"Tmdb": "1001"}},
        {"Id": "e1", "Type": "Episode", "Name": "Bola de Drac Z 001", "SeriesId": "s2",
         "SeriesName": "Dragon Ball Z", "ParentIndexNumber": 1, "IndexNumber": 1,
         "Path": f"{prefix}/dragon ball/Dragon Ball Z/SD/Bola de Drac Z 001 [SD].avi",
         "ProviderIds": {}},
        {"Id": "m1", "Type": "Movie", "Name": "Akira", "ProductionYear": 1988,
         "ProviderIds": {"Tmdb": "7001", "Imdb": "tt0094625"}},
        {"Id": "f1", "Type": "Folder", "Name": "ignorado"},
    ]  # fmt: skip


def transports(jellyfin: list[dict[str, Any]] | None = None) -> dict[str, Recorder]:
    return {
        "tmdb": FakeTmdb(),
        "tvdb": FakeTvdb(),
        "jellyfin": FakeJellyfin(jellyfin or jellyfin_items()),
    }


def factory(t: dict[str, Recorder]):
    return lambda provider: t.get(provider) or Deny()

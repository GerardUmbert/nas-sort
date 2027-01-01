"""TMDB v3 (https://developer.themoviedb.org). Endpoints contrastados en el design del cambio."""

from __future__ import annotations

from typing import Any

from nassort.services.metadata.http import DETAIL_TTL, SEARCH_TTL, HttpClient
from nassort.services.metadata.models import (
    Candidate,
    Catalog,
    CatalogEpisode,
    fill_absolute,
    year_of,
)

BASE_URL = "https://api.themoviedb.org/3"
# Tipos de grupo de episodios de TMDB.
GROUP_TYPES = {
    1: "emisión",
    2: "absoluto",
    3: "DVD",
    4: "digital",
    5: "arco",
    6: "producción",
    7: "TV",
}


def is_read_token(key: str) -> bool:
    """El token de lectura (v4) es un JWT; la clave v3 son 32 caracteres hexadecimales."""
    return key.count(".") == 2 and len(key) > 60


class Tmdb:
    provider = "tmdb"

    def __init__(self, http: HttpClient, key: str) -> None:
        self.http = http
        if is_read_token(key):
            self._headers = {"Authorization": f"Bearer {key}"}
            self._secret: dict[str, str] = {}
        else:
            self._headers = {}
            self._secret = {"api_key": key}

    def _get(self, path: str, params: dict[str, Any] | None = None, ttl=DETAIL_TTL) -> Any:
        return self.http.get(
            path, params, secret_params=self._secret, headers=self._headers, ttl=ttl
        )

    # ------------------------------------------------------------------ búsqueda

    def search(self, query: str, media_type: str, language: str) -> list[Candidate]:
        if media_type == "movie":
            data = self._get(
                "/search/movie",
                {"query": query, "language": language, "include_adult": "false", "page": 1},
                SEARCH_TTL,
            )
            return [self._movie_candidate(r) for r in (data or {}).get("results", [])]
        data = self._get(
            "/search/tv",
            {"query": query, "language": language, "include_adult": "false", "page": 1},
            SEARCH_TTL,
        )
        return [self._tv_candidate(r) for r in (data or {}).get("results", [])]

    @staticmethod
    def _tv_candidate(r: dict[str, Any]) -> Candidate:
        return Candidate(
            "tmdb",
            str(r["id"]),
            "series",
            r.get("name") or r.get("original_name") or "",
            original_title=r.get("original_name"),
            year=year_of(r.get("first_air_date")),
            popularity=float(r.get("popularity") or 0),
        )

    @staticmethod
    def _movie_candidate(r: dict[str, Any]) -> Candidate:
        return Candidate(
            "tmdb",
            str(r["id"]),
            "movie",
            r.get("title") or r.get("original_title") or "",
            original_title=r.get("original_title"),
            year=year_of(r.get("release_date")),
            popularity=float(r.get("popularity") or 0),
        )

    # ------------------------------------------------------------------ fichas

    def details(self, provider_id: str, media_type: str, language: str) -> Candidate | None:
        if media_type == "movie":
            data = self._get(f"/movie/{provider_id}", {"language": language})
            return self._movie_candidate(data) if data else None
        data = self._get(f"/tv/{provider_id}", {"language": language})
        if not data:
            return None
        c = self._tv_candidate(data)
        c.episode_count = _regular_episode_count(data)
        return c

    def alternative_titles(self, provider_id: str, media_type: str) -> set[str]:
        kind = "movie" if media_type == "movie" else "tv"
        data = self._get(f"/{kind}/{provider_id}/alternative_titles")
        rows = (data or {}).get("results") or (data or {}).get("titles") or []
        return {r["title"] for r in rows if r.get("title")}

    def episode_groups(self, provider_id: str) -> list[dict[str, Any]]:
        data = self._get(f"/tv/{provider_id}/episode_groups")
        out = []
        for g in (data or {}).get("results", []):
            out.append(
                {
                    "ordering": f"group:{g['id']}",
                    "name": g.get("name") or "",
                    "type": GROUP_TYPES.get(int(g.get("type") or 0), "otro"),
                    "episode_count": g.get("episode_count"),
                    "group_count": g.get("group_count"),
                }
            )
        return out

    # ------------------------------------------------------------------ catálogo

    def catalog(self, provider_id: str, ordering: str, languages: list[str]) -> Catalog | None:
        main = languages[0]
        data = self._get(f"/tv/{provider_id}", {"language": main})
        if not data:
            return None
        cat = Catalog(
            "tmdb",
            provider_id,
            ordering,
            "series",
            data.get("name") or data.get("original_name") or "",
            original_title=data.get("original_name"),
            year=year_of(data.get("first_air_date")),
        )
        # Títulos de episodio por idioma, en el orden de emisión.
        aired: dict[tuple[int, int], CatalogEpisode] = {}
        for s in data.get("seasons") or []:
            n = s.get("season_number")
            if n is None:
                continue
            for lang in languages:
                season = self._get(f"/tv/{provider_id}/season/{n}", {"language": lang})
                for e in (season or {}).get("episodes") or []:
                    key = (int(e.get("season_number", n)), int(e["episode_number"]))
                    ep = aired.setdefault(
                        key, CatalogEpisode(key[0], key[1], air_date=e.get("air_date"))
                    )
                    if e.get("name"):
                        ep.titles.setdefault(lang, e["name"])
        cat.titles = {data.get("name") or ""} | {data.get("original_name") or ""}
        cat.titles.discard("")

        if ordering.startswith("group:"):
            group = self._get(f"/tv/episode_group/{ordering.split(':', 1)[1]}")
            eps: list[CatalogEpisode] = []
            for g in sorted((group or {}).get("groups") or [], key=lambda g: g.get("order", 0)):
                season_no = int(g.get("order", 0))
                for e in sorted(g.get("episodes") or [], key=lambda e: e.get("order", 0)):
                    src = aired.get((int(e.get("season_number", -1)), int(e["episode_number"])))
                    titles = dict(src.titles) if src else {}
                    if not titles and e.get("name"):
                        titles[main] = e["name"]
                    eps.append(
                        CatalogEpisode(
                            season_no,
                            int(e.get("order", 0)) + 1,
                            titles=titles,
                            air_date=e.get("air_date"),
                        )
                    )
            cat.episodes = fill_absolute(eps)
        else:
            cat.episodes = fill_absolute(list(aired.values()))
        return cat

    def movie_catalog(self, provider_id: str, languages: list[str]) -> Catalog | None:
        data = self._get(f"/movie/{provider_id}", {"language": languages[0]})
        if not data:
            return None
        return Catalog(
            "tmdb",
            provider_id,
            "movie",
            "movie",
            data.get("title") or data.get("original_title") or "",
            original_title=data.get("original_title"),
            year=year_of(data.get("release_date")),
        )


def _regular_episode_count(data: dict[str, Any]) -> int | None:
    seasons = data.get("seasons")
    if seasons:
        return sum(int(s.get("episode_count") or 0) for s in seasons if s.get("season_number"))
    return data.get("number_of_episodes")

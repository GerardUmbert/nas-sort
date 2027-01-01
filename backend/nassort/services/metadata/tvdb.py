"""TheTVDB v4 (https://thetvdb.github.io/v4-api). Lectura tolerante: no todos los campos de la
respuesta están verificados (ver design del cambio)."""

from __future__ import annotations

import threading
from typing import Any

from nassort.services.metadata.http import DETAIL_TTL, SEARCH_TTL, HttpClient, ProviderAuthError
from nassort.services.metadata.models import (
    Candidate,
    Catalog,
    CatalogEpisode,
    WorkInfo,
    fill_absolute,
    year_of,
)

BASE_URL = "https://api4.thetvdb.com/v4"
SEASON_TYPES = {"aired": "official", "dvd": "dvd", "absolute": "absolute"}
MAX_PAGES = 50
# TheTVDB usa códigos de 3 letras.
LANG3 = {"ca": "cat", "es": "spa", "en": "eng", "fr": "fra", "de": "deu", "it": "ita", "ja": "jpn"}


# Países de 3 letras de TheTVDB → ISO 3166-1 alfa-2, como los usa Jellyfin.
COUNTRY2 = {
    "usa": "US", "esp": "ES", "gbr": "GB", "fra": "FR", "deu": "DE", "ita": "IT", "jpn": "JP",
    "can": "CA", "aus": "AU", "bra": "BR", "mex": "MX", "nld": "NL", "prt": "PT", "kor": "KR",
    "arg": "AR", "che": "CH", "aut": "AT", "bel": "BE", "dnk": "DK", "fin": "FI", "nor": "NO",
    "swe": "SE", "irl": "IE", "nzl": "NZ", "pol": "PL", "rus": "RU", "zaf": "ZA",
}  # fmt: skip


def lang3(code: str) -> str:
    return LANG3.get(code.split("-")[0].lower(), "eng")


def country2(code: str) -> str | None:
    c = code.strip().lower()
    if len(c) == 2 and c.isalpha():
        return c.upper()
    return COUNTRY2.get(c)


class Tvdb:
    provider = "tvdb"

    def __init__(self, http: HttpClient, key: str, pin: str = "") -> None:
        self.http = http
        self._key = key
        self._pin = pin
        self._token: str | None = None
        self._lock = threading.Lock()

    def _auth(self) -> dict[str, str]:
        with self._lock:
            if self._token is None:
                body: dict[str, str] = {"apikey": self._key}
                if self._pin:
                    body["pin"] = self._pin
                data = self.http.post("/login", body)
                token = ((data or {}).get("data") or {}).get("token")
                if not token:
                    raise ProviderAuthError("tvdb: el login no devolvió token. Revisa la clave.")
                self._token = token
            return {"Authorization": f"Bearer {self._token}"}

    def _get(self, path: str, params: dict[str, Any] | None = None, ttl=DETAIL_TTL) -> Any:
        return self.http.get(path, params, headers=self._auth(), ttl=ttl)

    def search(self, query: str, media_type: str, language: str) -> list[Candidate]:
        kind = "movie" if media_type == "movie" else "series"
        data = self._get("/search", {"query": query, "type": kind, "limit": 20}, SEARCH_TTL)
        return [self._candidate(r, media_type) for r in (data or {}).get("data") or []]

    @staticmethod
    def _candidate(r: dict[str, Any], media_type: str) -> Candidate:
        titles: set[str] = set()
        for a in r.get("aliases") or []:
            titles.add(a.get("name") if isinstance(a, dict) else str(a))
        trans = r.get("translations") or {}
        if isinstance(trans, dict):
            titles.update(str(v) for v in trans.values() if v)
        pid = str(r.get("tvdb_id") or r.get("id") or "").removeprefix("series-")
        pid = pid.removeprefix("movie-")
        return Candidate(
            "tvdb",
            pid,
            media_type,
            r.get("name") or "",
            year=year_of(r.get("year")) or year_of(r.get("first_air_time")),
            titles={t for t in titles if t},
        )

    def details(self, provider_id: str, media_type: str, language: str) -> Candidate | None:
        kind = "movies" if media_type == "movie" else "series"
        data = self._get(f"/{kind}/{provider_id}/extended", {"short": "true"})
        rec = (data or {}).get("data")
        if not rec:
            return None
        c = Candidate(
            "tvdb",
            provider_id,
            media_type,
            rec.get("name") or "",
            year=year_of(rec.get("year")) or year_of(rec.get("firstAired")),
        )
        for a in rec.get("aliases") or []:
            name = a.get("name") if isinstance(a, dict) else a
            if name:
                c.titles.add(str(name))
        return c

    def alternative_titles(self, provider_id: str, media_type: str) -> set[str]:
        c = self.details(provider_id, media_type, "eng")
        return c.titles if c else set()

    def episode_groups(self, provider_id: str) -> list[dict[str, Any]]:
        return [
            {"ordering": "aired", "name": "Emisión", "type": "emisión"},
            {"ordering": "dvd", "name": "DVD", "type": "DVD"},
            {"ordering": "absolute", "name": "Absoluto", "type": "absoluto"},
        ]

    def catalog(self, provider_id: str, ordering: str, languages: list[str]) -> Catalog | None:
        season_type = SEASON_TYPES.get(ordering, "official")
        eps: list[CatalogEpisode] = []
        series: dict[str, Any] = {}
        for page in range(MAX_PAGES):
            data = self._get(f"/series/{provider_id}/episodes/{season_type}", {"page": page})
            body = (data or {}).get("data") or {}
            series = series or body.get("series") or {}
            batch = body.get("episodes") or []
            if not batch:
                break
            for e in batch:
                season, number = e.get("seasonNumber"), e.get("number")
                if season is None or number is None:
                    continue
                titles = {languages[0]: e["name"]} if e.get("name") else {}
                eps.append(
                    CatalogEpisode(
                        int(season),
                        int(number),
                        absolute=e.get("absoluteNumber") or None,
                        titles=titles,
                        air_date=e.get("aired"),
                    )
                )
            # Si la respuesta trae `links`, se sigue `next`; si no, hasta una página vacía.
            links = (data or {}).get("links")
            if isinstance(links, dict) and not links.get("next"):
                break
        if not eps and not series:
            return None
        return Catalog(
            "tvdb",
            provider_id,
            ordering,
            "series",
            series.get("name") or "",
            year=year_of(series.get("year")) or year_of(series.get("firstAired")),
            episodes=fill_absolute(eps),
        )

    def work_info(self, provider_id: str, media_type: str, language: str) -> WorkInfo | None:
        """Géneros, idioma original y `contentRatings` de la ficha extendida (D-060, D-061).

        Es la misma petición que `details`, así que suele salir de la caché.
        """
        kind = "movies" if media_type == "movie" else "series"
        data = self._get(f"/{kind}/{provider_id}/extended", {"short": "true"})
        rec = (data or {}).get("data")
        if not rec:
            return None
        genres = [
            str(g.get("name"))
            for g in rec.get("genres") or []
            if isinstance(g, dict) and g.get("name")
        ]
        lang = rec.get("originalLanguage") or None
        low = {g.lower() for g in genres}
        info = WorkInfo(
            genres=genres,
            original_language=lang,
            anime="anime" in low or ("animation" in low and lang == "jpn"),
        )
        for r in rec.get("contentRatings") or []:
            if not isinstance(r, dict):
                continue
            country = country2(str(r.get("country") or ""))
            name = str(r.get("name") or "").strip()
            if country and name:
                info.ratings.setdefault(country, name)
        return info

    def movie_catalog(self, provider_id: str, languages: list[str]) -> Catalog | None:
        c = self.details(provider_id, "movie", lang3(languages[0]))
        if c is None:
            return None
        return Catalog("tvdb", provider_id, "movie", "movie", c.title, year=c.year)

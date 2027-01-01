"""Modelos comunes a todos los proveedores."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Candidate:
    provider: str  # tmdb | tvdb
    provider_id: str
    media_type: str  # series | movie
    title: str
    original_title: str | None = None
    year: int | None = None
    titles: set[str] = field(default_factory=set)
    episode_count: int | None = None
    popularity: float = 0.0
    hinted: bool = False  # Jellyfin da este ID para el grupo (D-030)

    @property
    def ref(self) -> tuple[str, str]:
        return (self.provider, self.provider_id)

    def all_titles(self) -> set[str]:
        out = {self.title, *self.titles}
        if self.original_title:
            out.add(self.original_title)
        return {t for t in out if t}

    def to_dict(self, score: float | None = None) -> dict[str, Any]:
        d: dict[str, Any] = {
            "provider": self.provider,
            "provider_id": self.provider_id,
            "media_type": self.media_type,
            "title": self.title,
            "original_title": self.original_title,
            "year": self.year,
            "episode_count": self.episode_count,
            "hinted": self.hinted,
            "titles": sorted(self.titles)[:12],
        }
        if score is not None:
            d["score"] = round(score, 1)
        return d


@dataclass
class CatalogEpisode:
    season: int
    episode: int
    absolute: int | None = None
    titles: dict[str, str] = field(default_factory=dict)  # idioma → título
    air_date: str | None = None


@dataclass
class Catalog:
    provider: str
    provider_id: str
    ordering: str
    media_type: str
    title: str
    original_title: str | None = None
    year: int | None = None
    titles: set[str] = field(default_factory=set)
    episodes: list[CatalogEpisode] = field(default_factory=list)


@dataclass
class WorkInfo:
    """Datos para clasificar una obra (D-060, D-061)."""

    genres: list[str] = field(default_factory=list)
    original_language: str | None = None
    anime: bool = False
    ratings: dict[str, str] = field(default_factory=dict)  # país ISO 3166-1 alfa-2 → calificación


def year_of(date: Any) -> int | None:
    if isinstance(date, int):
        return date if 1800 < date < 3000 else None
    if isinstance(date, str) and len(date) >= 4 and date[:4].isdigit():
        return int(date[:4])
    return None


def fill_absolute(episodes: list[CatalogEpisode]) -> list[CatalogEpisode]:
    """Numera en absoluto las temporadas ≥ 1 en orden si el proveedor no lo da (D-032)."""
    eps = sorted(episodes, key=lambda e: (e.season, e.episode))
    if any(e.absolute for e in eps if e.season >= 1):
        return eps
    n = 0
    for e in eps:
        if e.season >= 1:
            n += 1
            e.absolute = n
    return eps

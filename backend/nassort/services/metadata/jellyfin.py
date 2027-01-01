"""Jellyfin en solo lectura, como pista (D-030). Solo `GET /Items`; nada de administración."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from nassort.services.errors import InvalidInputError
from nassort.services.grouping import is_generic
from nassort.services.metadata.http import HttpClient, ProviderError
from nassort.services.parser import norm_key, parse_folder

TYPES = ("Series", "Movie", "Episode")
PAGE = 500
MAX_ITEMS = 2_000_000


@dataclass
class JellyfinItem:
    item_id: str
    type: str
    name: str | None
    original_title: str | None
    series_id: str | None
    series_name: str | None
    path: str | None
    year: int | None
    season: int | None
    episode: int | None
    episode_end: int | None
    tmdb: str | None
    tvdb: str | None

    def row(self, origin: str, ts: str) -> tuple:
        return (
            self.item_id, self.type, self.name, self.original_title, self.series_id,
            self.series_name, self.path, self.year, self.season, self.episode, self.episode_end,
            self.tmdb, self.tvdb, origin, ts,
        )  # fmt: skip


def _int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _str(v: Any) -> str | None:
    return v if isinstance(v, str) and v else None


def _provider_id(ids: dict[str, Any], name: str) -> str | None:
    for k, v in ids.items():
        if k.lower() == name and v not in (None, ""):
            return str(v)
    return None


def parse_items(data: Any) -> list[JellyfinItem]:
    """Valida todo el JSON antes de devolver nada. Acepta `{"Items": [...]}` o una lista."""
    if isinstance(data, dict) and isinstance(data.get("Items"), list):
        raw = data["Items"]
    elif isinstance(data, list):
        raw = data
    else:
        raise InvalidInputError("El JSON debe ser la respuesta de /Items (con «Items») o una lista")
    if len(raw) > MAX_ITEMS:
        raise InvalidInputError(f"Demasiados elementos (máximo {MAX_ITEMS})")
    out: list[JellyfinItem] = []
    for i, it in enumerate(raw):
        if not isinstance(it, dict) or not _str(it.get("Id")) or not _str(it.get("Type")):
            raise InvalidInputError(f"Elemento {i}: falta «Id» o «Type»")
        if it["Type"] not in TYPES:
            continue
        ids = it.get("ProviderIds") if isinstance(it.get("ProviderIds"), dict) else {}
        path = _str(it.get("Path"))
        if path is None:
            sources = it.get("MediaSources")
            if isinstance(sources, list) and sources and isinstance(sources[0], dict):
                path = _str(sources[0].get("Path"))
        out.append(
            JellyfinItem(
                it["Id"], it["Type"], _str(it.get("Name")), _str(it.get("OriginalTitle")),
                _str(it.get("SeriesId")), _str(it.get("SeriesName")), path,
                _int(it.get("ProductionYear")), _int(it.get("ParentIndexNumber")),
                _int(it.get("IndexNumber")), _int(it.get("IndexNumberEnd")),
                _provider_id(ids, "tmdb"), _provider_id(ids, "tvdb"),
            )
        )  # fmt: skip
    return out


def auth_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": (
            'MediaBrowser Client="nas-sort", Device="nas-sort", DeviceId="nas-sort",'
            f' Version="0.1", Token="{token}"'
        )
    }


class JellyfinClient:
    provider = "jellyfin"

    def __init__(self, http: HttpClient, token: str) -> None:
        self.http = http
        self._headers = auth_headers(token)

    def items(self) -> Iterator[list[JellyfinItem]]:
        start = 0
        while start < MAX_ITEMS:
            params = {
                "recursive": "true",
                "includeItemTypes": ",".join(TYPES),
                "fields": "Path,ProviderIds,OriginalTitle,MediaSources",
                "enableImages": "false",
                "startIndex": start,
                "limit": PAGE,
            }
            data = self.http.get("/Items", params, headers=self._headers, ttl=None)
            if data is None:
                raise ProviderError("jellyfin: /Items no encontrado. ¿La URL es correcta?")
            batch = parse_items(data)
            raw = data.get("Items") if isinstance(data, dict) else data
            yield batch
            total = data.get("TotalRecordCount") if isinstance(data, dict) else None
            start += len(raw or [])
            if not raw or (isinstance(total, int) and start >= total):
                return


# ---------------------------------------------------------------------- emparejamiento


def _distinctive(dir_path: str) -> bool:
    """Una sola carpeta basta para emparejar si no es de variante, temporada ni genérica."""
    name = dir_path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    info = parse_folder(name)
    return bool(info.words) and not (info.is_variant_only or info.is_season or is_generic(info))


def path_tail(path: str, n: int) -> tuple[str, ...]:
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    return tuple(p.lower() for p in parts[-n:]) if len(parts) >= n else ()


@dataclass
class Hints:
    """Índice en memoria de lo importado de Jellyfin para emparejar grupos."""

    by_dir: dict[tuple[str, ...], set[str]]  # cola de ruta de la serie → ids de serie
    by_file: dict[tuple[str, ...], str]  # cola de ruta de un episodio → id de su serie
    by_name: dict[str, set[str]]  # nombre normalizado → ids de serie/película
    ids: dict[str, tuple[str | None, str | None, str]]  # id → (tmdb, tvdb, tipo)

    @classmethod
    def build(cls, rows: list[dict[str, Any]]) -> Hints:
        h = cls({}, {}, {}, {})
        for r in rows:
            if r["type"] in ("Series", "Movie"):
                h.ids[r["item_id"]] = (r["tmdb"], r["tvdb"], r["type"])
                for name in (r["name"], r["original_title"]):
                    if name:
                        h.by_name.setdefault(norm_key(name), set()).add(r["item_id"])
                if r["path"]:
                    # Una película es un fichero: su carpeta es la del grupo.
                    p = r["path"] if r["type"] == "Series" else r["path"].rsplit("/", 1)[0]
                    for n in (2, 1):
                        tail = path_tail(p, n)
                        if tail:
                            h.by_dir.setdefault(tail, set()).add(r["item_id"])
            elif r["type"] == "Episode" and r["path"] and r["series_id"]:
                tail = path_tail(r["path"], 2)
                if tail:
                    h.by_file[tail] = r["series_id"]
        return h

    def match(
        self, dir_path: str, file_paths: list[str], names: list[str], media_type: str
    ) -> set[tuple[str, str]]:
        """IDs de proveedor que Jellyfin asocia a un grupo: por ruta y, si no, por nombre."""
        want = "Movie" if media_type == "movie" else "Series"
        found: set[str] = set()
        tail2 = path_tail(dir_path, 2)
        if tail2 and tail2 in self.by_dir:
            found |= self.by_dir[tail2]
        for fp in file_paths:
            sid = self.by_file.get(path_tail(fp, 2))
            if sid:
                found.add(sid)
        if not found:
            tail1 = path_tail(dir_path, 1)
            if tail1 and _distinctive(dir_path) and tail1 in self.by_dir:
                found |= self.by_dir[tail1]
        if not found:
            for n in names:
                found |= self.by_name.get(norm_key(n), set())
        out: set[tuple[str, str]] = set()
        for item_id in found:
            tmdb, tvdb, kind = self.ids.get(item_id, (None, None, ""))
            if kind != want:
                continue
            if tmdb:
                out.add(("tmdb", tmdb))
            if tvdb:
                out.add(("tvdb", tvdb))
        return out

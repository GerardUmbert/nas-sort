"""Agrupación en series × variantes (D-027, D-028). Función pura: sin BD ni disco.

Reglas (design de add-media-parsing):
1. La carpeta del grupo es la carpeta del vídeo subiendo mientras sea de temporada.
2. Si su nombre sin etiquetas ni años queda vacío o sus palabras están en el del padre, la serie
   es el padre y la carpeta aporta la variante (`Dragon Ball Z/HD`).
3. Si no, la carpeta es la serie y sus etiquetas la variante (`dragonball HD`).
4. Vídeos con títulos distintos en una misma carpeta (carpetas planas) se separan por título.
5. Las carpetas antecesoras aportan contexto (idioma).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from nassort.services.parser import (
    FolderInfo,
    Parsed,
    norm_key,
    parse_filename,
    parse_folder,
    resolve_with_context,
    variant_label,
)

GroupKey = tuple[str, str, str, str]  # (carpeta, clave de serie, variante auto, tipo)


@dataclass(frozen=True)
class FileRow:
    id: int
    relpath: str
    parent: str
    kind: str


@dataclass
class GroupSpec:
    key: GroupKey
    label: str
    variant: str
    media_type: str
    year: int | None
    source_dir: str
    context: dict[str, Any] = field(default_factory=dict)
    files: list[tuple[int, str]] = field(default_factory=list)  # (file_id, rol)


@dataclass
class Analysis:
    parses: dict[int, Parsed]
    groups: dict[GroupKey, GroupSpec]
    assignment: dict[int, tuple[GroupKey, str]]


@lru_cache(maxsize=65536)
def _folder(name: str) -> FolderInfo:
    return parse_folder(name)


def _split(path: str) -> list[str]:
    return path.split("/") if path else []


@dataclass
class _DirSeries:
    label: str | None  # None → la serie sale del título de cada fichero
    variant: str
    year: int | None
    context_langs: list[str]


# Palabras de carpetas "cajón de sastre": no dan nombre de serie, solo contexto.
GENERIC_WORDS = {
    "anime", "animes", "serie", "series", "seriess", "tv", "shows", "show", "videos", "video",
    "media", "multimedia", "descargas", "descarga", "downloads", "download", "nuevo", "nuevos",
    "nueva", "nuevas", "new", "nou", "nous", "varios", "varias", "varis", "misc", "otros",
    "otras", "altres", "pendientes", "pendents", "pendiente", "temp", "tmp", "completed",
    "complete", "incoming", "torrents", "torrent", "pelis", "peliculas", "pelicules", "movies",
    "cine", "infantil", "infantiles", "dibujos", "dibuixos", "animados", "animats", "catala",
    "castellano", "espanol", "ordenar", "por", "per", "sin", "sense", "de", "y", "i", "the",
    "and", "hd", "sd", "old", "viejo", "vell", "backup", "copia", "disco", "disk", "usb",
}  # fmt: skip


def is_generic(f: FolderInfo) -> bool:
    return bool(f.words) and all(w in GENERIC_WORDS or w.isdigit() for w in f.words)


def _dir_series(gdir: str) -> _DirSeries:
    comps = _split(gdir)
    infos = [_folder(c) for c in comps]
    langs: list[str] = []
    for f in infos:
        for lang in f.tags.get("language", []):
            if lang not in langs:
                langs.append(lang)
    if not infos:
        return _DirSeries(None, "", None, langs)
    g = infos[-1]
    if is_generic(g):
        return _DirSeries(None, variant_label(g.tags, None), None, langs)
    par = infos[-2] if len(infos) >= 2 else None
    if par is not None and (is_generic(par) or not par.words):
        par = None
    if not g.words or (par is not None and set(g.words) <= set(par.words)):
        variant = variant_label(g.tags, g.year) or g.title
        if par is not None:
            return _DirSeries(par.title, variant, par.year, langs)
        return _DirSeries(None, variant, None, langs)
    return _DirSeries(g.title, variant_label(g.tags, None), g.year, langs)


def analyze(files: list[FileRow]) -> Analysis:
    parses: dict[int, Parsed] = {}
    groups: dict[GroupKey, GroupSpec] = {}
    assignment: dict[int, tuple[GroupKey, str]] = {}

    # 1) Parsear todo con su contexto de carpeta.
    gdir_of: dict[int, str] = {}
    for f in files:
        name = f.relpath.rsplit("/", 1)[-1]
        comps = _split(f.parent)
        infos = [_folder(c) for c in comps]
        p = resolve_with_context(parse_filename(name), infos)
        parses[f.id] = p
        # Las carpetas de temporada no crean grupos, estén donde estén (Serie/Season 1/1080p).
        gdir_of[f.id] = "/".join(c for c, i in zip(comps, infos, strict=True) if not i.is_season)

    videos = [f for f in files if f.kind == "video"]
    by_gdir: dict[str, list[FileRow]] = defaultdict(list)
    for f in videos:
        by_gdir[gdir_of[f.id]].append(f)

    # 2) Grupos por carpeta.
    dir_groups: dict[str, list[GroupKey]] = defaultdict(list)  # carpeta real → grupos
    title_group: dict[tuple[str, str], GroupKey] = {}  # (gdir, clave título) → grupo

    for gdir in sorted(by_gdir):
        ds = _dir_series(gdir)
        members = by_gdir[gdir]
        episodes = [f for f in members if parses[f.id].media_type == "episode"]
        movies = [f for f in members if parses[f.id].media_type != "episode"]

        title_counts = Counter(norm_key(parses[f.id].title or "") for f in episodes)
        title_counts.pop("", None)
        split = ds.label is None or (
            len(title_counts) >= 2 and sum(1 for c in title_counts.values() if c >= 2) >= 2
        )

        for f in episodes:
            p = parses[f.id]
            if p.is_sample:
                continue
            if split:
                tkey = norm_key(p.title or "") or norm_key(ds.label or "sin titulo")
                label = _common_title(episodes, parses, tkey) or ds.label or "Sin título"
            else:
                tkey = norm_key(ds.label or "")
                label = ds.label or "Sin título"
            key: GroupKey = (gdir, tkey, ds.variant, "series")
            spec = groups.get(key)
            if spec is None:
                spec = groups[key] = GroupSpec(
                    key, label, ds.variant, "series", ds.year, gdir,
                    {"languages": ds.context_langs},
                )  # fmt: skip
            spec.files.append((f.id, "video"))
            assignment[f.id] = (key, "video")
            title_group[(gdir, norm_key(p.title or ""))] = key
            if key not in dir_groups[f.parent]:
                dir_groups[f.parent].append(key)

        for f in movies:
            p = parses[f.id]
            if p.is_sample:
                continue
            label = p.title or f.relpath.rsplit("/", 1)[-1]
            tkey = norm_key(label) + (str(p.year) if p.year else "")
            key = (gdir, tkey, variant_label(p.tags, None), "movie")
            spec = groups.get(key)
            if spec is None:
                spec = groups[key] = GroupSpec(
                    key, label, key[2], "movie", p.year, gdir, {"languages": ds.context_langs}
                )
            spec.files.append((f.id, "video"))
            assignment[f.id] = (key, "video")
            if key not in dir_groups[f.parent]:
                dir_groups[f.parent].append(key)

    # 3) Títulos de fichero más comunes (pista de búsqueda para la fase 3).
    for spec in groups.values():
        titles = Counter(parses[fid].title for fid, _ in spec.files if parses[fid].title)
        spec.context["titles"] = [t for t, _ in titles.most_common(3)]
        tags: Counter[str] = Counter()
        for fid, _ in spec.files:
            for lang in parses[fid].tags.get("language", []):
                tags[lang] += 1
        spec.context["file_languages"] = [t for t, _ in tags.most_common()]

    # 4) Subtítulos e imágenes: al grupo de los vídeos de su carpeta.
    for f in files:
        if f.kind not in ("subtitle", "image") or f.id in assignment:
            continue
        candidates = dir_groups.get(f.parent) or dir_groups.get(gdir_of[f.id]) or []
        if not candidates:
            continue
        key = candidates[0]
        if len(candidates) > 1:
            tkey = norm_key(parses[f.id].title or "")
            key = title_group.get((gdir_of[f.id], tkey), candidates[0])
        groups[key].files.append((f.id, f.kind))
        assignment[f.id] = (key, f.kind)

    return Analysis(parses, groups, assignment)


def _common_title(episodes: list[FileRow], parses: dict[int, Parsed], tkey: str) -> str | None:
    titles = Counter(
        parses[f.id].title
        for f in episodes
        if parses[f.id].title and norm_key(parses[f.id].title) == tkey
    )
    return titles.most_common(1)[0][0] if titles else None

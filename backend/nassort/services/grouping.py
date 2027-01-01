"""Agrupación en series × variantes (D-027, D-028). Función pura: sin BD ni disco.

Reglas (design de add-media-parsing):
1. La carpeta del grupo es la carpeta del vídeo subiendo mientras sea de temporada.
2. Si su nombre sin etiquetas ni años queda vacío o sus palabras están en el del padre, la serie
   es el padre y la carpeta aporta la variante (`Dragon Ball Z/HD`).
3. Si no, la carpeta es la serie y sus etiquetas la variante (`dragonball HD`).
4. Vídeos sueltos con títulos distintos en una misma carpeta (carpetas planas) se separan por
   título; los de sus subcarpetas de temporada son de la serie de la carpeta (D-055).
5. Las carpetas antecesoras aportan contexto (idioma).
6. Dos carpetas con la misma temporada y etiquetas distintas dan variantes (D-056).
7. Si los vídeos de una carpeta empiezan por números distintos, ese es el episodio (D-052).
8. Los extras van al grupo de su serie con rol `extra` (D-054).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from nassort.services.parser import (
    FolderInfo,
    Parsed,
    leading_number,
    norm_key,
    parse_filename,
    parse_folder,
    resolve_with_context,
    variant_label,
)

# Consenso del número inicial (D-052).
LEADING_MIN_VIDEOS = 3
LEADING_DISTINCT = 0.8
_LOOSE_RULES = ("absoluto", "absoluto-ambiguo")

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
    infos_of: dict[int, list[FolderInfo]] = {}
    for f in files:
        name = f.relpath.rsplit("/", 1)[-1]
        comps = _split(f.parent)
        infos = infos_of[f.id] = [_folder(c) for c in comps]
        parses[f.id] = resolve_with_context(parse_filename(name), infos)
        # Las carpetas de temporada no crean grupos, estén donde estén (Serie/Season 1/1080p), y
        # la de extras que contiene el fichero tampoco.
        last = len(comps) - 1
        gdir_of[f.id] = "/".join(
            c for n, (c, i) in enumerate(zip(comps, infos, strict=True))
            if not i.is_season and not (n == last and i.is_extras)
        )  # fmt: skip

    _leading_consensus(files, parses, infos_of)

    videos = [f for f in files if f.kind == "video"]
    by_gdir: dict[str, list[FileRow]] = defaultdict(list)
    for f in videos:
        by_gdir[gdir_of[f.id]].append(f)

    # 2) Grupos por carpeta.
    dir_groups: dict[str, list[GroupKey]] = defaultdict(list)  # carpeta real → grupos
    title_group: dict[tuple[str, str], GroupKey] = {}  # (gdir, clave título) → grupo
    gdir_keys: dict[str, list[GroupKey]] = defaultdict(list)  # gdir → sus grupos

    def add(key: GroupKey, f: FileRow, role: str, make: Callable[[], GroupSpec]) -> None:
        spec = groups.get(key)
        if spec is None:
            spec = groups[key] = make()
            gdir_keys[key[0]].append(key)
        spec.files.append((f.id, role))
        assignment[f.id] = (key, role)
        if key not in dir_groups[f.parent]:
            dir_groups[f.parent].append(key)

    for gdir in sorted(by_gdir):
        ds = _dir_series(gdir)
        members = [f for f in by_gdir[gdir] if not parses[f.id].is_sample]
        episodes = [f for f in members if parses[f.id].media_type == "episode"]
        extras = [f for f in members if parses[f.id].media_type == "extra"]
        movies = [f for f in members if parses[f.id].media_type not in ("episode", "extra")]
        season_variant = _season_variants(episodes, infos_of)

        # Solo los vídeos sueltos de la carpeta se separan por título (D-055).
        loose = [f for f in episodes if ds.label is None or f.parent == gdir]
        title_counts = Counter(norm_key(parses[f.id].title or "") for f in loose)
        title_counts.pop("", None)
        split = ds.label is None or (
            len(title_counts) >= 2 and sum(1 for c in title_counts.values() if c >= 2) >= 2
        )

        for f in episodes:
            p = parses[f.id]
            if split and (ds.label is None or f.parent == gdir):
                tkey = norm_key(p.title or "") or norm_key(ds.label or "sin titulo")
                label = _common_title(episodes, parses, tkey) or ds.label or "Sin título"
            else:
                tkey = norm_key(ds.label or "")
                label = ds.label or "Sin título"
            variant = " · ".join(v for v in (ds.variant, season_variant.get(f.id, "")) if v)
            key: GroupKey = (gdir, tkey, variant, "series")
            add(key, f, "video", lambda key=key, label=label, variant=variant, ds=ds: GroupSpec(
                key, label, variant, "series", ds.year, key[0], {"languages": ds.context_langs},
            ))  # fmt: skip
            title_group[(gdir, norm_key(p.title or ""))] = key

        def add_movie(f: FileRow, ds: _DirSeries = ds, gdir: str = gdir) -> None:
            p = parses[f.id]
            label = p.title or f.relpath.rsplit("/", 1)[-1]
            tkey = norm_key(label) + (str(p.year) if p.year else "")
            key = (gdir, tkey, variant_label(p.tags, None), "movie")
            add(key, f, "video", lambda: GroupSpec(
                key, label, key[2], "movie", p.year, gdir, {"languages": ds.context_langs}
            ))  # fmt: skip

        for f in movies:
            add_movie(f)

        # Extras: al grupo de la serie de la carpeta, o a su única película (D-054).
        here = gdir_keys[gdir]
        series = sorted(
            (k for k in here if k[3] == "series"), key=lambda k: (k[2] != ds.variant, k)
        )
        films = [k for k in here if k[3] == "movie"]
        host = series[0] if series else films[0] if len(films) == 1 else None
        for f in extras:
            if host is None:
                add_movie(f)
            else:
                add(host, f, "extra", lambda host=host: groups[host])

    # 3) Títulos de fichero más comunes (pista de búsqueda para la fase 3).
    for spec in groups.values():
        titles = Counter(
            parses[fid].title for fid, role in spec.files if role == "video" and parses[fid].title
        )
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


def _leading_consensus(
    files: list[FileRow], parses: dict[int, Parsed], infos_of: dict[int, list[FolderInfo]]
) -> None:
    """Carpetas que numeran por delante (`01 …`, `02 …`): el número inicial es el episodio."""
    by_parent: dict[str, list[FileRow]] = defaultdict(list)
    for f in files:
        if f.kind in ("video", "subtitle"):
            by_parent[f.parent].append(f)
    for members in by_parent.values():
        names = {f.id: f.relpath.rsplit("/", 1)[-1] for f in members}
        leads = [leading_number(names[f.id]) for f in members if f.kind == "video"]
        nums = [n for n in leads if n is not None]
        if len(nums) < LEADING_MIN_VIDEOS or len(set(nums)) < LEADING_DISTINCT * len(nums):
            continue
        for f in members:
            if parses[f.id].rule.split("+")[0] not in _LOOSE_RULES:
                continue
            p = parse_filename(names[f.id], prefer_leading=True)
            parses[f.id] = resolve_with_context(p, infos_of[f.id])


def _season_variants(
    episodes: list[FileRow], infos_of: dict[int, list[FolderInfo]]
) -> dict[int, str]:
    """Variante de las carpetas de temporada repetidas (`Season 01` y `Season 01 Catala`)."""
    folder_of: dict[int, FolderInfo] = {}
    names: dict[int | None, set[str]] = defaultdict(set)
    for f in episodes:
        sf = next((i for i in reversed(infos_of[f.id]) if i.is_season), None)
        if sf is not None:
            folder_of[f.id] = sf
            names[sf.season].add(sf.name)
    out: dict[int, str] = {}
    for fid, sf in folder_of.items():
        if len(names[sf.season]) >= 2 and sf.tags:
            out[fid] = variant_label(sf.tags, None)
    return out


def _common_title(episodes: list[FileRow], parses: dict[int, Parsed], tkey: str) -> str | None:
    titles = Counter(
        parses[f.id].title
        for f in episodes
        if parses[f.id].title and norm_key(parses[f.id].title) == tkey
    )
    return titles.most_common(1)[0][0] if titles else None

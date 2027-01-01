"""Planificador determinista (D-034, D-035, D-036; layout `versions`: D-042; extras: D-054;
bibliotecas y calificación: D-058, D-061).

Puro: no toca BD ni disco.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape

from nassort.services.parser import split_subtitle_suffix

NAME_MAX = 255
PATH_MAX = 4096
LOW = 0.8
SMALL_FILE_MAX = 20 * 1024 * 1024  # igual que el FS Guard
SERIES_DIR = "Series"
MOVIES_DIR = "Movies"
POSTER_NAMES = {"folder", "poster", "cover"}
FANART_NAMES = {"fanart", "backdrop", "background"}
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")


# ---------------------------------------------------------------------- nombres


def sanitize(name: str) -> str:
    s = _SPACES.sub(" ", _FORBIDDEN.sub(" ", name)).strip(" .")
    return s or "_"


def fit(title: str, suffix: str, limit: int = NAME_MAX) -> tuple[str, bool]:
    """`title + suffix` en ≤ `limit` bytes UTF-8, acortando solo el título."""
    if len((title + suffix).encode()) <= limit:
        return title + suffix, False
    room = max(1, limit - len(suffix.encode()))
    cut = title.encode()[:room].decode("utf-8", errors="ignore").rstrip(" .")
    return (cut or "_") + suffix, True


# ---------------------------------------------------------------------- entrada


@dataclass
class PlanFile:
    file_id: int
    relpath: str  # relativa a la raíz de origen
    abs_path: str  # objetivo del symlink (ruta del share, D-019)
    size: int
    mtime_ns: int
    kind: str  # rol en el grupo: video | extra | subtitle | image | other
    season: int | None = None
    episode: int | None = None
    episode_end: int | None = None
    confidence: float | None = None

    @property
    def parent(self) -> str:
        return self.relpath.rsplit("/", 1)[0] if "/" in self.relpath else ""

    @property
    def name(self) -> str:
        return self.relpath.rsplit("/", 1)[-1]

    @property
    def stem_ext(self) -> tuple[str, str]:
        n = self.name
        dot = n.rfind(".")
        return (n[:dot], n[dot + 1 :].lower()) if dot > 0 else (n, "")


@dataclass
class PlanGroup:
    group_id: int
    label: str
    variant: str
    media_type: str  # series | movie
    provider: str
    provider_id: str
    title: str
    year: int | None
    source_dir: str
    files: list[PlanFile] = field(default_factory=list)
    library: str = ""  # carpeta de la biblioteca (D-058); vacía: Series o Movies
    rating: str | None = None  # valor de <mpaa> (D-061)


@dataclass
class Op:
    op: str  # mkdir | symlink | copy_small_file | write_nfo
    dst: str  # relativa a la raíz de destino
    src_file_id: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    conflict: str | None = None
    warning: str | None = None

    def key(self) -> tuple:
        return (self.dst.split("/"), self.op)


@dataclass
class Plan:
    ops: list[Op]
    stats: dict[str, int]
    hash: str
    blocked: bool


# ---------------------------------------------------------------------- NFO


def tvshow_nfo(
    title: str, year: int | None, provider: str, pid: str, rating: str | None = None
) -> str:
    return _nfo("tvshow", title, year, provider, pid, rating)


def movie_nfo(
    title: str, year: int | None, provider: str, pid: str, rating: str | None = None
) -> str:
    return _nfo("movie", title, year, provider, pid, rating)


def _nfo(
    root: str, title: str, year: int | None, provider: str, pid: str, rating: str | None = None
) -> str:
    lines = [
        '<?xml version="1.0" encoding="utf-8" standalone="yes"?>',
        f"<{root}>",
        f"  <title>{escape(title)}</title>",
    ]
    if year:
        lines.append(f"  <year>{year}</year>")
    if rating:
        lines.append(f"  <mpaa>{escape(rating)}</mpaa>")
    lines += [
        f'  <uniqueid type="{provider}" default="true">{escape(pid)}</uniqueid>',
        f"  <{provider}id>{escape(pid)}</{provider}id>",
        f"</{root}>",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------- plan


def _folder_base(g: PlanGroup) -> str:
    year = f" ({g.year})" if g.year else ""
    return sanitize(f"{g.title}{year} [{g.provider}id-{g.provider_id}]")


def _variant_suffixes(groups: list[PlanGroup]) -> dict[int, str]:
    """Sufijo de variante por grupo: vacío si la obra solo tiene una; único dentro de la obra."""
    if len(groups) == 1:
        return {groups[0].group_id: ""}
    labels = {g.group_id: sanitize(g.variant or g.label) for g in groups}
    counts = Counter(labels.values())
    return {gid: f"{lab} {gid}" if counts[lab] > 1 else lab for gid, lab in labels.items()}


def _ep_code(season: int, episode: int, end: int | None) -> str:
    code = f"S{season:02d}E{episode:02d}"
    return f"{code}-E{end:02d}" if end and end > episode else code


def _version_labels(
    members: list[PlanGroup], suffixes: dict[int, str], quality: dict[int, str]
) -> dict[int, str]:
    """Etiqueta de versión por vídeo (D-042): calidad o variante, sin colisiones por episodio."""
    by_key: dict[tuple, list[tuple[PlanGroup, PlanFile]]] = defaultdict(list)
    for g in members:
        for f in g.files:
            if f.kind != "video":
                continue
            key = ("movie",) if g.media_type == "movie" else (f.season, f.episode, f.episode_end)
            by_key[key].append((g, f))
    out: dict[int, str] = {}
    for items in by_key.values():
        base = {
            f.file_id: sanitize(quality.get(f.file_id) or suffixes[g.group_id] or g.variant
                                or g.label)
            for g, f in items
        }  # fmt: skip
        counts = Counter(base.values())
        for g, f in items:
            lab = base[f.file_id]
            if counts[lab] > 1:
                extra = suffixes[g.group_id]
                lab = f"{lab} {extra}" if extra and extra != lab else f"{lab} {g.group_id}"
            out[f.file_id] = lab
    return out


def build_plan(
    groups: list[PlanGroup],
    *,
    dest_root: str | None = None,
    layout: str = "split",
    quality: dict[int, str] | None = None,
) -> Plan:
    """`layout`: `split` (una carpeta por variante) o `versions` (D-042).

    `quality`: etiqueta de calidad por `file_id` (D-041), para nombrar las versiones.
    """
    if layout not in ("split", "versions"):
        raise ValueError(f"Layout no válido: {layout}")
    ops: list[Op] = []
    stats: Counter[str] = Counter()
    dirs: set[str] = set()
    written: set[str] = set()  # NFO y carátulas: una sola vez por carpeta

    def mkdirs(path: str) -> None:
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            dirs.add("/".join(parts[:i]))

    # Una obra por biblioteca: ersions solo junta las variantes de la misma (D-058).
    works: dict[tuple[str, str, str, str], list[PlanGroup]] = defaultdict(list)
    for g in groups:
        lib = g.library or (MOVIES_DIR if g.media_type == "movie" else SERIES_DIR)
        works[(g.media_type, lib, g.provider, g.provider_id)].append(g)

    for (media_type, library, provider, pid), members in sorted(works.items()):
        members.sort(key=lambda g: (g.variant, g.group_id))
        suffixes = _variant_suffixes(members)
        merged = layout == "versions" and len(members) > 1
        vlabels = _version_labels(members, suffixes, quality or {}) if merged else {}
        stats["movies" if media_type == "movie" else "series"] += 1
        if merged:
            stats["merged_works"] += 1
        for g in members:
            suffix = "" if merged else suffixes[g.group_id]
            base = _folder_base(members[0] if merged else g)
            videos = [f for f in g.files if f.kind == "video"]
            extra_videos = [f for f in g.files if f.kind == "extra"]
            extras = [f for f in g.files if f.kind in ("subtitle", "image")]
            linked: dict[tuple[str, str], str] = {}  # (carpeta, nombre base) → destino sin ext

            if media_type == "movie":
                folder_name, cut = fit(base, "")
                folder = f"{library}/{folder_name}"
                title = sanitize(f"{g.title} ({g.year})" if g.year else g.title)
                vsuffix = f" - {suffix}" if suffix else ""
                if len(videos) > 1:
                    stats["movie_parts"] += len(videos)
                for n, f in enumerate(sorted(videos, key=lambda f: f.relpath), 1):
                    stem, ext = f.stem_ext
                    part = f" - part{n}" if len(videos) > 1 else ""
                    vs = f" - {vlabels[f.file_id]}" if merged else vsuffix
                    name, cut2 = fit(title, f"{vs}{part}.{ext}")
                    dst = f"{folder}/{name}"
                    ops.append(_link(f, dst, "nombre acortado" if cut or cut2 else None))
                    linked[(f.parent, stem)] = dst.rsplit(".", 1)[0]
                    stats["symlinks"] += 1
                nfo = f"{folder}/movie.nfo"
                if videos and nfo not in written:
                    written.add(nfo)
                    mkdirs(folder)
                    ops.append(_nfo_op(nfo, movie_nfo(g.title, g.year, provider, pid, g.rating)))
            else:
                folder_name, cut = fit(base, f" - {suffix}" if suffix else "")
                folder = f"{library}/{folder_name}"
                mkdirs(folder)
                shown = f"{g.title} [{g.variant or g.label}]" if suffix else g.title
                nfo = f"{folder}/tvshow.nfo"
                if nfo not in written:
                    written.add(nfo)
                    ops.append(_nfo_op(nfo, tvshow_nfo(shown, g.year, provider, pid, g.rating)))
                title = sanitize(g.title)
                for f in sorted(videos, key=lambda f: f.relpath):
                    if f.season is None or f.episode is None:
                        stats["skipped_unmapped"] += 1
                        continue
                    if f.confidence is not None and f.confidence < LOW:
                        stats["skipped_low"] += 1
                        continue
                    stem, ext = f.stem_ext
                    season_dir = f"{folder}/Season {f.season:02d}"
                    mkdirs(season_dir)
                    code = _ep_code(f.season, f.episode, f.episode_end)
                    vs = f" - {vlabels[f.file_id]}" if merged else ""
                    name, cut2 = fit(title, f" {code}{vs}.{ext}")
                    dst = f"{season_dir}/{name}"
                    ops.append(_link(f, dst, "nombre acortado" if cut or cut2 else None))
                    linked[(f.parent, stem)] = dst.rsplit(".", 1)[0]
                    stats["symlinks"] += 1

            # Extras (D-054): con su nombre original, en la carpeta `extras/` de la obra.
            for f in sorted(extra_videos, key=lambda f: f.relpath):
                stem, ext = f.stem_ext
                extras_dir = f"{folder}/extras"
                mkdirs(extras_dir)
                name, cut2 = fit(sanitize(stem), f".{ext}" if ext else "")
                dst = f"{extras_dir}/{name}"
                ops.append(_link(f, dst, "nombre acortado" if cut or cut2 else None))
                linked[(f.parent, stem)] = dst[: -(len(ext) + 1)] if ext else dst
                stats["extras"] += 1
                stats["symlinks"] += 1

            # Subtítulos e imágenes.
            for f in sorted(extras, key=lambda f: f.relpath):
                stem, ext = f.stem_ext
                if f.size > SMALL_FILE_MAX:
                    stats["skipped_large"] += 1
                    continue
                if f.kind == "subtitle":
                    base_stem, lang, flags = split_subtitle_suffix(stem)
                    target = linked.get((f.parent, base_stem))
                    if target is None:
                        stats["subtitles_unmatched"] += 1
                        continue
                    tail = "".join(f".{x}" for x in ([lang] if lang else []) + flags)
                    ops.append(_copy(f, f"{target}{tail}.{ext}"))
                    stats["copies"] += 1
                elif f.parent == g.source_dir and stem.lower() in POSTER_NAMES | FANART_NAMES:
                    kind = "poster" if stem.lower() in POSTER_NAMES else "fanart"
                    art = f"{folder}/{kind}.{ext}"
                    if art in written:  # layout versions: la carátula de la primera variante
                        stats["images_skipped"] += 1
                        continue
                    written.add(art)
                    ops.append(_copy(f, art))
                    stats["copies"] += 1
                else:
                    stats["images_skipped"] += 1

    ops += [Op("mkdir", d) for d in dirs]
    _mark_conflicts(ops, dest_root)
    ops.sort(key=Op.key)
    stats["dirs"] = len(dirs)
    stats["nfos"] = sum(1 for o in ops if o.op == "write_nfo")
    stats["conflicts"] = sum(1 for o in ops if o.conflict)
    stats["warnings"] = sum(1 for o in ops if o.warning)
    stats["bytes_linked"] = sum(o.payload.get("size", 0) for o in ops if o.op == "symlink")
    return Plan(ops, dict(sorted(stats.items())), plan_hash(ops), stats["conflicts"] > 0)


def _link(f: PlanFile, dst: str, warning: str | None) -> Op:
    payload = {"target": f.abs_path, "size": f.size, "mtime_ns": f.mtime_ns}
    return Op("symlink", dst, f.file_id, payload, warning=warning)


def _copy(f: PlanFile, dst: str) -> Op:
    payload = {"source": f.abs_path, "size": f.size, "mtime_ns": f.mtime_ns}
    return Op("copy_small_file", dst, f.file_id, payload)


def _nfo_op(dst: str, content: str) -> Op:
    digest = hashlib.sha256(content.encode()).hexdigest()
    return Op("write_nfo", dst, None, {"content": content, "sha256": digest})


def _mark_conflicts(ops: list[Op], dest_root: str | None) -> None:
    by_dst: dict[str, list[Op]] = defaultdict(list)
    for o in ops:
        by_dst[o.dst.casefold()].append(o)  # también choca lo que solo difiere en mayúsculas
    for same in by_dst.values():
        if len(same) > 1:
            srcs = sorted(
                {o.payload.get("target") or o.payload.get("source") or o.op for o in same}
            )
            for o in same:
                o.conflict = "mismo destino: " + " | ".join(srcs)[:900]
    root_len = len((dest_root or "/dest").rstrip("/").encode()) + 1
    for o in ops:
        if root_len + len(o.dst.encode()) > PATH_MAX:
            o.conflict = o.conflict or f"ruta de más de {PATH_MAX} bytes"


def plan_hash(ops: list[Op]) -> str:
    canon = [
        [o.op, o.dst, o.payload.get("target") or o.payload.get("source"), o.payload.get("size"),
         o.payload.get("mtime_ns"), o.payload.get("sha256"), o.conflict]
        for o in ops
    ]  # fmt: skip
    data = json.dumps(canon, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


# ---------------------------------------------------------------------- exportación


def sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def export_sh(plan_id: int, plan_hash_: str, ops: list[dict[str, Any]], dest_default: str) -> str:
    out = [
        "#!/bin/sh",
        f"# Plan {plan_id} de nas-sort ({plan_hash_[:16]}). Revísalo antes de ejecutarlo.",
        "# Solo crea cosas nuevas: no sobrescribe, no mueve y no borra nada.",
        "set -eu",
        "set -C  # las redirecciones no pisan ficheros existentes",
        f'DEST="${{DEST:-{dest_default}}}"',
        "",
    ]
    for o in ops:
        dst = f'"$DEST"/{sh_quote(o["dst"])}'
        payload = o["payload"]
        if o.get("conflict"):
            out.append(f"# CONFLICTO, no se aplica: {o['dst']} ({o['conflict']})")
            continue
        if o["op"] == "mkdir":
            out.append(f"mkdir -p {dst}")
        elif o["op"] == "symlink":
            out.append(f"ln -s {sh_quote(payload['target'])} {dst}")
        elif o["op"] == "copy_small_file":
            out.append(f"cat {sh_quote(payload['source'])} > {dst}")
        elif o["op"] == "write_nfo":
            out.append(f"cat > {dst} <<'NASSORT_EOF'")
            out.append(payload["content"].rstrip("\n"))
            out.append("NASSORT_EOF")
    out.append("")
    return "\n".join(out)

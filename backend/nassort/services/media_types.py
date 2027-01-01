"""Clasificación de ficheros por extensión (sin abrirlos)."""

from __future__ import annotations

VIDEO = frozenset(
    {
        "mkv", "avi", "mp4", "m4v", "mov", "wmv", "mpg", "mpeg", "ts", "m2ts", "mts",
        "webm", "flv", "ogm", "divx", "rmvb", "vob", "3gp",
    }
)  # fmt: skip
SUBTITLE = frozenset({"srt", "ass", "ssa", "sub", "idx", "vtt", "sup", "smi"})
IMAGE = frozenset({"jpg", "jpeg", "png", "webp", "gif", "bmp", "tbn"})


def split_ext(name: str) -> str:
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return ""
    return name[dot + 1 :].lower()


def kind_of(ext: str) -> str:
    if ext in VIDEO:
        return "video"
    if ext in SUBTITLE:
        return "subtitle"
    if ext in IMAGE:
        return "image"
    return "other"

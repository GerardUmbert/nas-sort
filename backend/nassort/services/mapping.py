"""Mapeo de ficheros a episodios y matriz episodios × variantes (D-032). Puro."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from nassort.services.metadata.models import CatalogEpisode
from nassort.services.parser import norm_words

TITLE_MIN = 85.0
TITLE_OVERRIDE = 90.0
LOW = 0.8


@dataclass
class FileParse:
    file_id: int
    season: int | None = None
    episode: int | None = None
    episode_end: int | None = None
    absolute: int | None = None
    absolute_end: int | None = None
    episode_title: str | None = None
    title_guess: str | None = None
    rule: str | None = None


@dataclass
class Mapped:
    file_id: int
    season: int
    episode: int
    episode_end: int | None
    method: str  # number | absolute | title | manual
    confidence: float


def _norm(text: str) -> str:
    return " ".join(norm_words(text))


class CatalogIndex:
    def __init__(self, episodes: Iterable[CatalogEpisode]) -> None:
        self.by_se: dict[tuple[int, int], CatalogEpisode] = {}
        self.by_abs: dict[int, CatalogEpisode] = {}
        self.titles: list[tuple[str, CatalogEpisode]] = []
        for e in episodes:
            self.by_se[(e.season, e.episode)] = e
            if e.absolute is not None:
                self.by_abs[e.absolute] = e
            for t in set(e.titles.values()):
                n = _norm(t)
                if n:
                    self.titles.append((n, e))

    def by_title(self, title: str, season: int | None) -> tuple[CatalogEpisode, float] | None:
        q = _norm(title)
        if not q:
            return None
        best: tuple[CatalogEpisode, float] | None = None
        for n, e in self.titles:
            if season is not None and e.season != season:
                continue
            s = 100.0 if n == q else float(fuzz.token_sort_ratio(q, n))
            if best is None or s > best[1]:
                best = (e, s)
        return best if best and best[1] >= TITLE_MIN else None


def map_file(f: FileParse, idx: CatalogIndex) -> Mapped | None:
    res: Mapped | None = None
    if f.season is not None and f.episode is not None:
        e = idx.by_se.get((f.season, f.episode))
        if e is not None:
            end = (
                f.episode_end if f.episode_end and (f.season, f.episode_end) in idx.by_se else None
            )
            res = Mapped(f.file_id, e.season, e.episode, end, "number", 1.0)
        elif f.season == 1 and f.episode in idx.by_abs:
            # «S01E153» en una serie con varias temporadas: es un absoluto.
            e = idx.by_abs[f.episode]
            res = Mapped(f.file_id, e.season, e.episode, None, "absolute", 0.85)
    if res is None and f.absolute is not None and f.absolute in idx.by_abs:
        e = idx.by_abs[f.absolute]
        end = None
        if f.absolute_end and f.absolute_end in idx.by_abs:
            last = idx.by_abs[f.absolute_end]
            end = last.episode if last.season == e.season else None
        res = Mapped(f.file_id, e.season, e.episode, end, "absolute", 0.95)

    title = f.episode_title
    if title is None and f.episode is None and f.absolute is None:
        title = f.title_guess  # fichero sin número: su nombre es el título del episodio
    if title:
        hit = idx.by_title(title, f.season)
        if hit is not None:
            e, s = hit
            if res is None:
                res = Mapped(f.file_id, e.season, e.episode, None, "title", round(s / 100, 2))
            elif (e.season, e.episode) == (res.season, res.episode):
                res.confidence = 1.0
            elif s >= TITLE_OVERRIDE:
                res.confidence = min(res.confidence, 0.6)  # número y título no coinciden
    return res


def map_files(files: Iterable[FileParse], episodes: Iterable[CatalogEpisode]) -> dict[int, Mapped]:
    idx = CatalogIndex(episodes)
    out: dict[int, Mapped] = {}
    for f in files:
        m = map_file(f, idx)
        if m is not None:
            out[f.file_id] = m
    return out


# ---------------------------------------------------------------------- matriz


@dataclass
class Cell:
    files: list[int] = field(default_factory=list)
    multi: bool = False
    low: bool = False


def cell_state(cell: Cell | None) -> str:
    if cell is None or not cell.files:
        return "missing"
    if len(cell.files) > 1:
        return "conflict" if cell.multi else "duplicate"
    return "low" if cell.low else "present"


def build_matrix(
    episodes: list[CatalogEpisode],
    columns: list[int],
    mappings: Iterable[dict[str, Any]],
    main_language: str,
) -> dict[str, Any]:
    """`mappings`: dicts con group_id, file_id, season, episode, episode_end, confidence."""
    by_se = {(e.season, e.episode): e for e in episodes}
    cells: dict[tuple[int, int, int], Cell] = {}
    orphans: dict[int, list[int]] = {}
    for m in mappings:
        gid = m["group_id"]
        last = m["episode_end"] or m["episode"]
        keys = [(m["season"], n) for n in range(m["episode"], last + 1)]
        if not any(k in by_se for k in keys):
            orphans.setdefault(gid, []).append(m["file_id"])
            continue
        for k in keys:
            cell = cells.setdefault((gid, *k), Cell())
            cell.files.append(m["file_id"])
            cell.multi = cell.multi or len(keys) > 1
            cell.low = cell.low or (m["confidence"] is not None and m["confidence"] < LOW)
    rows = []
    summary = {gid: dict.fromkeys(("present", "missing", "duplicate", "conflict", "low"), 0)
               for gid in columns}  # fmt: skip
    for e in sorted(episodes, key=lambda e: (e.season == 0, e.season, e.episode)):
        row_cells = {}
        for gid in columns:
            c = cells.get((gid, e.season, e.episode))
            state = cell_state(c)
            summary[gid][state] += 1
            row_cells[str(gid)] = {"state": state, "files": c.files if c else []}
        title = e.titles.get(main_language) or next(iter(e.titles.values()), None)
        rows.append(
            {
                "season": e.season,
                "episode": e.episode,
                "absolute": e.absolute,
                "title": title,
                "air_date": e.air_date,
                "cells": row_cells,
            }
        )
    return {"rows": rows, "summary": {str(k): v for k, v in summary.items()}, "orphans": orphans}

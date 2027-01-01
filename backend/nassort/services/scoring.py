"""Puntuación de candidatos de identificación (design de add-metadata-identification). Pura."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from rapidfuzz import fuzz

from nassort.services.metadata.models import Candidate
from nassort.services.parser import norm_words

MARGIN = 5.0
JELLYFIN_BONUS = 15.0
NEAR_MAX = 94.0


@dataclass
class Subject:
    """Lo que sabemos del grupo (o familia de variantes) que hay que identificar."""

    names: list[str]
    media_type: str
    year: int | None = None
    episodes: int | None = None  # episodios distintos detectados


def _norm(text: str) -> str:
    return " ".join(norm_words(text))


def title_similarity(names: Iterable[str], titles: Iterable[str]) -> float:
    """0–100. Solo un título idéntico (también sin espacios: `dragonball` = `Dragon Ball`) da
    100; uno parecido da como mucho `NEAR_MAX`, para que `Dragon Ball` no empate con
    `Dragon Ball Z` por una letra."""
    best = 0.0
    a_list = [_norm(n) for n in names if n and _norm(n)]
    b_list = [_norm(t) for t in titles if t and _norm(t)]
    for a in a_list:
        for b in b_list:
            if a == b or a.replace(" ", "") == b.replace(" ", ""):
                return 100.0
            s = max(
                fuzz.token_sort_ratio(a, b),
                fuzz.ratio(a.replace(" ", ""), b.replace(" ", "")),
            )
            best = max(best, min(NEAR_MAX, s))
    return best


def score(subject: Subject, cand: Candidate) -> float:
    s = title_similarity(subject.names, cand.all_titles())
    if subject.year and cand.year:
        diff = abs(subject.year - cand.year)
        s += 10 if diff == 0 else 5 if diff == 1 else -15
    if (
        subject.media_type == "series"
        and subject.episodes
        and cand.episode_count
        and subject.episodes > cand.episode_count * 1.2
    ):
        s -= 20
    if cand.hinted:
        s += JELLYFIN_BONUS
    return max(0.0, min(100.0, s))


@dataclass
class Decision:
    action: str  # identify | propose | none
    best: tuple[Candidate, float] | None
    ranked: list[tuple[Candidate, float]]


def decide(subject: Subject, candidates: Iterable[Candidate], threshold: float) -> Decision:
    merged: dict[tuple[str, str], Candidate] = {}
    for c in candidates:
        if c.media_type != subject.media_type:
            continue
        prev = merged.get(c.ref)
        if prev is None:
            merged[c.ref] = c
        else:
            prev.titles |= c.all_titles() - {prev.title}
            prev.hinted = prev.hinted or c.hinted
            prev.episode_count = prev.episode_count or c.episode_count
            prev.year = prev.year or c.year
    ranked = sorted(
        ((c, score(subject, c)) for c in merged.values()),
        key=lambda x: (-x[1], -x[0].popularity, x[0].provider, x[0].provider_id),
    )
    if not ranked:
        return Decision("none", None, [])
    best = ranked[0]
    # El margen se mide contra otras obras del mismo proveedor: la misma serie en TMDB y en
    # TVDB no es una ambigüedad.
    rivals = [x for x in ranked[1:] if x[0].provider == best[0].provider]
    margin_ok = not rivals or best[1] - rivals[0][1] >= MARGIN
    if best[1] >= threshold and margin_ok:
        return Decision("identify", best, ranked)
    return Decision("propose", best, ranked)

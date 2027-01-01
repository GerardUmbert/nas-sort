"""Bibliotecas de destino: reglas que deciden la carpeta de cada obra (D-058, D-059, D-060).

Las funciones de arriba son puras; `LibrariesService` solo lee la BD y los ajustes.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from nassort.db import Database
from nassort.services.errors import InvalidInputError
from nassort.services.parser import extract_tags
from nassort.services.planner import MOVIES_DIR, SERIES_DIR, sanitize

MEDIA_TYPES = ("series", "movie")
RESOLUTIONS = ("sd", "hd", "4k")
MAX_RULES = 50
FOLDER_MAX = 200
TAG_MAX = 60
IMPLICIT = {"series": SERIES_DIR, "movie": MOVIES_DIR}
TYPE_LABEL = {"series": "series", "movie": "películas"}
DEFAULT_COUNTRY = "ES"
FALLBACK_COUNTRY = "US"
SAMPLE = 20
_DIGITS = re.compile(r"\d+")


# ---------------------------------------------------------------------- reglas


@dataclass(frozen=True)
class Rule:
    folder: str
    media_type: str
    sources: tuple[int, ...] = ()
    resolution: str | None = None
    anime: bool | None = None
    variant_tag: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "folder": self.folder,
            "media_type": self.media_type,
            "sources": list(self.sources),
            "resolution": self.resolution,
            "anime": self.anime,
            "variant_tag": self.variant_tag,
        }


def clean_folder(raw: Any) -> str:
    """Ruta relativa saneada tramo a tramo como los nombres del plan (D-035)."""
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidInputError("Cada biblioteca necesita una carpeta")
    text = raw.strip().replace("\\", "/")
    if text.startswith("/"):
        raise InvalidInputError(f"La carpeta «{raw}» debe ser relativa a la raíz de destino")
    parts = [p.strip() for p in text.split("/") if p.strip()]
    if any(p in (".", "..") for p in parts):
        raise InvalidInputError(f"La carpeta «{raw}» no puede tener «.» ni «..»")
    folder = "/".join(sanitize(p) for p in parts)
    if len(folder.encode()) > FOLDER_MAX:
        raise InvalidInputError(f"La carpeta «{raw}» es demasiado larga")
    return folder


def _rule(raw: Any, n: int) -> Rule:
    if not isinstance(raw, dict):
        raise InvalidInputError(f"Regla {n}: debe ser un objeto")
    media_type = raw.get("media_type")
    if media_type not in MEDIA_TYPES:
        raise InvalidInputError(f"Regla {n}: el tipo debe ser series o movie")
    sources = raw.get("sources") or []
    if not isinstance(sources, list) or not all(
        isinstance(s, int) and not isinstance(s, bool) for s in sources
    ):
        raise InvalidInputError(f"Regla {n}: los orígenes son ids de raíz")
    resolution = raw.get("resolution") or None
    if resolution is not None and resolution not in RESOLUTIONS:
        raise InvalidInputError(f"Regla {n}: la resolución debe ser sd, hd o 4k")
    anime = raw.get("anime")
    if anime is not None and not isinstance(anime, bool):
        raise InvalidInputError(f"Regla {n}: anime debe ser sí, no o vacío")
    tag = raw.get("variant_tag")
    if tag is not None and not isinstance(tag, str):
        raise InvalidInputError(f"Regla {n}: la etiqueta de variante debe ser texto")
    tag = (tag or "").strip() or None
    if tag and len(tag) > TAG_MAX:
        raise InvalidInputError(f"Regla {n}: la etiqueta de variante es demasiado larga")
    return Rule(
        clean_folder(raw.get("folder")),
        media_type,
        tuple(sorted(set(sources))),
        resolution,
        anime,
        tag,
    )


def parse_rules(value: Any) -> list[dict[str, Any]]:
    """Tipo del ajuste `libraries`: lista (o su JSON) de reglas válidas, ya saneadas."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else []
        except json.JSONDecodeError as e:
            raise InvalidInputError("libraries debe ser una lista de reglas") from e
    if not isinstance(value, list):
        raise InvalidInputError("libraries debe ser una lista de reglas")
    if len(value) > MAX_RULES:
        raise InvalidInputError(f"Como mucho {MAX_RULES} reglas")
    rules = [_rule(r, n) for n, r in enumerate(value, 1)]
    check_folders(rules)
    return [r.to_dict() for r in rules]


def to_rules(value: Any) -> list[Rule]:
    return [
        Rule(
            d["folder"], d["media_type"], tuple(d.get("sources") or ()), d.get("resolution"),
            d.get("anime"), d.get("variant_tag"),
        )
        for d in parse_rules(value)
    ]  # fmt: skip


def country_code(value: Any) -> str:
    """Tipo del ajuste `rating_country`: código de país de dos letras."""
    text = str(value).strip().upper()
    if not (len(text) == 2 and text.isascii() and text.isalpha()):
        raise ValueError(value)
    return text


def _folders(rules: list[Rule]) -> list[tuple[str, str]]:
    seen: dict[str, tuple[str, str]] = {}
    for f, t in [(r.folder, r.media_type) for r in rules] + [(v, k) for k, v in IMPLICIT.items()]:
        seen.setdefault(f"{t}:{f.casefold()}", (f, t))
    return list(seen.values())


def check_folders(rules: list[Rule]) -> list[str]:
    """Carpetas de tipos distintos no pueden contenerse; del mismo tipo, se avisa (D-058).

    Cuentan también `Series` y `Movies`, que siempre existen como últimas reglas.
    """
    warnings: list[str] = []
    folders = _folders(rules)
    for i, (a, ta) in enumerate(folders):
        for b, tb in folders[i + 1 :]:
            fa, fb = a.casefold(), b.casefold()
            if fa == fb and ta != tb:
                raise InvalidInputError(
                    f"La carpeta «{a}» no puede tener a la vez series y películas"
                )
            outer, inner, same = None, None, ta == tb
            if fb.startswith(fa + "/"):
                outer, inner = a, b
            elif fa.startswith(fb + "/"):
                outer, inner = b, a
            if outer is None:
                continue
            if not same:
                raise InvalidInputError(
                    f"«{inner}» está dentro de «{outer}» y tienen tipos distintos: Jellyfin"
                    " leería unas como si fueran las otras"
                )
            warnings.append(
                f"Una biblioteca de Jellyfin en «{outer}» vería también lo de «{inner}»."
                " Apunta cada biblioteca a carpetas que no se contengan."
            )
    return warnings


# ---------------------------------------------------------------------- hechos de un grupo


@dataclass
class GroupFacts:
    group_id: int
    media_type: str
    root_id: int | None
    variant: str
    resolution: str | None = None
    anime: bool = False


def band_from_size(width: int | None, height: int | None) -> str | None:
    """Banda por la medida de ffprobe (D-059); la anchura cubre los formatos panorámicos."""
    w, h = width or 0, height or 0
    if not w and not h:
        return None
    if h >= 1440 or w >= 3200:
        return "4k"
    if h >= 720 or w >= 1200:
        return "hd"
    return "sd"


def band_from_tag(tag: str | None) -> str | None:
    """Banda por la etiqueta de resolución del nombre (`1080p`, `4K`, `SD`…)."""
    if not tag:
        return None
    low = tag.strip().lower()
    if low in ("4k", "uhd"):
        return "4k"
    if low in ("hd", "fhd", "fullhd"):
        return "hd"
    if low == "sd":
        return "sd"
    m = _DIGITS.search(low)
    if not m:
        return None
    n = int(m[0])
    return "4k" if n >= 1440 else "hd" if n >= 720 else "sd"


def group_resolution(bands: list[str | None]) -> str | None:
    """La banda mayoritaria entre los vídeos con resolución conocida; en empate, la mayor."""
    counts = Counter(b for b in bands if b)
    if not counts:
        return None
    return max(counts, key=lambda b: (counts[b], RESOLUTIONS.index(b)))


def _has_tag(variant: str, tag: str) -> bool:
    pattern = rf"(?<![0-9a-z]){re.escape(tag.casefold())}(?![0-9a-z])"
    return re.search(pattern, variant.casefold()) is not None


def matches(rule: Rule, g: GroupFacts) -> bool:
    if rule.media_type != g.media_type:
        return False
    if rule.sources and g.root_id not in rule.sources:
        return False
    if rule.resolution and g.resolution != rule.resolution:
        return False
    if rule.anime is not None and g.anime != rule.anime:
        return False
    return not (rule.variant_tag and not _has_tag(g.variant, rule.variant_tag))


def choose(rules: list[Rule], g: GroupFacts) -> tuple[int | None, str]:
    """(índice de la regla, carpeta). Sin regla que encaje: `Series` o `Movies` (índice None)."""
    for n, rule in enumerate(rules):
        if matches(rule, g):
            return n, rule.folder
    return None, IMPLICIT.get(g.media_type, SERIES_DIR)


# ---------------------------------------------------------------------- calificación


def pick_rating(ratings: dict[str, str], country: str) -> str | None:
    """Valor para `<mpaa>` (D-061): el del país elegido o el de EE. UU., con su prefijo."""
    for c in dict.fromkeys((country.upper(), FALLBACK_COUNTRY)):
        value = (ratings.get(c) or "").strip()
        if value:
            # Jellyfin no lee prefijos en los valores con `/` (p. ej. `A/i`).
            return value if "/" in value else f"{c}-{value}"
    return None


# ---------------------------------------------------------------------- servicio


class LibrariesService:
    def __init__(self, db: Database, settings: Any) -> None:
        self.db = db
        self.settings = settings

    def rules(self) -> list[Rule]:
        return to_rules(self.settings.get("libraries"))

    def rating_country(self) -> str:
        return str(self.settings.get("rating_country"))

    def _sources(self) -> dict[int, str]:
        return self.db.library.readers.read(
            lambda c: {
                r["id"]: r["path"]
                for r in c.execute("SELECT id, path FROM roots WHERE kind = 'source'")
            }
        )

    def _source_warnings(self, rules: list[Rule]) -> list[str]:
        known = self._sources()
        out = []
        for n, r in enumerate(rules, 1):
            gone = [s for s in r.sources if s not in known]
            if gone:
                out.append(
                    f"Regla {n} («{r.folder}»): el origen {', '.join(map(str, gone))} ya no está"
                    " registrado y no encaja con nada"
                )
        return out

    def get(self) -> dict[str, Any]:
        rules = self.rules()
        return {
            "rules": [r.to_dict() for r in rules],
            "implicit": [{"folder": f, "media_type": t} for t, f in IMPLICIT.items()],
            "rating_country": self.rating_country(),
            "warnings": check_folders(rules) + self._source_warnings(rules),
        }

    def save(self, rules: list[dict[str, Any]], rating_country: str | None = None) -> dict:
        parsed = to_rules(rules)
        known = self._sources()
        for n, r in enumerate(parsed, 1):
            gone = [s for s in r.sources if s not in known]
            if gone:
                raise InvalidInputError(f"Regla {n}: el origen {gone[0]} no es una raíz de origen")
        values: dict[str, Any] = {"libraries": [r.to_dict() for r in parsed]}
        if rating_country is not None:
            values["rating_country"] = rating_country
        self.settings.update(values)
        return self.get()

    # ------------------------------------------------------------------ hechos

    def facts(self, group_ids: list[int] | None = None) -> dict[int, GroupFacts]:
        """Hechos de los grupos identificados y no ignorados (todos, o los de `group_ids`)."""

        sql = (
            "SELECT g.id, g.media_type, g.root_id, g.variant_label, g.label,"
            " coalesce(w.anime, 0) AS anime FROM groups g"
            " JOIN identifications i ON i.group_id = g.id"
            " LEFT JOIN work_info w ON w.provider = i.provider"
            "  AND w.provider_id = i.provider_id AND w.media_type = i.media_type"
            " WHERE g.status != 'ignored'"
        )

        def read(c):
            if group_ids is None:
                rows = c.execute(sql + " ORDER BY g.id").fetchall()
            else:
                rows = []
                for i in range(0, len(group_ids), 500):
                    chunk = group_ids[i : i + 500]
                    rows += c.execute(
                        sql + f" AND g.id IN ({','.join('?' * len(chunk))})", chunk
                    ).fetchall()
            bands: dict[int, list[str | None]] = {}
            ids = [r["id"] for r in rows]
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                for f in c.execute(
                    "SELECT gf.group_id, p.tags_json, mi.width, mi.height, mi.error"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN parses p ON p.file_id = f.id"
                    " LEFT JOIN media_info mi ON mi.file_id = f.id AND mi.size = f.size"
                    "  AND mi.mtime_ns = f.mtime_ns"
                    f" WHERE gf.role = 'video' AND f.gone = 0"
                    f" AND gf.group_id IN ({','.join('?' * len(chunk))})",
                    chunk,
                ):
                    bands.setdefault(f["group_id"], []).append(_file_band(f))
            return rows, bands

        rows, bands = self.db.library.readers.read(read)
        out: dict[int, GroupFacts] = {}
        for r in rows:
            variant = r["variant_label"] or ""
            res = group_resolution(bands.get(r["id"], []))
            if res is None:  # la etiqueta de la carpeta de la variante
                tags, _ = extract_tags(variant or r["label"] or "")
                res = group_resolution([band_from_tag(t) for t in tags.get("resolution", [])])
            out[r["id"]] = GroupFacts(
                r["id"], r["media_type"], r["root_id"], variant, res, bool(r["anime"])
            )
        return out

    def assign(self, group_ids: list[int] | None = None) -> dict[int, str]:
        rules = self.rules()
        return {gid: choose(rules, g)[1] for gid, g in self.facts(group_ids).items()}

    def ratings(self, group_ids: list[int]) -> dict[int, str]:
        """Valor de `<mpaa>` por grupo, si la obra tiene calificación (D-061)."""
        country = self.rating_country()

        def read(c):
            out = {}
            for i in range(0, len(group_ids), 500):
                chunk = group_ids[i : i + 500]
                out.update(
                    (r[0], r[1])
                    for r in c.execute(
                        "SELECT i.group_id, w.ratings_json FROM identifications i"
                        " JOIN work_info w ON w.provider = i.provider"
                        "  AND w.provider_id = i.provider_id AND w.media_type = i.media_type"
                        f" WHERE i.group_id IN ({','.join('?' * len(chunk))})",
                        chunk,
                    )
                )
            return out

        raw = self.db.library.readers.read(read)
        out: dict[int, str] = {}
        for gid, js in raw.items():
            value = pick_rating(json.loads(js or "{}"), country)
            if value:
                out[gid] = value
        return out

    def preview(self, rules: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Reparto de los grupos identificados por biblioteca, con las reglas guardadas o otras."""
        parsed = self.rules() if rules is None else to_rules(rules)
        facts = self.facts()
        labels = self._labels(list(facts))
        rows: list[dict[str, Any]] = [
            {"rule": n, "folder": r.folder, "media_type": r.media_type, "groups": 0, "sample": []}
            for n, r in enumerate(parsed)
        ]
        implicit = {
            t: {"rule": None, "folder": f, "media_type": t, "groups": 0, "sample": []}
            for t, f in IMPLICIT.items()
        }
        unknown_res = 0
        for gid, g in facts.items():
            n, _folder = choose(parsed, g)
            row = rows[n] if n is not None else implicit.get(g.media_type, implicit["series"])
            row["groups"] += 1
            if len(row["sample"]) < SAMPLE:
                row["sample"].append({"group_id": gid, "label": labels.get(gid, ""),
                                      "variant": g.variant, "resolution": g.resolution,
                                      "anime": g.anime})  # fmt: skip
            unknown_res += g.resolution is None
        return {
            "libraries": rows + list(implicit.values()),
            "groups": len(facts),
            "unknown_resolution": unknown_res,
            "warnings": check_folders(parsed) + self._source_warnings(parsed),
        }

    def _labels(self, group_ids: list[int]) -> dict[int, str]:
        def read(c):
            out = {}
            for i in range(0, len(group_ids), 500):
                chunk = group_ids[i : i + 500]
                out.update(
                    (r[0], r[1] or r[2])
                    for r in c.execute(
                        "SELECT g.id, i.title, g.label FROM groups g"
                        " LEFT JOIN identifications i ON i.group_id = g.id"
                        f" WHERE g.id IN ({','.join('?' * len(chunk))})",
                        chunk,
                    )
                )
            return out

        return self.db.library.readers.read(read)

    def library_of(self, group_id: int) -> dict[str, Any] | None:
        """Biblioteca de un grupo con las reglas guardadas (para el MCP y el detalle)."""
        g = self.facts([group_id]).get(group_id)
        if g is None:
            return None
        n, folder = choose(self.rules(), g)
        return {"folder": folder, "rule": n, "resolution": g.resolution, "anime": g.anime}


def _file_band(f: Any) -> str | None:
    if f["error"] is None and (f["width"] or f["height"]):
        return band_from_size(f["width"], f["height"])
    tags = json.loads(f["tags_json"] or "{}")
    res = tags.get("resolution") or []
    return band_from_tag(res[0]) if res else None

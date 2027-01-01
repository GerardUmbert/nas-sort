"""Parser de nombres de fichero y carpeta (D-026). Sin E/S: solo texto.

Cada resultado guarda la regla que ganó (`rule`) y una confianza, para explicarlo en la UI.
Si cambias las reglas, sube `PARSER_VERSION`: se reanaliza todo al arrancar.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from nassort.services.media_types import SUBTITLE, split_ext

PARSER_VERSION = 2

# ---------------------------------------------------------------- etiquetas

# token normalizado → (categoría, valor canónico)
_TAGS: dict[str, tuple[str, str]] = {}


def _tag(category: str, canonical: str, *tokens: str) -> None:
    for t in tokens:
        _TAGS[t] = (category, canonical)


_tag("resolution", "2160p", "2160p", "4k", "uhd")
_tag("resolution", "1080p", "1080p", "1080i", "fullhd", "fhd")
_tag("resolution", "720p", "720p")
_tag("resolution", "576p", "576p")
_tag("resolution", "480p", "480p")
_tag("resolution", "HD", "hd")
_tag("resolution", "SD", "sd")
_tag("source", "BD", "bluray", "blu-ray", "bdrip", "brrip", "bd", "bdremux", "remux", "bdmv")
_tag("source", "DVD", "dvd", "dvdrip", "dvd5", "dvd9", "dvdr")
_tag("source", "TV", "tv", "tvrip", "hdtv", "dtt", "tdt", "satrip", "dvb")
_tag("source", "WEB", "web", "webrip", "web-dl", "webdl")
_tag("source", "VHS", "vhs", "vhsrip")
_tag("language", "ca", "catala", "català", "cat", "catalan", "valencia", "valencià")
_tag("language", "es", "castella", "castellà", "castellano", "esp", "español", "espanol",
     "spanish", "spa")  # fmt: skip
_tag("language", "es-419", "latino", "lat")
_tag("language", "ja", "jap", "japones", "japonés", "japanese", "jpn", "japo")
_tag("language", "en", "english", "eng", "ingles", "inglés", "angles", "anglès")
_tag("language", "subs", "vose", "vosc", "vos", "subbed", "subtitulado", "subtitulat")
_tag("language", "dual", "dual")
_tag("language", "multi", "multi", "multilang")
_tag(
    "edition",
    "Remaster",
    "remaster",
    "remastered",
    "remasterizado",
    "remasteritzat",
    "remasterizada",
)
_tag("edition", "Sin censura", "uncensored", "uncut")
_tag("edition", "Extended", "extended", "extendida", "extesa")
_tag("edition", "Sample", "sample", "muestra")
_tag("codec", "h264", "x264", "h264", "h.264", "avc")
_tag("codec", "h265", "x265", "h265", "h.265", "hevc")
_tag("codec", "XviD", "xvid")
_tag("codec", "DivX", "divx")
_tag("codec", "10bit", "10bit", "hi10p", "10-bit")
_tag("audio", "AAC", "aac")
_tag("audio", "AC3", "ac3", "dd5", "dd51")
_tag("audio", "DTS", "dts")
_tag("audio", "FLAC", "flac")
_tag("audio", "MP3", "mp3")

_PHRASES = [
    (re.compile(r"(?i)\b(?:sin|sense)\s+censura\b"), ("edition", "Sin censura")),
    (re.compile(r"(?i)\bdirector'?s\s+cut\b"), ("edition", "Director's cut")),
    (re.compile(r"(?i)\bweb[ ._-]dl\b"), ("source", "WEB")),
    (re.compile(r"(?i)\bblu[ ._-]ray\b"), ("source", "BD")),
    (re.compile(r"(?i)\b[257]\.[01]\b"), ("audio", "surround")),
]

# Tokens cortos y ambiguos: solo cuentan en mayúsculas o entre corchetes/paréntesis.
_AMBIGUOUS = {"cat", "esp", "spa", "tv", "sd", "hd", "bd", "web", "multi", "dual", "lat", "vos",
              "eng", "jap", "avc", "dts", "ac3", "aac", "dvd"}  # fmt: skip
_ALWAYS_SHORT_OK = {"hd", "sd", "bd", "dvd", "tv"}  # en mayúsculas siempre son etiqueta

SUB_LANGS = {
    "ca": "ca", "cat": "ca", "catala": "ca", "català": "ca", "catalan": "ca", "val": "ca",
    "es": "es", "spa": "es", "esp": "es", "castellano": "es", "español": "es", "spanish": "es",
    "lat": "es-419", "latino": "es-419",
    "en": "en", "eng": "en", "english": "en",
    "ja": "ja", "jpn": "ja", "jap": "ja",
    "fr": "fr", "fre": "fr", "fra": "fr", "de": "de", "ger": "de", "deu": "de",
    "it": "it", "ita": "it", "pt": "pt", "por": "pt",
}  # fmt: skip
SUB_FLAGS = {"forced", "default", "sdh", "cc", "hi", "full", "signs"}

_RESOLUTION_NUMBERS = {"480", "576", "720", "1080", "2160"}
_YEAR_RE = re.compile(r"(?<![\dA-Za-z])(19[3-9]\d|20[0-4]\d)(?![\dA-Za-z])")
_BRACKET_RE = re.compile(r"\[([^\]]*)\]|\(([^)]*)\)|\{([^}]*)\}")
_CRC_RE = re.compile(r"^[0-9A-Fa-f]{8}$")
_TOKEN_SPLIT = re.compile(r"[\s._\-\[\](){}+,]+")

# ---------------------------------------------------------------- reglas de episodio

_RULES: list[tuple[str, re.Pattern[str], float]] = [
    (
        "SxxEyy",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])S(?P<s>\d{1,2}|(?:19|20)\d\d)[ ._-]?E(?P<e>\d{1,4})"
            r"(?P<more>(?:[ ._-]?(?:-|E|-E)[ ._-]?E?\d{1,4})*)(?!\d)"
        ),
        0.97,
    ),
    (
        "NxNN",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])(?P<s>\d{1,2})x(?P<e>\d{2,3})"
            r"(?:\s?-\s?(?:\d{1,2}x)?(?P<end>\d{2,3}))?(?!\d)"
        ),
        0.95,
    ),
    (
        "TNEyy",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])(?:T|Temp(?:orada)?\.?|Season)\s?(?P<s>\d{1,2})\s?[-x ,.]?\s?"
            r"(?:E|Ep\.?|Episodi[oa]?|Cap(?:[ií]tol|[ií]tulo)?\.?)\s?(?P<e>\d{1,4})(?!\d)"
        ),
        0.93,
    ),
    (
        "palabra",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])(?:cap[ií]tol|cap[ií]tulo|episodi|episodio|episode|cap\.?|ep\.?|e)"
            r"\s?(?P<e>\d{1,4})(?:\s?(?:-|a|al)\s?(?P<end>\d{1,4}))?(?:v\d)?(?!\d)"
        ),
        0.85,
    ),
]
# Un rango de absolutos va sin espacios (`001-002`); `02 - 15` es título + episodio.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<n>\d{1,4})(?:v\d)?(?:-(?P<end>\d{1,4})(?:v\d)?)?(?![\dA-Za-z])"
)
_SEASON_FOLDER_RE = re.compile(
    r"(?i)^(?:temporada|temp\.?|season|saison|stagione|serie|s|t)\s?(?P<s>\d{1,2})$"
)
_SPECIALS_FOLDER_RE = re.compile(
    r"(?i)^(?:specials?|especial(?:s|es)?|ova'?s?|oav'?s?|season\s?0+|temporada\s?0+)$"
)
# Carpetas de extras de Jellyfin (D-054): lo que hay dentro no son episodios.
_EXTRAS_FOLDER_RE = re.compile(
    r"(?i)^(?:extras?|featurettes?|trailers?|behind[ ._-]the[ ._-]scenes|deleted[ ._-]scenes"
    r"|interviews?|bonus|making[ ._-]of)$"
)
_EXTRA_TOKEN_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:NC[ ._-]?(?:OP|ED)|creditless)(?:[ ._-]?\d{1,2})?(?![A-Za-z])"
)
# Sufijo de copia de un gestor de descargas o del sistema (D-052): `… (1)`, `…_2`.
_COPY_SUFFIX_RE = re.compile(r"(?:\s*\(\d\)|_\d)\s*$")
# Episodio decimal (D-053): `12.5` es un recopilatorio o especial entre episodios.
_DECIMAL_RE = re.compile(r"(?<![\dA-Za-z.])(?P<n>\d{1,4})\.5(?![\dA-Za-z])")


@dataclass
class Parsed:
    title: str | None = None
    season: int | None = None
    episode: int | None = None
    episode_end: int | None = None
    absolute: int | None = None
    absolute_end: int | None = None
    year: int | None = None
    episode_title: str | None = None
    tags: dict[str, list[str]] = field(default_factory=dict)
    sub_lang: str | None = None
    sub_flags: list[str] = field(default_factory=list)
    rule: str = "ninguna"
    confidence: float = 0.0
    is_sample: bool = False
    media_type: str = "unknown"  # episode | movie | extra | unknown

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class FolderInfo:
    name: str
    title: str
    words: list[str]
    tags: dict[str, list[str]]
    year: int | None
    season: int | None
    is_season: bool
    is_variant_only: bool
    is_extras: bool = False


# ---------------------------------------------------------------- utilidades


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def norm_key(text: str) -> str:
    """Clave para comparar títulos: minúsculas, sin acentos ni signos ni espacios."""
    return re.sub(r"[^a-z0-9]", "", strip_accents(text).lower())


def norm_words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", strip_accents(text).lower()) if w]


def _add_tag(tags: dict[str, list[str]], cat: str, value: str) -> None:
    lst = tags.setdefault(cat, [])
    if value not in lst:
        lst.append(value)


def extract_tags(text: str) -> tuple[dict[str, list[str]], str]:
    """Devuelve las etiquetas encontradas y el texto sin ellas (para sacar el título)."""
    tags: dict[str, list[str]] = {}
    out = text
    for rx, (cat, value) in _PHRASES:
        if rx.search(out):
            _add_tag(tags, cat, value)
            out = rx.sub(" ", out)

    def bracket(m: re.Match[str]) -> str:
        inner = next(g for g in m.groups() if g is not None)
        if _CRC_RE.match(inner.strip()):
            return " "
        toks = [t for t in _TOKEN_SPLIT.split(inner) if t]
        known = [t for t in toks if t.lower() in _TAGS or _is_res_token(t)]
        if toks and len(known) == len(toks):
            for t in toks:
                _record(tags, t, bracketed=True)
            return " "
        year = _YEAR_RE.fullmatch(inner.strip())
        if year:
            return f" {inner.strip()} "
        if inner.strip().isdigit():
            return f" {inner.strip()} "
        # Corchete con texto (grupo de fansub, comentario): se descarta del título.
        for t in toks:
            if t.lower() in _TAGS:
                _record(tags, t, bracketed=True)
        return " " if m.group(0).startswith("[") else f" {inner} "

    out = _BRACKET_RE.sub(bracket, out)
    kept = []
    for raw in re.split(r"(\s+|[._]+)", out):
        tok = raw.strip(" ._-")
        if tok and (tok.lower() in _TAGS or _is_res_token(tok)) and _counts(tok):
            _record(tags, tok, bracketed=False)
            kept.append(" ")
        else:
            kept.append(raw)
    return tags, "".join(kept)


def _is_res_token(tok: str) -> bool:
    return bool(re.fullmatch(r"(?i)\d{3,4}[pi]", tok))


def _counts(tok: str) -> bool:
    low = tok.lower()
    if low in _AMBIGUOUS:
        return tok.isupper() and (low in _ALWAYS_SHORT_OK or len(tok) >= 2)
    return True


def _record(tags: dict[str, list[str]], tok: str, *, bracketed: bool) -> None:
    low = tok.lower()
    if low in _TAGS:
        if low in _AMBIGUOUS and not bracketed and not tok.isupper():
            return
        cat, value = _TAGS[low]
        _add_tag(tags, cat, value)
    elif _is_res_token(tok):
        _add_tag(tags, "resolution", low.replace("i", "p"))


def clean_title(text: str) -> str:
    t = re.sub(r"[._]+", " ", text)
    t = re.sub(r"\s+-\s*$|^\s*-\s+", " ", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = t.strip(" -_.,~#")
    return t


def _strip_year(text: str) -> tuple[str, int | None]:
    found = list(_YEAR_RE.finditer(text))
    if not found:
        return text, None
    m = found[-1]
    return (text[: m.start()] + text[m.end() :]), int(m.group(1))


# ---------------------------------------------------------------- nombres de fichero


def split_subtitle_suffix(stem: str) -> tuple[str, str | None, list[str]]:
    """`Serie 01.ca.forced` → (`Serie 01`, `ca`, [`forced`])."""
    lang, flags = None, []
    while "." in stem:
        head, last = stem.rsplit(".", 1)
        low = last.lower()
        if low in SUB_FLAGS:
            flags.append(low)
        elif low in SUB_LANGS and lang is None:
            lang = SUB_LANGS[low]
        else:
            break
        stem = head
    return stem, lang, flags


def _stem_of(filename: str) -> tuple[str, str]:
    ext = split_ext(filename)
    stem = filename[: -(len(ext) + 1)] if ext else filename
    return stem, ext


def _strip_copy_suffix(stem: str) -> str:
    """`Serie 10 (1)` → `Serie 10`; `Serie_2` se queda igual (no queda otro número)."""
    m = _COPY_SUFFIX_RE.search(stem)
    if m and re.search(r"\d", stem[: m.start()]):
        return stem[: m.start()]
    return stem


def leading_number(filename: str) -> int | None:
    """Número con el que empieza el nombre (sin etiquetas ni grupo de fansub), si lo hay."""
    stem, ext = _stem_of(filename)
    if ext in SUBTITLE:
        stem = split_subtitle_suffix(stem)[0]
    _, text = extract_tags(_strip_copy_suffix(stem))
    m = _NUMBER_RE.match(text.lstrip(" ._-"))
    if not m or (len(m.group("n")) == 4 and _YEAR_RE.fullmatch(m.group("n"))):
        return None
    return int(m.group("n"))


def parse_filename(filename: str, *, prefer_leading: bool = False) -> Parsed:
    """`prefer_leading`: la carpeta numera por delante (D-052); el número inicial gana."""
    stem, ext = _stem_of(filename)
    p = Parsed()
    if ext in SUBTITLE:
        stem, p.sub_lang, p.sub_flags = split_subtitle_suffix(stem)
    stem = _strip_copy_suffix(stem)
    tags, text = extract_tags(stem)
    p.tags = tags
    p.is_sample = "Sample" in tags.get("edition", []) or bool(
        re.search(r"(?i)(?:^|[ ._-])sample(?:$|[ ._-])", stem)
    )

    extra = _EXTRA_TOKEN_RE.search(text)
    if extra:  # opening o ending sin créditos (D-054)
        p.title = clean_title(_strip_year(text[: extra.start()])[0]) or None
        p.media_type, p.rule, p.confidence = "extra", "extra", 0.9
        return p

    for name, rx, conf in _RULES:
        m = rx.search(text)
        if not m:
            continue
        gd = m.groupdict()
        e = int(gd["e"])
        end = None
        if gd.get("more"):
            nums = [int(x) for x in re.findall(r"\d{1,4}", gd["more"])]
            end = nums[-1] if nums else None
        elif gd.get("end"):
            end = int(gd["end"])
        before, after = text[: m.start()], text[m.end() :]
        if "s" in gd and gd["s"] is not None:
            p.season, p.episode = int(gd["s"]), e
            p.episode_end = end if end and end > e else None
        else:
            p.absolute = e
            p.absolute_end = end if end and end > e else None
        p.rule, p.confidence = name, conf
        _finish(p, before, after)
        return p

    decimal = _DECIMAL_RE.search(text)
    if decimal:  # `12.5`: especial sin número (D-053)
        p.season = 0
        p.rule, p.confidence = "decimal", 0.5
        _finish(p, text[: decimal.start()], text[decimal.end() :])
        return p

    # Absoluto: número suelto que no es año ni resolución.
    candidates = []
    for m in _NUMBER_RE.finditer(text):
        n = m.group("n")
        if len(n) == 4 and _YEAR_RE.fullmatch(n):
            continue
        if n in _RESOLUTION_NUMBERS and text[m.end() : m.end() + 1].lower() in ("p", "i"):
            continue
        candidates.append(m)
    if candidates:
        dash = [m for m in candidates if re.search(r"-\s*$", text[: m.start()])]
        m = dash[0] if dash else candidates[-1]
        first = candidates[0]
        leads = not clean_title(text[: first.start()])
        if m.start() == 0 or not clean_title(text[: m.start()]) or (prefer_leading and leads):
            m = first
        n = int(m.group("n"))
        end = int(m.group("end")) if m.group("end") else None
        if end is not None and not (n < end <= n + 12):
            end = None  # `1-2` de «Ranma 1-2» no es un rango de episodios
        p.absolute = n
        p.absolute_end = end if end and end > n else None
        p.rule = "absoluto" if len(candidates) == 1 else "absoluto-ambiguo"
        p.confidence = 0.75 if len(candidates) == 1 else 0.6
        if m.start() == 0 or (prefer_leading and m is first):
            p.rule = "numero-inicial"
        _finish(p, text[: m.start()], text[m.end() :])
        return p

    title, year = _strip_year(text)
    p.title = clean_title(title) or None
    p.year = year
    p.media_type = "movie"
    p.rule = "pelicula" if year else "sin-numero"
    p.confidence = 0.8 if year else 0.5
    return p


def _finish(p: Parsed, before: str, after: str) -> None:
    before, year = _strip_year(before)
    p.year = year
    p.title = clean_title(before) or None
    rest, _ = _strip_year(after)
    et = clean_title(rest)
    p.episode_title = et if re.search(r"[^\W\d_]{2,}", et) else None
    p.media_type = "episode"


# ---------------------------------------------------------------- carpetas


def parse_folder(name: str) -> FolderInfo:
    tags, text = extract_tags(name)
    text_no_year, year = _strip_year(text)
    title = clean_title(text_no_year)
    season = None
    is_season = False
    m = _SEASON_FOLDER_RE.match(title)
    if m:
        season, is_season = int(m.group("s")), True
    elif _SPECIALS_FOLDER_RE.match(title):
        season, is_season = 0, True
    words = norm_words(title)
    is_variant_only = not words and (bool(tags) or year is not None)
    is_extras = not is_season and bool(_EXTRAS_FOLDER_RE.match(title))
    return FolderInfo(name, title, words, tags, year, season, is_season, is_variant_only, is_extras)


def variant_label(tags: dict[str, list[str]], year: int | None, extra: list[str] = ()) -> str:
    parts: list[str] = []
    if year is not None:
        parts.append(str(year))
    parts.extend(extra)
    for cat in ("edition", "resolution", "source", "language"):
        parts.extend(v for v in tags.get(cat, []) if v != "Sample")
    return " · ".join(dict.fromkeys(parts))


def resolve_with_context(p: Parsed, folders: list[FolderInfo]) -> Parsed:
    """Completa el resultado del fichero con la temporada de su carpeta."""
    if folders and folders[-1].is_extras:  # carpeta de extras (D-054)
        p.season = p.episode = p.episode_end = p.absolute = p.absolute_end = None
        p.media_type, p.rule, p.confidence = "extra", "carpeta-extras", 0.9
        return p
    season_folder = next((f for f in reversed(folders) if f.is_season), None)
    if season_folder is None or p.season is not None:
        return p
    if p.absolute is not None:
        p.season = season_folder.season
        p.episode, p.episode_end = p.absolute, p.absolute_end
        p.absolute = p.absolute_end = None
        p.rule += "+carpeta"
    elif p.media_type == "movie":
        # Sin número dentro de una carpeta de temporada o de especiales: episodio sin numerar.
        p.season = season_folder.season
        p.media_type = "episode"
        p.episode_title = p.title
        p.title = None
        p.rule = "carpeta-temporada"
        p.confidence = 0.4
    return p

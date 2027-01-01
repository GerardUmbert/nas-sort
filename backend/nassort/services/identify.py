"""Identificación, catálogo de episodios, mapeo y matriz (add-metadata-identification).

Toda la red ocurre fuera de transacciones: se lee de la BD, se consulta a los proveedores y se
guarda el resultado de cada familia en una transacción corta (D-010, D-029).
"""

from __future__ import annotations

import json
import logging
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from nassort.db import Database
from nassort.db.journal import now_iso
from nassort.jobs import JobContext, JobManager
from nassort.services import Author
from nassort.services.errors import ConflictError, InvalidInputError, NotFoundError, ServiceError
from nassort.services.mapping import FileParse, build_matrix, map_files
from nassort.services.metadata import jellyfin as jf
from nassort.services.metadata import tmdb, tvdb
from nassort.services.metadata.http import (
    HttpClient,
    ProviderAuthError,
    ProviderError,
    RateLimiter,
)
from nassort.services.metadata.models import Candidate, Catalog, CatalogEpisode, WorkInfo
from nassort.services.scoring import Decision, Subject, decide, score
from nassort.services.settings import SettingsService

log = logging.getLogger(__name__)

CATALOG_MAX_AGE = timedelta(days=7)
WORK_INFO_MAX_AGE = timedelta(days=30)
ENRICH = 5
ORDERINGS_BASE = {"tmdb": ["aired"], "tvdb": ["aired", "dvd", "absolute"]}
BATCH = 1000

TransportFactory = Callable[[str], httpx.BaseTransport | None]


class Provider(Protocol):
    provider: str

    def search(self, query: str, media_type: str, language: str) -> list[Candidate]: ...
    def details(self, provider_id: str, media_type: str, language: str) -> Candidate | None: ...
    def alternative_titles(self, provider_id: str, media_type: str) -> set[str]: ...
    def episode_groups(self, provider_id: str) -> list[dict[str, Any]]: ...
    def catalog(self, provider_id: str, ordering: str, languages: list[str]) -> Catalog | None: ...
    def movie_catalog(self, provider_id: str, languages: list[str]) -> Catalog | None: ...
    def work_info(self, provider_id: str, media_type: str, language: str) -> WorkInfo | None: ...


class NoProviderError(ServiceError):
    status = 409


@dataclass
class Family:
    """Grupos hermanos (misma clave de serie) que comparten identificación (D-031)."""

    key: tuple[Any, ...]
    media_type: str
    groups: list[dict[str, Any]]
    names: list[str]
    year: int | None
    episodes: int | None
    dirs: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    @property
    def ids(self) -> list[int]:
        return [g["id"] for g in self.groups]

    def locked(self) -> dict[str, Any] | None:
        for g in self.groups:
            ident = g.get("ident")
            if ident and (ident["source"] == "manual" or ident["author"] == "user"):
                return ident
        return None


def _join(root: str, rel: str) -> str:
    return f"{root.rstrip('/')}/{rel}" if rel else root


class IdentifyService:
    def __init__(
        self,
        db: Database,
        settings: SettingsService,
        jobs: JobManager,
        *,
        transport_factory: TransportFactory | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.jobs = jobs
        self.transport_factory = transport_factory or (lambda _p: None)
        self.sleep = sleep
        self._limiters: dict[str, RateLimiter] = {}
        self._clients: dict[str, tuple[tuple[str, ...], Any]] = {}
        self._clients_lock = threading.Lock()  # solo el diccionario; nunca alrededor de red o BD

    # ------------------------------------------------------------------ proveedores

    def _http(self, provider: str, base_url: str, rate: Callable[[], float]) -> HttpClient:
        kw: dict[str, Any] = {}
        if self.sleep is not None:
            kw["sleep"] = self.sleep
        limiter = self._limiters.setdefault(provider, RateLimiter(rate, **kw))
        return HttpClient(
            self.db,
            provider,
            base_url,
            limiter=limiter,
            transport=self.transport_factory(provider),
            **kw,
        )

    def _rate(self) -> float:
        return float(self.settings.get("metadata_rate_per_s"))

    def providers(self) -> list[Provider]:
        """Clientes de los proveedores con clave. Se reutilizan mientras la clave no cambie."""
        wanted = {
            "tmdb": (self.settings.secret("tmdb_api_key"),),
            "tvdb": (self.settings.secret("tvdb_api_key"), self.settings.secret("tvdb_pin")),
        }
        out: list[Provider] = []
        with self._clients_lock:
            for name, creds in wanted.items():
                cached = self._clients.get(name)
                if cached and cached[0] != creds:
                    cached[1].http.close()
                    cached = None
                    del self._clients[name]
                if not creds[0]:
                    continue
                if cached is None:
                    if name == "tmdb":
                        prov: Any = tmdb.Tmdb(self._http("tmdb", tmdb.BASE_URL, self._rate), *creds)
                    else:
                        prov = tvdb.Tvdb(self._http("tvdb", tvdb.BASE_URL, self._rate), *creds)
                    cached = self._clients[name] = (creds, prov)
                out.append(cached[1])
        return out

    def close(self) -> None:
        with self._clients_lock:
            for _creds, prov in self._clients.values():
                prov.http.close()
            self._clients.clear()

    def has_provider(self) -> bool:
        return bool(self.settings.secret("tmdb_api_key") or self.settings.secret("tvdb_api_key"))

    def provider(self, name: str) -> Provider:
        for p in self.providers():
            if p.provider == name:
                return p
        raise NoProviderError(f"No hay clave de {name.upper()} configurada en Ajustes")

    def languages(self) -> list[str]:
        langs = [x.strip() for x in str(self.settings.get("metadata_languages")).split(",")]
        return [x for x in langs if x] or ["en-US"]

    # ------------------------------------------------------------------ familias

    def families(
        self, *, root_id: int | None = None, group_ids: list[int] | None = None
    ) -> list[Family]:
        where = ["g.status != 'ignored'"]
        args: list[Any] = []
        if root_id:
            where.append("g.root_id = ?")
            args.append(root_id)
        if group_ids:
            where.append(f"g.series_key IN (SELECT series_key FROM groups WHERE id IN"
                         f" ({','.join('?' * len(group_ids))}))")  # fmt: skip
            args += group_ids

        def read(c):
            groups = [
                dict(r)
                for r in c.execute(
                    "SELECT g.id, g.label, g.variant_label, g.series_key, g.media_type, g.year,"
                    " g.source_dir, g.context_json, g.status, r.path AS root_path"
                    " FROM groups g LEFT JOIN roots r ON r.id = g.root_id"
                    f" WHERE {' AND '.join(where)} ORDER BY g.series_key, g.id",
                    args,
                )
            ]
            ids = [g["id"] for g in groups]
            idents: dict[int, dict] = {}
            episodes: dict[int, int] = {}
            files: dict[int, list[str]] = {}
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                marks = ",".join("?" * len(chunk))
                for r in c.execute(
                    f"SELECT * FROM identifications WHERE group_id IN ({marks})", chunk
                ):
                    idents[r["group_id"]] = dict(r)
                for r in c.execute(
                    "SELECT gf.group_id, count(DISTINCT coalesce(p.season, -1) || ':' ||"
                    " coalesce(p.episode, p.absolute, -1)) AS n"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN parses p ON p.file_id = f.id"
                    f" WHERE gf.role = 'video' AND f.gone = 0 AND gf.group_id IN ({marks})"
                    " GROUP BY gf.group_id",
                    chunk,
                ):
                    episodes[r["group_id"]] = r["n"]
                for r in c.execute(
                    "SELECT gf.group_id, f.relpath FROM group_files gf"
                    " JOIN files f ON f.id = gf.file_id"
                    f" WHERE gf.role = 'video' AND f.gone = 0 AND gf.group_id IN ({marks})"
                    " ORDER BY f.relpath",
                    chunk,
                ):
                    lst = files.setdefault(r["group_id"], [])
                    if len(lst) < 20:
                        lst.append(r["relpath"])
            return groups, idents, episodes, files

        groups, idents, episodes, files = self.db.library.readers.read(read)
        fams: dict[tuple, Family] = {}
        for g in groups:
            g["ident"] = idents.get(g["id"])
            key = (g["series_key"], g["media_type"]) + (
                (g["year"],) if g["media_type"] == "movie" else ()
            )
            fam = fams.get(key)
            if fam is None:
                fam = fams[key] = Family(key, g["media_type"], [], [], None, None)
            fam.groups.append(g)
            ctx = json.loads(g["context_json"] or "{}")
            for n in [g["label"], *(ctx.get("titles") or [])[:3]]:
                if n and n not in fam.names:
                    fam.names.append(n)
            root = g["root_path"] or ""
            fam.dirs.append(_join(root, g["source_dir"] or ""))
            fam.files += [_join(root, rel) for rel in files.get(g["id"], [])]
            if episodes.get(g["id"]):
                fam.episodes = max(fam.episodes or 0, episodes[g["id"]])
        for fam in fams.values():
            years = Counter(g["year"] for g in fam.groups if g["year"])
            fam.year = years.most_common(1)[0][0] if years else None
        return list(fams.values())

    # ------------------------------------------------------------------ identificación

    def _hints(self) -> jf.Hints | None:
        rows = self.db.library.readers.read(
            lambda c: [dict(r) for r in c.execute("SELECT * FROM jellyfin_items")]
        )
        return jf.Hints.build(rows) if rows else None

    def identify_family(
        self,
        fam: Family,
        providers: list[Provider],
        hints: jf.Hints | None,
        threshold: float,
    ) -> Decision:
        langs = self.languages()
        subject = Subject(fam.names[:4], fam.media_type, fam.year, fam.episodes)
        hinted = hints.match(fam.dirs[0], fam.files, fam.names, fam.media_type) if hints else set()
        collected: list[Candidate] = []
        for prov in providers:
            cands: list[Candidate] = []
            for q in fam.names[:3]:
                found = prov.search(q, fam.media_type, langs[0])
                if not found:
                    for lang in langs[1:]:
                        found = prov.search(q, fam.media_type, lang)
                        if found:
                            break
                cands += found
            for p, pid in sorted(hinted):
                if p != prov.provider:
                    continue
                c = prov.details(pid, fam.media_type, langs[0])
                if c is not None:
                    c.hinted = True
                    cands.append(c)
            prelim = decide(subject, cands, threshold)
            for c, _s in prelim.ranked[:ENRICH]:
                d = prov.details(c.provider_id, fam.media_type, langs[0])
                if d is not None:
                    c.episode_count = d.episode_count or c.episode_count
                    c.year = c.year or d.year
                    c.titles |= d.all_titles()
                c.titles |= prov.alternative_titles(c.provider_id, fam.media_type)
            dec = decide(subject, prelim_cands(prelim), threshold)
            if dec.action != "identify" and dec.ranked:
                # Nombres traducidos de los mejores, en los demás idiomas.
                for c, _s in dec.ranked[:3]:
                    for lang in langs[1:]:
                        d = prov.details(c.provider_id, fam.media_type, lang)
                        if d is not None:
                            c.titles |= d.all_titles()
                dec = decide(subject, prelim_cands(dec), threshold)
            if dec.action == "identify":
                return dec
            collected += [c for c, _ in dec.ranked]
        if not collected:
            return Decision("none", None, [])
        ranked = sorted(((c, score(subject, c)) for c in collected), key=lambda x: -x[1])
        return Decision("propose", ranked[0], ranked)

    def run_identify(self, ctx: JobContext) -> None:
        providers = self.providers()
        if not providers:
            raise NoProviderError(
                "No hay ninguna clave de TMDB ni de TheTVDB. Configura una en Ajustes."
            )
        params = ctx.params
        author = Author(params.get("author", "user"))
        fams = self.families(root_id=params.get("root_id"), group_ids=params.get("group_ids"))
        force = bool(params.get("force"))
        threshold = float(self.settings.get("identify_threshold"))
        hints = self._hints()
        stats = Counter()
        touched: set[tuple[str, str, str, str]] = set()
        for n, fam in enumerate(fams):
            ctx.checkpoint()
            ctx.progress(n / max(1, len(fams)), f"Identificando {fam.names[0]}")
            locked = fam.locked()
            if locked is not None:
                missing = [g["id"] for g in fam.groups if not g["ident"]]
                if missing:
                    self._save_identification(missing, locked, Author.AUTO, source=locked["source"])
                touched.add(_ref(locked))
                stats["manual"] += 1
                continue
            if not force and all(g["ident"] for g in fam.groups):
                stats["skipped"] += 1
                continue
            try:
                dec = self.identify_family(fam, providers, hints, threshold)
            except ProviderAuthError:
                raise
            except ProviderError as e:
                log.warning("Identificación de %s falló: %s", fam.names[0], e)
                stats["errors"] += 1
                continue
            if dec.action == "identify" and dec.best is not None:
                c, s = dec.best
                ident = {
                    "provider": c.provider,
                    "provider_id": c.provider_id,
                    "ordering": "aired" if fam.media_type == "series" else "movie",
                    "confidence": round(s / 100, 3),
                    "title": c.title,
                    "year": c.year,
                    "media_type": fam.media_type,
                }
                self._save_identification(
                    fam.ids, ident, author, source="jellyfin" if c.hinted else "auto"
                )
                self._close_proposals(fam.ids)
                touched.add(_ref(ident))
                stats["identified"] += 1
            elif dec.action == "propose":
                self._propose(fam, dec)
                stats["proposed"] += 1
            else:
                self._propose(fam, dec)
                stats["not_found"] += 1
        ctx.progress(0.9, "Descargando episodios")
        for ref in sorted(touched):
            ctx.checkpoint()
            try:
                self.refresh_catalog(*ref)
            except ProviderError as e:
                log.warning("Catálogo %s falló: %s", ref, e)
                stats["errors"] += 1
        ctx.progress(
            1.0,
            f"{stats['identified']} identificadas, {stats['proposed'] + stats['not_found']}"
            f" para revisar, {stats['skipped'] + stats['manual']} sin cambios",
        )

    def _save_identification(
        self, group_ids: list[int], ident: dict[str, Any], author: Author, *, source: str
    ) -> None:
        ts = now_iso()
        rows = [
            (gid, ident["provider"], str(ident["provider_id"]), ident.get("ordering") or "aired",
             ",".join(self.languages()[:1]), ident.get("confidence"), source, author.value, ts,
             ident.get("title"), ident.get("year"), ident.get("media_type") or "series")
            for gid in group_ids
        ]  # fmt: skip

        def write(c) -> None:
            for r in rows:
                old = c.execute(
                    "SELECT provider, provider_id, ordering FROM identifications"
                    " WHERE group_id = ?",
                    (r[0],),
                ).fetchone()
                if old and tuple(old) != (r[1], r[2], r[3]):
                    # Otra serie u otro orden: sus mapeos automáticos ya no valen.
                    c.execute(
                        "DELETE FROM mappings WHERE group_id = ? AND author NOT IN ('user', 'ai')",
                        (r[0],),
                    )
                c.execute(
                    "INSERT INTO identifications(group_id, provider, provider_id, ordering,"
                    " language, confidence, source, author, decided_at, title, year, media_type)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(group_id) DO UPDATE SET"
                    " provider=excluded.provider, provider_id=excluded.provider_id,"
                    " ordering=excluded.ordering, language=excluded.language,"
                    " confidence=excluded.confidence, source=excluded.source,"
                    " author=excluded.author, decided_at=excluded.decided_at,"
                    " title=excluded.title, year=excluded.year, media_type=excluded.media_type",
                    r,
                )

        self.db.library.writer.run(write)

    # ------------------------------------------------------------------ propuestas

    def _propose(self, fam: Family, dec: Decision) -> None:
        target = f"group:{min(fam.ids)}"
        payload = json.dumps(
            {
                "group_ids": fam.ids,
                "label": fam.names[0],
                "media_type": fam.media_type,
                "year": fam.year,
                "candidates": [c.to_dict(s) for c, s in dec.ranked[:3]],
            },
            ensure_ascii=False,
        )
        ts = now_iso()
        marks = ",".join("?" * len(fam.ids))

        def write(c) -> None:
            row = c.execute(
                "SELECT id FROM proposals WHERE kind = 'identification' AND target = ?"
                " AND status = 'pending'",
                (target,),
            ).fetchone()
            if row:
                c.execute("UPDATE proposals SET payload_json = ? WHERE id = ?", (payload, row[0]))
            else:
                c.execute(
                    "INSERT INTO proposals(kind, target, payload_json, author, created_at)"
                    " VALUES ('identification', ?, ?, 'auto', ?)",
                    (target, payload, ts),
                )
            c.execute(
                f"UPDATE groups SET status = 'review' WHERE status = 'new' AND id IN ({marks})",
                fam.ids,
            )

        self.db.library.writer.run(write)

    def _close_proposals(self, group_ids: list[int]) -> None:
        targets = [f"group:{g}" for g in group_ids]
        marks = ",".join("?" * len(targets))
        self.db.library.writer.run(
            lambda c: c.execute(
                "UPDATE proposals SET status = 'rejected', decided_at = ?"
                f" WHERE kind = 'identification' AND status = 'pending' AND target IN ({marks})",
                [now_iso(), *targets],
            )
        )

    # ------------------------------------------------------------------ manual

    def search(
        self, q: str, provider: str, media_type: str, year: int | None = None
    ) -> list[dict[str, Any]]:
        if not q.strip():
            raise InvalidInputError("Escribe algo que buscar")
        prov = self.provider(provider)
        langs = self.languages()
        cands: list[Candidate] = []
        for lang in langs[:2]:
            cands += prov.search(q.strip(), media_type, lang)
        subject = Subject([q], media_type, year)
        dec = decide(subject, cands, 101)
        return [c.to_dict(s) for c, s in dec.ranked[:20]]

    def orderings(self, provider: str, provider_id: str) -> list[dict[str, Any]]:
        prov = self.provider(provider)
        out = [{"ordering": "aired", "name": "Emisión", "type": "emisión"}]
        extra = [o for o in prov.episode_groups(provider_id) if o["ordering"] != "aired"]
        return out + extra

    def set_manual(
        self,
        group_id: int,
        *,
        provider: str,
        provider_id: str,
        ordering: str | None,
        media_type: str | None = None,
        apply_to_siblings: bool = True,
        author: Author = Author.USER,
    ) -> dict[str, Any]:
        if provider not in ("tmdb", "tvdb"):
            raise InvalidInputError("Proveedor no válido")
        if not str(provider_id).strip():
            raise InvalidInputError("Falta el ID")
        group = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT id, series_key, media_type, label FROM groups WHERE id = ?", (group_id,)
            ).fetchone()
        )
        if group is None:
            raise NotFoundError(f"Grupo {group_id} no encontrado")
        mt = media_type or group["media_type"]
        ordering = ordering or ("movie" if mt == "movie" else "aired")
        valid = ordering in ORDERINGS_BASE[provider] or (
            provider == "tmdb" and ordering.startswith("group:")
        )
        if mt == "series" and not valid:
            raise InvalidInputError(f"Orden no válido para {provider}: {ordering}")
        ids = [group_id]
        if apply_to_siblings:
            ids = self.db.library.readers.read(
                lambda c: [
                    r[0]
                    for r in c.execute(
                        "SELECT g.id FROM groups g LEFT JOIN identifications i"
                        " ON i.group_id = g.id WHERE g.series_key = ? AND g.media_type = ?"
                        " AND (g.id = ? OR i.group_id IS NULL OR i.source != 'manual')",
                        (group["series_key"], group["media_type"], group_id),
                    )
                ]
            )
        ident = {
            "provider": provider,
            "provider_id": str(provider_id).strip(),
            "ordering": ordering,
            "confidence": 1.0,
            "media_type": mt,
            "title": None,
            "year": None,
        }
        self._save_identification(ids, ident, author, source="manual")
        self._close_proposals(ids)
        job_id = self.jobs.submit(
            "catalog",
            {"provider": provider, "provider_id": ident["provider_id"], "ordering": ordering,
             "media_type": mt},
            author=author.value,
        )  # fmt: skip
        return {"group_ids": ids, "job_id": job_id, "identification": self.identification(group_id)}

    def clear(self, group_id: int) -> None:
        def write(c) -> None:
            c.execute(
                "DELETE FROM mappings WHERE group_id = ? AND author NOT IN ('user', 'ai')",
                (group_id,),
            )
            c.execute("DELETE FROM identifications WHERE group_id = ?", (group_id,))

        self.db.library.writer.run(write)

    def identification(self, group_id: int) -> dict[str, Any] | None:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT * FROM identifications WHERE group_id = ?", (group_id,)
            ).fetchone()
        )
        return dict(row) if row else None

    # ------------------------------------------------------------------ catálogo

    def catalog_fresh(self, provider: str, provider_id: str, ordering: str) -> bool:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT fetched_at FROM catalog_series WHERE provider = ? AND provider_id = ?"
                " AND ordering = ?",
                (provider, provider_id, ordering),
            ).fetchone()
        )
        if row is None:
            return False
        fetched = datetime.fromisoformat(row[0].replace("Z", "+00:00"))
        return datetime.now(UTC) - fetched < CATALOG_MAX_AGE

    def refresh_catalog(
        self, provider: str, provider_id: str, ordering: str, media_type: str, *, force=False
    ) -> int:
        """Descarga (si hace falta) el catálogo y recalcula los mapeos. Devuelve nº de mapeos."""
        if force or not self.catalog_fresh(provider, provider_id, ordering):
            prov = self.provider(provider)
            langs = self.languages()
            if media_type == "movie":
                cat = prov.movie_catalog(provider_id, langs)
            else:
                cat = prov.catalog(provider_id, ordering, langs)
            if cat is None:
                raise ProviderError(f"{provider}: {provider_id} no existe")
            self._save_catalog(cat)
        self.refresh_work_info(provider, provider_id, media_type, force=force)
        return self.remap(provider, provider_id, ordering)

    # ------------------------------------------------------------------ clasificación

    def work_info(self, provider: str, provider_id: str, media_type: str) -> dict[str, Any] | None:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT * FROM work_info WHERE provider = ? AND provider_id = ? AND media_type = ?",
                (provider, provider_id, media_type),
            ).fetchone()
        )
        if row is None:
            return None
        d = dict(row)
        d["genres"] = json.loads(d.pop("genres_json") or "[]")
        d["ratings"] = json.loads(d.pop("ratings_json") or "{}")
        d["anime"] = bool(d["anime"])
        return d

    def _work_info_fresh(self, provider: str, provider_id: str, media_type: str) -> bool:
        info = self.work_info(provider, provider_id, media_type)
        if info is None:
            return False
        fetched = datetime.fromisoformat(info["fetched_at"].replace("Z", "+00:00"))
        return datetime.now(UTC) - fetched < WORK_INFO_MAX_AGE

    def refresh_work_info(
        self, provider: str, provider_id: str, media_type: str, *, force: bool = False
    ) -> bool:
        """Géneros, idioma original y calificaciones de una obra (D-060, D-061).

        No es imprescindible para identificar: si el proveedor falla, se registra y se sigue.
        Devuelve si se ha descargado.
        """
        if not force and self._work_info_fresh(provider, provider_id, media_type):
            return False
        try:
            info = self.provider(provider).work_info(provider_id, media_type, self.languages()[0])
        except ProviderAuthError:
            raise
        except ServiceError as e:
            log.warning("Sin datos de clasificación de %s %s: %s", provider, provider_id, e)
            return False
        if info is None:
            return False
        row = (provider, provider_id, media_type, json.dumps(info.genres, ensure_ascii=False),
               info.original_language, int(info.anime),
               json.dumps(info.ratings, ensure_ascii=False, sort_keys=True), now_iso())  # fmt: skip
        self.db.library.writer.run(
            lambda c: c.execute("INSERT OR REPLACE INTO work_info VALUES (?,?,?,?,?,?,?,?)", row)
        )
        return True

    def run_classify(self, ctx: JobContext) -> None:
        """Rellena los datos de clasificación de las obras ya identificadas (con caché)."""
        force = bool(ctx.params.get("force"))
        works = self.db.library.readers.read(
            lambda c: [
                tuple(r)
                for r in c.execute(
                    "SELECT DISTINCT i.provider, i.provider_id, i.media_type FROM identifications i"
                    " LEFT JOIN work_info w ON w.provider = i.provider"
                    "  AND w.provider_id = i.provider_id AND w.media_type = i.media_type"
                    " WHERE ? OR w.provider IS NULL ORDER BY i.provider, i.provider_id",
                    (int(force),),
                )
            ]
        )
        done = 0
        for n, (provider, provider_id, media_type) in enumerate(works):
            ctx.checkpoint()
            ctx.progress(n / max(1, len(works)), f"{provider} {provider_id}")
            if self.refresh_work_info(provider, provider_id, media_type, force=force):
                done += 1
        ctx.progress(1.0, f"{done} de {len(works)} obras con datos de clasificación")

    def _save_catalog(self, cat: Catalog) -> None:
        ts = now_iso()
        eps = [
            (cat.provider, cat.provider_id, cat.ordering, e.season, e.episode, e.absolute,
             json.dumps(e.titles, ensure_ascii=False), e.air_date)
            for e in cat.episodes
        ]  # fmt: skip

        def write(c) -> None:
            key = (cat.provider, cat.provider_id, cat.ordering)
            c.execute(
                "DELETE FROM catalog_episodes WHERE provider = ? AND provider_id = ?"
                " AND ordering = ?",
                key,
            )
            c.executemany("INSERT OR REPLACE INTO catalog_episodes VALUES (?,?,?,?,?,?,?,?)", eps)
            c.execute(
                "INSERT OR REPLACE INTO catalog_series VALUES (?,?,?,?,?,?,?,?,?)",
                (*key, cat.media_type, cat.title, cat.original_title, cat.year,
                 json.dumps(sorted(cat.titles), ensure_ascii=False), ts),
            )  # fmt: skip
            c.execute(
                "UPDATE identifications SET title = ?, year = coalesce(?, year)"
                " WHERE provider = ? AND provider_id = ? AND ordering = ?",
                (cat.title, cat.year, *key),
            )

        self.db.library.writer.run(write)

    def _episodes(self, provider: str, provider_id: str, ordering: str) -> list[CatalogEpisode]:
        return self.db.library.readers.read(
            lambda c: [
                CatalogEpisode(
                    r["season"], r["episode"], r["absolute"], json.loads(r["titles_json"] or "{}"),
                    r["air_date"],
                )
                for r in c.execute(
                    "SELECT * FROM catalog_episodes WHERE provider = ? AND provider_id = ?"
                    " AND ordering = ? ORDER BY season, episode",
                    (provider, provider_id, ordering),
                )
            ]
        )  # fmt: skip

    def remap(self, provider: str, provider_id: str, ordering: str) -> int:
        episodes = self._episodes(provider, provider_id, ordering)

        def read(c):
            gids = [
                r[0]
                for r in c.execute(
                    "SELECT group_id FROM identifications WHERE provider = ? AND provider_id = ?"
                    " AND ordering = ? AND media_type = 'series'",
                    (provider, provider_id, ordering),
                )
            ]
            files: dict[int, list[FileParse]] = {}
            manual: set[int] = set()
            for gid in gids:
                for r in c.execute(
                    "SELECT f.id, p.season, p.episode, p.episode_end, p.absolute, p.absolute_end,"
                    " p.episode_title, p.title_guess, p.rule, m.author AS m_author"
                    " FROM group_files gf JOIN files f ON f.id = gf.file_id"
                    " LEFT JOIN parses p ON p.file_id = f.id"
                    " LEFT JOIN mappings m ON m.file_id = f.id"
                    " WHERE gf.group_id = ? AND gf.role = 'video' AND f.gone = 0",
                    (gid,),
                ):
                    if r["m_author"] in ("user", "ai"):  # decisiones manuales (D-046)
                        manual.add(r["id"])
                        continue
                    files.setdefault(gid, []).append(
                        FileParse(r["id"], r["season"], r["episode"], r["episode_end"],
                                  r["absolute"], r["absolute_end"], r["episode_title"],
                                  r["title_guess"], r["rule"])
                    )  # fmt: skip
            return gids, files, manual

        gids, files, _manual = self.db.library.readers.read(read)
        rows = []
        for gid, fps in files.items():
            for m in map_files(fps, episodes).values():
                rows.append(
                    (m.file_id, gid, m.season, m.episode, m.episode_end, m.method, m.confidence)
                )
        marks = ",".join("?" * len(gids)) or "NULL"

        def write(c) -> None:
            c.execute(
                "DELETE FROM mappings WHERE author NOT IN ('user', 'ai')"
                f" AND group_id IN ({marks})",
                gids,
            )

        self.db.library.writer.run(write)
        for i in range(0, len(rows), BATCH):
            chunk = rows[i : i + BATCH]
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "INSERT INTO mappings(file_id, group_id, season, episode, episode_end, method,"
                    " confidence, author) VALUES (?,?,?,?,?,?,?, 'auto')"
                    " ON CONFLICT(file_id) DO UPDATE SET group_id=excluded.group_id,"
                    " season=excluded.season, episode=excluded.episode,"
                    " episode_end=excluded.episode_end, method=excluded.method,"
                    " confidence=excluded.confidence, author='auto'"
                    " WHERE mappings.author NOT IN ('user', 'ai')",
                    chunk,
                )
            )
        return len(rows)

    def run_catalog(self, ctx: JobContext) -> None:
        p = ctx.params
        ctx.progress(0.1, "Descargando episodios")
        n = self.refresh_catalog(
            p["provider"], p["provider_id"], p["ordering"], p.get("media_type", "series"),
            force=bool(p.get("force")),
        )  # fmt: skip
        ctx.progress(1.0, f"{n} ficheros mapeados")

    # ------------------------------------------------------------------ mapeo manual

    def set_mapping(
        self, file_id: int, season: int, episode: int, episode_end: int | None, author: Author
    ) -> dict[str, Any]:
        if season < 0 or episode < 0 or (episode_end is not None and episode_end < episode):
            raise InvalidInputError("Temporada o episodio no válidos")
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT gf.group_id, i.provider FROM group_files gf"
                " LEFT JOIN identifications i ON i.group_id = gf.group_id WHERE gf.file_id = ?",
                (file_id,),
            ).fetchone()
        )
        if row is None:
            raise NotFoundError(f"El fichero {file_id} no está en ningún grupo")
        if row["provider"] is None:
            raise ConflictError("Identifica antes la serie del grupo")
        rec = (file_id, row["group_id"], season, episode, episode_end, author.value)
        self.db.library.writer.run(
            lambda c: c.execute(
                "INSERT INTO mappings(file_id, group_id, season, episode, episode_end, method,"
                " confidence, author) VALUES (?,?,?,?,?, 'manual', 1.0, ?)"
                " ON CONFLICT(file_id) DO UPDATE SET group_id=excluded.group_id,"
                " season=excluded.season, episode=excluded.episode,"
                " episode_end=excluded.episode_end, method='manual', confidence=1.0,"
                " author=excluded.author",
                rec,
            )
        )
        return {"file_id": file_id, "group_id": row["group_id"], "season": season,
                "episode": episode, "episode_end": episode_end, "method": "manual"}  # fmt: skip

    def clear_mapping(self, file_id: int) -> None:
        ident = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT i.provider, i.provider_id, i.ordering FROM mappings m"
                " JOIN identifications i ON i.group_id = m.group_id WHERE m.file_id = ?",
                (file_id,),
            ).fetchone()
        )
        self.db.library.writer.run(
            lambda c: c.execute("DELETE FROM mappings WHERE file_id = ?", (file_id,))
        )
        if ident is not None:
            self.remap(*tuple(ident))

    # ------------------------------------------------------------------ matriz

    def matrix(self, group_id: int) -> dict[str, Any]:
        ident = self.identification(group_id)
        if ident is None:
            raise ConflictError("El grupo no está identificado")
        key = (ident["provider"], ident["provider_id"], ident["ordering"])

        def read(c):
            series = c.execute(
                "SELECT * FROM catalog_series WHERE provider = ? AND provider_id = ?"
                " AND ordering = ?",
                key,
            ).fetchone()
            cols = [
                dict(r)
                for r in c.execute(
                    "SELECT g.id, g.label, g.variant_label, g.source_dir FROM identifications i"
                    " JOIN groups g ON g.id = i.group_id WHERE i.provider = ? AND"
                    " i.provider_id = ? AND i.ordering = ? ORDER BY g.variant_label, g.id",
                    key,
                )
            ]
            ids = [col["id"] for col in cols]
            marks = ",".join("?" * len(ids))
            maps = [
                dict(r)
                for r in c.execute(
                    "SELECT m.* FROM mappings m JOIN files f ON f.id = m.file_id"
                    f" WHERE f.gone = 0 AND m.group_id IN ({marks})",
                    ids,
                )
            ]
            unmapped = [
                dict(r)
                for r in c.execute(
                    "SELECT gf.group_id, f.id, f.relpath FROM group_files gf"
                    " JOIN files f ON f.id = gf.file_id LEFT JOIN mappings m ON m.file_id = f.id"
                    f" WHERE gf.role = 'video' AND f.gone = 0 AND m.file_id IS NULL"
                    f" AND gf.group_id IN ({marks}) ORDER BY f.relpath LIMIT 2000",
                    ids,
                )
            ]
            return (dict(series) if series else None), cols, maps, unmapped

        series, cols, maps, unmapped = self.db.library.readers.read(read)
        if series is None:
            return {"identification": ident, "series": None, "columns": cols, "rows": [],
                    "summary": {}, "orphans": {}, "unmapped": unmapped}  # fmt: skip
        episodes = self._episodes(*key)
        m = build_matrix(episodes, [col["id"] for col in cols], maps, self.languages()[0])
        series["titles"] = json.loads(series.pop("titles_json") or "[]")
        file_info = {x["file_id"]: x for x in maps}
        return {
            "identification": ident,
            "series": series,
            "columns": cols,
            **m,
            "unmapped": unmapped,
            "mappings": {
                str(fid): {"method": x["method"], "confidence": x["confidence"],
                           "author": x["author"]}
                for fid, x in file_info.items()
            },
        }  # fmt: skip

    # ------------------------------------------------------------------ Jellyfin

    def jellyfin_prepare(self, data: Any) -> list[jf.JellyfinItem]:
        return jf.parse_items(data)

    def store_jellyfin(self, items: list[jf.JellyfinItem], origin: str) -> dict[str, int]:
        ts = now_iso()
        self.db.library.writer.run(
            lambda c: c.execute("DELETE FROM jellyfin_items WHERE origin = ?", (origin,))
        )
        rows = [it.row(origin, ts) for it in items]
        for i in range(0, len(rows), BATCH):
            chunk = rows[i : i + BATCH]
            self.db.library.writer.run(
                lambda c, chunk=chunk: c.executemany(
                    "INSERT OR REPLACE INTO jellyfin_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    chunk,
                )
            )
        return dict(Counter(it.type for it in items))

    def run_jellyfin_import(self, ctx: JobContext) -> None:
        items = ctx.params["items"]
        ctx.progress(0.2, f"Guardando {len(items)} elementos")
        counts = self.store_jellyfin(items, "import")
        ctx.progress(1.0, ", ".join(f"{v} {k}" for k, v in counts.items()) or "vacío")

    def run_jellyfin_sync(self, ctx: JobContext) -> None:
        url = str(self.settings.get("jellyfin_url")).strip().rstrip("/")
        token = self.settings.secret("jellyfin_api_key")
        if not url or not token:
            raise NoProviderError("Configura la URL y el token de Jellyfin en Ajustes")
        if not url.startswith(("http://", "https://")):
            raise InvalidInputError("La URL de Jellyfin debe empezar por http:// o https://")
        http = self._http("jellyfin", url, lambda: 10.0)
        try:
            client = jf.JellyfinClient(http, token)
            items: list[jf.JellyfinItem] = []
            for batch in client.items():
                ctx.checkpoint()
                items += batch
                ctx.progress(0.5, f"{len(items)} elementos leídos")
        finally:
            http.close()
        counts = self.store_jellyfin(items, "api")
        ctx.progress(1.0, ", ".join(f"{v} {k}" for k, v in counts.items()) or "vacío")

    def jellyfin_status(self) -> dict[str, Any]:
        rows = self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    "SELECT origin, type, count(*) AS n, max(imported_at) AS at,"
                    " sum(path IS NOT NULL) AS with_path FROM jellyfin_items"
                    " GROUP BY origin, type"
                )
            ]
        )
        return {
            "configured": bool(
                str(self.settings.get("jellyfin_url")).strip()
                and self.settings.secret("jellyfin_api_key")
            ),
            "counts": rows,
        }


def prelim_cands(dec: Decision) -> list[Candidate]:
    return [c for c, _ in dec.ranked]


def _ref(ident: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        ident["provider"],
        str(ident["provider_id"]),
        ident.get("ordering") or "aired",
        ident.get("media_type") or "series",
    )

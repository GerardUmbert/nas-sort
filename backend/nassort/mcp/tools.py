"""Herramientas MCP en una lista cerrada, por niveles (D-045, D-046).

- `read` y `propose`: siempre disponibles con el token. Leen o crean propuestas y borradores.
- `jobs`: lanzar análisis (solo leen los originales) y decidir propuestas. Ajuste
  `mcp_allow_jobs`.
- `apply`: aplicar, deshacer y reparar en el destino, siempre a través del FS Guard y con la misma
  comprobación previa y confirmación que la interfaz. Ajuste `mcp_allow_apply`.

Nada cambia ajustes ni el modo, y todo lo que hace un agente queda con autor `ai`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nassort.services import Author
from nassort.services.container import Services
from nassort.services.errors import InvalidInputError, NotFoundError

Handler = Callable[[Services, dict[str, Any]], Any]

LEVELS = ("read", "propose", "jobs", "apply", "reorganize")
LEVEL_SETTING = {
    "jobs": "mcp_allow_jobs",
    "apply": "mcp_allow_apply",
    "reorganize": "mcp_allow_reorganize",
}
LEVEL_LABEL = {
    "jobs": "Permitir al agente lanzar análisis y decidir propuestas",
    "apply": "Permitir al agente aplicar, deshacer y reparar",
    "reorganize": "Permitir al agente mover los ficheros originales",
}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    handler: Handler
    level: str = "read"

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {
                "readOnlyHint": self.level == "read",
                "destructiveHint": self.level in ("apply", "reorganize"),
                "idempotentHint": self.level == "read",
                "openWorldHint": self.name == "search_metadata",
            },
        }


def enabled(services: Services, tool: Tool) -> bool:
    key = LEVEL_SETTING.get(tool.level)
    return key is None or bool(services.settings.get(key))


# ---------------------------------------------------------------------- argumentos


def _obj(props: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": False,
    }


INT = {"type": "integer"}
STR = {"type": "string"}
REASON = {"type": "string", "description": "Por qué lo propones (se muestra al usuario)"}


def _int(args: dict[str, Any], key: str, default: int | None = None, lo: int = 0,
         hi: int = 10**12) -> int | None:  # fmt: skip
    v = args.get(key, default)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise InvalidInputError(f"{key} debe ser un entero entre {lo} y {hi}")
    return v


def _req_int(args: dict[str, Any], key: str) -> int:
    v = _int(args, key)
    if v is None:
        raise InvalidInputError(f"Falta {key}")
    return v


def _str(args: dict[str, Any], key: str, max_len: int = 500) -> str | None:
    v = args.get(key)
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > max_len:
        raise InvalidInputError(f"{key} debe ser texto de hasta {max_len} caracteres")
    return v


def _ints(args: dict[str, Any], key: str) -> list[int] | None:
    v = args.get(key)
    if v is None:
        return None
    if not isinstance(v, list) or not all(
        isinstance(x, int) and not isinstance(x, bool) for x in v
    ):
        raise InvalidInputError(f"{key} debe ser una lista de enteros")
    if len(v) > 10_000:
        raise InvalidInputError(f"{key}: como mucho 10000 elementos")
    return v


# ---------------------------------------------------------------------- lectura


def _status(s: Services, a: dict[str, Any]) -> Any:
    return s.status.status()


def _roots(s: Services, a: dict[str, Any]) -> Any:
    return {"items": s.roots.list()}


def _list_series(s: Services, a: dict[str, Any]) -> Any:
    return s.groups.list(
        status=_str(a, "status", 20), media_type=_str(a, "media_type", 10), q=_str(a, "query"),
        root_id=_int(a, "root_id"), cursor=_str(a, "cursor"), limit=_int(a, "limit", 50, 1, 200),
    )  # fmt: skip


def _get_series(s: Services, a: dict[str, Any]) -> Any:
    gid = _req_int(a, "group_id")
    out = s.groups.get(gid)
    out["identification"] = s.identify.identification(gid)
    out["library"] = s.libraries.library_of(gid)
    return out


def _matrix(s: Services, a: dict[str, Any]) -> Any:
    return s.identify.matrix(_req_int(a, "group_id"))


def _versions(s: Services, a: dict[str, Any]) -> Any:
    return s.media.versions(_req_int(a, "group_id"))


def _unassigned(s: Services, a: dict[str, Any]) -> Any:
    return {"items": s.groups.unassigned(_int(a, "root_id"), _int(a, "limit", 200, 1, 2000))}


def _search(s: Services, a: dict[str, Any]) -> Any:
    provider = _str(a, "provider", 10) or "tmdb"
    media_type = _str(a, "media_type", 10) or "series"
    if provider not in ("tmdb", "tvdb") or media_type not in ("series", "movie"):
        raise InvalidInputError("provider: tmdb|tvdb; media_type: series|movie")
    q = _str(a, "query", 200) or ""
    return {"items": s.identify.search(q, provider, media_type, _int(a, "year", None, 1800, 2200))}


def _proposals(s: Services, a: dict[str, Any]) -> Any:
    return s.proposals.list(
        status=_str(a, "status", 20), kind=_str(a, "kind", 40),
        after_id=_int(a, "after_id", 0) or 0, limit=_int(a, "limit", 100, 1, 500) or 100,
    )  # fmt: skip


def _libraries(s: Services, a: dict[str, Any]) -> Any:
    return {**s.libraries.get(), "preview": s.libraries.preview()}


def _plans(s: Services, a: dict[str, Any]) -> Any:
    return {"items": s.plans.list(_int(a, "limit", 50, 1, 500) or 50)}


def _plan(s: Services, a: dict[str, Any]) -> Any:
    pid = _req_int(a, "plan_id")
    return {**s.plans.get(pid), "folders": s.plans.folders(pid)}


def _plan_ops(s: Services, a: dict[str, Any]) -> Any:
    return s.plans.ops(
        _req_int(a, "plan_id"), after_seq=_int(a, "after_seq", 0) or 0,
        limit=_int(a, "limit", 200, 1, 2000) or 200,
        conflicts_only=bool(a.get("conflicts_only", False)), prefix=_str(a, "prefix", 4096),
    )  # fmt: skip


def _runs(s: Services, a: dict[str, Any]) -> Any:
    return {"items": s.execution.list_runs(_int(a, "limit", 50, 1, 500) or 50)}


def _run_ops(s: Services, a: dict[str, Any]) -> Any:
    return s.execution.run_ops(
        _req_int(a, "run_id"), after_seq=_int(a, "after_seq", 0) or 0,
        limit=_int(a, "limit", 200, 1, 2000) or 200, state=_str(a, "state", 20),
    )  # fmt: skip


def _link_health(s: Services, a: dict[str, Any]) -> Any:
    page = s.links.list(state=_str(a, "state", 20), limit=_int(a, "limit", 200, 1, 2000) or 200)
    return {**page, **s.links.summary(), "schedule": s.schedule.status()}


def _job(s: Services, a: dict[str, Any]) -> Any:
    job_id = _req_int(a, "job_id")
    job = s.jobs.get(job_id)
    if job is None:
        raise NotFoundError(f"Trabajo {job_id} no encontrado")
    return job


def _jobs(s: Services, a: dict[str, Any]) -> Any:
    return {"items": s.jobs.recent(_int(a, "limit", 20, 1, 200) or 20)}


def _preflight(s: Services, a: dict[str, Any]) -> Any:
    return s.execution.preflight(_req_int(a, "plan_id"))


def _undo_preview(s: Services, a: dict[str, Any]) -> Any:
    return s.execution.undo_preview(_req_int(a, "run_id"), _str(a, "prefix", 4096))


# ---------------------------------------------------------------------- propuestas


def _propose_identification(s: Services, a: dict[str, Any]) -> Any:
    ids = _ints(a, "group_ids")
    if not ids:
        raise InvalidInputError("Falta group_ids")
    return s.proposals.create(
        "identification",
        {"group_ids": ids, "provider": _str(a, "provider", 10),
         "provider_id": _str(a, "provider_id", 40), "ordering": _str(a, "ordering", 80),
         "media_type": _str(a, "media_type", 10), "title": _str(a, "title"),
         "year": _int(a, "year", None, 1800, 2200), "reason": _str(a, "reason", 2000)},
        author=Author.AI,
    )  # fmt: skip


def _propose_mapping(s: Services, a: dict[str, Any]) -> Any:
    return s.proposals.create(
        "mapping",
        {"file_id": _req_int(a, "file_id"), "season": _req_int(a, "season"),
         "episode": _req_int(a, "episode"), "episode_end": _int(a, "episode_end"),
         "reason": _str(a, "reason", 2000)},
        author=Author.AI,
    )  # fmt: skip


def _propose_group_change(s: Services, a: dict[str, Any]) -> Any:
    return s.proposals.create(
        "group_edit",
        {"group_id": _req_int(a, "group_id"), "label": _str(a, "label", 300),
         "variant_label": _str(a, "variant_label", 100), "status": _str(a, "status", 20),
         "merge_into": _int(a, "merge_into"), "split_files": _ints(a, "split_files"),
         "reason": _str(a, "reason", 2000)},
        author=Author.AI,
    )  # fmt: skip


def _draft_plan(s: Services, a: dict[str, Any]) -> Any:
    layout = _str(a, "layout", 10) or "split"
    plan = s.plans.create(
        group_ids=_ints(a, "group_ids"), root_id=_int(a, "root_id"), layout=layout,
        author=Author.AI,
    )  # fmt: skip
    return {
        **plan,
        "note": "Plan guardado; no se ha escrito nada. Para aplicarlo: preflight_plan y luego"
        " apply_plan con confirm = ops (si está permitido), o desde la interfaz.",
    }


# ---------------------------------------------------------------------- trabajos (mcp_allow_jobs)

AI = Author.AI.value


def _scope(s: Services, a: dict[str, Any]) -> dict[str, Any]:
    root_id, group_ids = _int(a, "root_id"), _ints(a, "group_ids")
    if root_id:
        s.roots.get(root_id)
    return {k: v for k, v in (("root_id", root_id), ("group_ids", group_ids)) if v}


def _scan(s: Services, a: dict[str, Any]) -> Any:
    root_id = _req_int(a, "root_id")
    s.scans.check_scannable(root_id)
    return {"job_id": s.jobs.submit("scan", {"root_id": root_id}, author=AI)}


def _analyze(s: Services, a: dict[str, Any]) -> Any:
    root_id = _req_int(a, "root_id")
    s.roots.get(root_id)
    return {"job_id": s.jobs.submit("analyze", {"root_id": root_id}, author=AI)}


def _identify(s: Services, a: dict[str, Any]) -> Any:
    if not s.identify.has_provider():
        raise InvalidInputError("Falta una clave de TMDB o de TheTVDB en Ajustes")
    params = {**_scope(s, a), "force": bool(a.get("force", False)), "author": AI}
    return {"job_id": s.jobs.submit("identify", params, author=AI)}


def _probe(s: Services, a: dict[str, Any]) -> Any:
    group_id, root_id = _int(a, "group_id"), _int(a, "root_id")
    if not group_id and not root_id:
        raise InvalidInputError("Indica group_id o root_id")
    params = {k: v for k, v in (("group_id", group_id), ("root_id", root_id)) if v}
    params["force"] = bool(a.get("force", False))
    return {"job_id": s.jobs.submit("probe", params, author=AI)}


def _check_links(s: Services, a: dict[str, Any]) -> Any:
    return {"job_id": s.jobs.submit("link_check", {}, author=AI)}


def _accept(s: Services, a: dict[str, Any]) -> Any:
    return s.proposals.accept(
        _req_int(a, "proposal_id"), _int(a, "choice", 0, 0, 100) or 0,
        _str(a, "ordering", 80), by=Author.AI,
    )  # fmt: skip


def _reject(s: Services, a: dict[str, Any]) -> Any:
    return s.proposals.reject(_req_int(a, "proposal_id"), by=Author.AI)


def _cancel(s: Services, a: dict[str, Any]) -> Any:
    job_id = _req_int(a, "job_id")
    return {"job_id": job_id, "cancelled": s.jobs.cancel(job_id)}


# ---------------------------------------------------------------------- aplicar (mcp_allow_apply)


def _apply(s: Services, a: dict[str, Any]) -> Any:
    return s.execution.execute(_req_int(a, "plan_id"), _int(a, "confirm"), author=Author.AI)


def _undo(s: Services, a: dict[str, Any]) -> Any:
    run = s.execution.get_run(_req_int(a, "run_id"))
    if run.get("kind") == "reorganize" and not s.settings.get("mcp_allow_reorganize"):
        raise InvalidInputError(
            "Es una reorganización de originales: el usuario tiene que activar"
            f" «{LEVEL_LABEL['reorganize']}» en Ajustes"
        )
    return s.execution.undo(
        _req_int(a, "run_id"), prefix=_str(a, "prefix", 4096), confirm=_int(a, "confirm"),
        author=Author.AI,
    )  # fmt: skip


def _repair(s: Services, a: dict[str, Any]) -> Any:
    items = a.get("items")
    if not isinstance(items, list) or not items or len(items) > 100_000:
        raise InvalidInputError("items debe ser una lista de {run_id, seq, path?}")
    if not all(isinstance(i, dict) for i in items):
        raise InvalidInputError("items debe ser una lista de {run_id, seq, path?}")
    return s.links.repair(items, author=Author.AI)


# ---------------------------------------------------------------------- reorganizar originales


def _reorgs(s: Services, a: dict[str, Any]) -> Any:
    return {"items": s.reorganize.list(_int(a, "limit", 20, 1, 200) or 20)}


def _reorg(s: Services, a: dict[str, Any]) -> Any:
    return s.reorganize.get(_req_int(a, "plan_id"))


def _reorg_ops(s: Services, a: dict[str, Any]) -> Any:
    op = _str(a, "op", 10)
    if op not in (None, "mkdir", "rename", "relink", "rmdir"):
        raise InvalidInputError("op: mkdir|rename|relink|rmdir")
    return s.reorganize.ops(
        _req_int(a, "plan_id"), after_seq=_int(a, "after_seq", 0) or 0,
        limit=_int(a, "limit", 200, 1, 2000) or 200, op=op,
        conflicts_only=bool(a.get("conflicts_only", False)),
    )  # fmt: skip


def _reorg_preflight(s: Services, a: dict[str, Any]) -> Any:
    return s.reorganize.preflight(_req_int(a, "plan_id"))


def _draft_reorg(s: Services, a: dict[str, Any]) -> Any:
    subdir = _str(a, "subdir", 200)
    return s.reorganize.draft(
        root_id=_req_int(a, "root_id"), subdir="Organizado" if subdir is None else subdir,
        prefix=_str(a, "prefix", 4096), remove_empty=bool(a.get("remove_empty", True)),
        author=Author.AI,
    )  # fmt: skip


def _apply_reorg(s: Services, a: dict[str, Any]) -> Any:
    return s.reorganize.execute(_req_int(a, "plan_id"), _int(a, "confirm"), author=Author.AI)


TOOLS: tuple[Tool, ...] = (
    Tool("get_status", "Estado de nas-sort: modo, raíces y avisos.", _obj({}), _status),
    Tool("list_roots", "Raíces de origen y destino registradas.", _obj({}), _roots),
    Tool(
        "list_series",
        "Series y películas detectadas (grupos), paginadas con `cursor`.",
        _obj(
            {
                "query": STR,
                "status": {"enum": ["new", "review", "ok", "ignored"]},
                "media_type": {"enum": ["series", "movie"]},
                "root_id": INT,
                "cursor": STR,
                "limit": INT,
            }
        ),
        _list_series,
    ),
    Tool(
        "get_series",
        "Detalle de un grupo con sus ficheros e identificación.",
        _obj({"group_id": INT}, ("group_id",)),
        _get_series,
    ),
    Tool(
        "get_episode_matrix",
        "Matriz de episodios por variante (presentes, faltan, dudosos).",
        _obj({"group_id": INT}, ("group_id",)),
        _matrix,
    ),
    Tool(
        "get_versions",
        "Calidad de cada variante por episodio (si se analizó con ffprobe).",
        _obj({"group_id": INT}, ("group_id",)),
        _versions,
    ),
    Tool(
        "list_unassigned_files",
        "Vídeos que no están en ningún grupo.",
        _obj({"root_id": INT, "limit": INT}),
        _unassigned,
    ),
    Tool(
        "search_metadata",
        "Busca una serie o película en TMDB o TheTVDB (no devuelve claves).",
        _obj(
            {
                "query": STR,
                "provider": {"enum": ["tmdb", "tvdb"]},
                "media_type": {"enum": ["series", "movie"]},
                "year": INT,
            },
            ("query",),
        ),
        _search,
    ),
    Tool(
        "list_proposals",
        "Propuestas y su estado.",
        _obj(
            {
                "status": {"enum": ["pending", "accepted", "rejected"]},
                "kind": STR,
                "after_id": INT,
                "limit": INT,
            }
        ),
        _proposals,
    ),
    Tool(
        "get_libraries",
        "Bibliotecas de destino: reglas, país de la calificación y cuántas obras van a cada una."
        " Las reglas solo las cambia el usuario.",
        _obj({}),
        _libraries,
    ),
    Tool("list_plans", "Planes generados.", _obj({"limit": INT}), _plans),
    Tool(
        "get_plan",
        "Resumen de un plan y sus carpetas.",
        _obj({"plan_id": INT}, ("plan_id",)),
        _plan,
    ),
    Tool(
        "get_plan_ops",
        "Operaciones de un plan, paginadas.",
        _obj(
            {
                "plan_id": INT,
                "after_seq": INT,
                "limit": INT,
                "conflicts_only": {"type": "boolean"},
                "prefix": STR,
            },
            ("plan_id",),
        ),
        _plan_ops,
    ),
    Tool(
        "list_runs",
        "Ejecuciones (aplicar, deshacer, reparar) del journal.",
        _obj({"limit": INT}),
        _runs,
    ),
    Tool(
        "get_run_ops",
        "Operaciones de una ejecución del journal.",
        _obj(
            {
                "run_id": INT,
                "after_seq": INT,
                "limit": INT,
                "state": {"enum": ["pending", "done", "failed", "undone", "skipped"]},
            },
            ("run_id",),
        ),
        _run_ops,
    ),
    Tool(
        "get_link_health",
        "Resultado de la última comprobación de enlaces y su programación (schedule: si está"
        " encendida, la expresión cron y la próxima hora). La programación solo la cambia el"
        " usuario.",
        _obj({"state": {"enum": ["ok", "broken", "changed", "missing", "repaired"]}, "limit": INT}),
        _link_health,
    ),
    Tool(
        "propose_identification",
        "Propone identificar unos grupos con una serie o película de TMDB/TheTVDB. Queda pendiente"
        " hasta que se acepte.",
        _obj(
            {
                "group_ids": {"type": "array", "items": INT},
                "provider": {"enum": ["tmdb", "tvdb"]},
                "provider_id": STR,
                "ordering": STR,
                "media_type": {"enum": ["series", "movie"]},
                "title": STR,
                "year": INT,
                "reason": REASON,
            },
            ("group_ids", "provider", "provider_id"),
        ),
        _propose_identification,
        level="propose",
    ),
    Tool(
        "propose_mapping",
        "Propone asignar un vídeo a un episodio (temporada y episodio). Queda pendiente.",
        _obj(
            {"file_id": INT, "season": INT, "episode": INT, "episode_end": INT, "reason": REASON},
            ("file_id", "season", "episode"),
        ),
        _propose_mapping,
        level="propose",
    ),
    Tool(
        "propose_group_change",
        "Propone renombrar un grupo, cambiar su variante o estado, unirlo a otro o separar"
        " ficheros. Queda pendiente.",
        _obj(
            {
                "group_id": INT,
                "label": STR,
                "variant_label": STR,
                "status": {"enum": ["new", "review", "ok", "ignored"]},
                "merge_into": INT,
                "split_files": {"type": "array", "items": INT},
                "reason": REASON,
            },
            ("group_id",),
        ),
        _propose_group_change,
        level="propose",
    ),
    Tool(
        "draft_plan",
        "Genera un plan (solo se guarda en la base de datos; no escribe en disco). Se aplica con"
        " preflight_plan y apply_plan, o desde la interfaz.",
        _obj(
            {
                "group_ids": {"type": "array", "items": INT},
                "root_id": INT,
                "layout": {"enum": ["split", "versions"]},
            }
        ),
        _draft_plan,
        level="propose",
    ),
    # ---------------------------------------------------------------- lectura de trabajos
    Tool(
        "get_job",
        "Estado de un trabajo (en cola, en marcha, hecho, fallido): progreso, mensaje y error.",
        _obj({"job_id": INT}, ("job_id",)),
        _job,
    ),
    Tool(
        "list_jobs",
        "Últimos trabajos, del más reciente al más antiguo.",
        _obj({"limit": INT}),
        _jobs,
    ),
    Tool(
        "preflight_plan",
        "Comprobaciones previas de un plan (modo, orígenes en solo lectura, destino, conflictos,"
        " espacio). Da `ops`, el número que hay que pasar como confirm a apply_plan.",
        _obj({"plan_id": INT}, ("plan_id",)),
        _preflight,
    ),
    Tool(
        "undo_preview",
        "Qué quitaría deshacer una ejecución (entera o una carpeta con `prefix`). Da `remove`, el"
        " número que hay que pasar como confirm a undo_run.",
        _obj({"run_id": INT, "prefix": STR}, ("run_id",)),
        _undo_preview,
    ),
    # ---------------------------------------------------------------- trabajos
    Tool(
        "scan_root",
        "Escanea una raíz de origen montada (solo lectura; puede despertar discos)."
        " Devuelve job_id.",
        _obj({"root_id": INT}, ("root_id",)),
        _scan,
        level="jobs",
    ),
    Tool(
        "analyze_root",
        "Reagrupa en series y variantes los ficheros escaneados de una raíz. Devuelve job_id.",
        _obj({"root_id": INT}, ("root_id",)),
        _analyze,
        level="jobs",
    ),
    Tool(
        "identify_series",
        "Identifica en TMDB/TheTVDB una raíz entera o unos grupos. `force` repite también los ya"
        " identificados automáticamente. Devuelve job_id.",
        _obj(
            {
                "root_id": INT,
                "group_ids": {"type": "array", "items": INT},
                "force": {"type": "boolean"},
            }
        ),
        _identify,
        level="jobs",
    ),
    Tool(
        "probe_quality",
        "Analiza la calidad con ffprobe de una serie o de una raíz (solo lectura; puede despertar"
        " discos). Devuelve job_id.",
        _obj({"group_id": INT, "root_id": INT, "force": {"type": "boolean"}}),
        _probe,
        level="jobs",
    ),
    Tool(
        "check_links",
        "Comprueba todos los enlaces creados por nas-sort (puede despertar discos)."
        " Devuelve job_id.",
        _obj({}),
        _check_links,
        level="jobs",
    ),
    Tool(
        "accept_proposal",
        "Acepta una propuesta. En las de identificación, `choice` es el índice del candidato. El"
        " cambio queda con autor ai.",
        _obj({"proposal_id": INT, "choice": INT, "ordering": STR}, ("proposal_id",)),
        _accept,
        level="jobs",
    ),
    Tool(
        "reject_proposal",
        "Rechaza una propuesta.",
        _obj({"proposal_id": INT}, ("proposal_id",)),
        _reject,
        level="jobs",
    ),
    Tool(
        "cancel_job",
        "Pide parar un trabajo en cola o en marcha (para en el siguiente punto seguro).",
        _obj({"job_id": INT}, ("job_id",)),
        _cancel,
        level="jobs",
    ),
    # ---------------------------------------------------------------- aplicar
    Tool(
        "apply_plan",
        "Aplica un plan en el destino: crea carpetas, symlinks a los originales y copias de"
        " subtítulos y NFO, a través del FS Guard. Nunca toca los originales. Requiere que"
        " preflight_plan esté ok y confirm = ops. Devuelve job_id.",
        _obj({"plan_id": INT, "confirm": INT}, ("plan_id", "confirm")),
        _apply,
        level="apply",
    ),
    Tool(
        "undo_run",
        "Deshace una ejecución (entera o una carpeta con `prefix`): quita solo lo que sigue siendo"
        " de nas-sort. Requiere confirm = remove de undo_preview. Devuelve job_id.",
        _obj({"run_id": INT, "prefix": STR, "confirm": INT}, ("run_id", "confirm")),
        _undo,
        level="apply",
    ),
    Tool(
        "repair_links",
        "Repara enlaces rotos hacia su nuevo original (de get_link_health). Cada elemento:"
        " {run_id, seq, path?}; sin path se usa el candidato encontrado. Devuelve job_id.",
        _obj(
            {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"run_id": INT, "seq": INT, "path": STR},
                        "required": ["run_id", "seq"],
                    },
                }
            },
            ("items",),
        ),
        _repair,
        level="apply",
    ),
    # ---------------------------------------------------------------- reorganizar originales
    Tool(
        "list_reorganizations",
        "Planes de reorganización de los ficheros originales.",
        _obj({"limit": INT}),
        _reorgs,
    ),
    Tool(
        "get_reorganization",
        "Resumen de un plan de reorganización: movimientos, reapuntados, conflictos.",
        _obj({"plan_id": INT}, ("plan_id",)),
        _reorg,
    ),
    Tool(
        "get_reorganization_ops",
        "Operaciones de un plan de reorganización (origen → destino), paginadas.",
        _obj(
            {
                "plan_id": INT,
                "after_seq": INT,
                "limit": INT,
                "op": {"enum": ["mkdir", "rename", "relink", "rmdir"]},
                "conflicts_only": {"type": "boolean"},
            },
            ("plan_id",),
        ),
        _reorg_ops,
    ),
    Tool(
        "reorganization_preflight",
        "Comprobaciones previas de una reorganización. Da `renames`, el número que hay que pasar"
        " como confirm a apply_reorganization.",
        _obj({"plan_id": INT}, ("plan_id",)),
        _reorg_preflight,
    ),
    Tool(
        "draft_reorganization",
        "Calcula un plan para mover los ficheros originales de una raíz a la misma estructura que"
        " su librería de enlaces, bajo `subdir` (por defecto Organizado; vacío = la propia raíz)."
        " `prefix` limita a una carpeta de la librería. Solo se guarda; no mueve nada.",
        _obj(
            {
                "root_id": INT,
                "subdir": STR,
                "prefix": STR,
                "remove_empty": {"type": "boolean"},
            },
            ("root_id",),
        ),
        _draft_reorg,
        level="propose",
    ),
    Tool(
        "apply_reorganization",
        "Mueve los ficheros originales según el plan (solo rename dentro del mismo origen; nunca"
        " copia ni sobrescribe) y reapunta los enlaces. Requiere el modo reorganize,"
        " reorganization_preflight ok y confirm = renames. Se deshace con undo_run. Devuelve"
        " job_id.",
        _obj({"plan_id": INT, "confirm": INT}, ("plan_id", "confirm")),
        _apply_reorg,
        level="reorganize",
    ),
)

BY_NAME = {t.name: t for t in TOOLS}

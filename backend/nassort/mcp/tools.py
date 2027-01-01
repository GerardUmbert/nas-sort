"""Herramientas MCP: lectura y propuestas. Lista cerrada; nada aplica ni escribe en disco."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nassort.services import Author
from nassort.services.container import Services
from nassort.services.errors import InvalidInputError

Handler = Callable[[Services, dict[str, Any]], Any]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    handler: Handler
    read_only: bool = True

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {
                "readOnlyHint": self.read_only,
                "destructiveHint": False,
                "idempotentHint": self.read_only,
                "openWorldHint": self.name == "search_metadata",
            },
        }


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
    return {**page, **s.links.summary()}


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
    return {**plan, "note": "Borrador guardado; solo el usuario puede aplicarlo desde la interfaz."}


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
        "Resultado de la última comprobación de enlaces.",
        _obj({"state": {"enum": ["ok", "broken", "changed", "missing", "repaired"]}, "limit": INT}),
        _link_health,
    ),
    Tool(
        "propose_identification",
        "Propone identificar unos grupos con una serie o película de TMDB/TheTVDB. Queda pendiente"
        " hasta que el usuario la acepte.",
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
        read_only=False,
    ),
    Tool(
        "propose_mapping",
        "Propone asignar un vídeo a un episodio (temporada y episodio). Queda pendiente.",
        _obj(
            {"file_id": INT, "season": INT, "episode": INT, "episode_end": INT, "reason": REASON},
            ("file_id", "season", "episode"),
        ),
        _propose_mapping,
        read_only=False,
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
        read_only=False,
    ),
    Tool(
        "draft_plan",
        "Genera un plan borrador (solo se guarda en la base de datos; no escribe en disco). Solo el"
        " usuario puede aplicarlo.",
        _obj(
            {
                "group_ids": {"type": "array", "items": INT},
                "root_id": INT,
                "layout": {"enum": ["split", "versions"]},
            }
        ),
        _draft_plan,
        read_only=False,
    ),
)

BY_NAME = {t.name: t for t in TOOLS}

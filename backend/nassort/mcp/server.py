"""Protocolo MCP (JSON-RPC 2.0) sin dependencias: initialize, ping, tools/list y tools/call.

El transporte HTTP está en `nassort.api.mcp`; aquí solo se traduce un mensaje a una respuesta.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from nassort import __version__
from nassort.mcp.tools import BY_NAME, TOOLS
from nassort.services.container import Services
from nassort.services.errors import ServiceError

log = logging.getLogger("nassort.mcp")

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INSTRUCTIONS = (
    "nas-sort ordena una librería de series y películas para Jellyfin sin tocar los originales."
    " Con estas herramientas puedes leer lo que ha detectado y crear propuestas (identificar,"
    " asignar episodios, corregir grupos) o planes borrador. Nada se aplica hasta que el usuario"
    " lo acepta en la interfaz; no hay herramientas para aplicar, deshacer ni cambiar ajustes."
    " Explica siempre el motivo en `reason`."
)


def error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _result(msg_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _text(data: Any, is_error: bool = False) -> dict[str, Any]:
    body = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, default=str)
    return {"content": [{"type": "text", "text": body}], "isError": is_error}


def call_tool(services: Services, name: str, args: dict[str, Any]) -> dict[str, Any]:
    tool = BY_NAME[name]
    unknown = set(args) - set(tool.schema.get("properties", {}))
    if unknown:
        return _text(f"Argumentos no admitidos: {sorted(unknown)}", True)
    try:
        return _text(tool.handler(services, args))
    except ServiceError as e:
        return _text(str(e), True)
    except (KeyError, TypeError, ValueError) as e:
        return _text(f"Argumentos no válidos: {e}", True)
    except Exception:
        log.exception("Herramienta MCP %s", name)
        return _text("Error interno; revisa el registro de nas-sort.", True)


def handle(services: Services, msg: Any) -> dict[str, Any] | None:
    """Responde a un mensaje. Devuelve None para notificaciones y respuestas del cliente."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return error(None, INVALID_REQUEST, "Se espera un objeto JSON-RPC 2.0")
    method = msg.get("method")
    msg_id = msg.get("id")
    if method is None:  # respuesta del cliente a algo que no pedimos
        return None
    if "id" not in msg:  # notificación (p. ej. notifications/initialized)
        return None
    params = msg.get("params") or {}
    if not isinstance(params, dict):
        return error(msg_id, INVALID_PARAMS, "params debe ser un objeto")

    if method == "initialize":
        wanted = params.get("protocolVersion")
        version = wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return _result(
            msg_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "nas-sort", "version": __version__},
                "instructions": INSTRUCTIONS,
            },
        )
    if method == "ping":
        return _result(msg_id, {})
    if method == "tools/list":
        return _result(msg_id, {"tools": [t.describe() for t in TOOLS]})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in BY_NAME:
            return error(msg_id, INVALID_PARAMS, f"Herramienta desconocida: {name}")
        if not isinstance(args, dict):
            return error(msg_id, INVALID_PARAMS, "arguments debe ser un objeto")
        return _result(msg_id, call_tool(services, name, args))
    return error(msg_id, METHOD_NOT_FOUND, f"Método no soportado: {method}")

"""Transporte HTTP del MCP (Streamable HTTP sin sesiones ni SSE): POST /mcp con token Bearer."""

from __future__ import annotations

import hmac
import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from nassort.mcp.server import PARSE_ERROR, error, handle
from nassort.services.container import Services

router = APIRouter()

MAX_BODY = 1_000_000


def _svc(request: Request) -> Services:
    return request.app.state.services


def _refuse(request: Request) -> Response | None:
    """Token obligatorio (sin token configurado el MCP está apagado) y Origin del mismo host."""
    token = _svc(request).settings.secret("mcp_token")
    if not token:
        return JSONResponse(
            {"detail": "El servidor MCP está apagado: define un token MCP en Ajustes."}, 403
        )
    auth = request.headers.get("authorization", "")
    given = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
    if not given or not hmac.compare_digest(given.encode(), token.encode()):
        return JSONResponse(
            {"detail": "Token MCP incorrecto"}, 401, headers={"WWW-Authenticate": "Bearer"}
        )
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host", ""):
        return JSONResponse({"detail": "Origen no permitido"}, 403)
    return None


@router.post("/mcp")
async def mcp_post(request: Request) -> Response:
    refused = _refuse(request)
    if refused:
        return refused
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return JSONResponse(error(None, PARSE_ERROR, "Mensaje demasiado grande"), 413)
    try:
        msg = json.loads(raw)
    except ValueError:
        return JSONResponse(error(None, PARSE_ERROR, "JSON no válido"), 400)
    if isinstance(msg, list):
        return JSONResponse(error(None, -32600, "No se admiten lotes JSON-RPC"), 400)
    out = await run_in_threadpool(handle, _svc(request), msg)
    if out is None:
        return Response(status_code=202)
    return JSONResponse(out)


@router.get("/mcp")
async def mcp_get(request: Request) -> Response:
    # Sin flujo SSE del servidor: el cliente solo usa POST.
    refused = _refuse(request)
    return refused or Response(status_code=405, headers={"Allow": "POST"})


@router.delete("/mcp")
async def mcp_delete(request: Request) -> Response:
    refused = _refuse(request)
    return refused or Response(status_code=405, headers={"Allow": "POST"})

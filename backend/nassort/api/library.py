"""Rutas de fuentes, escaneo, inventario, explorador y ajustes. Solo validan y delegan."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Query, Request
from pydantic import BaseModel, Field

from nassort.services.container import Services
from nassort.services.errors import InvalidInputError

router = APIRouter(prefix="/api")

MAX_INVENTORY_BYTES = 200 * 1024 * 1024


def _svc(request: Request) -> Services:
    return request.app.state.services


class RootIn(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    kind: Literal["source", "dest"]


class ScanIn(BaseModel):
    root_id: int


@router.get("/roots")
def list_roots(request: Request) -> list[dict[str, Any]]:
    return _svc(request).roots.list()


@router.get("/roots/suggestions")
def root_suggestions(request: Request) -> list[dict[str, Any]]:
    return _svc(request).roots.suggestions()


@router.post("/roots", status_code=201)
def add_root(request: Request, body: RootIn) -> dict[str, Any]:
    return _svc(request).roots.register(body.path, body.kind)


@router.get("/roots/{root_id}/tree")
def tree(
    request: Request,
    root_id: int,
    path: str = "",
    after_dir: str = "",
    after_file: str = "",
    limit: int = Query(200, ge=1, le=1000),
) -> dict[str, Any]:
    return _svc(request).explorer.tree(
        root_id, path, after_dir=after_dir, after_file=after_file, limit=limit
    )


@router.get("/roots/{root_id}/scans")
def scans(request: Request, root_id: int) -> list[dict[str, Any]]:
    svc = _svc(request)
    svc.roots.get(root_id)
    return svc.explorer.last_scans(root_id)


@router.post("/scans", status_code=202)
def start_scan(request: Request, body: ScanIn) -> dict[str, Any]:
    svc = _svc(request)
    svc.scans.check_scannable(body.root_id)
    return {"job_id": svc.jobs.submit("scan", {"root_id": body.root_id})}


@router.post("/inventory", status_code=202)
async def upload_inventory(
    request: Request, root_path: str | None = Query(None, max_length=4096)
) -> dict[str, Any]:
    svc = _svc(request)
    raw = await request.body()
    if len(raw) > MAX_INVENTORY_BYTES:
        raise InvalidInputError("El inventario supera 200 MB")
    text = raw.decode("utf-8", errors="surrogateescape")
    root, lines = svc.inventory.prepare(text, root_path)  # valida todo antes de encolar
    job_id = svc.jobs.submit("inventory", {"text": text, "root_path": root})
    return {"job_id": job_id, "root_path": root, "lines": len(lines)}


@router.get("/settings")
def get_settings(request: Request) -> dict[str, Any]:
    return _svc(request).settings.public()


@router.put("/settings")
def put_settings(request: Request, body: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    return _svc(request).settings.update(body)

"""Rutas de planes: generar, ver y exportar. Aplicar está en `api/runs.py`."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from nassort.services.container import Services

router = APIRouter(prefix="/api")


def _svc(request: Request) -> Services:
    return request.app.state.services


class PlanIn(BaseModel):
    group_ids: list[int] | None = Field(None, max_length=100_000)
    root_id: int | None = None
    dest_root_id: int | None = None
    layout: Literal["split", "versions"] = "split"


class ProbeIn(BaseModel):
    group_id: int | None = None
    root_id: int | None = None
    force: bool = False


@router.post("/quality/probe", status_code=202)
def probe(request: Request, body: ProbeIn) -> dict[str, Any]:
    """Analiza la calidad con ffprobe: de una serie (y sus variantes) o de un origen."""
    if not body.group_id and not body.root_id:
        raise HTTPException(422, "Indica group_id o root_id")
    return {"job_id": _svc(request).jobs.submit("probe", body.model_dump(exclude_none=True))}


@router.get("/groups/{group_id}/versions")
def versions(request: Request, group_id: int) -> dict[str, Any]:
    return _svc(request).media.versions(group_id)


@router.post("/plans", status_code=202)
def create_plan(request: Request, body: PlanIn) -> dict[str, Any]:
    return {"job_id": _svc(request).jobs.submit("plan", body.model_dump(exclude_none=True))}


@router.get("/plans")
def list_plans(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    return _svc(request).plans.list(limit)


@router.get("/plans/{plan_id}")
def get_plan(request: Request, plan_id: int) -> dict[str, Any]:
    return _svc(request).plans.get(plan_id)


@router.get("/plans/{plan_id}/ops")
def plan_ops(
    request: Request,
    plan_id: int,
    after_seq: int = 0,
    limit: int = Query(200, ge=1, le=2000),
    conflicts_only: bool = False,
    op: Literal["mkdir", "symlink", "copy_small_file", "write_nfo"] | None = None,
    prefix: str | None = Query(None, max_length=4096),
) -> dict[str, Any]:
    return _svc(request).plans.ops(
        plan_id, after_seq=after_seq, limit=limit, conflicts_only=conflicts_only, op=op,
        prefix=prefix,
    )  # fmt: skip


@router.get("/plans/{plan_id}/folders")
def plan_folders(request: Request, plan_id: int) -> list[dict[str, Any]]:
    return _svc(request).plans.folders(plan_id)


@router.get("/plans/{plan_id}/export")
def export_plan(request: Request, plan_id: int, fmt: Literal["csv", "json", "sh"]) -> Response:
    body, mime, name = _svc(request).plans.export(plan_id, fmt)
    return Response(
        body,
        media_type=f"{mime}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )

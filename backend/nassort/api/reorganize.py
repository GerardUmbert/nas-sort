"""Rutas de la reorganización de originales (D-047..D-049). Deshacer va por /api/runs/{id}/undo."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from nassort.services.container import Services
from nassort.services.execution import PreflightError

router = APIRouter(prefix="/api/reorganize")


def _svc(request: Request) -> Services:
    return request.app.state.services


class DraftIn(BaseModel):
    root_id: int
    subdir: str = Field("Organizado", max_length=200)
    prefix: str | None = Field(None, max_length=4096)
    remove_empty: bool = True


class ExecuteIn(BaseModel):
    confirm: int | None = None


@router.get("/plans")
def plans(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    return _svc(request).reorganize.list(limit)


@router.post("/plans", status_code=201)
def draft(request: Request, body: DraftIn) -> dict[str, Any]:
    return _svc(request).reorganize.draft(
        root_id=body.root_id, subdir=body.subdir, prefix=body.prefix,
        remove_empty=body.remove_empty,
    )  # fmt: skip


@router.get("/plans/{plan_id}")
def get_plan(request: Request, plan_id: int) -> dict[str, Any]:
    return _svc(request).reorganize.get(plan_id)


@router.get("/plans/{plan_id}/ops")
def plan_ops(
    request: Request,
    plan_id: int,
    after_seq: int = 0,
    limit: int = Query(200, ge=1, le=2000),
    op: Literal["mkdir", "rename", "relink", "rmdir"] | None = None,
    conflicts_only: bool = False,
) -> dict[str, Any]:
    return _svc(request).reorganize.ops(
        plan_id, after_seq=after_seq, limit=limit, op=op, conflicts_only=conflicts_only
    )


@router.post("/plans/{plan_id}/preflight")
def preflight(request: Request, plan_id: int) -> dict[str, Any]:
    return _svc(request).reorganize.preflight(plan_id)


@router.post("/plans/{plan_id}/execute", status_code=202)
def execute(request: Request, plan_id: int, body: ExecuteIn | None = None) -> dict[str, Any]:
    try:
        return _svc(request).reorganize.execute(plan_id, body.confirm if body else None)
    except PreflightError as e:
        raise HTTPException(409, {"error": str(e), "checks": e.preflight.get("checks", [])}) from e

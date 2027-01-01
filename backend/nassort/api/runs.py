"""Rutas de ejecución: preflight, aplicar, ejecuciones, deshacer y salud de enlaces."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from nassort.services.container import Services
from nassort.services.execution import PreflightError

router = APIRouter(prefix="/api")


def _svc(request: Request) -> Services:
    return request.app.state.services


def _refused(e: PreflightError) -> HTTPException:
    return HTTPException(409, {"error": str(e), "checks": e.preflight.get("checks", [])})


class ExecuteIn(BaseModel):
    confirm: int | None = None


class UndoIn(BaseModel):
    prefix: str | None = Field(None, max_length=4096)
    confirm: int | None = None


class RepairItem(BaseModel):
    run_id: int
    seq: int
    path: str | None = Field(None, max_length=4096)


class RepairIn(BaseModel):
    items: list[RepairItem] = Field(..., min_length=1, max_length=100_000)


@router.post("/plans/{plan_id}/preflight")
def preflight(request: Request, plan_id: int) -> dict[str, Any]:
    return _svc(request).execution.preflight(plan_id)


@router.post("/plans/{plan_id}/execute", status_code=202)
def execute(request: Request, plan_id: int, body: ExecuteIn | None = None) -> dict[str, Any]:
    try:
        return _svc(request).execution.execute(plan_id, body.confirm if body else None)
    except PreflightError as e:
        raise _refused(e) from e


@router.get("/runs")
def list_runs(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    return _svc(request).execution.list_runs(limit)


@router.get("/runs/{run_id}")
def get_run(request: Request, run_id: int) -> dict[str, Any]:
    return _svc(request).execution.get_run(run_id)


@router.get("/runs/{run_id}/ops")
def run_ops(
    request: Request,
    run_id: int,
    after_seq: int = 0,
    limit: int = Query(200, ge=1, le=2000),
    state: Literal["pending", "done", "failed", "undone", "skipped"] | None = None,
) -> dict[str, Any]:
    return _svc(request).execution.run_ops(run_id, after_seq=after_seq, limit=limit, state=state)


@router.post("/runs/{run_id}/undo/preview")
def undo_preview(request: Request, run_id: int, body: UndoIn | None = None) -> dict[str, Any]:
    return _svc(request).execution.undo_preview(run_id, body.prefix if body else None)


@router.post("/runs/{run_id}/undo", status_code=202)
def undo(request: Request, run_id: int, body: UndoIn) -> dict[str, Any]:
    try:
        return _svc(request).execution.undo(run_id, prefix=body.prefix, confirm=body.confirm)
    except PreflightError as e:
        raise _refused(e) from e


@router.post("/links/check", status_code=202)
def check_links(request: Request) -> dict[str, Any]:
    return {"job_id": _svc(request).jobs.submit("link_check", {})}


@router.get("/links")
def list_links(
    request: Request,
    state: Literal["ok", "broken", "changed", "missing", "repaired"] | None = None,
    after_run: int = 0,
    after_seq: int = 0,
    limit: int = Query(200, ge=1, le=2000),
) -> dict[str, Any]:
    links = _svc(request).links
    page = links.list(state=state, after=(after_run, after_seq), limit=limit)
    return {**page, **links.summary()}


class ScheduleIn(BaseModel):
    enabled: bool | None = None
    cron: str | None = Field(None, max_length=200)


@router.get("/links/schedule")
def link_schedule(request: Request) -> dict[str, Any]:
    return _svc(request).schedule.status()


@router.put("/links/schedule")
def set_link_schedule(request: Request, body: ScheduleIn) -> dict[str, Any]:
    return _svc(request).schedule.update(enabled=body.enabled, cron=body.cron)


@router.get("/links/schedule/preview")
def preview_link_schedule(
    request: Request, cron: str = Query(..., max_length=200)
) -> dict[str, Any]:
    return _svc(request).schedule.preview(cron)


@router.post("/links/repair", status_code=202)
def repair_links(request: Request, body: RepairIn) -> dict[str, Any]:
    try:
        return _svc(request).links.repair([i.model_dump() for i in body.items])
    except PreflightError as e:
        raise _refused(e) from e

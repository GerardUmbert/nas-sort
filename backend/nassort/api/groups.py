"""Rutas de la bandeja de series. Solo validan y delegan en `GroupsService`."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from nassort.services import Author
from nassort.services.container import Services

router = APIRouter(prefix="/api")


def _svc(request: Request) -> Services:
    return request.app.state.services


class GroupPatch(BaseModel):
    label: str | None = Field(None, min_length=1, max_length=300)
    variant_label: str | None = Field(None, max_length=200)
    status: Literal["new", "review", "ok", "ignored"] | None = None
    merge_into: int | None = None
    split_files: list[int] | None = None
    add_files: list[int] | None = None


class AnalyzeIn(BaseModel):
    root_id: int


@router.get("/groups")
def list_groups(
    request: Request,
    status: Literal["new", "review", "ok", "ignored"] | None = None,
    media_type: Literal["series", "movie"] | None = None,
    q: str | None = Query(None, max_length=200),
    root_id: int | None = None,
    cursor: str | None = Query(None, max_length=500),
    limit: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    return _svc(request).groups.list(
        status=status, media_type=media_type, q=q, root_id=root_id, cursor=cursor, limit=limit
    )


@router.get("/groups/{group_id}")
def get_group(request: Request, group_id: int) -> dict[str, Any]:
    return _svc(request).groups.get(group_id)


@router.patch("/groups/{group_id}")
def patch_group(request: Request, group_id: int, body: GroupPatch) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    return _svc(request).groups.update(group_id, changes, Author.USER)


@router.get("/files/unassigned")
def unassigned(request: Request, root_id: int | None = None) -> list[dict[str, Any]]:
    return _svc(request).groups.unassigned(root_id)


@router.post("/analyze", status_code=202)
def analyze(request: Request, body: AnalyzeIn) -> dict[str, Any]:
    svc = _svc(request)
    svc.roots.get(body.root_id)
    return {"job_id": svc.jobs.submit("analyze", {"root_id": body.root_id})}

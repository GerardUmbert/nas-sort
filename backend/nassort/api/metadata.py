"""Rutas de identificación, mapeo, matriz, propuestas y Jellyfin. Solo validan y delegan."""

from __future__ import annotations

import json
from typing import Any, Literal

import anyio
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from nassort.services import Author
from nassort.services.container import Services
from nassort.services.errors import InvalidInputError

router = APIRouter(prefix="/api")

MAX_JELLYFIN_BYTES = 200 * 1024 * 1024


def _svc(request: Request) -> Services:
    return request.app.state.services


class IdentificationIn(BaseModel):
    provider: Literal["tmdb", "tvdb"]
    provider_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    ordering: str | None = Field(None, max_length=80)
    media_type: Literal["series", "movie"] | None = None
    apply_to_siblings: bool = True


class IdentifyIn(BaseModel):
    root_id: int | None = None
    group_ids: list[int] | None = Field(None, max_length=10_000)
    force: bool = False


class MappingIn(BaseModel):
    season: int = Field(ge=0, le=9999)
    episode: int = Field(ge=0, le=99999)
    episode_end: int | None = Field(None, ge=0, le=99999)


class AcceptIn(BaseModel):
    choice: int = Field(0, ge=0, le=20)
    ordering: str | None = Field(None, max_length=80)


@router.get("/metadata/search")
def search(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    provider: Literal["tmdb", "tvdb"] = "tmdb",
    media_type: Literal["series", "movie"] = "series",
    year: int | None = Query(None, ge=1800, le=3000),
) -> list[dict[str, Any]]:
    return _svc(request).identify.search(q, provider, media_type, year)


@router.get("/metadata/orderings")
def orderings(
    request: Request,
    provider: Literal["tmdb", "tvdb"],
    provider_id: str = Query(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$"),
) -> list[dict[str, Any]]:
    return _svc(request).identify.orderings(provider, provider_id)


@router.put("/groups/{group_id}/identification")
def put_identification(request: Request, group_id: int, body: IdentificationIn) -> dict[str, Any]:
    return _svc(request).identify.set_manual(
        group_id,
        provider=body.provider,
        provider_id=body.provider_id,
        ordering=body.ordering,
        media_type=body.media_type,
        apply_to_siblings=body.apply_to_siblings,
        author=Author.USER,
    )


@router.delete("/groups/{group_id}/identification", status_code=204)
def delete_identification(request: Request, group_id: int) -> None:
    svc = _svc(request)
    svc.groups.get(group_id)
    svc.identify.clear(group_id)


@router.get("/groups/{group_id}/matrix")
def matrix(request: Request, group_id: int) -> dict[str, Any]:
    return _svc(request).identify.matrix(group_id)


@router.post("/identify", status_code=202)
def identify(request: Request, body: IdentifyIn) -> dict[str, Any]:
    svc = _svc(request)
    if not svc.identify.has_provider():
        raise InvalidInputError("Configura una clave de TMDB o de TheTVDB en Ajustes")
    if body.root_id:
        svc.roots.get(body.root_id)
    params = body.model_dump(exclude_none=True)
    return {"job_id": svc.jobs.submit("identify", params)}


@router.put("/mappings/{file_id}")
def put_mapping(request: Request, file_id: int, body: MappingIn) -> dict[str, Any]:
    return _svc(request).identify.set_mapping(
        file_id, body.season, body.episode, body.episode_end, Author.USER
    )


@router.delete("/mappings/{file_id}", status_code=204)
def delete_mapping(request: Request, file_id: int) -> None:
    _svc(request).identify.clear_mapping(file_id)


@router.get("/proposals")
def proposals(
    request: Request,
    status: Literal["pending", "accepted", "rejected"] | None = "pending",
    kind: str | None = Query(None, max_length=40),
    after_id: int = 0,
    limit: int = Query(100, ge=1, le=500),
) -> dict[str, Any]:
    return _svc(request).proposals.list(status=status, kind=kind, after_id=after_id, limit=limit)


@router.post("/proposals/{proposal_id}/accept")
def accept(request: Request, proposal_id: int, body: AcceptIn) -> dict[str, Any]:
    return _svc(request).proposals.accept(proposal_id, body.choice, body.ordering)


@router.post("/proposals/{proposal_id}/reject")
def reject(request: Request, proposal_id: int) -> dict[str, Any]:
    return _svc(request).proposals.reject(proposal_id)


@router.get("/jellyfin")
def jellyfin_status(request: Request) -> dict[str, Any]:
    return _svc(request).identify.jellyfin_status()


@router.post("/jellyfin/import", status_code=202)
async def jellyfin_import(request: Request) -> dict[str, Any]:
    svc = _svc(request)
    raw = await request.body()
    if len(raw) > MAX_JELLYFIN_BYTES:
        raise InvalidInputError("El JSON supera 200 MB")

    def prepare():
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as e:
            raise InvalidInputError("El fichero no es JSON válido") from e
        return svc.identify.jellyfin_prepare(data)  # valida todo antes de encolar

    items = await anyio.to_thread.run_sync(prepare)
    job_id = svc.jobs.submit("jellyfin_import", {"items": items})
    with_path = sum(1 for it in items if it.path)
    return {"job_id": job_id, "items": len(items), "with_path": with_path}


@router.post("/jellyfin/sync", status_code=202)
def jellyfin_sync(request: Request) -> dict[str, Any]:
    return {"job_id": _svc(request).jobs.submit("jellyfin_sync", {})}

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from nassort.jobs import JobManager
from nassort.services.status import StatusService

router = APIRouter()


def _status(request: Request) -> StatusService:
    return request.app.state.status


def _jobs(request: Request) -> JobManager:
    return request.app.state.jobs


@router.get("/health")
def health() -> dict[str, str]:
    # No toca la BD ni el disco: debe responder en < 200 ms aunque haya un escaneo en marcha.
    return {"status": "ok"}


@router.get("/api/status")
def status(request: Request) -> dict[str, Any]:
    return _status(request).status()


@router.get("/api/diagnostics")
def diagnostics(request: Request) -> dict[str, Any]:
    return {
        "db": request.app.state.db.metrics(),
        "sse_clients": _jobs(request).bus.subscriber_count,
    }


@router.get("/api/jobs")
def list_jobs(
    request: Request, after_id: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500)
) -> list[dict[str, Any]]:
    return _jobs(request).list(after_id=after_id, limit=limit)


@router.get("/api/jobs/{job_id}")
def get_job(request: Request, job_id: int) -> dict[str, Any]:
    job = _jobs(request).get(job_id)
    if job is None:
        raise HTTPException(404, "Trabajo no encontrado")
    return job


@router.delete("/api/jobs/{job_id}", status_code=202)
def cancel_job(request: Request, job_id: int) -> dict[str, Any]:
    if not _jobs(request).cancel(job_id):
        raise HTTPException(409, "El trabajo no está en curso")
    return {"id": job_id, "cancel_requested": True}


@router.post("/api/plans/{plan_id}/execute")
def execute_plan(request: Request, plan_id: int) -> dict[str, Any]:
    st = _status(request).status()
    if not st["can_apply"]:
        raise HTTPException(
            409,
            {
                "error": "No se puede aplicar",
                "mode": st["mode"],
                "warnings": st["warnings"],
            },
        )
    raise HTTPException(501, "La ejecución de planes llega en la fase 5 (add-plan-execution)")


@router.get("/api/events")
async def events(request: Request, limit: int = Query(0, ge=0)) -> StreamingResponse:
    """Server-Sent Events. `limit` > 0 cierra tras N eventos (útil en pruebas)."""
    bus = _jobs(request).bus

    async def stream():
        yield ": conectado\n\n"
        sent = 0
        async for ev in bus.subscribe():
            yield f"event: {ev.get('type', 'message')}\ndata: {json.dumps(ev)}\n\n"
            sent += 1
            if limit and sent >= limit:
                return
            if await request.is_disconnected():
                return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

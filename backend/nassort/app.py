"""Aplicación FastAPI. Arranque: comprobar un solo worker, abrir BD (migrar), recuperar trabajos."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from nassort import __version__
from nassort.api.groups import router as groups_router
from nassort.api.library import router as library_router
from nassort.api.mcp import router as mcp_router
from nassort.api.metadata import router as metadata_router
from nassort.api.plans import router as plans_router
from nassort.api.reorganize import router as reorganize_router
from nassort.api.routes import router
from nassort.api.runs import router as runs_router
from nassort.config import Settings, check_single_worker
from nassort.db import Database
from nassort.jobs import EventBus, JobManager
from nassort.services.container import build_services
from nassort.services.errors import ServiceError

log = logging.getLogger("nassort")

PLACEHOLDER = """<!doctype html><html lang="es"><meta charset="utf-8"><title>nas-sort</title>
<body style="font-family:system-ui;margin:3rem"><h1>nas-sort</h1>
<p>La interfaz no está compilada. La API responde en <a href="/api/status">/api/status</a>.</p>
</body></html>"""


def create_app(settings: Settings | None = None, *, transport_factory=None) -> FastAPI:
    """`transport_factory` solo para tests: respuestas HTTP grabadas, nunca red."""
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        check_single_worker(os.environ)
        for w in settings.warnings:
            log.warning(w)
        db = await asyncio.to_thread(Database.open, settings.config_dir)
        bus = EventBus()
        bus.bind(asyncio.get_running_loop())
        jobs = JobManager(db, bus)
        interrupted = await asyncio.to_thread(jobs.recover_interrupted)
        services = await asyncio.to_thread(
            lambda: build_services(settings, db, jobs, transport_factory=transport_factory)
        )
        if interrupted:
            services.startup_warnings.append(
                f"{interrupted} trabajo(s) quedaron interrumpidos por un reinicio"
            )
        app.state.db = db
        app.state.jobs = jobs
        app.state.services = services
        app.state.status = services.status
        log.info("nas-sort %s en modo %s", __version__, settings.mode.value)
        await asyncio.to_thread(services.schedule.start)
        try:
            yield
        finally:
            await asyncio.to_thread(services.schedule.stop)
            await asyncio.to_thread(jobs.shutdown)
            services.identify.close()
            await asyncio.to_thread(db.close)

    app = FastAPI(title="nas-sort", version=__version__, lifespan=lifespan)

    @app.exception_handler(ServiceError)
    async def service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    app.include_router(router)
    app.include_router(library_router)
    app.include_router(groups_router)
    app.include_router(metadata_router)
    app.include_router(plans_router)
    app.include_router(runs_router)
    app.include_router(reorganize_router)
    app.include_router(mcp_router)
    app.state.settings = settings

    frontend = settings.frontend_dir
    if frontend and (Path(frontend) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    else:

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def placeholder() -> str:
            return PLACEHOLDER

    return app


def main() -> None:
    import uvicorn

    settings = Settings.from_env()
    check_single_worker(os.environ)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        workers=1,
        proxy_headers=True,
        log_level="info",
    )


if __name__ == "__main__":
    main()

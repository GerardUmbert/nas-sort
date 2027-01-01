"""Construye y conecta los servicios. La API y el MCP reciben este contenedor."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from nassort.config import Settings
from nassort.db import Database
from nassort.jobs import Category, JobManager
from nassort.services import Author
from nassort.services.errors import ServiceError
from nassort.services.explorer import ExplorerService
from nassort.services.inventory import InventoryService
from nassort.services.roots import RootsService
from nassort.services.scan import ScanService
from nassort.services.settings import SettingsService
from nassort.services.status import StatusService


@dataclass
class Services:
    config: Settings
    db: Database
    jobs: JobManager
    roots: RootsService
    settings: SettingsService
    status: StatusService
    scans: ScanService
    inventory: InventoryService
    explorer: ExplorerService
    startup_warnings: list[str] = field(default_factory=list)


def build_services(config: Settings, db: Database, jobs: JobManager) -> Services:
    roots = RootsService(db)
    settings = SettingsService(db)
    warnings: list[str] = []
    status = StatusService(config, roots, extra_warnings=warnings)
    scans = ScanService(db, roots, settings)
    inventory = InventoryService(db, roots)
    explorer = ExplorerService(db)
    jobs.register("scan", Category.READ, scans.run_job)
    jobs.register("inventory", Category.READ, inventory.run_job)
    svc = Services(config, db, jobs, roots, settings, status, scans, inventory, explorer, warnings)
    ensure_default_roots(svc)
    return svc


def ensure_default_roots(svc: Services) -> None:
    """Registra NASSORT_SOURCE y NASSORT_DEST si existen y aún no están registradas."""
    for path, kind in ((svc.config.default_source, "source"), (svc.config.default_dest, "dest")):
        if path is None or not Path(path).is_dir():
            continue
        known = {(r["path"], r["origin"]) for r in svc.roots.list()}
        candidate = Path(path).resolve().as_posix()
        if (candidate, "mount") in known:
            continue
        try:
            svc.roots.register(str(path), kind, author=Author.AUTO)
        except ServiceError as e:
            svc.startup_warnings.append(str(e))

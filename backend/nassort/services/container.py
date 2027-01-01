"""Construye y conecta los servicios. La API y el MCP reciben este contenedor."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from nassort.config import Settings
from nassort.db import Database
from nassort.jobs import Category, JobManager
from nassort.services import Author
from nassort.services.errors import ServiceError
from nassort.services.execution import ExecutionService
from nassort.services.explorer import ExplorerService
from nassort.services.groups import GroupsService
from nassort.services.identify import IdentifyService, TransportFactory
from nassort.services.inventory import InventoryService
from nassort.services.libraries import LibrariesService
from nassort.services.links import LinksService
from nassort.services.mediainfo import MediaInfoService
from nassort.services.plans import PlansService
from nassort.services.proposals import ProposalsService
from nassort.services.reorganize import ReorganizeService
from nassort.services.roots import RootsService
from nassort.services.scan import ScanService
from nassort.services.schedule import ScheduleService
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
    groups: GroupsService
    identify: IdentifyService
    proposals: ProposalsService
    plans: PlansService
    execution: ExecutionService
    links: LinksService
    media: MediaInfoService
    reorganize: ReorganizeService
    schedule: ScheduleService
    libraries: LibrariesService
    startup_warnings: list[str] = field(default_factory=list)


def build_services(
    config: Settings,
    db: Database,
    jobs: JobManager,
    *,
    transport_factory: TransportFactory | None = None,
    sleep=None,
) -> Services:
    roots = RootsService(db, proc_mounts=config.proc_mounts, config_dir=config.config_dir)
    settings = SettingsService(db)
    warnings: list[str] = []
    status = StatusService(config, roots, extra_warnings=warnings)
    scans = ScanService(db, roots, settings)
    inventory = InventoryService(db, roots)
    explorer = ExplorerService(db)
    groups = GroupsService(db)
    identify = IdentifyService(db, settings, jobs, transport_factory=transport_factory, sleep=sleep)
    proposals = ProposalsService(db, identify, groups)
    media = MediaInfoService(db, settings, **({"sleep": sleep} if sleep else {}))
    libraries = LibrariesService(db, settings)
    plans = PlansService(db, quality=media.labels, libraries=libraries)
    execution = ExecutionService(
        db, config, roots, settings, plans, jobs, **({"sleep": sleep} if sleep else {})
    )
    links = LinksService(db, execution, roots, jobs)
    reorganize = ReorganizeService(db, config, roots, settings, execution, jobs)
    schedule = ScheduleService(settings, jobs)
    status.alerts.append(links.alert)
    jobs.register("scan", Category.READ, scans.run_job)
    jobs.register("inventory", Category.READ, inventory.run_job)
    jobs.register("analyze", Category.READ, groups.run_job)
    jobs.register("identify", Category.READ, identify.run_identify)
    jobs.register("catalog", Category.READ, identify.run_catalog)
    jobs.register("classify", Category.READ, identify.run_classify)
    jobs.register("jellyfin_import", Category.READ, identify.run_jellyfin_import)
    jobs.register("jellyfin_sync", Category.READ, identify.run_jellyfin_sync)
    jobs.register("plan", Category.READ, plans.run_job)
    jobs.register("apply", Category.DISK_WRITE, execution.run_apply)
    jobs.register("undo", Category.DISK_WRITE, execution.run_undo)
    jobs.register("repair", Category.DISK_WRITE, links.run_repair)
    jobs.register("link_check", Category.READ, links.run_check)
    jobs.register("probe", Category.READ, media.run_probe)
    jobs.register("reorganize", Category.DISK_WRITE, reorganize.run_reorganize)
    jobs.register("reorganize_undo", Category.DISK_WRITE, reorganize.run_undo)

    def analyze_later(root_id: int) -> None:
        jobs.submit("analyze", {"root_id": root_id}, author=Author.AUTO.value)

    def identify_later(root_id: int) -> None:
        # Sin claves no se intenta: el usuario lo lanzará al configurarlas.
        if identify.has_provider():
            jobs.submit(
                "identify", {"root_id": root_id, "author": "auto"}, author=Author.AUTO.value
            )

    scans.after_ingest = analyze_later
    inventory.after_ingest = analyze_later
    groups.after_analyze = identify_later
    svc = Services(
        config, db, jobs, roots, settings, status, scans, inventory, explorer, groups, identify,
        proposals, plans, execution, links, media, reorganize, schedule, libraries, warnings,
    )  # fmt: skip
    # Antes de aceptar trabajos: cerrar lo que una caída dejó a medias (D-039).
    rec = execution.recover()
    if rec["runs"] or rec["done"] or rec["failed"] or rec["skipped"]:
        warnings.append(
            f"Recuperación tras un reinicio: {rec['runs']} ejecución(es) interrumpida(s);"
            f" {rec['done']} operaciones confirmadas en disco, {rec['failed']} no llegaron a"
            f" hacerse y {rec['skipped']} carpetas quedan sin atribuir. Revisa Ejecuciones."
        )
    ensure_default_roots(svc)
    # Si cambió la versión del parser (o hay ficheros sin analizar), se reanaliza.
    for root_id in groups.roots_needing_analysis():
        analyze_later(root_id)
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

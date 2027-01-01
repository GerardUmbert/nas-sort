"""Estado del sistema: modo, raíces y avisos. Solo lee."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from nassort import __version__
from nassort.config import Mode, Settings
from nassort.db.location import config_location_warning
from nassort.services.roots import RootsService


@dataclass
class StatusService:
    settings: Settings
    roots: RootsService
    extra_warnings: list[str] = field(default_factory=list)

    @property
    def probe(self) -> dict[str, Any]:
        return self.roots.probe

    @probe.setter
    def probe(self, value: dict[str, Any]) -> None:
        self.roots.probe = value

    def status(self) -> dict[str, Any]:
        roots = self.roots.list()
        warnings = list(self.settings.warnings) + list(self.extra_warnings)
        loc = config_location_warning(self.settings.config_dir, self.settings.proc_mounts)
        if loc:
            warnings.append(loc)
        mounted_sources = [r for r in roots if r["kind"] == "source" and r["origin"] == "mount"]
        writable_sources = [r["path"] for r in mounted_sources if r["writable"]]
        if writable_sources:
            warnings.append(
                "Origen montado con escritura: "
                + ", ".join(writable_sources)
                + ". Aplicar planes está bloqueado hasta que se monte en solo lectura (ro)."
            )
        can_apply = (
            self.settings.mode is Mode.WRITE
            and bool(mounted_sources)
            and not writable_sources
            and any(r["writable"] for r in roots if r["kind"] == "dest")
        )
        return {
            "version": __version__,
            "mode": self.settings.mode.value,
            "can_apply": can_apply,
            "roots": [
                {
                    "id": r["id"],
                    "path": r["path"],
                    "kind": r["kind"],
                    "origin": r["origin"],
                    "exists": r["exists"],
                    "writable": r["writable"],
                    "dev": r["dev"],
                }
                for r in roots
            ],
            "warnings": warnings,
        }

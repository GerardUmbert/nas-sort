"""Estado del sistema: modo, raíces y avisos. Solo lee."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nassort import __version__
from nassort.config import Mode, Settings
from nassort.db.location import config_location_warning
from nassort.roots import RootKind, RootsOverlapError, describe_root, validate_roots


@dataclass
class StatusService:
    settings: Settings
    extra_warnings: list[str] = field(default_factory=list)
    probe: dict[str, Any] = field(default_factory=dict)

    def sources(self) -> list[Path]:
        return [self.settings.default_source] if self.settings.default_source else []

    def dests(self) -> list[Path]:
        return [self.settings.default_dest] if self.settings.default_dest else []

    def status(self) -> dict[str, Any]:
        roots = [describe_root(p, RootKind.SOURCE, **self.probe) for p in self.sources()]
        roots += [describe_root(p, RootKind.DEST, **self.probe) for p in self.dests()]
        warnings = list(self.settings.warnings) + list(self.extra_warnings)
        try:
            validate_roots(self.sources(), self.dests())
        except RootsOverlapError as e:
            warnings.append(str(e))
        loc = config_location_warning(self.settings.config_dir, self.settings.proc_mounts)
        if loc:
            warnings.append(loc)
        writable_sources = [r.path for r in roots if r.kind is RootKind.SOURCE and r.writable]
        if writable_sources:
            warnings.append(
                "Origen montado con escritura: "
                + ", ".join(writable_sources)
                + ". Aplicar planes está bloqueado hasta que se monte en solo lectura (ro)."
            )
        can_apply = (
            self.settings.mode is Mode.WRITE
            and not writable_sources
            and any(r.writable for r in roots if r.kind is RootKind.DEST)
        )
        return {
            "version": __version__,
            "mode": self.settings.mode.value,
            "can_apply": can_apply,
            "roots": [r.as_dict() for r in roots],
            "warnings": warnings,
        }

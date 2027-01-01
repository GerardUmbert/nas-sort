"""Configuración leída del entorno del contenedor."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

DEFAULT_PORT = 8737


class Mode(StrEnum):
    READONLY = "readonly"
    WRITE = "write"
    REORGANIZE = "reorganize"
    """D-047: lo de `write` y, además, mover los originales (origen montado con escritura)."""

    @property
    def writes(self) -> bool:
        return self is not Mode.READONLY


def parse_mode(raw: str | None) -> tuple[Mode, str | None]:
    """Devuelve el modo y, si el valor no era válido, un aviso.

    Cualquier valor que no sea exactamente `readonly`, `write` o `reorganize` arranca en solo
    lectura.
    """
    if raw is None or raw.strip() == "":
        return Mode.READONLY, None
    value = raw.strip().lower()
    for mode in Mode:
        if value == mode.value:
            return mode, None
    return Mode.READONLY, f"NASSORT_MODE={raw!r} no es válido: se arranca en solo lectura"


class MultipleWorkersError(RuntimeError):
    pass


def check_single_worker(env: Mapping[str, str]) -> None:
    """nas-sort debe correr en un único proceso: cada BD tiene un solo escritor."""
    for key in ("WEB_CONCURRENCY", "NASSORT_WORKERS"):
        value = env.get(key, "").strip()
        if value not in ("", "1"):
            raise MultipleWorkersError(
                f"{key}={value}: nas-sort solo admite un worker (un escritor por base de datos)"
            )


def _optional_path(env: Mapping[str, str], key: str, default: str) -> Path | None:
    value = env.get(key, default).strip()
    return Path(value) if value else None


@dataclass(frozen=True)
class Settings:
    mode: Mode
    config_dir: Path
    default_source: Path | None = None
    default_dest: Path | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)
    small_file_max_bytes: int = 20 * 1024 * 1024
    proc_mounts: Path = Path("/proc/mounts")
    frontend_dir: Path | None = None
    host: str = "0.0.0.0"
    port: int = DEFAULT_PORT

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        mode, warning = parse_mode(env.get("NASSORT_MODE"))
        frontend = env.get("NASSORT_FRONTEND_DIR", "").strip()
        return cls(
            mode=mode,
            config_dir=Path(env.get("NASSORT_CONFIG_DIR", "/config")),
            default_source=_optional_path(env, "NASSORT_SOURCE", "/mnt/user/media"),
            default_dest=_optional_path(env, "NASSORT_DEST", "/dest"),
            warnings=(warning,) if warning else (),
            frontend_dir=Path(frontend) if frontend else None,
            host=env.get("NASSORT_HOST", "0.0.0.0"),
            port=int(env.get("NASSORT_PORT", str(DEFAULT_PORT))),
        )

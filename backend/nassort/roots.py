"""Raíces de origen y destino: detección de escritura y validación de solapamiento.

Este módulo solo lee. Nunca crea ficheros para "probar" si una raíz es escribible (D-018).
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

ST_RDONLY = getattr(os, "ST_RDONLY", 1)
_STATVFS = getattr(os, "statvfs", None)


class RootKind(StrEnum):
    SOURCE = "source"
    DEST = "dest"


class RootsOverlapError(ValueError):
    pass


@dataclass(frozen=True)
class RootInfo:
    path: str
    kind: RootKind
    exists: bool
    writable: bool
    dev: int | None

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "kind": self.kind.value,
            "exists": self.exists,
            "writable": self.writable,
            "dev": self.dev,
        }


AccessFn = Callable[[str, int], bool]
StatvfsFn = Callable[[str], object] | None


def is_writable(
    path: Path,
    *,
    access: AccessFn = os.access,
    statvfs: StatvfsFn = _STATVFS,
) -> bool:
    """Indica si el proceso podría escribir en `path` sin intentar escribir.

    Una raíz es de solo lectura si el montaje tiene `ST_RDONLY` o si `access(W_OK)` lo niega.
    """
    p = str(path)
    if not os.path.isdir(p):
        return False
    if statvfs is not None:
        try:
            flags = statvfs(p).f_flag  # type: ignore[attr-defined]
        except OSError:
            flags = 0
        if flags & ST_RDONLY:
            return False
    return bool(access(p, os.W_OK))


def describe_root(
    path: Path,
    kind: RootKind,
    *,
    access: AccessFn = os.access,
    statvfs: StatvfsFn = _STATVFS,
) -> RootInfo:
    try:
        st = os.stat(path)
    except OSError:
        return RootInfo(str(path), kind, exists=False, writable=False, dev=None)
    return RootInfo(
        str(path),
        kind,
        exists=True,
        writable=is_writable(path, access=access, statvfs=statvfs),
        dev=st.st_dev,
    )


def normalize_root(path: Path | str) -> Path:
    """Ruta absoluta canónica de una raíz (resuelve enlaces de la propia raíz)."""
    p = Path(path)
    if not p.is_absolute():
        raise ValueError(f"La raíz debe ser una ruta absoluta: {path}")
    if ".." in p.parts:
        raise ValueError(f"La raíz no puede contener '..': {path}")
    return Path(os.path.realpath(p))


def _contains(outer: Path, inner: Path) -> bool:
    return inner == outer or inner.is_relative_to(outer)


def validate_roots(sources: Sequence[Path], dests: Sequence[Path]) -> None:
    """Rechaza un destino que esté dentro de un origen o que lo contenga."""
    for dest in dests:
        for source in sources:
            if _contains(source, dest):
                raise RootsOverlapError(
                    f"El destino {dest} está dentro del origen {source}: "
                    "nas-sort no puede escribir dentro de los originales"
                )
            if _contains(dest, source):
                raise RootsOverlapError(
                    f"El destino {dest} contiene el origen {source}: "
                    "elige una carpeta de destino separada de los originales"
                )


def writable_sources(sources: Iterable[Path], **probe: object) -> list[Path]:
    return [s for s in sources if is_writable(s, **probe)]  # type: ignore[arg-type]


# ---------------------------------------------------------------- montajes (D-057)

_VIRTUAL_FS = {
    "proc", "sysfs", "tmpfs", "devtmpfs", "devpts", "mqueue", "cgroup", "cgroup2", "overlay",
    "securityfs", "debugfs", "tracefs", "pstore", "bpf", "fusectl", "configfs", "hugetlbfs",
    "autofs", "nsfs", "binfmt_misc", "shm", "ramfs", "efivarfs", "rpc_pipefs", "selinuxfs",
}  # fmt: skip
_SYSTEM_DIRS = ("/proc", "/sys", "/dev", "/etc", "/run", "/tmp", "/usr", "/var", "/bin", "/sbin",
                "/lib", "/lib64", "/opt", "/app", "/root", "/boot")  # fmt: skip
_OCTAL_ESCAPE = re.compile(r"\\([0-7]{3})")


@dataclass(frozen=True)
class Mount:
    path: str
    fstype: str
    read_only: bool


def _unescape(field: str) -> str:
    """`/proc/mounts` escribe el espacio como `\\040`, el tabulador como `\\011`…"""
    return _OCTAL_ESCAPE.sub(lambda m: chr(int(m.group(1), 8)), field)


def _under(path: str, base: str) -> bool:
    return path == base or path.startswith(base.rstrip("/") + "/")


def container_mounts(
    mounts_text: str, *, exclude: Iterable[str] = (), is_dir: Callable[[str], bool] = os.path.isdir
) -> list[Mount]:
    """Carpetas montadas que podrían ser raíces: sin montajes del sistema ni los excluidos."""
    excluded = [e.rstrip("/") or "/" for e in exclude]
    seen: dict[str, Mount] = {}
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        path, fstype = _unescape(parts[1]), parts[2]
        if fstype in _VIRTUAL_FS or path == "/":
            continue
        if any(_under(path, d) for d in _SYSTEM_DIRS) or any(_under(path, e) for e in excluded):
            continue
        if not is_dir(path):
            continue
        # El último montaje en un mismo punto es el que se ve.
        seen[path] = Mount(path, fstype, "ro" in parts[3].split(","))
    return sorted(seen.values(), key=lambda m: m.path)

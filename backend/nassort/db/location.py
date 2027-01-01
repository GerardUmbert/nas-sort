"""Comprobación de dónde vive /config: SQLite en WAL no debe estar en FUSE ni en red (D-011)."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

RISKY_FS = ("fuse", "nfs", "cifs", "smb", "9p", "sshfs", "davfs")


def mount_for(path: PurePosixPath, mounts_text: str) -> tuple[str, str] | None:
    """Devuelve (punto de montaje, tipo) del montaje más largo que contiene `path`."""
    best: tuple[str, str] | None = None
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        mnt = parts[1].replace("\\040", " ")
        fstype = parts[2]
        mp = PurePosixPath(mnt)
        if (path == mp or path.is_relative_to(mp)) and (best is None or len(mnt) > len(best[0])):
            best = (mnt, fstype)
    return best


def config_location_warning(config_dir: Path, proc_mounts: Path) -> str | None:
    try:
        text = proc_mounts.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = mount_for(PurePosixPath(config_dir.as_posix()), text)
    if found is None:
        return None
    mnt, fstype = found
    if any(fstype.lower().startswith(r) or r in fstype.lower() for r in RISKY_FS):
        return (
            f"/config está en un sistema de ficheros {fstype} ({mnt}). SQLite puede bloquearse o "
            "corromperse: mapea /config a una ruta del pool, p. ej. /mnt/cache/appdata/nas-sort."
        )
    return None

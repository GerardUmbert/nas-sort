"""Escaneo de una raíz montada (D-023): solo metadatos, sin abrir ficheros ni seguir enlaces."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from nassort.db import Database
from nassort.jobs import JobCancelledError, JobContext
from nassort.services.errors import ConflictError
from nassort.services.ingest import Ingest, IngestStats
from nassort.services.roots import RootsService
from nassort.services.settings import SettingsService


def scan_tree(
    root: Path,
    ingest: Ingest,
    *,
    ctx: JobContext | None = None,
    pause_s: float = 0.0,
) -> IngestStats:
    stack = [""]
    dirs_done = 0
    while stack:
        if ctx is not None:
            ctx.checkpoint()
        rel = stack.pop()
        path = root / rel if rel else root
        try:
            it = os.scandir(path)
        except OSError as e:
            ingest.warn(f"No se pudo leer {rel or '/'}: {e.strerror or e}")
            continue
        subdirs = []
        with it:
            for entry in it:
                relpath = f"{rel}/{entry.name}" if rel else entry.name
                try:
                    if entry.is_symlink():
                        ingest.warn(f"Enlace ignorado (no se sigue): {relpath}")
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        subdirs.append(relpath)
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError as e:
                    ingest.warn(f"No se pudo leer {relpath}: {e.strerror or e}")
                    continue
                ingest.add(
                    relpath,
                    size=st.st_size,
                    mtime_ns=st.st_mtime_ns,
                    dev=st.st_dev or None,
                    ino=st.st_ino or None,
                    nlink=st.st_nlink,
                )
        stack.extend(sorted(subdirs, reverse=True))
        dirs_done += 1
        if ctx is not None and dirs_done % 20 == 0:
            ctx.progress(dirs_done / (dirs_done + len(stack)), f"{dirs_done} carpetas")
        if pause_s:
            time.sleep(pause_s)
    return ingest.finish()


class ScanService:
    def __init__(self, db: Database, roots: RootsService, settings: SettingsService) -> None:
        self.db = db
        self.roots = roots
        self.settings = settings
        self.after_ingest: Callable[[int], None] | None = None

    def check_scannable(self, root_id: int) -> dict:
        root = self.roots.get(root_id)
        if root["origin"] != "mount":
            raise ConflictError("Una raíz de inventario no se puede escanear (D-024)")
        if root["kind"] != "source":
            raise ConflictError("Solo se escanean raíces de origen")
        return root

    def run_job(self, ctx: JobContext) -> None:
        root = self.check_scannable(int(ctx.params["root_id"]))
        pause = int(self.settings.get("scan_pause_ms")) / 1000
        ingest = Ingest(self.db, root["id"], "mount")
        try:
            stats = scan_tree(Path(root["path"]), ingest, ctx=ctx, pause_s=pause)
        except JobCancelledError:
            ingest.finish("cancelled")
            raise
        except BaseException:
            ingest.finish("failed")
            raise
        ctx.progress(
            1.0, f"{stats.added} nuevos, {stats.changed} cambiados, {stats.gone} ya no están"
        )
        if self.after_ingest:
            self.after_ingest(root["id"])

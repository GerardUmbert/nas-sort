"""Explorador de origen: carpetas y ficheros de una carpeta, con paginación por clave (D-025)."""

from __future__ import annotations

from typing import Any

from nassort.db import Database
from nassort.services.errors import NotFoundError


class ExplorerService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def tree(
        self,
        root_id: int,
        path: str = "",
        *,
        after_dir: str = "",
        after_file: str = "",
        limit: int = 200,
    ) -> dict[str, Any]:
        path = path.strip("/")

        def read(c):
            root = c.execute("SELECT id FROM roots WHERE id = ?", (root_id,)).fetchone()
            if root is None:
                return None
            here = c.execute(
                "SELECT file_count, video_count, total_bytes FROM dirs"
                " WHERE root_id = ? AND relpath = ?",
                (root_id, path),
            ).fetchone()
            dirs = c.execute(
                "SELECT relpath, name, file_count, video_count, total_bytes FROM dirs"
                " WHERE root_id = ? AND parent = ? AND relpath != '' AND name > ?"
                " ORDER BY name LIMIT ?",
                (root_id, path, after_dir, limit + 1),
            ).fetchall()
            files = c.execute(
                "SELECT id, relpath, size, mtime_ns, ext, kind FROM files"
                " WHERE root_id = ? AND parent = ? AND gone = 0 AND relpath > ?"
                " ORDER BY relpath LIMIT ?",
                (root_id, path, after_file, limit + 1),
            ).fetchall()
            return here, [dict(r) for r in dirs], [dict(r) for r in files]

        result = self.db.library.readers.read(read)
        if result is None:
            raise NotFoundError(f"Raíz {root_id} no encontrada")
        here, dirs, files = result
        if here is None and path:
            raise NotFoundError(f"Carpeta no encontrada: {path}")
        next_dir = dirs[limit - 1]["name"] if len(dirs) > limit else None
        next_file = files[limit - 1]["relpath"] if len(files) > limit else None
        for f in files:
            f["name"] = f["relpath"].rsplit("/", 1)[-1]
        return {
            "root_id": root_id,
            "path": path,
            "totals": dict(here) if here else {"file_count": 0, "video_count": 0, "total_bytes": 0},
            "dirs": dirs[:limit],
            "files": files[:limit],
            "next_dir_cursor": next_dir,
            "next_file_cursor": next_file,
        }

    def last_scans(self, root_id: int, limit: int = 10) -> list[dict[str, Any]]:
        return self.db.library.readers.read(
            lambda c: [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM scans WHERE root_id = ? ORDER BY id DESC LIMIT ?",
                    (root_id, limit),
                )
            ]
        )

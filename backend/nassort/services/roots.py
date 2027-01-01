"""Raíces de origen y destino registradas en `library.db` (spec `library-inventory`)."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
from typing import Any

from nassort.db import Database
from nassort.roots import RootKind, container_mounts, describe_root, normalize_root
from nassort.services import Author
from nassort.services.errors import ConflictError, InvalidInputError, NotFoundError
from nassort.services.util import to_i64

ORIGINS = ("mount", "inventory")


def normalize_posix(path: str) -> str:
    """Normaliza una ruta POSIX sin tocar el disco (para inventarios de otra máquina)."""
    p = PurePosixPath(path)
    if not p.is_absolute():
        raise InvalidInputError(f"La ruta debe ser absoluta: {path}")
    if ".." in p.parts:
        raise InvalidInputError(f"La ruta no puede contener '..': {path}")
    text = os.path.normpath(str(p)).replace("\\", "/")
    return text if text.startswith("/") else "/" + text


def _overlaps(a: str, b: str) -> bool:
    pa, pb = PurePosixPath(a), PurePosixPath(b)
    return pa == pb or pa.is_relative_to(pb) or pb.is_relative_to(pa)


class RootsService:
    def __init__(
        self,
        db: Database,
        probe: dict[str, Any] | None = None,
        *,
        proc_mounts: Path = Path("/proc/mounts"),
        config_dir: Path | None = None,
    ) -> None:
        self.db = db
        self.probe = probe or {}
        self.proc_mounts = proc_mounts
        self.config_dir = config_dir

    def suggestions(self) -> list[dict[str, Any]]:
        """Carpetas montadas que aún no son raíces (D-057). Solo propone: no registra nada."""
        try:
            text = self.proc_mounts.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        rows = self._rows()
        registered = [r["path"] for r in rows if r["origin"] == "mount"]
        exclude = [self.config_dir.as_posix()] if self.config_dir else []
        out = []
        for m in container_mounts(text, exclude=exclude):
            if m.path in registered:
                continue
            overlaps = next((p for p in registered if _overlaps(p, m.path)), None)
            out.append({
                "path": m.path,
                "fstype": m.fstype,
                "read_only": m.read_only,
                "kind": "source" if m.read_only else "dest",
                "overlaps": overlaps,
            })  # fmt: skip
        return out

    def _rows(self) -> list[dict[str, Any]]:
        return self.db.library.readers.read(
            lambda c: [dict(r) for r in c.execute("SELECT * FROM roots ORDER BY id")]
        )

    def list(self) -> list[dict[str, Any]]:
        out = []
        for r in self._rows():
            if r["origin"] == "mount":
                live = describe_root(Path(r["path"]), RootKind(r["kind"]), **self.probe)
                r.update(exists=live.exists, writable=live.writable, dev=live.dev)
            else:
                r.update(exists=False, writable=False)
            out.append(r)
        return out

    def get(self, root_id: int) -> dict[str, Any]:
        row = self.db.library.readers.read(
            lambda c: c.execute("SELECT * FROM roots WHERE id = ?", (root_id,)).fetchone()
        )
        if row is None:
            raise NotFoundError(f"Raíz {root_id} no encontrada")
        return dict(row)

    def register(
        self,
        path: str,
        kind: str,
        *,
        origin: str = "mount",
        author: Author = Author.USER,
    ) -> dict[str, Any]:
        if kind not in ("source", "dest"):
            raise InvalidInputError("kind debe ser 'source' o 'dest'")
        if origin not in ORIGINS:
            raise InvalidInputError("origin debe ser 'mount' o 'inventory'")
        if origin == "inventory" and kind != "source":
            raise InvalidInputError("Un inventario solo puede ser una raíz de origen")
        if origin == "mount":
            try:
                norm = normalize_root(path).as_posix()
            except ValueError as e:
                raise InvalidInputError(str(e)) from e
        else:
            norm = normalize_posix(path)

        for r in self._rows():
            if r["path"] == norm and r["origin"] == origin:
                raise ConflictError(f"La raíz {norm} ya está registrada")
            if r["kind"] != kind and _overlaps(r["path"], norm):
                src, dst = (r["path"], norm) if kind == "dest" else (norm, r["path"])
                raise ConflictError(
                    f"El destino {dst} y el origen {src} se solapan: "
                    "el destino debe estar fuera de los originales y no contenerlos"
                )

        dev, writable = None, False
        if origin == "mount":
            info = describe_root(Path(norm), RootKind(kind), **self.probe)
            if not info.exists:
                raise InvalidInputError(f"La carpeta {norm} no existe dentro del contenedor")
            dev, writable = info.dev, info.writable

        root_id = self.db.library.writer.run(
            lambda c: int(
                c.execute(
                    "INSERT INTO roots(path, kind, origin, dev, writable, author)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (norm, kind, origin, to_i64(dev), int(writable), author.value),
                ).lastrowid
            )
        )
        return self.get(root_id)

    def find(self, path: str, origin: str) -> dict[str, Any] | None:
        row = self.db.library.readers.read(
            lambda c: c.execute(
                "SELECT * FROM roots WHERE path = ? AND origin = ?", (path, origin)
            ).fetchone()
        )
        return dict(row) if row else None

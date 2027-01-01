"""Importación de `inventario.tsv` (D-013, D-024): `find -printf '%s\\t%T@\\t%i\\t%n\\t%p\\n'`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath

from nassort.db import Database
from nassort.jobs import JobCancelledError, JobContext
from nassort.services import Author
from nassort.services.errors import InvalidInputError
from nassort.services.ingest import Ingest, IngestStats
from nassort.services.roots import RootsService, normalize_posix

MAX_ERRORS = 20


@dataclass(frozen=True)
class InventoryLine:
    size: int
    mtime_ns: int
    ino: int
    nlink: int
    path: str


def parse_tsv(text: str) -> list[InventoryLine]:
    """Valida todo el fichero antes de importar nada. Lanza con los números de línea erróneos."""
    lines: list[InventoryLine] = []
    errors: list[str] = []
    for n, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        parts = raw.split("\t", 4)
        try:
            if len(parts) != 5:
                raise ValueError("se esperaban 5 columnas separadas por tabulador")
            size, mtime, ino, nlink, path = parts
            if not path.startswith("/"):
                raise ValueError("la ruta debe ser absoluta")
            if ".." in PurePosixPath(path).parts:
                raise ValueError("la ruta no puede contener '..'")
            lines.append(
                InventoryLine(int(size), int(float(mtime) * 1e9), int(ino), int(nlink), path)
            )
        except ValueError as e:
            errors.append(f"línea {n}: {e}")
            if len(errors) >= MAX_ERRORS:
                break
    if errors:
        raise InvalidInputError(
            "Inventario no válido; no se ha importado nada. " + "; ".join(errors)
        )
    if not lines:
        raise InvalidInputError("El inventario está vacío")
    return lines


def common_root(paths: list[str]) -> str:
    split = [PurePosixPath(p).parent.parts for p in paths]
    common: list[str] = []
    for parts in zip(*split, strict=False):
        if all(p == parts[0] for p in parts):
            common.append(parts[0])
        else:
            break
    return str(PurePosixPath(*common)) if common else "/"


class InventoryService:
    def __init__(self, db: Database, roots: RootsService) -> None:
        self.db = db
        self.roots = roots
        self.after_ingest: Callable[[int], None] | None = None

    def prepare(self, text: str, root_path: str | None = None) -> tuple[str, list[InventoryLine]]:
        lines = parse_tsv(text)
        root = normalize_posix(root_path) if root_path else common_root([x.path for x in lines])
        rp = PurePosixPath(root)
        outside = [x.path for x in lines if not PurePosixPath(x.path).is_relative_to(rp)]
        if outside:
            raise InvalidInputError(f"Rutas fuera de {root}: {outside[:3]}")
        return root, lines

    def import_lines(
        self,
        root: str,
        lines: list[InventoryLine],
        *,
        ctx: JobContext | None = None,
        author: Author = Author.USER,
    ) -> tuple[int, IngestStats]:
        existing = self.roots.find(root, "inventory")
        root_row = existing or self.roots.register(
            root, "source", origin="inventory", author=author
        )
        ingest = Ingest(self.db, root_row["id"], "inventory")
        rp = PurePosixPath(root)
        try:
            for i, x in enumerate(lines):
                if ctx is not None and i % 1000 == 0:
                    ctx.checkpoint()
                    ctx.progress(i / len(lines), f"{i} de {len(lines)} líneas")
                rel = PurePosixPath(x.path).relative_to(rp).as_posix()
                ingest.add(rel, size=x.size, mtime_ns=x.mtime_ns, ino=x.ino, nlink=x.nlink)
        except JobCancelledError:
            ingest.finish("cancelled")
            raise
        return root_row["id"], ingest.finish()

    def run_job(self, ctx: JobContext) -> None:
        root, lines = self.prepare(ctx.params["text"], ctx.params.get("root_path"))
        root_id, stats = self.import_lines(root, lines, ctx=ctx)
        ctx.progress(
            1.0, f"{stats.added} nuevos, {stats.changed} cambiados, {stats.gone} ya no están"
        )
        if self.after_ingest:
            self.after_ingest(root_id)

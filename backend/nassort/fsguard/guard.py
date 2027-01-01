from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import stat
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from nassort.config import Mode
from nassort.fsguard.errors import (
    ConflictError,
    CrossDeviceError,
    NotArmedError,
    OperationNotAllowedError,
    OperationRefusedError,
    ReadOnlyModeError,
    ReorganizeModeError,
    SourceWritableError,
)
from nassort.roots import is_writable, normalize_root, validate_roots

ALLOWED_OPERATIONS = frozenset(
    {
        "mkdir",
        "symlink",
        "copy_small_file",
        "write_nfo",
        "remove_own_symlink",
        "remove_own_file",
        "rmdir_own_empty",
        "relink_own_symlink",
        # Solo en modo `reorganize` (D-047): escriben en un origen.
        "mkdir_source",
        "rename_source",
        "rmdir_empty_source",
    }
)
SOURCE_OPERATIONS = frozenset({"mkdir_source", "rename_source", "rmdir_empty_source"})

SMALL_FILE_EXTENSIONS = frozenset(
    {
        # subtítulos
        ".srt",
        ".ass",
        ".ssa",
        ".sub",
        ".idx",
        ".vtt",
        ".sup",
        # imágenes
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        # metadatos
        ".nfo",
    }
)

DEFAULT_SMALL_FILE_MAX_BYTES = 20 * 1024 * 1024
_CHUNK = 1024 * 1024
_READ_FLAGS = os.O_RDONLY | getattr(os, "O_BINARY", 0)
_NOATIME = getattr(os, "O_NOATIME", 0)
_CREATE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)


class OpStatus(StrEnum):
    DONE = "done"
    """La operación ha cambiado el disco."""
    EXISTS = "exists"
    """Ya estaba hecha (mismo objetivo o mismo hash): no se ha tocado nada."""
    GONE = "gone"
    """Al deshacer, la entrada ya no existía."""


@dataclass(frozen=True)
class OpResult:
    op: str
    path: str
    status: OpStatus
    target: str | None = None
    sha256: str | None = None
    size: int | None = None
    created: tuple[str, ...] = field(default_factory=tuple)


def _sha256_file(fd: int, limit: int | None = None) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    while chunk := os.read(fd, _CHUNK):
        total += len(chunk)
        if limit is not None and total > limit:
            raise OperationRefusedError("El fichero supera el tamaño máximo permitido")
        h.update(chunk)
    return h.hexdigest(), total


def _open_source(path: Path) -> int:
    """Abre un original solo para lectura y, si se puede, sin actualizar su atime."""
    if _NOATIME:
        try:
            return os.open(path, _READ_FLAGS | _NOATIME)
        except PermissionError:
            pass
    return os.open(path, _READ_FLAGS)


def _hash_path(path: Path) -> str:
    fd = _open_source(path)
    try:
        return _sha256_file(fd)[0]
    finally:
        os.close(fd)


def read_link(path: Path | str) -> str:
    """Contenido de un symlink. En Windows quita el prefijo `\\\\?\\` que añade el sistema."""
    text = os.readlink(path)
    if os.name == "nt" and text.startswith("\\\\?\\"):
        text = text[4:]
    return text


def _within(path: Path, root: Path) -> bool:
    return path == root or path.is_relative_to(root)


class FsGuard:
    """Punto único de escritura. Se crea con las raíces y el modo, y se arma antes de aplicar."""

    def __init__(
        self,
        *,
        sources: Sequence[Path | str],
        dests: Sequence[Path | str],
        mode: Mode,
        small_file_max_bytes: int = DEFAULT_SMALL_FILE_MAX_BYTES,
        writable_probe: Callable[[Path], bool] = is_writable,
    ) -> None:
        self.sources = tuple(normalize_root(s) for s in sources)
        self.dests = tuple(normalize_root(d) for d in dests)
        if not self.dests:
            raise ValueError("Hace falta al menos una raíz de destino")
        validate_roots(self.sources, self.dests)
        self.mode = mode
        self.small_file_max_bytes = small_file_max_bytes
        self._writable_probe = writable_probe
        self._armed = False

    # ------------------------------------------------------------------ armado

    def check_ready(self) -> None:
        """Comprueba, sin escribir, que se puede aplicar.

        En `write`, los orígenes tienen que estar en solo lectura. En `reorganize` (D-047) el
        usuario los ha montado con escritura a propósito.
        """
        if not self.mode.writes:
            raise ReadOnlyModeError("nas-sort está en modo solo lectura (NASSORT_MODE=readonly)")
        if self.mode is Mode.WRITE:
            writable = [s for s in self.sources if self._writable_probe(s)]
            if writable:
                raise SourceWritableError(writable)

    def arm(self) -> FsGuard:
        self._armed = False
        self.check_ready()
        self._armed = True
        return self

    def disarm(self) -> None:
        self._armed = False

    def __enter__(self) -> FsGuard:
        return self.arm()

    def __exit__(self, *exc: object) -> None:
        self.disarm()

    def _require_armed(self) -> None:
        if not self.mode.writes:
            raise ReadOnlyModeError("nas-sort está en modo solo lectura (NASSORT_MODE=readonly)")
        if not self._armed:
            raise NotArmedError("El FS Guard no está armado: llama a arm() antes de aplicar")

    def _require_reorganize(self) -> None:
        self._require_armed()
        if self.mode is not Mode.REORGANIZE:
            raise ReorganizeModeError(
                "Solo se escribe en los originales en modo reorganizar (NASSORT_MODE=reorganize)"
            )

    # ------------------------------------------------------------------ despacho

    def execute(self, op: str, **kwargs: Any) -> OpResult:
        if op not in ALLOWED_OPERATIONS:
            raise OperationNotAllowedError(f"Operación no admitida por el FS Guard: {op!r}")
        return getattr(self, op)(**kwargs)

    # ------------------------------------------------------------------ validación de rutas

    def _clean(self, path: Path | str, what: str) -> Path:
        p = Path(path)
        if not p.is_absolute():
            raise OperationRefusedError(f"{what} debe ser una ruta absoluta: {path}")
        if ".." in p.parts:
            raise OperationRefusedError(f"{what} no puede contener '..': {path}")
        return Path(os.path.normpath(p))

    def _in_source(self, p: Path) -> bool:
        return any(_within(p, s) for s in self.sources)

    def check_dest(self, path: Path | str) -> Path:
        """Valida una ruta de destino sin tocar el disco. Devuelve la ruta normalizada."""
        p = self._clean(path, "El destino")
        root = next((d for d in self.dests if _within(p, d)), None)
        if root is None:
            raise OperationRefusedError(f"El destino está fuera de las raíces de destino: {p}")
        if p == root:
            raise OperationRefusedError("No se puede operar sobre la propia raíz de destino")
        if self._in_source(p):
            raise OperationRefusedError(f"El destino está dentro de un origen: {p}")
        cur = root
        for part in p.relative_to(root).parts[:-1]:
            cur = cur / part
            try:
                st = os.lstat(cur)
            except FileNotFoundError:
                break
            if stat.S_ISLNK(st.st_mode):
                raise OperationRefusedError(f"El camino atraviesa un enlace simbólico: {cur}")
            if not stat.S_ISDIR(st.st_mode):
                raise OperationRefusedError(f"El camino atraviesa algo que no es carpeta: {cur}")
        parent_real = Path(os.path.realpath(p.parent))
        if not _within(parent_real, root):
            raise OperationRefusedError(f"El destino resuelto sale de la raíz de destino: {p}")
        if self._in_source(parent_real):
            raise OperationRefusedError(f"El destino resuelto está dentro de un origen: {p}")
        return p

    def check_source_path(self, path: Path | str, what: str = "La ruta") -> tuple[Path, Path]:
        """Valida una ruta dentro de un origen (que puede no existir aún). Devuelve (ruta, raíz).

        Nunca la propia raíz, nunca dentro de un destino y sin atravesar enlaces simbólicos.
        """
        p = self._clean(path, what)
        root = next((s for s in self.sources if _within(p, s)), None)
        if root is None:
            raise OperationRefusedError(f"{what} está fuera de las raíces de origen: {p}")
        if p == root:
            raise OperationRefusedError("No se puede operar sobre la propia raíz de origen")
        if any(_within(p, d) for d in self.dests):
            raise OperationRefusedError(f"{what} está dentro de un destino: {p}")
        cur = root
        for part in p.relative_to(root).parts[:-1]:
            cur = cur / part
            try:
                st = os.lstat(cur)
            except FileNotFoundError:
                break
            if stat.S_ISLNK(st.st_mode):
                raise OperationRefusedError(f"El camino atraviesa un enlace simbólico: {cur}")
            if not stat.S_ISDIR(st.st_mode):
                raise OperationRefusedError(f"El camino atraviesa algo que no es carpeta: {cur}")
        real_parent = Path(os.path.realpath(p.parent))
        if not _within(real_parent, root):
            raise OperationRefusedError(f"{what} resuelta sale de su raíz de origen: {p}")
        return p, root

    def check_source_file(self, path: Path | str) -> tuple[Path, os.stat_result]:
        """Valida que `path` es un fichero regular existente dentro de un origen."""
        p = self._clean(path, "El objetivo")
        if not self._in_source(p):
            raise OperationRefusedError(f"El objetivo está fuera de las raíces de origen: {p}")
        try:
            st = os.lstat(p)
        except FileNotFoundError as e:
            raise OperationRefusedError(f"El objetivo no existe: {p}") from e
        if not stat.S_ISREG(st.st_mode):
            raise OperationRefusedError(f"El objetivo no es un fichero regular: {p}")
        real = Path(os.path.realpath(p))
        if not self._in_source(real):
            raise OperationRefusedError(f"El objetivo resuelto sale de las raíces de origen: {p}")
        return p, st

    # ------------------------------------------------------------------ operaciones

    def mkdir(self, path: Path | str) -> OpResult:
        self._require_armed()
        p = self.check_dest(path)
        root = next(d for d in self.dests if _within(p, d))
        created: list[str] = []
        cur = root
        for part in p.relative_to(root).parts:
            cur = cur / part
            try:
                os.mkdir(cur)
                created.append(str(cur))
            except FileExistsError:
                st = os.lstat(cur)
                if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
                    raise ConflictError(f"Ya existe y no es una carpeta: {cur}") from None
        status = OpStatus.DONE if created else OpStatus.EXISTS
        return OpResult("mkdir", str(p), status, created=tuple(created))

    def symlink(self, path: Path | str, target: Path | str) -> OpResult:
        self._require_armed()
        link = self.check_dest(path)
        tgt, _ = self.check_source_file(target)
        if not link.parent.is_dir():
            raise OperationRefusedError(f"La carpeta del enlace no existe: {link.parent}")
        try:
            os.symlink(tgt, link)
        except FileExistsError:
            if os.path.islink(link) and read_link(link) == str(tgt):
                return OpResult("symlink", str(link), OpStatus.EXISTS, target=str(tgt))
            raise ConflictError(f"La ruta ya está ocupada por otra entrada: {link}") from None
        return OpResult("symlink", str(link), OpStatus.DONE, target=str(tgt))

    def copy_small_file(self, path: Path | str, source: Path | str) -> OpResult:
        self._require_armed()
        dst = self.check_dest(path)
        src, st = self.check_source_file(source)
        self._check_small(src.suffix, st.st_size, src)
        fd = _open_source(src)
        try:
            return self._write_new(
                "copy_small_file", dst, lambda: _iter_fd(fd, self.small_file_max_bytes), str(src)
            )
        finally:
            os.close(fd)

    def write_nfo(self, path: Path | str, content: str | bytes) -> OpResult:
        self._require_armed()
        dst = self.check_dest(path)
        if dst.suffix.lower() != ".nfo":
            raise OperationRefusedError(f"write_nfo solo escribe ficheros .nfo: {dst}")
        data = content.encode("utf-8") if isinstance(content, str) else bytes(content)
        if len(data) > self.small_file_max_bytes:
            raise OperationRefusedError("El NFO supera el tamaño máximo permitido")
        return self._write_new("write_nfo", dst, lambda: iter((data,)), None)

    def remove_own_symlink(self, path: Path | str, target: Path | str) -> OpResult:
        self._require_armed()
        link = self.check_dest(path)
        try:
            st = os.lstat(link)
        except FileNotFoundError:
            return OpResult("remove_own_symlink", str(link), OpStatus.GONE, target=str(target))
        if not stat.S_ISLNK(st.st_mode):
            raise ConflictError(f"No es un enlace simbólico; se conserva: {link}")
        current = read_link(link)
        if current != str(target):
            raise ConflictError(f"El enlace apunta a otro sitio ({current}); se conserva: {link}")
        os.unlink(link)  # unlink nunca sigue el enlace: borra solo la entrada
        return OpResult("remove_own_symlink", str(link), OpStatus.DONE, target=current)

    def remove_own_file(self, path: Path | str, sha256: str) -> OpResult:
        self._require_armed()
        p = self.check_dest(path)
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            return OpResult("remove_own_file", str(p), OpStatus.GONE, sha256=sha256)
        if not stat.S_ISREG(st.st_mode):
            raise ConflictError(f"No es un fichero regular; se conserva: {p}")
        current = _hash_path(p)
        if current != sha256:
            raise ConflictError(f"El fichero ha cambiado desde que se creó; se conserva: {p}")
        os.unlink(p)
        return OpResult("remove_own_file", str(p), OpStatus.DONE, sha256=current)

    def rmdir_own_empty(self, path: Path | str) -> OpResult:
        self._require_armed()
        p = self.check_dest(path)
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            return OpResult("rmdir_own_empty", str(p), OpStatus.GONE)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise ConflictError(f"No es una carpeta; se conserva: {p}")
        try:
            os.rmdir(p)
        except OSError as e:
            raise ConflictError(f"La carpeta no está vacía; se conserva: {p}") from e
        return OpResult("rmdir_own_empty", str(p), OpStatus.DONE)

    def relink_own_symlink(
        self, path: Path | str, old_target: Path | str, new_target: Path | str
    ) -> OpResult:
        """Cambia el objetivo de un enlace nuestro (el que apunta a `old_target`) sin dejar
        nunca la ruta vacía: crea un enlace temporal y lo publica encima con `replace`."""
        self._require_armed()
        link = self.check_dest(path)
        new, _ = self.check_source_file(new_target)
        try:
            st = os.lstat(link)
        except FileNotFoundError as e:
            raise ConflictError(f"El enlace ya no existe: {link}") from e
        if not stat.S_ISLNK(st.st_mode):
            raise ConflictError(f"No es un enlace simbólico; se conserva: {link}")
        current = os.path.normpath(read_link(link))
        if current == str(new):
            return OpResult("relink_own_symlink", str(link), OpStatus.EXISTS, target=str(new))
        if current != os.path.normpath(str(old_target)):
            raise ConflictError(f"El enlace apunta a otro sitio ({current}); se conserva: {link}")
        tmp = link.parent / f".nassort-{uuid.uuid4().hex}.lnk"
        try:
            os.symlink(new, tmp)
            os.replace(tmp, link)  # solo sustituye nuestro enlace, ya comprobado
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
        return OpResult("relink_own_symlink", str(link), OpStatus.DONE, target=str(new))

    # ------------------------------------------------------------------ originales (reorganize)

    def mkdir_source(self, path: Path | str) -> OpResult:
        self._require_reorganize()
        p, root = self.check_source_path(path, "La carpeta")
        created: list[str] = []
        cur = root
        for part in p.relative_to(root).parts:
            cur = cur / part
            try:
                os.mkdir(cur)
                created.append(str(cur))
            except FileExistsError:
                st = os.lstat(cur)
                if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
                    raise ConflictError(f"Ya existe y no es una carpeta: {cur}") from None
        status = OpStatus.DONE if created else OpStatus.EXISTS
        return OpResult("mkdir_source", str(p), status, created=tuple(created))

    def rename_source(
        self, source: Path | str, path: Path | str, expect_ino: int | None = None
    ) -> OpResult:
        """Mueve un original a otra ruta de su misma raíz. Nunca sobrescribe, nunca copia."""
        self._require_reorganize()
        dst, dst_root = self.check_source_path(path, "El destino")
        src_clean = self._clean(source, "El original")
        if not os.path.lexists(src_clean) and expect_ino is not None:
            with contextlib.suppress(FileNotFoundError):
                st = os.lstat(dst)
                if stat.S_ISREG(st.st_mode) and st.st_ino == expect_ino:
                    return OpResult("rename_source", str(dst), OpStatus.EXISTS,
                                    target=str(src_clean), size=st.st_size)  # fmt: skip
        src, st = self.check_source_file(source)
        src_root = next(s for s in self.sources if _within(src, s))
        if src_root != dst_root:
            raise CrossDeviceError(f"El destino está en otra raíz de origen; no se mueve: {dst}")
        if expect_ino is not None and st.st_ino != expect_ino:
            raise ConflictError(f"El original ya no es el del escaneo (otro inode): {src}")
        parent = dst.parent
        try:
            pst = os.lstat(parent)
        except FileNotFoundError as e:
            raise OperationRefusedError(f"La carpeta de destino no existe: {parent}") from e
        if stat.S_ISLNK(pst.st_mode) or not stat.S_ISDIR(pst.st_mode):
            raise OperationRefusedError(f"La carpeta de destino no es una carpeta: {parent}")
        if os.path.lexists(dst):
            raise ConflictError(f"La ruta ya está ocupada; no se sobrescribe: {dst}")
        try:
            os.rename(src, dst)
        except OSError as e:
            if e.errno == errno.EXDEV:
                raise CrossDeviceError(
                    f"Mover {src} cambiaría de disco o de share; no se copia nunca"
                ) from e
            raise
        after = os.lstat(dst)
        if after.st_ino != st.st_ino or after.st_size != st.st_size or os.path.lexists(src):
            raise ConflictError(f"El fichero movido no coincide con el original: {dst}")
        return OpResult("rename_source", str(dst), OpStatus.DONE, target=str(src),
                        size=st.st_size)  # fmt: skip

    def rmdir_empty_source(self, path: Path | str) -> OpResult:
        self._require_reorganize()
        p, _root = self.check_source_path(path, "La carpeta")
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            return OpResult("rmdir_empty_source", str(p), OpStatus.GONE)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise ConflictError(f"No es una carpeta; se conserva: {p}")
        try:
            os.rmdir(p)
        except OSError as e:
            raise ConflictError(f"La carpeta no está vacía; se conserva: {p}") from e
        return OpResult("rmdir_empty_source", str(p), OpStatus.DONE)

    # ------------------------------------------------------------------ internos

    def _check_small(self, suffix: str, size: int, src: Path) -> None:
        if suffix.lower() not in SMALL_FILE_EXTENSIONS:
            raise OperationRefusedError(f"Solo se copian subtítulos, imágenes y NFO: {src}")
        if size > self.small_file_max_bytes:
            raise OperationRefusedError(
                f"El fichero ocupa {size} bytes y el máximo es {self.small_file_max_bytes}: {src}"
            )

    def _write_new(
        self,
        op: str,
        dst: Path,
        chunks: Callable[[], Any],
        source: str | None,
    ) -> OpResult:
        """Escribe en un temporal propio y lo publica con `link`, que nunca sobrescribe."""
        if not dst.parent.is_dir():
            raise OperationRefusedError(f"La carpeta de destino no existe: {dst.parent}")
        tmp = dst.parent / f".nassort-{uuid.uuid4().hex}.tmp"
        h = hashlib.sha256()
        size = 0
        fd = os.open(tmp, _CREATE_FLAGS, 0o666)
        try:
            try:
                for chunk in chunks():
                    h.update(chunk)
                    size += len(chunk)
                    view = memoryview(chunk)
                    while view:
                        written = os.write(fd, view)
                        view = view[written:]
                os.fsync(fd)
            finally:
                os.close(fd)
            digest = h.hexdigest()
            try:
                os.link(tmp, dst)
            except FileExistsError:
                if os.path.isfile(dst) and not os.path.islink(dst) and _hash_path(dst) == digest:
                    return OpResult(
                        op, str(dst), OpStatus.EXISTS, target=source, sha256=digest, size=size
                    )
                raise ConflictError(f"La ruta ya está ocupada por otro fichero: {dst}") from None
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
        return OpResult(op, str(dst), OpStatus.DONE, target=source, sha256=digest, size=size)


def _iter_fd(fd: int, limit: int):
    total = 0
    while chunk := os.read(fd, _CHUNK):
        total += len(chunk)
        if total > limit:
            raise OperationRefusedError("El fichero ha crecido por encima del tamaño máximo")
        yield chunk

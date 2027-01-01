"""FS Guard: el único código de nas-sort que escribe en disco fuera de /config.

Reglas (AGENTS.md, spec `write-safety`):
- Solo siete operaciones: mkdir, symlink, copy_small_file, write_nfo, remove_own_symlink,
  remove_own_file y rmdir_own_empty. No hay rename, move, chmod ni borrado genérico.
- Todo destino queda confinado a una raíz de destino; nunca dentro de un origen.
- Nunca se sobrescribe nada; repetir una operación ya hecha no cambia nada.
- Nunca se sigue un enlace al borrar.
"""

from nassort.fsguard.errors import (
    ConflictError,
    FsGuardError,
    NotArmedError,
    OperationNotAllowedError,
    OperationRefusedError,
    ReadOnlyModeError,
    SourceWritableError,
)
from nassort.fsguard.guard import (
    ALLOWED_OPERATIONS,
    SMALL_FILE_EXTENSIONS,
    FsGuard,
    OpResult,
    OpStatus,
)

__all__ = [
    "ALLOWED_OPERATIONS",
    "SMALL_FILE_EXTENSIONS",
    "ConflictError",
    "FsGuard",
    "FsGuardError",
    "NotArmedError",
    "OpResult",
    "OpStatus",
    "OperationNotAllowedError",
    "OperationRefusedError",
    "ReadOnlyModeError",
    "SourceWritableError",
]

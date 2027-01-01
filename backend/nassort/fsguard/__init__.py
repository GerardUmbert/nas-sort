"""FS Guard: el único código de nas-sort que escribe en disco fuera de /config.

Reglas (AGENTS.md, spec `write-safety` y `source-reorganization`):
- En el destino: mkdir, symlink, copy_small_file, write_nfo, remove_own_symlink, remove_own_file,
  rmdir_own_empty y relink_own_symlink. Todo queda confinado a una raíz de destino.
- En un origen, solo en modo `reorganize` (D-047): mkdir_source, rename_source (sin sobrescribir,
  dentro de la misma raíz, nunca entre discos) y rmdir_empty_source. No hay move, chmod, copia
  entre discos ni borrado de ficheros.
- Nunca se sobrescribe nada; repetir una operación ya hecha no cambia nada.
- Nunca se sigue un enlace al borrar.
"""

from nassort.fsguard.errors import (
    ConflictError,
    CrossDeviceError,
    FsGuardError,
    NotArmedError,
    OperationNotAllowedError,
    OperationRefusedError,
    ReadOnlyModeError,
    ReorganizeModeError,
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
    "CrossDeviceError",
    "FsGuard",
    "FsGuardError",
    "NotArmedError",
    "OpResult",
    "OpStatus",
    "OperationNotAllowedError",
    "OperationRefusedError",
    "ReadOnlyModeError",
    "ReorganizeModeError",
    "SourceWritableError",
]

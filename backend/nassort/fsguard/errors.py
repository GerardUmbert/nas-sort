from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path


class FsGuardError(Exception):
    """Base de todos los rechazos del FS Guard. Ninguno deja cambios en disco."""


class OperationNotAllowedError(FsGuardError):
    pass


class OperationRefusedError(FsGuardError):
    """La ruta o el objetivo no cumplen las reglas (fuera del destino, '..', enlaces...)."""


class ConflictError(FsGuardError):
    """El destino ya existe y no es lo que se pedía, o no coincide con lo registrado."""


class ReadOnlyModeError(FsGuardError):
    pass


class NotArmedError(FsGuardError):
    pass


class SourceWritableError(FsGuardError):
    def __init__(self, roots: Sequence[Path]):
        self.roots = tuple(roots)
        names = ", ".join(str(r) for r in self.roots)
        super().__init__(
            f"Origen montado con escritura: {names}. Móntalo en solo lectura (ro) para aplicar."
        )


class CrossDeviceError(FsGuardError):
    """Mover cambiaría de disco o de share (`EXDEV`). Nunca se copia: se detiene (D-048)."""


class ReorganizeModeError(FsGuardError):
    """Una operación sobre un origen fuera del modo `reorganize` (D-047)."""

"""Utilidades sin estado compartidas por los servicios."""

from __future__ import annotations


def to_i64(value: int | None) -> int | None:
    """SQLite guarda enteros con signo de 64 bits; `st_dev`/`st_ino` pueden ser sin signo."""
    if value is None:
        return None
    value &= (1 << 64) - 1
    return value - (1 << 64) if value >= 1 << 63 else value

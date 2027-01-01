"""Ajustes en `library.db`. Las claves secretas nunca se devuelven ni se registran (regla 6)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nassort.db import Database
from nassort.services.cron import CronError, cron_text
from nassort.services.errors import InvalidInputError
from nassort.services.libraries import country_code, parse_rules


def flag(value: Any) -> bool:
    """Sí/no. Acepta booleanos y su texto; cualquier otra cosa es un error."""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on", "si", "sí"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    raise ValueError(value)


@dataclass(frozen=True)
class Setting:
    default: Any
    kind: Callable[[Any], Any]
    secret: bool = False
    minimum: int | None = None
    maximum: int | None = None


SETTINGS: dict[str, Setting] = {
    "scan_pause_ms": Setting(0, int, minimum=0, maximum=5000),
    "metadata_languages": Setting("ca-ES,es-ES,en-US", str),
    "metadata_rate_per_s": Setting(4, int, minimum=1, maximum=40),
    "identify_threshold": Setting(80, int, minimum=50, maximum=100),
    "tmdb_api_key": Setting("", str, secret=True),
    "tvdb_api_key": Setting("", str, secret=True),
    "tvdb_pin": Setting("", str, secret=True),
    "jellyfin_url": Setting("", str),
    "jellyfin_api_key": Setting("", str, secret=True),
    "mcp_token": Setting("", str, secret=True),
    # D-046: lo que un agente puede hacer por MCP además de leer y proponer.
    "mcp_allow_jobs": Setting(False, flag),
    "mcp_allow_apply": Setting(False, flag),
    "mcp_allow_reorganize": Setting(False, flag),  # D-047: mover los originales
    "apply_pause_ms": Setting(0, int, minimum=0, maximum=5000),
    # D-051: comprobación de enlaces programada. Apagada por defecto: despierta los discos.
    "link_check_auto": Setting(False, flag),
    "link_check_cron": Setting("0 4 * * 0", cron_text),
    # D-061: país de la calificación por edades del NFO (con respaldo US).
    "rating_country": Setting("ES", country_code),
    # D-058: reglas de bibliotecas de destino. Se editan en Ajustes → Organización.
    "libraries": Setting([], parse_rules),
}


class SettingsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def _raw(self) -> dict[str, str]:
        return self.db.library.readers.read(
            lambda c: {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM settings")}
        )

    def get(self, key: str) -> Any:
        spec = SETTINGS[key]
        raw = self._raw().get(key)
        if raw is None:
            return spec.default
        return spec.kind(raw)

    def secret(self, key: str) -> str:
        """Valor de una clave secreta para uso interno (cliente HTTP). Nunca para respuestas."""
        if not SETTINGS[key].secret:
            raise KeyError(key)
        return str(self.get(key))

    def public(self) -> dict[str, Any]:
        raw = self._raw()
        out: dict[str, Any] = {}
        for key, spec in SETTINGS.items():
            if spec.secret:
                out[key] = {"set": bool(raw.get(key))}
            else:
                out[key] = spec.kind(raw[key]) if key in raw else spec.default
        return out

    def update(self, values: dict[str, Any]) -> dict[str, Any]:
        rows = []
        for key, value in values.items():
            spec = SETTINGS.get(key)
            if spec is None:
                raise InvalidInputError(f"Ajuste desconocido: {key}")
            try:
                typed = spec.kind(value)
            except CronError as e:
                raise InvalidInputError(f"Valor no válido para {key}: {e}") from e
            except (TypeError, ValueError) as e:
                raise InvalidInputError(f"Valor no válido para {key}") from e
            if spec.minimum is not None and typed < spec.minimum:
                raise InvalidInputError(f"{key} debe ser ≥ {spec.minimum}")
            if spec.maximum is not None and typed > spec.maximum:
                raise InvalidInputError(f"{key} debe ser ≤ {spec.maximum}")
            rows.append((key, json.dumps(typed, ensure_ascii=False) if isinstance(typed, list)
                         else str(typed)))  # fmt: skip
        self.db.library.writer.run(
            lambda c: c.executemany(
                "INSERT INTO settings(key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                rows,
            )
        )
        return self.public()

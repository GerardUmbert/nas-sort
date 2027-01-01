"""Lógica de dominio, independiente de FastAPI. La usan la API REST y, más adelante, el MCP (D-021).

Reglas:
- Ningún módulo de aquí importa `fastapi` ni `starlette`.
- Cada cambio de estado recibe y guarda su autor: `user`, `ai` o `auto`.
"""

from enum import StrEnum


class Author(StrEnum):
    USER = "user"
    AI = "ai"
    AUTO = "auto"

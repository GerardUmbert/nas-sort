"""Capas (tarea 7b.2): routers sin lógica de dominio y servicios sin dependencia de HTTP."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "nassort"


def _imports(path: Path) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    return mods


def _bad(paths, forbidden: tuple[str, ...]) -> dict[str, set[str]]:
    out = {}
    for p in paths:
        bad = {m for m in _imports(p) if m.startswith(forbidden)}
        if bad:
            out[p.name] = bad
    return out


def test_routers_sin_acceso_directo_a_bd_ni_disco():
    forbidden = ("nassort.db", "nassort.fsguard", "sqlite3", "os", "shutil")
    assert _bad((PACKAGE / "api").glob("*.py"), forbidden) == {}


def test_servicios_independientes_de_http():
    assert _bad((PACKAGE / "services").glob("*.py"), ("fastapi", "starlette")) == {}

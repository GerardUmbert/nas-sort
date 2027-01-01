"""Lint de seguridad (tareas 3.8 y 4.8): busca escrituras de disco fuera de los módulos permitidos.

- Solo `nassort/fsguard/` puede escribir, borrar o enlazar en el sistema de ficheros.
- Solo `nassort/db/` puede abrir SQLite y escribir en /config (journal.jsonl).
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "nassort"

FS_CALLS = {
    "os.link",
    "os.symlink",
    "os.remove",
    "os.unlink",
    "os.rename",
    "os.renames",
    "os.replace",
    "os.rmdir",
    "os.removedirs",
    "os.mkdir",
    "os.makedirs",
    "os.chmod",
    "os.chown",
    "os.truncate",
    "os.write",
    "os.utime",
}
# db/ escribe solo en /config: crear la carpeta y añadir al journal.jsonl.
DB_FS_CALLS = {"os.write", "os.mkdir", "os.makedirs"}
PATH_METHODS = {
    "write_text",
    "write_bytes",
    "unlink",
    "rename",
    "replace",
    "symlink_to",
    "hardlink_to",
    "mkdir",
    "rmdir",
    "touch",
    "chmod",
}
WRITE_MODES = set("wax+")


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ""


def _open_mode(call: ast.Call) -> str | None:
    mode = call.args[1] if len(call.args) > 1 else None
    for kw in call.keywords:
        if kw.arg == "mode":
            mode = kw.value
    if mode is None:
        return "r"
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return mode.value
    return "?"


def violations(source: str, *, allow_fs: bool, allow_db: bool) -> list[str]:
    tree = ast.parse(source)
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [a.name for a in node.names]
            mod = node.module if isinstance(node, ast.ImportFrom) else None
            if not allow_fs and ("shutil" in names or mod == "shutil"):
                found.append(f"línea {node.lineno}: import shutil")
            if not allow_db and mod == "sqlite3" and "connect" in names:
                found.append(f"línea {node.lineno}: from sqlite3 import connect")
            if not allow_fs and mod == "os" and set(names) & {n.split(".")[1] for n in FS_CALLS}:
                found.append(f"línea {node.lineno}: from os import {names}")
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        if not allow_fs and name in FS_CALLS and not (allow_db and name in DB_FS_CALLS):
            found.append(f"línea {node.lineno}: {name}")
        if not allow_fs and name.startswith("shutil."):
            found.append(f"línea {node.lineno}: {name}")
        if not allow_db and name == "sqlite3.connect":
            found.append(f"línea {node.lineno}: sqlite3.connect")
        if (
            not allow_fs
            and not allow_db
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in PATH_METHODS
            and name not in {"str.replace"}
            and not _is_str_replace(node)
        ):
            found.append(f"línea {node.lineno}: .{node.func.attr}()")
        if not allow_fs and not allow_db and name in {"open", "io.open", "os.open"}:
            mode = _open_mode(node) if name != "os.open" else "?"
            if mode is None or set(mode) & WRITE_MODES or mode == "?":
                found.append(f"línea {node.lineno}: {name} en modo {mode!r}")
    return found


def _is_str_replace(call: ast.Call) -> bool:
    # "texto".replace(a, b) o variable.replace(a, b) con dos argumentos: es str.replace.
    return call.func.attr == "replace" and len(call.args) == 2  # type: ignore[attr-defined]


def _scan() -> dict[str, list[str]]:
    report: dict[str, list[str]] = {}
    for path in PACKAGE.rglob("*.py"):
        rel = path.relative_to(PACKAGE).as_posix()
        allow_fs = rel.startswith("fsguard/")
        allow_db = rel.startswith("db/")
        found = violations(path.read_text(encoding="utf-8"), allow_fs=allow_fs, allow_db=allow_db)
        if found:
            report[rel] = found
    return report


def test_nadie_fuera_del_fsguard_escribe_en_disco():
    assert _scan() == {}


def test_el_lint_detecta_casos_plantados():
    planted = """
import os, shutil, sqlite3
from pathlib import Path
os.symlink("a", "b")
os.rename("a", "b")
shutil.rmtree("x")
Path("x").write_text("hola")
Path("x").unlink()
open("x", "w")
sqlite3.connect("x.db")
"""
    found = violations(planted, allow_fs=False, allow_db=False)
    for needle in (
        "os.symlink",
        "os.rename",
        "shutil",
        ".write_text",
        ".unlink",
        "open",
        "sqlite3",
    ):
        assert any(needle in f for f in found), needle


def test_el_lint_permite_lecturas():
    ok = """
import os
from pathlib import Path
open("x").read()
open("x", "rb").read()
os.lstat("x")
"texto".replace("a", "b")
"""
    assert violations(ok, allow_fs=False, allow_db=False) == []

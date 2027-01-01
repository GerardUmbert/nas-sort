"""Fixtures comunes. Todo vive en `tmp_path`: ningún test toca rutas reales (AGENTS.md, regla 1)."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from devtools.synth import load_yaml, materialize
from nassort.config import Mode
from nassort.fsguard import FsGuard

TREES = Path(__file__).parent / "trees"


@pytest.fixture
def roots(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "media"
    dest = tmp_path / "dest"
    source.mkdir()
    dest.mkdir()
    return source, dest


def make_guard(source: Path, dest: Path, *, mode: Mode = Mode.WRITE, **kw) -> FsGuard:
    # En los tests el origen es escribible en disco: el sondeo simula un montaje `ro`.
    kw.setdefault("writable_probe", lambda p: False)
    return FsGuard(sources=[source], dests=[dest], mode=mode, **kw)


@pytest.fixture
def guard(roots: tuple[Path, Path]) -> FsGuard:
    source, dest = roots
    return make_guard(source, dest).arm()


@pytest.fixture
def dragon_ball(roots: tuple[Path, Path]) -> Path:
    source, _ = roots
    target = source / "anime catala"
    materialize(load_yaml(TREES / "dragon-ball.yaml"), target)
    return target


def snapshot(root: Path) -> dict[str, tuple]:
    """Listado + stat completo + contenido de todo un árbol, sin seguir enlaces."""
    snap: dict[str, tuple] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in sorted(dirnames) + sorted(filenames):
            p = Path(dirpath) / name
            st = os.lstat(p)
            content = p.read_bytes() if stat.S_ISREG(st.st_mode) else None
            snap[str(p.relative_to(root))] = (
                st.st_mode,
                st.st_ino,
                st.st_dev,
                st.st_nlink,
                st.st_uid,
                st.st_gid,
                st.st_size,
                st.st_mtime_ns,
                st.st_ctime_ns if os.name != "nt" else None,
                content,
            )
    return snap

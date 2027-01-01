from pathlib import Path
from types import SimpleNamespace

import pytest

from nassort.roots import (
    ST_RDONLY,
    RootKind,
    RootsOverlapError,
    describe_root,
    is_writable,
    validate_roots,
)


def _listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_montaje_ro_se_detecta_sin_crear_ficheros(tmp_path):
    (tmp_path / "a.mkv").write_bytes(b"x")
    before = _listing(tmp_path)

    def ro_statvfs(_):
        return SimpleNamespace(f_flag=ST_RDONLY)

    info = describe_root(tmp_path, RootKind.SOURCE, statvfs=ro_statvfs)
    assert info.writable is False
    assert info.exists is True
    assert info.dev is not None
    assert _listing(tmp_path) == before


def test_access_denegado_es_solo_lectura(tmp_path):
    assert is_writable(tmp_path, access=lambda p, m: False, statvfs=None) is False


def test_directorio_escribible(tmp_path):
    assert is_writable(tmp_path, statvfs=lambda _: SimpleNamespace(f_flag=0)) is True


def test_raiz_inexistente(tmp_path):
    info = describe_root(tmp_path / "no-existe", RootKind.DEST)
    assert (info.exists, info.writable, info.dev) == (False, False, None)


def test_destino_que_contiene_el_origen():
    with pytest.raises(RootsOverlapError, match="contiene el origen"):
        validate_roots([Path("/mnt/user/media/anime catala")], [Path("/mnt/user/media")])


def test_destino_dentro_del_origen():
    with pytest.raises(RootsOverlapError, match="dentro del origen"):
        validate_roots([Path("/mnt/user/media")], [Path("/mnt/user/media/ordenado")])


def test_raices_separadas():
    validate_roots([Path("/mnt/user/media")], [Path("/dest"), Path("/mnt/user/media2")])

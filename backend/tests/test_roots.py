from pathlib import Path
from types import SimpleNamespace

import pytest

from nassort.roots import (
    ST_RDONLY,
    RootKind,
    RootsOverlapError,
    container_mounts,
    describe_root,
    is_writable,
    validate_roots,
)

# `/proc/mounts` de un contenedor de Unraid con tres carpetas de originales (D-057).
MOUNTS = """\
overlay / overlay rw,relatime,lowerdir=/x 0 0
proc /proc proc rw,nosuid,nodev,noexec,relatime 0 0
tmpfs /dev tmpfs rw,nosuid,size=65536k,mode=755 0 0
sysfs /sys sysfs ro,nosuid,nodev,noexec,relatime 0 0
shfs /mnt/user/movies fuse.shfs ro,nosuid,nodev,noatime 0 0
shfs /mnt/user/anime\\040catala fuse.shfs ro,nosuid,nodev,noatime 0 0
shfs /mnt/user/downloads/completed_and_sharing fuse.shfs ro,nosuid,nodev,noatime 0 0
/dev/nvme0n1p1 /dest btrfs rw,noatime,ssd 0 0
/dev/nvme0n1p1 /config btrfs rw,noatime,ssd 0 0
/dev/nvme0n1p1 /config/cache btrfs rw,noatime,ssd 0 0
/dev/loop2 /etc/hosts btrfs rw,noatime 0 0
/dev/loop2 /etc/resolv.conf btrfs rw,noatime 0 0
"""


def test_montajes_del_contenedor():
    got = container_mounts(MOUNTS, exclude=["/config"], is_dir=lambda p: True)
    assert [(m.path, m.read_only) for m in got] == [
        ("/dest", False),
        ("/mnt/user/anime catala", True),  # `\040` es un espacio
        ("/mnt/user/downloads/completed_and_sharing", True),
        ("/mnt/user/movies", True),
    ]


def test_montajes_que_no_son_carpetas_no_cuentan():
    got = container_mounts(MOUNTS, exclude=["/config"], is_dir=lambda p: p != "/dest")
    assert "/dest" not in [m.path for m in got]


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

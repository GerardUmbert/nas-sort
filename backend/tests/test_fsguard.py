import hashlib
import os
from pathlib import Path

import pytest

from nassort.config import Mode
from nassort.fsguard import (
    ALLOWED_OPERATIONS,
    ConflictError,
    CrossDeviceError,
    NotArmedError,
    OperationNotAllowedError,
    OperationRefusedError,
    OpStatus,
    ReadOnlyModeError,
    ReorganizeModeError,
    SourceWritableError,
)
from nassort.fsguard.guard import read_link
from tests.conftest import make_guard, snapshot


@pytest.fixture
def video(roots) -> Path:
    source, _ = roots
    p = source / "anime catala" / "Bola de Drac Z 001 [SD].avi"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"video original")
    return p


@pytest.fixture
def sub(roots) -> Path:
    source, _ = roots
    p = source / "anime catala" / "Bola de Drac Z 001 [SD].ca.srt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\nHola\n")
    return p


# ---------------------------------------------------------------- modo y armado


def test_modo_solo_lectura_rechaza_todo(roots, video):
    source, dest = roots
    g = make_guard(source, dest, mode=Mode.READONLY)
    with pytest.raises(ReadOnlyModeError):
        g.arm()
    with pytest.raises(ReadOnlyModeError):
        g.symlink(dest / "x.avi", video)
    assert list(dest.iterdir()) == []


def test_sin_armar_no_escribe(roots, video):
    source, dest = roots
    g = make_guard(source, dest)
    with pytest.raises(NotArmedError):
        g.mkdir(dest / "Serie")
    assert list(dest.iterdir()) == []


def test_origen_escribible_impide_aplicar(roots, video):
    source, dest = roots
    g = make_guard(source, dest, writable_probe=lambda p: p == source)
    with pytest.raises(SourceWritableError) as e:
        g.arm()
    assert str(source) in str(e.value)
    with pytest.raises(NotArmedError):
        g.mkdir(dest / "Serie")
    assert list(dest.iterdir()) == []


def test_operacion_no_admitida(guard, roots):
    _, dest = roots
    for op in ("rename", "move", "chmod", "remove", "unlink", "rmtree"):
        with pytest.raises(OperationNotAllowedError):
            guard.execute(op, path=dest / "x")
    assert {
        "mkdir",
        "symlink",
        "copy_small_file",
        "write_nfo",
        "remove_own_symlink",
        "remove_own_file",
        "rmdir_own_empty",
        "relink_own_symlink",
        "mkdir_source",
        "rename_source",
        "rmdir_empty_source",
    } == ALLOWED_OPERATIONS
    assert not any(hasattr(guard, name) for name in ("rename", "move", "chmod", "remove"))


# ---------------------------------------------------------------- confinamiento


def test_escape_con_punto_punto(guard, roots, video):
    source, dest = roots
    with pytest.raises(OperationRefusedError):
        guard.symlink(Path(f"{dest}/../media/anime catala/x.avi"), video)
    assert sorted(p.name for p in (source / "anime catala").iterdir()) == [video.name]


def test_destino_relativo(guard, video):
    with pytest.raises(OperationRefusedError):
        guard.symlink(Path("relativo/x.avi"), video)


def test_destino_fuera_de_la_raiz(guard, tmp_path, video):
    with pytest.raises(OperationRefusedError):
        guard.mkdir(tmp_path / "otra")
    assert not (tmp_path / "otra").exists()


def test_destino_dentro_del_origen(guard, roots, video):
    source, _ = roots
    with pytest.raises(OperationRefusedError):
        guard.mkdir(source / "nuevo")
    assert not (source / "nuevo").exists()


def test_camino_que_atraviesa_un_enlace(guard, roots, video):
    source, dest = roots
    # Un symlink de carpeta dentro del destino que apunta al origen: no se puede usar de puente.
    os.symlink(source, dest / "puente", target_is_directory=True)
    with pytest.raises(OperationRefusedError, match="enlace"):
        guard.mkdir(dest / "puente" / "nuevo")
    assert not (source / "nuevo").exists()


def test_no_opera_sobre_la_raiz(guard, roots):
    _, dest = roots
    with pytest.raises(OperationRefusedError):
        guard.rmdir_own_empty(dest)
    assert dest.is_dir()


# ---------------------------------------------------------------- symlink


def test_enlace_correcto(guard, roots, video):
    _, dest = roots
    guard.mkdir(dest / "Serie" / "Season 01")
    link = dest / "Serie" / "Season 01" / "Serie - S01E01.avi"
    r = guard.symlink(link, video)
    assert r.status is OpStatus.DONE
    assert link.is_symlink()
    assert read_link(link) == str(video)
    assert link.read_bytes() == b"video original"


def test_enlace_repetido_es_idempotente(guard, roots, video):
    _, dest = roots
    link = dest / "x.avi"
    guard.symlink(link, video)
    assert guard.symlink(link, video).status is OpStatus.EXISTS


def test_destino_ocupado_por_otro_fichero(guard, roots, video):
    _, dest = roots
    other = dest / "x.avi"
    other.write_bytes(b"otra cosa")
    with pytest.raises(ConflictError):
        guard.symlink(other, video)
    assert other.read_bytes() == b"otra cosa"
    assert not other.is_symlink()


def test_objetivo_fuera_del_origen(guard, roots, tmp_path):
    _, dest = roots
    outside = tmp_path / "passwd"
    outside.write_text("root:x:0:0")
    with pytest.raises(OperationRefusedError):
        guard.symlink(dest / "x", outside)
    with pytest.raises(OperationRefusedError):
        guard.symlink(dest / "x", Path("/etc/passwd"))
    assert not os.path.lexists(dest / "x")


def test_objetivo_inexistente_o_carpeta(guard, roots, video):
    source, dest = roots
    with pytest.raises(OperationRefusedError):
        guard.symlink(dest / "x", source / "no-existe.mkv")
    with pytest.raises(OperationRefusedError):
        guard.symlink(dest / "x", video.parent)


def test_objetivo_que_es_un_enlace(guard, roots, video, tmp_path):
    source, dest = roots
    secret = tmp_path / "secreto.txt"
    secret.write_text("x")
    trap = source / "trampa.mkv"
    os.symlink(secret, trap)
    with pytest.raises(OperationRefusedError):
        guard.symlink(dest / "x.mkv", trap)


# ---------------------------------------------------------------- copias y NFO


def test_copiar_subtitulo(guard, roots, sub):
    _, dest = roots
    before = snapshot(sub.parent)
    dst = dest / "Serie - S01E01.ca.srt"
    r = guard.copy_small_file(dst, sub)
    assert r.status is OpStatus.DONE
    assert dst.read_bytes() == sub.read_bytes()
    assert r.sha256 == hashlib.sha256(sub.read_bytes()).hexdigest()
    assert not dst.is_symlink()
    assert snapshot(sub.parent) == before
    assert not any(p.name.startswith(".nassort-") for p in dest.iterdir())
    assert guard.copy_small_file(dst, sub).status is OpStatus.EXISTS


def test_copiar_un_video_se_rechaza(guard, roots, video):
    _, dest = roots
    with pytest.raises(OperationRefusedError):
        guard.copy_small_file(dest / "x.avi", video)
    assert list(dest.iterdir()) == []


def test_copiar_por_encima_del_limite(roots, sub):
    source, dest = roots
    g = make_guard(source, dest, small_file_max_bytes=10).arm()
    with pytest.raises(OperationRefusedError, match="máximo"):
        g.copy_small_file(dest / "x.srt", sub)
    assert list(dest.iterdir()) == []


def test_copia_sobre_fichero_distinto(guard, roots, sub):
    _, dest = roots
    dst = dest / "x.srt"
    dst.write_text("editado por otro")
    with pytest.raises(ConflictError):
        guard.copy_small_file(dst, sub)
    assert dst.read_text() == "editado por otro"


def test_write_nfo(guard, roots):
    _, dest = roots
    r = guard.write_nfo(dest / "tvshow.nfo", "<tvshow><title>Bola de Drac Z</title></tvshow>")
    assert r.status is OpStatus.DONE
    assert "Bola de Drac Z" in (dest / "tvshow.nfo").read_text(encoding="utf-8")
    with pytest.raises(OperationRefusedError):
        guard.write_nfo(dest / "x.mkv", "no")


# ---------------------------------------------------------------- deshacer


def test_deshacer_symlink_deja_el_original(guard, roots, video):
    _, dest = roots
    before = video.read_bytes()
    link = dest / "x.avi"
    guard.symlink(link, video)
    assert guard.remove_own_symlink(link, video).status is OpStatus.DONE
    assert not os.path.lexists(link)
    assert video.read_bytes() == before
    assert guard.remove_own_symlink(link, video).status is OpStatus.GONE


def test_deshacer_symlink_que_apunta_a_otro(guard, roots, video, sub):
    _, dest = roots
    link = dest / "x.avi"
    guard.symlink(link, sub)
    with pytest.raises(ConflictError):
        guard.remove_own_symlink(link, video)
    assert link.is_symlink()


def test_deshacer_no_borra_ficheros_reales_como_symlink(guard, roots, video):
    _, dest = roots
    real = dest / "x.avi"
    real.write_bytes(b"real")
    with pytest.raises(ConflictError):
        guard.remove_own_symlink(real, video)
    assert real.read_bytes() == b"real"


def test_fichero_modificado_se_conserva(guard, roots, sub):
    _, dest = roots
    dst = dest / "x.srt"
    r = guard.copy_small_file(dst, sub)
    dst.write_text("editado por Bazarr")
    with pytest.raises(ConflictError, match="cambiado"):
        guard.remove_own_file(dst, r.sha256)
    assert dst.read_text() == "editado por Bazarr"


def test_borrar_fichero_propio(guard, roots, sub):
    _, dest = roots
    dst = dest / "x.srt"
    r = guard.copy_small_file(dst, sub)
    assert guard.remove_own_file(dst, r.sha256).status is OpStatus.DONE
    assert not dst.exists()
    assert sub.exists()


def test_remove_own_file_no_sigue_enlaces(guard, roots, sub):
    _, dest = roots
    link = dest / "x.srt"
    guard.symlink(link, sub)
    digest = hashlib.sha256(sub.read_bytes()).hexdigest()
    with pytest.raises(ConflictError):
        guard.remove_own_file(link, digest)
    assert sub.exists() and link.is_symlink()


def test_rmdir_solo_vacias(guard, roots, video):
    _, dest = roots
    guard.mkdir(dest / "Serie" / "Season 01")
    guard.symlink(dest / "Serie" / "Season 01" / "e.avi", video)
    with pytest.raises(ConflictError):
        guard.rmdir_own_empty(dest / "Serie" / "Season 01")
    guard.remove_own_symlink(dest / "Serie" / "Season 01" / "e.avi", video)
    assert guard.rmdir_own_empty(dest / "Serie" / "Season 01").status is OpStatus.DONE
    assert guard.rmdir_own_empty(dest / "Serie").status is OpStatus.DONE
    assert list(dest.iterdir()) == []
    assert video.exists()


def test_mkdir_idempotente_y_conflicto(guard, roots):
    _, dest = roots
    r = guard.mkdir(dest / "a" / "b")
    assert r.status is OpStatus.DONE
    assert len(r.created) == 2
    assert guard.mkdir(dest / "a" / "b").status is OpStatus.EXISTS
    (dest / "f").write_text("x")
    with pytest.raises(ConflictError):
        guard.mkdir(dest / "f")


# ---------------------------------------------------------------- reorganizar (D-047, D-048)


def _reorg_guard(source, dest, mode=Mode.REORGANIZE):
    return make_guard(source, dest, mode=mode, writable_probe=lambda p: True).arm()


def test_en_modo_write_no_se_toca_el_origen(roots, video):
    source, dest = roots
    g = make_guard(source, dest).arm()
    before = snapshot(source)
    for op, kw in (
        ("mkdir_source", {"path": source / "Nueva"}),
        ("rename_source", {"source": video, "path": source / "otro.avi"}),
        ("rmdir_empty_source", {"path": video.parent}),
    ):
        with pytest.raises(ReorganizeModeError):
            g.execute(op, **kw)
    assert snapshot(source) == before
    # Y en modo write un origen escribible sigue bloqueando aplicar.
    with pytest.raises(SourceWritableError):
        make_guard(source, dest, writable_probe=lambda p: True).arm()


def test_rename_source_mueve_sin_sobrescribir(roots, video, sub):
    source, dest = roots
    g = _reorg_guard(source, dest)
    ino = os.lstat(video).st_ino
    g.mkdir_source(source / "Organizado" / "Serie")
    new = source / "Organizado" / "Serie" / "S01E01.avi"
    res = g.rename_source(video, new, expect_ino=ino)
    assert res.status is OpStatus.DONE and not video.exists()
    assert os.lstat(new).st_ino == ino and new.read_bytes() == b"video original"
    # Repetir no hace nada (ya está en su sitio).
    assert g.rename_source(video, new, expect_ino=ino).status is OpStatus.EXISTS
    # Nunca sobrescribe.
    with pytest.raises(ConflictError):
        g.rename_source(sub, new)
    assert new.read_bytes() == b"video original" and sub.exists()


def test_rename_source_confinado(roots, video, tmp_path):
    source, dest = roots
    g = _reorg_guard(source, dest)
    for bad in (dest / "x.avi", tmp_path / "fuera.avi", source):
        with pytest.raises(OperationRefusedError):
            g.rename_source(video, bad)
    with pytest.raises(OperationRefusedError):
        g.rename_source(video, source / "no-existe" / "x.avi")  # la carpeta debe existir
    with pytest.raises(ConflictError):
        g.rename_source(video, source / "x.avi", expect_ino=-1)  # otro fichero
    assert video.exists()


def test_rename_source_nunca_copia_entre_discos(roots, video, monkeypatch):
    import errno

    from nassort.fsguard import guard as guard_mod

    source, dest = roots
    g = _reorg_guard(source, dest)

    def cross(*_a, **_k):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(guard_mod.os, "rename", cross)
    with pytest.raises(CrossDeviceError):
        g.rename_source(video, source / "x.avi")
    assert video.read_bytes() == b"video original" and not (source / "x.avi").exists()


def test_rmdir_empty_source(roots, video):
    source, dest = roots
    g = _reorg_guard(source, dest)
    with pytest.raises(ConflictError):
        g.rmdir_empty_source(video.parent)  # no está vacía
    with pytest.raises(OperationRefusedError):
        g.rmdir_empty_source(source)  # nunca la raíz
    empty = source / "vacia"
    empty.mkdir()
    assert g.rmdir_empty_source(empty).status is OpStatus.DONE
    assert g.rmdir_empty_source(empty).status is OpStatus.GONE
    with pytest.raises(OperationRefusedError):
        g.mkdir_source(dest / "x")


def test_relink_own_symlink(roots, video, sub):
    source, dest = roots
    g = _reorg_guard(source, dest)
    link = dest / "e.avi"
    g.symlink(link, video)
    moved = source / "movido.avi"
    g.rename_source(video, moved)
    with pytest.raises(ConflictError):
        g.relink_own_symlink(link, sub, moved)  # apunta a otro sitio: se conserva
    assert g.relink_own_symlink(link, video, moved).status is OpStatus.DONE
    assert os.path.normpath(read_link(link)) == os.path.normpath(str(moved))
    assert link.read_bytes() == b"video original"
    assert g.relink_own_symlink(link, video, moved).status is OpStatus.EXISTS
    assert [p.name for p in dest.iterdir()] == ["e.avi"]  # sin temporales
    real = dest / "real.avi"
    real.write_bytes(b"x")
    with pytest.raises(ConflictError):
        g.relink_own_symlink(real, video, moved)

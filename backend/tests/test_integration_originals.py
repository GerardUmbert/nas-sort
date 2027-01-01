"""Plan completo sobre un árbol sintético: los originales quedan idénticos (spec write-safety)."""

from pathlib import Path

from nassort.fsguard import SMALL_FILE_EXTENSIONS, OpStatus
from nassort.fsguard.guard import read_link
from tests.conftest import snapshot

VIDEO = {".mkv", ".avi", ".mp4"}


def test_enlazar_y_copiar_todo_el_arbol(guard, roots, dragon_ball):
    source, dest = roots
    before = snapshot(source)
    files = sorted(p for p in dragon_ball.rglob("*") if p.is_file())
    links = copies = 0
    for f in files:
        rel = f.relative_to(source)
        target = dest / "Series" / rel
        guard.mkdir(target.parent)
        if f.suffix.lower() in VIDEO:
            assert guard.symlink(target, f).status is OpStatus.DONE
            links += 1
        elif f.suffix.lower() in SMALL_FILE_EXTENSIONS:
            assert guard.copy_small_file(target, f).status is OpStatus.DONE
            copies += 1

    assert links == 119 + 153 + 5 + 5 + 10 + 15
    assert copies == 3
    assert snapshot(source) == before

    # Repetir todo no cambia nada (idempotente).
    for f in files:
        target = dest / "Series" / f.relative_to(source)
        if f.suffix.lower() in VIDEO:
            assert guard.symlink(target, f).status is OpStatus.EXISTS
    assert snapshot(source) == before

    # Cada enlace resuelve a su original y su contenido es el del original.
    for link in (dest / "Series").rglob("*.mkv"):
        real = Path(read_link(link))
        assert real.is_relative_to(source)
        assert link.read_bytes() == real.read_bytes()

import pytest

from devtools.synth import (
    UnsafeTargetError,
    expand_name,
    load_inventory,
    load_yaml,
    materialize,
    parse_size,
)
from tests.conftest import TREES


def test_expansion_de_rangos():
    assert expand_name("E{01..03}.mkv") == ["E01.mkv", "E02.mkv", "E03.mkv"]
    assert expand_name("E{1..2,5}") == ["E1", "E2", "E5"]
    assert len(expand_name("Z {001..040,042..120}")) == 119


def test_tamanos():
    assert parse_size("1.2G") == int(1.2 * 1024**3)
    assert parse_size("40K") == 40 * 1024
    assert parse_size(None) == 0


@pytest.mark.parametrize(
    "tree", ["dragon-ball.yaml", "edge-cases.yaml", "flat-movies.yaml", "organized.yaml"]
)
def test_genera_y_verifica(tmp_path, tree):
    files = load_yaml(TREES / tree)
    manifest = materialize(files, tmp_path / "out")
    on_disk = {
        p.relative_to(tmp_path / "out").as_posix()
        for p in (tmp_path / "out").rglob("*")
        if p.is_file()
    }
    assert on_disk == set(manifest)
    contents = {(tmp_path / "out" / rel).read_bytes() for rel in manifest}
    assert len(contents) == len(manifest), "cada fichero debe tener contenido distinto"


def test_dragon_ball_tiene_huecos(tmp_path):
    names = {f.path.name for f in load_yaml(TREES / "dragon-ball.yaml")}
    assert "Bola de Drac Z 041 [HD].mkv" not in names
    assert "Bola de Drac Z 041 [SD].avi" in names


def test_inventario_tsv_inventado(tmp_path):
    tsv = tmp_path / "inventario-ejemplo.tsv"
    tsv.write_text(
        "1288490188\t1700000000.0\t101\t1\t/mnt/user/media/anime catala/DBZ/HD/01.mkv\n"
        "367001600\t1700000000.0\t102\t1\t/mnt/user/media/anime catala/DBZ/SD/01.avi\n"
        "40960\t1700000000.0\t103\t1\t/mnt/user/media/anime catala/DBZ/SD/01.ca.srt\n",
        encoding="utf-8",
    )
    files = load_inventory(tsv)
    assert [f.path.as_posix() for f in files] == ["HD/01.mkv", "SD/01.avi", "SD/01.ca.srt"]
    assert files[0].nominal_size == 1288490188
    materialize(files, tmp_path / "out")
    assert (tmp_path / "out" / "SD" / "01.ca.srt").is_file()


def test_no_genera_en_carpetas_con_contenido(tmp_path):
    (tmp_path / "algo").write_text("x")
    with pytest.raises(UnsafeTargetError):
        materialize([], tmp_path)

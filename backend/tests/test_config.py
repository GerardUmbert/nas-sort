import pytest

from nassort.config import Mode, MultipleWorkersError, Settings, check_single_worker, parse_mode


def test_sin_variable_arranca_en_solo_lectura():
    assert parse_mode(None) == (Mode.READONLY, None)
    assert Settings.from_env({}).mode is Mode.READONLY


def test_write_explicito():
    assert parse_mode("write") == (Mode.WRITE, None)
    assert parse_mode(" WRITE ") == (Mode.WRITE, None)


@pytest.mark.parametrize("raw", ["yes", "rw", "true", "writ", "1"])
def test_valor_desconocido_arranca_en_solo_lectura_con_aviso(raw):
    mode, warning = parse_mode(raw)
    assert mode is Mode.READONLY
    assert warning and "solo lectura" in warning
    assert Settings.from_env({"NASSORT_MODE": raw}).warnings


def test_un_solo_worker():
    check_single_worker({})
    check_single_worker({"WEB_CONCURRENCY": "1"})
    with pytest.raises(MultipleWorkersError):
        check_single_worker({"WEB_CONCURRENCY": "4"})

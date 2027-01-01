"""Comprobación de enlaces programada (D-051): expresiones cron, reloj y API. Solo `tmp_path`."""

from __future__ import annotations

import threading
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from nassort.app import create_app
from nassort.db import Database
from nassort.jobs import Category, JobManager
from nassort.services.cron import CronError, parse
from nassort.services.errors import InvalidInputError
from nassort.services.schedule import ScheduleService
from nassort.services.settings import SettingsService
from tests.test_identify import _config


def T(s: str) -> datetime:
    return datetime.fromisoformat(s)


# ---------------------------------------------------------------- cron


@pytest.mark.parametrize(
    ("expr", "after", "expected"),
    [
        ("0 4 * * 0", "2027-01-01T12:00", "2027-01-03T04:00"),  # 1-1-2027 es viernes
        ("0 4 * * 7", "2027-01-01T12:00", "2027-01-03T04:00"),  # 7 también es domingo
        ("0 4 * * sun", "2027-01-01T12:00", "2027-01-03T04:00"),
        ("30 3 * * *", "2027-01-01T03:30", "2027-01-02T03:30"),  # estrictamente después
        ("30 3 * * *", "2027-01-01T03:29", "2027-01-01T03:30"),
        ("*/15 * * * *", "2027-01-01T10:07", "2027-01-01T10:15"),
        ("0 9-17/4 * * mon-fri", "2027-01-01T14:00", "2027-01-01T17:00"),  # 9, 13 y 17
        ("0 9-17/4 * * mon-fri", "2027-01-01T17:00", "2027-01-04T09:00"),  # lunes
        ("0 0 1,15 * *", "2027-01-02T00:00", "2027-01-15T00:00"),
        ("0 0 29 feb *", "2027-01-01T00:00", "2028-02-29T00:00"),
        ("0 0 13 * 5", "2027-01-02T00:00", "2027-01-08T00:00"),  # día 13 O viernes
        ("@daily", "2027-01-01T00:00", "2027-01-02T00:00"),
        ("@weekly", "2027-01-01T00:00", "2027-01-03T00:00"),
        ("@hourly", "2027-01-01T10:59", "2027-01-01T11:00"),
    ],
)
def test_proxima_hora(expr, after, expected):
    assert parse(expr).next_after(T(after)) == T(expected)


@pytest.mark.parametrize(
    ("expr", "fragment"),
    [
        ("0 4 * *", "5 campos"),
        ("61 4 * * *", "minuto: 61"),
        ("0 24 * * *", "hora: 24"),
        ("0 4 * * 8", "día de la semana: 8"),
        ("0 4 5-1 * *", "al revés"),
        ("0 4 * * x", "no es un número"),
        ("*/0 * * * *", "paso"),
        ("0 0 31 2 *", "ninguna fecha"),
    ],
)
def test_expresion_no_valida(expr, fragment):
    with pytest.raises(CronError, match=fragment):
        parse(expr).next_after(T("2027-01-01T00:00"))


def test_ajuste_valida_y_normaliza(tmp_path):
    db = Database.open(tmp_path)
    try:
        s = SettingsService(db)
        assert s.get("link_check_auto") is False  # apagada por defecto
        s.update({"link_check_cron": "  0   3 * *   1 "})
        assert s.get("link_check_cron") == "0 3 * * 1"
        with pytest.raises(InvalidInputError, match="hora: 25"):
            s.update({"link_check_cron": "0 25 * * *"})
        assert s.get("link_check_cron") == "0 3 * * 1"
    finally:
        db.close()


# ---------------------------------------------------------------- reloj


@pytest.fixture
def env(tmp_path):
    db = Database.open(tmp_path)
    jobs = JobManager(db)
    release = threading.Event()
    calls: list[dict] = []

    def fake_check(ctx):
        calls.append(ctx.params)
        release.wait(10)

    jobs.register("link_check", Category.READ, fake_check)
    settings = SettingsService(db)
    now = {"t": T("2027-01-01T12:00")}
    sched = ScheduleService(settings, jobs, clock=lambda: now["t"])
    yield sched, settings, jobs, now, release, calls
    release.set()
    jobs.shutdown()
    db.close()


def test_apagada_no_lanza_nada(env):
    sched, _settings, _jobs, now, _release, _calls = env
    for t in ("2027-01-03T04:00", "2027-01-10T04:00"):
        now["t"] = T(t)
        assert sched.tick() is None
    st = sched.status()
    assert st["enabled"] is False and st["next_run"] is None and st["last_auto"] is None


def test_lanza_a_su_hora_con_autor_auto(env):
    sched, settings, jobs, now, release, calls = env
    settings.update({"link_check_auto": True, "link_check_cron": "0 4 * * 0"})
    assert sched.tick() is None  # se calcula la primera hora, no se lanza al encender
    assert sched.status()["next_run"] == "2027-01-03T04:00"
    now["t"] = T("2027-01-03T03:59")
    assert sched.tick() is None
    now["t"] = T("2027-01-03T04:00")
    job_id = sched.tick()
    assert job_id is not None
    release.set()
    jobs.wait(job_id)
    job = jobs.get(job_id)
    assert job["author"] == "auto" and job["status"] == "done"
    assert calls == [{"scheduled_for": "2027-01-03T04:00"}]
    st = sched.status()
    assert st["last_auto"]["id"] == job_id
    assert st["next_run"] == "2027-01-10T04:00"
    assert sched.tick() is None  # la misma hora no se repite


def test_no_recupera_horas_perdidas(env):
    sched, settings, _jobs, now, _release, _calls = env
    settings.update({"link_check_auto": True, "link_check_cron": "0 4 * * *"})
    sched.tick()
    now["t"] = T("2027-01-05T10:00")  # el contenedor estuvo apagado varios días
    assert sched.tick() is not None  # una sola comprobación, no una por día perdido
    assert sched.tick() is None
    assert sched.status()["next_run"] == "2027-01-06T04:00"


def test_salta_si_ya_hay_una_en_marcha(env):
    sched, settings, jobs, now, release, _calls = env
    settings.update({"link_check_auto": True, "link_check_cron": "*/5 * * * *"})
    sched.tick()
    running = jobs.submit("link_check", {})  # el usuario la lanzó a mano
    now["t"] = T("2027-01-01T12:05")
    assert sched.tick() is None
    assert sched.status()["last_skipped"] == "2027-01-01T12:05"
    release.set()
    jobs.wait(running)
    now["t"] = T("2027-01-01T12:10")
    assert sched.tick() is not None


def test_cambiar_la_expresion_recalcula(env):
    sched, settings, _jobs, now, _release, _calls = env
    settings.update({"link_check_auto": True, "link_check_cron": "0 4 * * 0"})
    sched.tick()
    settings.update({"link_check_cron": "0 13 * * *"})
    assert sched.tick() is None
    assert sched.status()["next_run"] == "2027-01-01T13:00"
    now["t"] = T("2027-01-01T13:00")
    assert sched.tick() is not None


def test_apagar_y_encender_no_lanza_al_momento(env):
    sched, settings, _jobs, now, _release, _calls = env
    settings.update({"link_check_auto": True, "link_check_cron": "0 4 * * *"})
    sched.tick()
    settings.update({"link_check_auto": False})
    now["t"] = T("2027-01-02T05:00")
    assert sched.tick() is None
    settings.update({"link_check_auto": True})
    assert sched.tick() is None
    assert sched.status()["next_run"] == "2027-01-03T04:00"


def test_vista_previa(env):
    sched, *_ = env
    pv = sched.preview("0 4 * * 0")
    assert pv["upcoming"][:2] == ["2027-01-03T04:00", "2027-01-10T04:00"]
    assert len(pv["upcoming"]) == 5
    with pytest.raises(InvalidInputError, match="5 campos"):
        sched.preview("cada domingo")


# ---------------------------------------------------------------- API


def test_api_programacion(tmp_path):
    app = create_app(_config(tmp_path))
    with TestClient(app) as c:
        st = c.get("/api/links/schedule").json()
        assert st["enabled"] is False and st["cron"] == "0 4 * * 0" and st["next_run"] is None
        r = c.put("/api/links/schedule", json={"enabled": True, "cron": "30 2 * * *"})
        assert r.status_code == 200
        assert r.json()["enabled"] is True and r.json()["next_run"].endswith("02:30")
        r = c.put("/api/links/schedule", json={"cron": "30 2 * *"})
        assert r.status_code == 422 and "5 campos" in r.json()["detail"]
        assert c.get("/api/links/schedule").json()["cron"] == "30 2 * * *"
        pv = c.get("/api/links/schedule/preview", params={"cron": "@weekly"}).json()
        assert len(pv["upcoming"]) == 5
        assert c.get("/api/links/schedule/preview", params={"cron": "x"}).status_code == 422
        settings = c.get("/api/settings").json()
        assert settings["link_check_auto"] is True
        assert settings["link_check_cron"] == "30 2 * * *"

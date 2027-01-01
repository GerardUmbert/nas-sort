import threading

import pytest

from nassort.db import Database
from nassort.jobs import Category, JobManager, JobStatus, UnknownJobKindError


@pytest.fixture
def db(tmp_path):
    d = Database.open(tmp_path / "config")
    yield d
    d.close()


@pytest.fixture
def jobs(db):
    m = JobManager(db)
    yield m
    m.shutdown()


def test_estados_y_progreso(jobs):
    def work(ctx):
        for i in range(5):
            ctx.checkpoint()
            ctx.progress((i + 1) / 5, f"paso {i + 1}")

    jobs.register("demo", Category.READ, work)
    job_id = jobs.submit("demo", author="user")
    jobs.wait(job_id)
    job = jobs.get(job_id)
    assert job["status"] == "done"
    assert job["progress"] == 1
    assert job["author"] == "user"
    assert job["started_at"] and job["finished_at"]


def test_fallo_queda_registrado(jobs):
    jobs.register("falla", Category.READ, lambda ctx: 1 / 0)
    job_id = jobs.submit("falla")
    jobs.wait(job_id)
    job = jobs.get(job_id)
    assert job["status"] == "failed"
    assert "ZeroDivisionError" in job["error"]


def test_tipo_desconocido(jobs):
    with pytest.raises(UnknownJobKindError):
        jobs.submit("no-existe")


def test_solo_un_trabajo_de_escritura_a_la_vez(jobs):
    release = threading.Event()
    running = []

    def write_job(ctx):
        running.append(ctx.job_id)
        release.wait(5)

    jobs.register("aplicar", Category.DISK_WRITE, write_job)
    a = jobs.submit("aplicar")
    b = jobs.submit("aplicar")
    for _ in range(200):
        if running:
            break
        threading.Event().wait(0.01)
    assert running == [a]
    assert jobs.get(b)["status"] == JobStatus.QUEUED
    release.set()
    jobs.wait(a)
    jobs.wait(b)
    assert running == [a, b]
    assert jobs.get(b)["status"] == "done"


def test_cancelar_a_mitad_en_punto_seguro(jobs, db):
    batches_done = []
    third = threading.Event()
    go_on = threading.Event()

    def batches(ctx):
        for i in range(100):
            ctx.checkpoint()
            rows = [(f"lote{i}-{j}", "x") for j in range(50)]  # preparado fuera de la transacción
            db.library.writer.run(
                lambda c, rows=rows: c.executemany("INSERT INTO settings VALUES (?, ?)", rows)
            )
            batches_done.append(i)
            if i == 2:
                third.set()
                go_on.wait(5)

    jobs.register("lotes", Category.READ, batches)
    job_id = jobs.submit("lotes")
    assert third.wait(5)
    assert jobs.cancel(job_id)
    go_on.set()
    jobs.wait(job_id)

    assert jobs.get(job_id)["status"] == "cancelled"
    assert batches_done == [0, 1, 2]
    count = db.library.readers.read(
        lambda c: c.execute("SELECT count(*) FROM settings").fetchone()[0]
    )
    assert count == 3 * 50  # solo lotes completos confirmados
    # El escritor no se quedó con una transacción abierta: sigue aceptando trabajos al momento.
    t0 = threading.Event()
    db.library.writer.run(lambda c: t0.set(), timeout=1)
    assert t0.is_set()
    assert db.library.writer.queue_depth == 0


def test_cancelar_en_cola(jobs):
    release = threading.Event()
    jobs.register("aplicar", Category.DISK_WRITE, lambda ctx: release.wait(5))
    a = jobs.submit("aplicar")
    b = jobs.submit("aplicar")
    assert jobs.cancel(b)
    release.set()
    jobs.wait(a)
    assert jobs.get(b)["status"] == "cancelled"
    assert jobs.get(a)["status"] == "done"


def test_al_arrancar_los_interrumpidos_quedan_fallidos(tmp_path):
    d = Database.open(tmp_path / "config")
    d.library.writer.run(
        lambda c: c.execute(
            "INSERT INTO jobs(kind, status, created_at) VALUES ('scan', 'running', 'antes')"
        )
    )
    d.close()

    d = Database.open(tmp_path / "config")
    m = JobManager(d)
    assert m.recover_interrupted() == 1
    job = m.list()[0]
    assert job["status"] == "failed"
    assert "reinicio" in job["error"]
    d.close()

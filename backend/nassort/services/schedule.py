"""Comprobación de enlaces programada (D-051).

Apagada por defecto. El usuario la enciende y elige la expresión cron en la interfaz. Un hilo
mira el reloj cada 30 s y, cuando toca, lanza el trabajo `link_check` con autor `auto`. Solo lee:
comprobar no repara nada. Si el contenedor estaba apagado a la hora prevista, no se recupera esa
comprobación; se espera a la siguiente. Se usa la hora local del contenedor (`TZ`).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any

from nassort.jobs import JobManager
from nassort.services import Author
from nassort.services.cron import CronError, parse
from nassort.services.errors import InvalidInputError
from nassort.services.settings import SettingsService

log = logging.getLogger(__name__)

KIND = "link_check"
TICK_S = 30.0
PREVIEW = 5


def _fmt(t: datetime | None) -> str | None:
    return t.isoformat(timespec="minutes") if t else None


class ScheduleService:
    def __init__(
        self,
        settings: SettingsService,
        jobs: JobManager,
        *,
        clock: Callable[[], datetime] = datetime.now,
        tick_s: float = TICK_S,
    ) -> None:
        self.settings = settings
        self.jobs = jobs
        self.clock = clock
        self.tick_s = tick_s
        self._lock = threading.Lock()
        self._expr: str | None = None
        self._next: datetime | None = None
        self._skipped: datetime | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ reloj

    def tick(self, now: datetime | None = None) -> int | None:
        """Lanza la comprobación si ya toca. Devuelve el id del trabajo, si lanzó uno."""
        now = now or self.clock()
        enabled = self.settings.get("link_check_auto")
        expr = self.settings.get("link_check_cron")
        with self._lock:
            if not enabled:
                self._expr = self._next = None
                return None
            if expr != self._expr or self._next is None:
                # Encendida o cambiada: se cuenta desde ahora, sin recuperar horas pasadas.
                self._expr = expr
                self._next = parse(expr).next_after(now)
                return None
            if now < self._next:
                return None
            due = self._next
            self._next = parse(expr).next_after(now)
        if self.jobs.is_active(KIND):
            log.info("Comprobación de enlaces de las %s saltada: ya hay una en marcha", _fmt(due))
            with self._lock:
                self._skipped = due
            return None
        log.info("Comprobación de enlaces programada (%s)", _fmt(due))
        return self.jobs.submit(KIND, {"scheduled_for": _fmt(due)}, author=Author.AUTO.value)

    def _loop(self) -> None:
        while not self._stop.wait(self.tick_s):
            try:
                self.tick()
            except Exception:  # un fallo del reloj no debe tumbar el servidor
                log.exception("Fallo en la comprobación programada")

    def start(self) -> None:
        if self._thread is not None:
            return
        try:
            self.tick()  # calcula la primera hora sin esperar al primer intervalo
        except Exception:
            log.exception("Fallo en la comprobación programada")
        self._thread = threading.Thread(target=self._loop, name="link-check-schedule", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)
            self._thread = None

    # ------------------------------------------------------------------ consultar y cambiar

    def status(self) -> dict[str, Any]:
        now = self.clock()
        enabled = bool(self.settings.get("link_check_auto"))
        expr = self.settings.get("link_check_cron")
        with self._lock:
            nxt = self._next if expr == self._expr else None
            skipped = self._skipped
        if enabled and nxt is None:
            nxt = parse(expr).next_after(now)
        last = self.jobs.latest(KIND, Author.AUTO.value)
        fields = ("id", "status", "started_at", "finished_at", "message", "error")
        return {
            "enabled": enabled,
            "cron": expr,
            "timezone": now.astimezone().tzname(),
            "next_run": _fmt(nxt) if enabled else None,
            "last_skipped": _fmt(skipped),
            "last_auto": {k: last[k] for k in fields} if last else None,
        }

    def preview(self, expr: str) -> dict[str, Any]:
        try:
            cron = parse(expr)
            upcoming = cron.upcoming(self.clock(), PREVIEW)
        except CronError as e:
            raise InvalidInputError(str(e)) from e
        return {"cron": cron.text, "upcoming": [_fmt(t) for t in upcoming]}

    def update(self, *, enabled: bool | None = None, cron: str | None = None) -> dict[str, Any]:
        values: dict[str, Any] = {}
        if cron is not None:
            values["link_check_cron"] = cron
        if enabled is not None:
            values["link_check_auto"] = enabled
        if values:
            self.settings.update(values)
        return self.status()

"""Expresiones cron de 5 campos (D-051), sin dependencias.

`minuto hora día-del-mes mes día-de-la-semana`, con `*`, números, rangos `a-b`, pasos `*/n` y
`a-b/n`, listas con comas y nombres en inglés (`jan`, `mon`). El domingo es 0 o 7. Como en cron,
si se restringen el día del mes y el de la semana, basta con que se cumpla uno de los dos.
Atajos: `@hourly`, `@daily`, `@weekly`, `@monthly`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

ALIASES = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
}
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
# (nombre, mínimo, máximo, nombres)
FIELDS = (
    ("minuto", 0, 59, None),
    ("hora", 0, 23, None),
    ("día del mes", 1, 31, None),
    ("mes", 1, 12, MONTHS),
    ("día de la semana", 0, 7, DAYS),
)
SEARCH_DAYS = 366 * 5  # más allá no hay fecha válida (p. ej. 30 de febrero)


class CronError(ValueError):
    """Expresión no válida. El mensaje se enseña al usuario."""


@dataclass(frozen=True)
class Cron:
    text: str
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]  # 0 = domingo
    any_day: bool
    any_weekday: bool

    def _day_ok(self, d: datetime) -> bool:
        dom = d.day in self.days
        dow = (d.isoweekday() % 7) in self.weekdays
        if self.any_day and self.any_weekday:
            return True
        if self.any_day:
            return dow
        if self.any_weekday:
            return dom
        return dom or dow

    def next_after(self, when: datetime) -> datetime:
        """Primer minuto que cumple la expresión estrictamente después de `when`."""
        start = when - timedelta(seconds=when.second, microseconds=when.microsecond)
        start += timedelta(minutes=1)
        day = datetime.combine(start.date(), time(), tzinfo=start.tzinfo)
        hours = sorted(self.hours)
        minutes = sorted(self.minutes)
        for _ in range(SEARCH_DAYS):
            if day.month in self.months and self._day_ok(day):
                for h in hours:
                    for m in minutes:
                        t = day + timedelta(hours=h, minutes=m)
                        if t >= start:
                            return t
            day += timedelta(days=1)
        raise CronError("La expresión no coincide con ninguna fecha")

    def upcoming(self, when: datetime, n: int) -> list[datetime]:
        out: list[datetime] = []
        for _ in range(n):
            when = self.next_after(when)
            out.append(when)
        return out


def _value(text: str, lo: int, hi: int, names: tuple[str, ...] | None, label: str) -> int:
    t = text.strip().lower()
    if names and t[:3] in names and not t.isdigit():
        return names.index(t[:3]) + (1 if names is MONTHS else 0)
    if not t.isdigit():
        raise CronError(f"{label}: «{text}» no es un número")
    v = int(t)
    if not lo <= v <= hi:
        raise CronError(f"{label}: {v} está fuera de {lo}-{hi}")
    return v


def _field(text: str, lo: int, hi: int, names: tuple[str, ...] | None, label: str) -> set[int]:
    out: set[int] = set()
    for part in text.split(","):
        if not part:
            raise CronError(f"{label}: hay una coma de más")
        rng, _, step_text = part.partition("/")
        step = 1
        if step_text:
            if not step_text.isdigit() or int(step_text) == 0:
                raise CronError(f"{label}: el paso «{step_text}» no es válido")
            step = int(step_text)
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            left, _, right = rng.partition("-")
            a = _value(left, lo, hi, names, label)
            b = _value(right, lo, hi, names, label)
            if a > b:
                raise CronError(f"{label}: el rango {a}-{b} está al revés")
        else:
            a = _value(rng, lo, hi, names, label)
            b = hi if step_text else a
        out.update(range(a, b + 1, step))
    return out


def parse(text: str) -> Cron:
    raw = " ".join(str(text).split())
    expr = ALIASES.get(raw.lower(), raw)
    parts = expr.split(" ")
    if len(parts) != 5:
        raise CronError(
            "Hacen falta 5 campos: minuto hora día-del-mes mes día-de-la-semana"
            " (p. ej. «0 4 * * 0»)"
        )
    sets = [
        _field(p, lo, hi, names, label)
        for p, (label, lo, hi, names) in zip(parts, FIELDS, strict=True)
    ]
    weekdays = {0 if d == 7 else d for d in sets[4]}
    return Cron(
        text=raw,
        minutes=frozenset(sets[0]),
        hours=frozenset(sets[1]),
        days=frozenset(sets[2]),
        months=frozenset(sets[3]),
        weekdays=frozenset(weekdays),
        any_day=parts[2].startswith("*"),
        any_weekday=parts[4].startswith("*"),
    )


def cron_text(value: object) -> str:
    """Tipo de ajuste: valida la expresión y la guarda normalizada."""
    return parse(str(value)).text

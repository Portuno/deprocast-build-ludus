"""Rutinas: tareas que un Bot hace solo, con un horario (cron de 5 campos, en su zona horaria).

- Las crea el dueño (panel o MCP) y quedan activas.
- Un Bot puede **proponer** una (`programar_rutina`), pero queda en pausa hasta que el dueño la
  activa: una rutina es una instrucción que se repite, y solo el dueño da instrucciones.
- Cuando toca, la tarea entra a la cola del Bot como un mensaje «rutina» y se trabaja como cualquier
  pedido (con su tope, el kill switch y la gobernanza de siempre).
- Si el servidor estuvo apagado, una rutina vencida corre una vez al volver, no una por cada vez
  que se perdió.

En el servidor las revisa un ciclo interno cada 30 s. En Vercel no hay procesos de fondo: hay que
llamar `GET /rutinas/latido` con un cron externo (ver BOTS.md).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS bot_rutinas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, persona_id TEXT NOT NULL, nombre TEXT NOT NULL,
    cron TEXT NOT NULL, tarea TEXT NOT NULL, activa INTEGER NOT NULL, propuesta_por TEXT,
    creada TEXT NOT NULL, ultima TEXT, proxima TEXT, corridas INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS bot_rutinas_p ON bot_rutinas(persona_id);
"""

MAX_RUTINAS = 20  # por Bot
MIN_INTERVALO = timedelta(minutes=10)  # nada más seguido que cada 10 minutos

ALIAS = {"@cada_hora": "0 * * * *", "@hourly": "0 * * * *", "@diaria": "0 9 * * *", "@daily": "0 9 * * *",
         "@semanal": "0 9 * * 1", "@weekly": "0 9 * * 1", "@mensual": "0 9 1 * *", "@monthly": "0 9 1 * *"}
_RANGOS = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
_NOMBRES = ["minuto", "hora", "día del mes", "mes", "día de la semana"]


class CronError(ValueError):
    pass


class Cron:
    """Cron de 5 campos: minuto hora día-del-mes mes día-de-la-semana (0 y 7 = domingo).

    Acepta *, números, rangos a-b, listas a,b y pasos */n o a-b/n. Como en cron clásico, si se
    restringen día del mes y día de la semana, alcanza con que coincida uno de los dos.
    """

    def __init__(self, expr: str):
        expr = ALIAS.get(str(expr or "").strip().lower(), str(expr or "").strip())
        parts = expr.split()
        if len(parts) != 5:
            raise CronError("el horario va con 5 campos: minuto hora día-del-mes mes día-de-la-semana (p. ej. «0 9 * * 1-5»)")
        self.expr = " ".join(parts)
        self.sets = [self._field(p, lo, hi, n) for p, (lo, hi), n in zip(parts, _RANGOS, _NOMBRES)]
        self.sets[4] = {0 if d == 7 else d for d in self.sets[4]}
        self.dom_any, self.dow_any = parts[2] == "*", parts[4] == "*"

    @staticmethod
    def _field(p: str, lo: int, hi: int, nombre: str) -> set[int]:
        out: set[int] = set()
        for item in p.split(","):
            m = re.fullmatch(r"(\*|\d+(?:-\d+)?)(?:/(\d+))?", item)
            if not m:
                raise CronError(f"no entiendo «{item}» en el {nombre}")
            rng, step = m.group(1), int(m.group(2) or 1)
            if step < 1:
                raise CronError(f"paso inválido en el {nombre}")
            if rng == "*":
                a, b = lo, hi
            elif "-" in rng:
                a, b = map(int, rng.split("-"))
            else:
                a = b = int(rng)
                if m.group(2):
                    b = hi
            if not (lo <= a <= hi and lo <= b <= hi and a <= b):
                raise CronError(f"el {nombre} va de {lo} a {hi}")
            out.update(range(a, b + 1, step))
        return out

    def _day_ok(self, d: datetime) -> bool:
        dom = d.day in self.sets[2]
        dow = (d.isoweekday() % 7) in self.sets[4]
        if self.dom_any or self.dow_any:
            return dom and dow
        return dom or dow

    def next(self, after: datetime) -> datetime:
        """El próximo momento (con zona horaria) estrictamente después de `after`."""
        t = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = t + timedelta(days=366 * 5)
        while t < limit:
            if t.month not in self.sets[3]:
                t = (t.replace(day=1, hour=0, minute=0) + timedelta(days=32)).replace(day=1)
                continue
            if not self._day_ok(t):
                t = t.replace(hour=0, minute=0) + timedelta(days=1)
                continue
            if t.hour not in self.sets[1]:
                t = t.replace(minute=0) + timedelta(hours=1)
                continue
            if t.minute not in self.sets[0]:
                t += timedelta(minutes=1)
                continue
            return t
        raise CronError("ese horario no ocurre nunca")

    def min_gap(self, start: datetime) -> timedelta:
        """El intervalo más corto entre corridas en las próximas 48 h (para rechazar lo demasiado seguido)."""
        a = self.next(start)
        best = timedelta(days=9999)
        for _ in range(60):
            b = self.next(a)
            best = min(best, b - a)
            if b - start > timedelta(hours=48):
                break
            a = b
        return best


def tz_of(name: str) -> ZoneInfo | timezone:
    try:
        return ZoneInfo(name) if name else timezone.utc
    except Exception:
        return timezone.utc


def check(expr: str, tz_name: str = "UTC") -> Cron:
    c = Cron(expr)
    now = datetime.now(tz_of(tz_name))
    if c.min_gap(now) < MIN_INTERVALO:
        raise CronError("demasiado seguido: una rutina corre como mucho cada 10 minutos")
    return c


def describe(expr: str) -> str:
    """Una lectura corta del horario, para el panel."""
    try:
        c = Cron(expr)
    except CronError:
        return expr
    m, h, dom, mon, dow = c.expr.split()
    dias = {"1-5": "de lunes a viernes", "0,6": "los fines de semana", "6,0": "los fines de semana", "*": "todos los días",
            "1": "los lunes", "2": "los martes", "3": "los miércoles", "4": "los jueves", "5": "los viernes",
            "6": "los sábados", "0": "los domingos", "7": "los domingos"}
    if re.fullmatch(r"\d+", m) and re.fullmatch(r"\d+", h) and dom == "*" and mon == "*" and dow in dias:
        return f"{dias[dow]} a las {int(h):02d}:{int(m):02d}"
    if re.fullmatch(r"\d+", m) and h == "*" and dom == "*" and mon == "*" and dow == "*":
        return f"cada hora, a los {int(m)} minutos"
    if re.fullmatch(r"\d+", m) and re.fullmatch(r"\d+", h) and re.fullmatch(r"\d+", dom) and mon == "*" and dow == "*":
        return f"el día {int(dom)} de cada mes a las {int(h):02d}:{int(m):02d}"
    return c.expr


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")

"""Radar de LinkedIn: el Bot lee y sugiere; el clic lo hace su dueño.

LinkedIn prohíbe automatizar invitaciones, «Me gusta» y comentarios (Acuerdo de usuario, 8.2). El radar respeta eso:
el Bot lee tu feed o tus sugerencias en su Computer (`computer.radar`, que solo baja la página), elige unos pocos con
el porqué y una sugerencia (un comentario, una nota de invitación) y te los muestra en una tarjeta. Vos abrís cada uno
en su Computer y hacés el clic. Nada sale de Ludus sin tu mano.

Las URLs de cada sugerencia salen de la página leída (`computer.limpiar_radar`), nunca del modelo: el Bot elige por
número entre los candidatos. Hay topes por día y no se repite lo que ya sugirió en `DIAS_SIN_REPETIR`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .db import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS radar (
    id INTEGER PRIMARY KEY AUTOINCREMENT, persona_id TEXT NOT NULL, tipo TEXT NOT NULL, url TEXT NOT NULL,
    quien TEXT NOT NULL, texto TEXT NOT NULL, por_que TEXT NOT NULL, sugerencia TEXT NOT NULL,
    estado TEXT NOT NULL, creado TEXT NOT NULL, decidido TEXT
);
CREATE INDEX IF NOT EXISTS radar_p ON radar(persona_id, creado);
"""

TIPOS = ("posteos", "personas")
TOPE_DIA = {"posteos": 5, "personas": 5}  # sugerencias por día: lo que una persona hace a mano en un rato
LECTURAS_DIA = 4  # veces por día que mira LinkedIn
DIAS_SIN_REPETIR = 30
ESTADOS = ("sugerido", "hecho", "saltado")


class RadarError(ValueError):
    pass


def install(store: Store) -> None:
    store.conn.executescript(SCHEMA)


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _hoy() -> str:
    return _ahora().date().isoformat()


def sugeridos_hoy(store: Store, pid: str, tipo: str) -> int:
    return store.conn.execute("SELECT COUNT(*) c FROM radar WHERE persona_id=? AND tipo=? AND substr(creado,1,10)=?",
                              (pid, tipo, _hoy())).fetchone()["c"]


def quedan_hoy(store: Store, pid: str, tipo: str) -> int:
    return max(0, TOPE_DIA[tipo] - sugeridos_hoy(store, pid, tipo))


def lecturas_hoy(store: Store, pid: str) -> int:
    return store.conn.execute("SELECT COUNT(*) c FROM audit WHERE actor=? AND action='bot_radar' AND substr(ts,1,10)=?",
                              (pid, _hoy())).fetchone()["c"]


def ya_vistos(store: Store, pid: str) -> set[str]:
    desde = (_ahora() - timedelta(days=DIAS_SIN_REPETIR)).isoformat(timespec="seconds")
    return {r["url"] for r in store.conn.execute("SELECT url FROM radar WHERE persona_id=? AND creado>=?", (pid, desde))}


def guardar(store: Store, pid: str, tipo: str, items: list[dict]) -> list[dict]:
    """items: [{url, quien, texto, por_que, sugerencia}] ya validados contra la lectura."""
    if tipo not in TIPOS:
        raise RadarError("tipo: posteos o personas")
    items = items[:quedan_hoy(store, pid, tipo)]
    ahora = _ahora().isoformat(timespec="seconds")
    ids = []
    for x in items:
        cur = store.conn.execute(
            "INSERT INTO radar(persona_id, tipo, url, quien, texto, por_que, sugerencia, estado, creado) VALUES(?,?,?,?,?,?,?,?,?)",
            (pid, tipo, x["url"], x.get("quien", "")[:120], x.get("texto", "")[:600], x.get("por_que", "")[:400],
             x.get("sugerencia", "")[:1200], "sugerido", ahora))
        ids.append(cur.lastrowid)
    store.conn.commit()
    return [obtener(store, pid, i) for i in ids]


def obtener(store: Store, pid: str, rid: int) -> dict | None:
    r = store.conn.execute("SELECT * FROM radar WHERE id=? AND persona_id=?", (rid, pid)).fetchone()
    return dict(r) if r else None


def marcar(store: Store, pid: str, rid: int, estado: str, actor: str = "operador") -> dict:
    if estado not in ESTADOS[1:]:
        raise RadarError("estado: hecho o saltado")
    if not obtener(store, pid, rid):
        raise KeyError(rid)
    store.conn.execute("UPDATE radar SET estado=?, decidido=? WHERE id=? AND persona_id=?",
                       (estado, _ahora().isoformat(timespec="seconds"), rid, pid))
    store.conn.commit()
    store.audit(actor, "radar_" + estado, str(rid), {"persona": pid})
    return obtener(store, pid, rid)


def listar(store: Store, pid: str, limite: int = 50) -> list[dict]:
    rows = store.conn.execute("SELECT * FROM radar WHERE persona_id=? ORDER BY id DESC LIMIT ?", (pid, limite)).fetchall()
    return [dict(r) for r in rows]


def resumen(store: Store, pid: str) -> dict:
    return {"hoy": {t: sugeridos_hoy(store, pid, t) for t in TIPOS}, "tope": TOPE_DIA,
            "lecturas_hoy": lecturas_hoy(store, pid), "lecturas_tope": LECTURAS_DIA,
            "hechos_semana": store.conn.execute(
                "SELECT COUNT(*) c FROM radar WHERE persona_id=? AND estado='hecho' AND decidido>=?",
                (pid, (_ahora() - timedelta(days=7)).isoformat(timespec="seconds"))).fetchone()["c"]}

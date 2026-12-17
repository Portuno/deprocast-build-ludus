"""Permisos de los Bots: reglas del dueño antes de cada herramienta.

Cada Bot tiene reglas, escritas por su dueño:

- «preguntar»: «Preguntame antes de …». El Bot muestra una tarjeta (permitir una vez, siempre o negar) y espera.
- «permitir»: «Hacelo sin preguntar».
- «bloquear»: «No lo hagas nunca».

Una regla nombra una herramienta (o todas, «*») y, si querés, un texto: «si contiene rm», «si la ruta empieza con
informes/*». El texto se busca en los argumentos de la llamada (sin distinguir mayúsculas; con * y ? funciona como
comodín). Si chocan, gana la más estricta: bloquear > preguntar > permitir. Sin reglas que apliquen, vale lo de
`DEFECTO` (lo que tiene más efecto pregunta).

Las reglas son deterministas a propósito: ningún modelo decide si una regla aplica, así que nada de lo que lea un Bot
puede convencerlo de saltarse una.
"""
from __future__ import annotations

import fnmatch
import json
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS bot_reglas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, persona_id TEXT NOT NULL, tipo TEXT NOT NULL,
    herramienta TEXT NOT NULL, patron TEXT NOT NULL DEFAULT '', texto TEXT NOT NULL DEFAULT '',
    creada TEXT NOT NULL, por TEXT NOT NULL DEFAULT 'operador'
);
CREATE INDEX IF NOT EXISTS bot_reglas_persona ON bot_reglas(persona_id);
"""

TIPOS = ("preguntar", "permitir", "bloquear")
PESO = {"permitir": 0, "preguntar": 1, "bloquear": 2}
MAX_REGLAS = 60

# Sin reglas que apliquen: lo que tiene efecto difícil de deshacer, o fuera de su carpeta, pregunta.
DEFECTO = {
    "shell": "preguntar",
    "borrar_archivo": "preguntar",
    "computer_leer": "preguntar",
    "radar_linkedin": "preguntar",
}

# Qué texto de los argumentos guarda «permitir siempre» (lo justo para no abrir de más).
CLAVE_SIEMPRE = {"shell": "comando", "borrar_archivo": "ruta", "escribir_archivo": "ruta", "computer_leer": "url", "radar_linkedin": "que"}

FRASE = {"preguntar": "Preguntame antes de", "permitir": "Permitido sin preguntar:", "bloquear": "Nunca:"}


class ReglaError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def texto_de(args: dict | None) -> str:
    """Los argumentos como texto plano, para buscar el patrón."""
    if not args:
        return ""
    partes = []
    for k, v in args.items():
        partes.append(f"{k}={v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}")
    return "\n".join(partes)


def coincide(patron: str, args: dict | None) -> bool:
    patron = (patron or "").strip().lower()
    if not patron:
        return True
    valores = [str(v).lower() for v in (args or {}).values() if isinstance(v, (str, int, float))]
    if patron.startswith("="):  # exactamente ese valor (lo que guarda «permitir siempre»)
        return any(v.strip() == patron[1:].strip() for v in valores)
    texto = texto_de(args).lower()
    if any(c in patron for c in "*?["):
        return any(fnmatch.fnmatchcase(v, patron) for v in valores) or fnmatch.fnmatchcase(texto, f"*{patron}*")
    return patron in texto


def describir(r: dict) -> str:
    herr = "cualquier herramienta" if r["herramienta"] == "*" else f"«{r['herramienta']}»"
    p = r.get("patron") or ""
    cond = f" si es exactamente «{p[1:]}»" if p.startswith("=") else f" si contiene «{p}»" if p else ""
    return f"{FRASE[r['tipo']]} {herr}{cond}"


def decidir(reglas: list[dict], herramienta: str, args: dict | None) -> tuple[str, dict | None]:
    """(«permitir» | «preguntar» | «bloquear», la regla que decidió o None si fue el valor por defecto)."""
    aplican = [r for r in reglas if r["herramienta"] in ("*", herramienta) and coincide(r.get("patron", ""), args)]
    if aplican:
        r = max(aplican, key=lambda x: (PESO[x["tipo"]], x["herramienta"] != "*", x["id"]))
        return r["tipo"], r
    return DEFECTO.get(herramienta, "permitir"), None


class Reglas:
    def __init__(self, store) -> None:
        self.store = store
        store.conn.executescript(SCHEMA)

    def _row(self, r) -> dict:
        d = dict(r)
        d["descripcion"] = describir(d)
        return d

    def listar(self, pid: str) -> list[dict]:
        rows = self.store.conn.execute("SELECT * FROM bot_reglas WHERE persona_id=? ORDER BY id", (pid,)).fetchall()
        return [self._row(r) for r in rows]

    def guardar(self, pid: str, tipo: str, herramienta: str, patron: str = "", texto: str = "",
                por: str = "operador", validas: set[str] | None = None) -> dict:
        tipo, herramienta = str(tipo or "").strip(), str(herramienta or "").strip() or "*"
        patron, texto = str(patron or "").strip()[:200], str(texto or "").strip()[:300]
        if tipo not in TIPOS:
            raise ReglaError("el tipo es preguntar, permitir o bloquear")
        if herramienta != "*" and validas is not None and herramienta not in validas:
            raise ReglaError(f"no hay una herramienta «{herramienta}»")
        n = self.store.conn.execute("SELECT COUNT(*) AS n FROM bot_reglas WHERE persona_id=?", (pid,)).fetchone()["n"]
        if n >= MAX_REGLAS:
            raise ReglaError(f"ya hay {MAX_REGLAS} reglas: borrá alguna")
        dup = self.store.conn.execute(
            "SELECT * FROM bot_reglas WHERE persona_id=? AND tipo=? AND herramienta=? AND patron=?",
            (pid, tipo, herramienta, patron)).fetchone()
        if dup:
            return self._row(dup)
        cur = self.store.conn.execute(
            "INSERT INTO bot_reglas(persona_id, tipo, herramienta, patron, texto, creada, por) VALUES(?,?,?,?,?,?,?)",
            (pid, tipo, herramienta, patron, texto, _now(), por))
        self.store.conn.commit()
        r = self._row(self.store.conn.execute("SELECT * FROM bot_reglas WHERE id=?", (cur.lastrowid,)).fetchone())
        self.store.audit(por, "regla_creada", pid, {"regla": r["id"], "descripcion": r["descripcion"], "texto": texto})
        return r

    def borrar(self, pid: str, rid: int, por: str = "operador") -> dict:
        r = self.store.conn.execute("SELECT * FROM bot_reglas WHERE id=? AND persona_id=?", (rid, pid)).fetchone()
        if not r:
            raise ReglaError("esa regla no existe")
        self.store.conn.execute("DELETE FROM bot_reglas WHERE id=?", (rid,))
        self.store.conn.commit()
        self.store.audit(por, "regla_borrada", pid, {"regla": rid, "descripcion": describir(dict(r))})
        return {"borrada": rid}

    def decidir(self, pid: str, herramienta: str, args: dict | None) -> tuple[str, dict | None]:
        return decidir(self.listar(pid), herramienta, args)

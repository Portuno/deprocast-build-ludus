"""Llaves de las redes cargadas desde el panel: cifradas en la base de Ludus y de solo escritura.

La alternativa a una variable `LUDUS_SECRET_<REF>` en el servidor (que sigue ganando si existe). Sirve para
conectar una red sin tocar NaN ni reiniciar: el dueño pega la llave en Puertas → «Conectar», Ludus la cifra
con la misma clave que los tokens de los Bots (`cuentas._fernet`) y nunca la devuelve: ni la API, ni el MCP,
ni la auditoría, ni los errores. Lo único que se puede leer es qué campos tiene y cuándo se cargó.

Escribir y borrar llaves es solo del panel (`mcp.SIN_MCP`): ningún agente toca secretos.
Contraseñas de inicio de sesión no van acá: para eso está el Computer (login a mano, takeover).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from . import cuentas, vault
from .db import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS llaves (
    ref TEXT PRIMARY KEY, cifrado TEXT NOT NULL, campos TEXT NOT NULL, actualizada TEXT NOT NULL
);
"""
REF = re.compile(r"^[a-z0-9_]{1,64}$")
MAX_BYTES = 8192
# Estas no se cargan por acá: la del dueño es la que da la clave para cifrar todo lo demás.
RESERVADAS = {cuentas.OWNER_REF}

_store: Store | None = None


class LlaveError(ValueError):
    pass


def install(store: Store) -> None:
    global _store
    store.conn.executescript(SCHEMA)
    _store = store
    vault.guardadas = leer


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def leer(ref: str) -> dict | None:
    """La llave en claro, solo para `vault.resolve` (drivers). Nunca sale por la API."""
    if _store is None or ref in RESERVADAS:
        return None
    row = _store.conn.execute("SELECT cifrado FROM llaves WHERE ref=?", (ref,)).fetchone()
    f = cuentas._fernet() if row else None
    if not f:
        return None
    try:
        return json.loads(f.decrypt(row["cifrado"].encode()))
    except Exception:  # la clave cambió: hay que volver a cargarla
        return None


def validar(ref: str, datos: dict) -> dict:
    if not REF.match(ref or ""):
        raise LlaveError("el nombre de la credencial va en minúsculas, números y _ (hasta 64)")
    if ref in RESERVADAS:
        raise LlaveError("esa credencial no se carga desde el panel: va como variable del servidor")
    if not isinstance(datos, dict) or not datos:
        raise LlaveError("faltan los datos de la llave")
    limpio = {}
    for k, v in datos.items():
        if not isinstance(k, str) or not re.match(r"^[a-z_]{1,40}$", k):
            raise LlaveError("campo inválido")
        if not isinstance(v, (str, int)) or isinstance(v, bool):
            raise LlaveError(f"«{k}» tiene que ser texto")
        v = str(v).strip()
        if v:
            limpio[k] = v
    if not limpio:
        raise LlaveError("los campos están vacíos")
    if len(json.dumps(limpio)) > MAX_BYTES:
        raise LlaveError("la llave es demasiado grande")
    return limpio


def guardar(ref: str, datos: dict, actor: str = "operador") -> dict:
    datos = validar(ref, datos)
    f = cuentas._fernet()
    if _store is None or not f:
        raise LlaveError("no hay con qué cifrar: definí LUDUS_CLAVE_BOVEDA (24+ caracteres, Sensitive) o conectá tu cuenta de Deprocast")
    _store.conn.execute(
        "INSERT INTO llaves(ref, cifrado, campos, actualizada) VALUES(?,?,?,?) ON CONFLICT(ref) DO UPDATE SET "
        "cifrado=excluded.cifrado, campos=excluded.campos, actualizada=excluded.actualizada",
        (ref, f.encrypt(json.dumps(datos).encode()).decode(), json.dumps(sorted(datos)), _now()))
    _store.conn.commit()
    _store.audit(actor, "llave_guardada", ref, {"campos": sorted(datos)})
    return publica(ref)


def borrar(ref: str, actor: str = "operador") -> bool:
    if _store is None:
        return False
    n = _store.conn.execute("DELETE FROM llaves WHERE ref=?", (ref,)).rowcount
    _store.conn.commit()
    if n:
        _store.audit(actor, "llave_borrada", ref, {})
    return bool(n)


def publica(ref: str) -> dict | None:
    """Lo que se puede mostrar: campos y fecha, nunca valores."""
    if _store is None:
        return None
    row = _store.conn.execute("SELECT ref, campos, actualizada FROM llaves WHERE ref=?", (ref,)).fetchone()
    if not row:
        return None
    return {"ref": row["ref"], "campos": json.loads(row["campos"]), "actualizada": row["actualizada"],
            "legible": leer(ref) is not None, "pisada_por_variable": vault.en_entorno(ref)}


def listar() -> list[dict]:
    if _store is None:
        return []
    return [publica(r["ref"]) for r in _store.conn.execute("SELECT ref FROM llaves ORDER BY ref").fetchall()]

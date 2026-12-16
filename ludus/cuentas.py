"""Cuentas de Deprocast de los Bots, con alta automática.

Cada personaje de Ludus es un Bot que trabaja para el dueño, y cada Bot tiene su propia cuenta de
Deprocast: su memoria, su corpus, su Mastropiero y un tope diario de tokens que se gasta *adentro*
de Deprocast. La cuenta se da de alta sola desde la cuenta del dueño, con una app suya que tiene el
permiso «cuentas» (deprocastweb, `POST /api/apps/cuentas`).

- Credencial del dueño (bóveda): LUDUS_SECRET_DEPROCAST_DUENO = {"base": "https://<servidor>", "token": "dpc_…"}
- Cada alta devuelve un token `dpc_…` de la cuenta del Bot. Se guarda **cifrado** en la base de
  Ludus con LUDUS_CLAVE_BOVEDA (Fernet). Sin esa clave no se dan de alta cuentas: un token en claro
  en la base no es aceptable.
- Una credencial manual (LUDUS_SECRET_<deprocast_ref>) siempre gana sobre la automática.
- Pedir el alta de nuevo no duplica la cuenta: rota el token (el anterior deja de valer).

Ni el token del dueño ni el de los Bots aparecen nunca en respuestas, errores ni auditoría.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from datetime import datetime, timezone

import httpx

from . import vault
from .db import Store
from .models import Persona

OWNER_REF = "deprocast_dueno"
TIMEOUT = 150.0  # el alta prende el Deprocast del Bot: puede tardar
PERMISOS = ["leer", "cargar", "mensaje", "memoria"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS bot_cuentas (
    persona_id TEXT PRIMARY KEY, cuenta_id INTEGER NOT NULL, base TEXT NOT NULL,
    token_cifrado TEXT NOT NULL, permisos TEXT NOT NULL, tope_dia INTEGER,
    creada TEXT NOT NULL, actualizada TEXT NOT NULL
);
"""

_store: Store | None = None


class CuentaError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def install(store: Store) -> None:
    """La base donde viven los tokens cifrados (la llama create_app)."""
    global _store
    store.conn.executescript(SCHEMA)
    _store = store


def _fernet():
    key = os.environ.get("LUDUS_CLAVE_BOVEDA", "")
    if len(key) < 24:
        return None
    from cryptography.fernet import Fernet
    # Acepta cualquier frase larga: la clave de Fernet sale de su SHA-256.
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def _valid_base(base: str) -> bool:
    return base.startswith("https://") or base.startswith("http://127.0.0.1")


def owner_creds() -> dict | None:
    try:
        c = vault.resolve(OWNER_REF)
    except Exception:
        return None
    return c if _valid_base(str(c.get("base", ""))) and c.get("token") else None


def ready() -> dict:
    """Qué falta para el alta automática (sin revelar nada)."""
    return {"dueno": owner_creds() is not None, "clave": _fernet() is not None,
            "env_dueno": f"LUDUS_SECRET_{OWNER_REF.upper()}", "env_clave": "LUDUS_CLAVE_BOVEDA"}


def _row(pid: str) -> dict | None:
    if _store is None:
        return None
    r = _store.conn.execute("SELECT * FROM bot_cuentas WHERE persona_id=?", (pid,)).fetchone()
    return dict(r) if r else None


def stored(pid: str) -> dict | None:
    """La credencial automática del Bot ({"base", "token"}), o None (sin alta, o sin la clave para leerla)."""
    row, f = _row(pid), _fernet()
    if not row or not f:
        return None
    try:
        token = f.decrypt(row["token_cifrado"].encode()).decode()
    except Exception:  # la clave cambió: hay que volver a dar el alta (rota el token)
        return None
    return {"base": row["base"], "token": token}


def public(pid: str) -> dict | None:
    """Lo que se puede mostrar de la cuenta automática (sin token)."""
    row = _row(pid)
    if not row:
        return None
    return {"cuenta_id": row["cuenta_id"], "base": row["base"], "permisos": json.loads(row["permisos"]),
            "tope_dia": row["tope_dia"], "creada": row["creada"], "actualizada": row["actualizada"],
            "legible": stored(pid) is not None}


def ref_for(p: Persona) -> str:
    """La ref única de su cuenta de Bot en Deprocast (minúsculas, números, - y _)."""
    return re.sub(r"[^a-z0-9_-]", "", p.id.lower())[:40] or "bot"


async def provision(store: Store, p: Persona, actor: str = "operador") -> dict:
    """Da de alta (o rota) la cuenta de Deprocast del Bot y guarda su token cifrado."""
    owner, f = owner_creds(), _fernet()
    if not owner:
        raise CuentaError(f"falta la credencial de tu cuenta de Deprocast: LUDUS_SECRET_{OWNER_REF.upper()} "
                          "con una app tuya que tenga el permiso «cuentas»")
    if not f:
        raise CuentaError("falta LUDUS_CLAVE_BOVEDA (24+ caracteres, Sensitive): sin ella los tokens de los Bots "
                          "no se pueden guardar cifrados")
    body = {"ref": ref_for(p), "nombre": p.name, "tope_dia": p.bot.tope_deprocast, "permisos": PERMISOS}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(f"{str(owner['base']).rstrip('/')}/api/apps/cuentas", json=body,
                             headers={"Authorization": f"Bearer {owner['token']}"})
    except httpx.HTTPError as e:
        raise CuentaError(vault.redact(f"Deprocast no contestó: {type(e).__name__}: {str(e)[:160]}")) from None
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or not str(data.get("token", "")).startswith("dpc_"):
        msg = {401: "el token de tu cuenta no es válido", 403: "tu app no tiene el permiso «cuentas»"}.get(r.status_code)
        raise CuentaError(vault.redact(msg or f"Deprocast respondió {r.status_code}: {str(data.get('error', ''))[:200]}"))
    base = str(data.get("base", ""))
    if not _valid_base(base):
        raise CuentaError("Deprocast devolvió una dirección de cuenta que no es https")
    cuenta = data.get("cuenta") or {}
    now = _now()
    store.conn.execute(
        "INSERT INTO bot_cuentas(persona_id, cuenta_id, base, token_cifrado, permisos, tope_dia, creada, actualizada) "
        "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(persona_id) DO UPDATE SET cuenta_id=excluded.cuenta_id, base=excluded.base, "
        "token_cifrado=excluded.token_cifrado, permisos=excluded.permisos, tope_dia=excluded.tope_dia, actualizada=excluded.actualizada",
        (p.id, int(cuenta.get("id") or 0), base, f.encrypt(data["token"].encode()).decode(),
         json.dumps(data.get("permisos") or PERMISOS), cuenta.get("tope_dia"), now, now))
    store.conn.commit()
    store.audit(actor, "cuenta_bot_creada" if data.get("creada") else "cuenta_bot_rotada", p.id,
                {"cuenta_id": cuenta.get("id"), "ref": body["ref"], "tope_dia": cuenta.get("tope_dia")})
    return public(p.id) | {"creada": bool(data.get("creada"))}


async def owner_list() -> list[dict] | None:
    """Las cuentas de Bot vistas desde la cuenta del dueño (estado, tope, gasto). None si no se puede."""
    owner = owner_creds()
    if not owner:
        return None
    try:
        async with httpx.AsyncClient(timeout=8.0) as c:
            r = await c.get(f"{str(owner['base']).rstrip('/')}/api/apps/cuentas",
                            headers={"Authorization": f"Bearer {owner['token']}"})
            r.raise_for_status()
            return list(r.json().get("cuentas") or [])
    except Exception:
        return None

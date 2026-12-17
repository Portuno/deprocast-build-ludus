"""Cuentas de Deprocast de los Bots, con alta automática.

Cada personaje de Ludus es un Bot que trabaja para el dueño, y cada Bot tiene su propia cuenta de
Deprocast: su memoria, su corpus, su Mastropiero y un tope diario de tokens que se gasta *adentro*
de Deprocast. La cuenta se da de alta sola desde la cuenta del dueño, con una app suya que tiene el
permiso «cuentas» (deprocastweb, `POST /api/apps/cuentas`).

- Credencial del dueño (bóveda): LUDUS_SECRET_DEPROCAST_DUENO = {"base": "https://<servidor>", "token": "dpc_…"}
- Cada alta devuelve un token `dpc_…` de la cuenta del Bot. Se guarda **cifrado** (Fernet) en la base
  de Ludus, nunca en claro. La clave es LUDUS_CLAVE_BOVEDA si existe; si no, sale del token del dueño
  (HMAC-SHA256 con una etiqueta propia). Eso no agrega riesgo: quien tiene el token del dueño ya puede
  crear y rotar las cuentas de todos los Bots. Si el token del dueño cambia, los guardados dejan de
  leerse y el Bot vuelve a darse de alta solo (rota su token).
- Una credencial manual (LUDUS_SECRET_<deprocast_ref>) siempre gana sobre la automática.
- Pedir el alta de nuevo no duplica la cuenta: rota el token (el anterior deja de valer).

Ni el token del dueño ni el de los Bots aparecen nunca en respuestas, errores ni auditoría.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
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


_DERIVADA = b"ludus/boveda-bots/v1"


def _clave() -> tuple[bytes, str] | None:
    """Los 32 bytes de la clave y de dónde salen: «propia» (LUDUS_CLAVE_BOVEDA) o «derivada» (token del dueño)."""
    key = os.environ.get("LUDUS_CLAVE_BOVEDA", "")
    if len(key) >= 24:
        # Acepta cualquier frase larga: la clave sale de su SHA-256.
        return hashlib.sha256(key.encode()).digest(), "propia"
    owner = owner_creds()
    if owner and len(str(owner["token"])) >= 24:
        return hmac.new(str(owner["token"]).encode(), _DERIVADA, hashlib.sha256).digest(), "derivada"
    return None


def _fernet():
    k = _clave()
    if not k:
        return None
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(k[0]))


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
    k = _clave()
    return {"dueno": owner_creds() is not None, "clave": k is not None, "clave_fuente": k[1] if k else None,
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
        raise CuentaError("no hay con qué cifrar los tokens de los Bots: el token de tu app de Deprocast es muy corto. "
                          "Definí LUDUS_CLAVE_BOVEDA (24+ caracteres, Sensitive)")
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


async def fijar_tope(store: Store, p: Persona, actor: str = "operador") -> bool:
    """Cambia el tope diario de su cuenta en Deprocast sin rotar el token (POST /api/apps/cuentas/<id>).
    Si no hay cuenta automática o Deprocast no contesta, se audita y sigue: el tope nuevo entra al rotar."""
    row, owner = _row(p.id), owner_creds()
    if not row or not owner or not row["cuenta_id"]:
        return False
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(f"{str(owner['base']).rstrip('/')}/api/apps/cuentas/{int(row['cuenta_id'])}",
                             json={"tope_dia": p.bot.tope_deprocast}, headers={"Authorization": f"Bearer {owner['token']}"})
        ok = r.status_code < 400
        tope = ((r.json() if ok else {}).get("cuenta") or {}).get("tope_dia", p.bot.tope_deprocast)
    except (httpx.HTTPError, ValueError) as e:
        store.audit(actor, "cuenta_bot_tope_error", p.id, {"error": vault.redact(type(e).__name__)})
        return False
    if not ok:
        store.audit(actor, "cuenta_bot_tope_error", p.id, {"status": r.status_code})
        return False
    store.conn.execute("UPDATE bot_cuentas SET tope_dia=?, actualizada=? WHERE persona_id=?", (tope, _now(), p.id))
    store.conn.commit()
    store.audit(actor, "cuenta_bot_tope", p.id, {"cuenta_id": row["cuenta_id"], "tope_dia": tope})
    return True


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

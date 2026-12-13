"""Bóveda de credenciales de los personajes.

Los JSON de personajes sólo guardan referencias (`credential_ref`, `email_ref`). El secreto
se resuelve acá, en este orden:
  1. variable de entorno LUDUS_SECRET_<REF> con un JSON (útil en servidores),
  2. archivo LUDUS_SECRETS_FILE (JSON {ref: {...}}), fuera del repo y con permisos 600.
Siguiente paso natural: un backend para Bitwarden (`bw get item`) o 1Password (`op read`).
"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path


class MissingCredential(KeyError):
    pass


def resolve(ref: str) -> dict:
    if not ref:
        raise MissingCredential("el canal no tiene credential_ref")
    env = os.environ.get(f"LUDUS_SECRET_{ref.upper()}")
    if env:
        return json.loads(env)
    path = os.environ.get("LUDUS_SECRETS_FILE")
    if path and Path(path).exists():
        p = Path(path)
        if p.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise PermissionError(f"{p} es legible por otros usuarios: chmod 600")
        data = json.loads(p.read_text())
        if ref in data:
            return data[ref]
    raise MissingCredential(ref)


_SECRET_RE = re.compile(r"(access_token|app_password|password|token|key)=([^&\s'\"]+)", re.I)


_PATH_SECRETS = [
    (re.compile(r"(/bot)\d+:[\w-]+"), r"\1***"),  # token de bot de Telegram en la ruta
    (re.compile(r"(/api/webhooks/\d+/)[\w-]+"), r"\1***"),  # token de webhook de Discord
    (re.compile(r"\b(dpc_)[\w-]+"), r"\1***"),  # token de app conectada de Deprocast (memoria)
]


def redact(text: str) -> str:
    """Quita valores de credenciales de un texto (p. ej. una URL dentro de un error de httpx)."""
    text = _SECRET_RE.sub(r"\1=***", text)
    for rx, rep in _PATH_SECRETS:
        text = rx.sub(rep, text)
    return text

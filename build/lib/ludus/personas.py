"""Carga de personajes desde la carpeta tenants/ (lo que exporte Deprocast) o por API."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from .db import Store
from .models import Mode, Persona


def sync_dir(store: Store, folder: Path) -> dict:
    loaded, errors = [], {}
    for f in sorted(folder.glob("*.json")):
        try:
            p = Persona.model_validate(json.loads(f.read_text()))
        except (ValidationError, json.JSONDecodeError) as e:
            errors[f.name] = str(e)
            continue
        upsert(store, p, actor=f"archivo:{f.name}")
        loaded.append(p.id)
    return {"loaded": loaded, "errors": errors}


def upsert(store: Store, p: Persona, actor: str) -> None:
    prev = store.get_persona(p.id)
    # El modo no se cambia por sincronización: sólo por /personas/{id}/mode, con su control.
    # Un personaje nuevo siempre entra en SHADOW.
    p = p.model_copy(update={"mode": prev.mode if prev else Mode.SHADOW})
    store.upsert_persona(p)
    store.audit(actor, "persona_synced", p.id, {"nuevo": prev is None})

"""Política de gobernanza: decide dónde se detiene cada borrador.

Es configuración, no ramas de código: el modo efectivo es el más estricto entre
el kill switch, el personaje, el canal y los pisos fijos de abajo.
"""
from __future__ import annotations

from .db import Store
from .models import Channel, ChannelConfig, Mode, Persona, Verdict, strictest

# Canales que nunca pasan a AUTONOMOUS.
CHANNEL_FLOOR: dict[Channel, Mode] = {
    Channel.reddit: Mode.SUPERVISED,
    Channel.forum: Mode.SUPERVISED,
}

SHADOW, REVIEW, PUBLISH = "shadow", "review", "publish"


def effective_mode(store: Store, persona: Persona, channel: Channel, cfg: ChannelConfig) -> Mode:
    if store.killed():
        return Mode.PAUSED
    floor = CHANNEL_FLOOR.get(channel)
    # Un perfil que todavía no declara ser personaje de ficción no publica.
    disclosure_floor = None if cfg.profile_disclosed else Mode.SHADOW
    # Lo que publica el Computer (navegador) siempre lo aprueba una persona.
    computer_floor = Mode.SUPERVISED if cfg.via == "computer" else None
    # La cuenta real del dueño: cada publicación la firma él.
    propia_floor = Mode.SUPERVISED if persona.propia else None
    return strictest(persona.mode, cfg.mode, floor, disclosure_floor, computer_floor, propia_floor)


def decide(mode: Mode, verdict: Verdict, min_score: float) -> str:
    if mode == Mode.SHADOW:
        return SHADOW
    if mode == Mode.SUPERVISED:
        return REVIEW
    if mode == Mode.AUTONOMOUS and verdict.passed and verdict.score >= min_score:
        return PUBLISH
    return REVIEW  # fallo o duda en AUTONOMOUS: se degrada a revisión humana


def agreement(store: Store, persona_id: str) -> tuple[int, float]:
    """Acuerdo entre el veredicto automático y la etiqueta humana sobre borradores revisados."""
    labeled = [d for d in store.list_drafts(persona_id=persona_id, limit=10_000) if d["human_label"]]
    if not labeled:
        return 0, 0.0
    hits = sum(1 for d in labeled if d["verdict"]["passed"] == (d["human_label"] == "approve"))
    return len(labeled), hits / len(labeled)


def can_promote(store: Store, persona_id: str, target: Mode, min_labels: int, min_agreement: float) -> tuple[bool, str]:
    if target != Mode.AUTONOMOUS:
        return True, "ok"
    n, rate = agreement(store, persona_id)
    if n < min_labels:
        return False, f"hacen falta {min_labels} borradores etiquetados por una persona (hay {n})"
    if rate < min_agreement:
        return False, f"acuerdo auditor-humano {rate:.0%} < {min_agreement:.0%}"
    return True, f"acuerdo {rate:.0%} sobre {n}"

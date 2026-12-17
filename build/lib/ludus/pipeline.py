"""Grafo de Ludus: evento → brief → adaptadores → reglas → auditor → puerta de gobernanza → publicación."""
from __future__ import annotations

from typing import Awaitable, Callable

from . import adapters, auditor, governance, memoria, rules, vault
from .config import Settings
from .db import (APPROVED_MANUAL, FAILED, PENDING, PUBLISHED, REJECTED, RETRACTED, SHADOWED,
                 Store, iso, now)
from .drivers import REGISTRY
from .llm import BudgetedLLM, BudgetExceeded
from .models import Channel, Decision, DecisionKind, Event, ManualPublication, Mode, ReplyTarget

Notify = Callable[[dict], Awaitable[None]]


class LudusError(Exception):
    pass


async def run_event(event: Event, store: Store, llm: BudgetedLLM, s: Settings,
                    notify: Notify | None = None) -> list[dict]:
    persona = store.get_persona(event.persona_id)
    if not persona:
        raise LudusError(f"personaje desconocido: {event.persona_id}")
    if store.killed() or persona.mode == Mode.PAUSED:
        store.audit("sistema", "event_skipped", persona.id, {"motivo": "kill switch o personaje en pausa"})
        return []

    targets = event.channels or [ch for ch, c in persona.channels.items() if c.enabled]
    if event.reply_to:  # una respuesta sólo tiene sentido en el canal del contenido original
        targets = [event.reply_to.channel]

    try:
        brief = await adapters.make_brief(persona, event, llm, s.writer_model)
    except BudgetExceeded as e:
        store.audit("sistema", "budget_exceeded", persona.id, {"error": str(e)})
        return []
    brief_id = store.save_brief(persona.id, event.model_dump(mode="json"), brief.model_dump())
    store.audit("sistema", "brief_created", brief_id, {"persona": persona.id, "idea": event.idea})

    # Lo que recuerda (perfil vivo y su corpus en Deprocast). Si no hay cuenta o no contesta, escribe sin memoria.
    memory = await memoria.context(store, persona, event.idea)
    if memory:
        store.audit("sistema", "memoria_usada", brief_id, {"persona": persona.id, "caracteres": len(memory)})

    results = []
    for channel in targets:
        cfg = persona.channels.get(channel)
        if not cfg or not cfg.enabled:
            continue
        mode = governance.effective_mode(store, persona, channel, cfg)
        if mode == Mode.PAUSED:
            continue
        try:
            recent = store.recent_bodies(persona.id, channel.value)
            parts = await adapters.write(persona, channel, cfg, brief, event, recent, llm, s.writer_model,
                                         memory=memory)
            verdict = rules.check(persona, channel, cfg, parts, store, event.reply_to)
            if verdict.passed:
                verdict = await auditor.audit(persona, channel, cfg, brief, parts, llm, s.auditor_model)
        except BudgetExceeded as e:
            store.audit("sistema", "budget_exceeded", persona.id, {"error": str(e)})
            break

        action = governance.decide(mode, verdict, s.autonomous_min_score)
        status = {governance.SHADOW: SHADOWED, governance.REVIEW: PENDING,
                  governance.PUBLISH: PENDING}[action]
        media = None
        if channel == Channel.instagram:
            media = {"image_url": event.media_url} if event.media_url else {"card": True}
        elif event.media_url and channel in (Channel.facebook, Channel.telegram, Channel.discord):
            media = {"image_url": event.media_url}
        did = store.save_draft(
            brief_id=brief_id, persona_id=persona.id, channel=channel.value, mode=mode.value,
            status=status, body=parts, verdict=verdict.model_dump(),
            reply_to=event.reply_to.model_dump(mode="json") if event.reply_to else None,
            ttl_hours=s.review_ttl_hours if action == governance.REVIEW else None,
            media=media,
        )
        store.audit("sistema", f"draft_{action}", did,
                    {"persona": persona.id, "canal": channel.value, "modo": mode.value,
                     "veredicto": verdict.model_dump()})
        if action == governance.PUBLISH:
            await publish_draft(did, store, actor="auditor", public_url=s.public_url)
        elif action == governance.REVIEW and notify:
            await notify(store.get_draft(did))
        results.append(store.get_draft(did))
    return results


def media_for(d: dict, public_url: str) -> dict | None:
    """Resuelve la imagen que va a descargar la red: la que trajo el encargo o la tarjeta generada."""
    m = d.get("media")
    if not m:
        return None
    if m.get("image_url"):
        return {"image_url": m["image_url"]}
    if not public_url:
        raise LudusError("Para publicar la tarjeta en Instagram, Ludus necesita su URL pública: "
                         "definí LUDUS_PUBLIC_URL (en Vercel se toma sola del dominio de producción).")
    return {"image_url": f"{public_url}/media/{d['id']}.jpg"}


async def publish_draft(did: str, store: Store, actor: str, public_url: str = "") -> dict:
    d = store.get_draft(did)
    persona = store.get_persona(d["persona_id"])
    channel = Channel(d["channel"])
    cfg = persona.channels[channel]
    # Re-chequeo justo antes de salir: kill switch, modo actual y reglas duras.
    mode = governance.effective_mode(store, persona, channel, cfg)
    if mode in (Mode.PAUSED, Mode.SHADOW):
        raise LudusError(f"no se publica: el canal está en {mode.value}")
    reply_to = ReplyTarget(**d["reply_to"]) if d["reply_to"] else None
    v = rules.check(persona, channel, cfg, d["body"], store, reply_to)
    if not v.passed:
        raise LudusError(f"no pasa las reglas: {v.violations}")

    driver = None if cfg.via == "computer" else REGISTRY.get(channel)
    if driver is None:
        store.update_draft(did, status=APPROVED_MANUAL, published_at=iso(now()), decided_by=actor)
        store.audit(actor, "ready_manual", did, {"canal": channel.value, "via": cfg.via})
        return store.get_draft(did)
    try:
        ids = await driver.publish(d["body"], vault.resolve(cfg.credential_ref), reply_to,
                                   media=media_for(d, public_url), cfg=cfg)
    except Exception as e:
        store.update_draft(did, status=FAILED, decided_by=actor)
        err = vault.redact(repr(e))
        store.audit(actor, "publish_failed", did, {"error": err})
        raise LudusError(f"falló la publicación: {err}") from e
    store.update_draft(did, status=PUBLISHED, external_ids=ids, published_at=iso(now()), decided_by=actor)
    store.audit(actor, "published", did, {"canal": channel.value, "ids": ids})
    d = store.get_draft(did)
    await memoria.record_publication(store, persona, d, _url_of(ids))
    return d


def _url_of(ids: list) -> str:
    return next((str(i) for i in ids or [] if str(i).startswith("https://")), "")


async def apply_decision(did: str, dec: Decision, store: Store, public_url: str = "") -> dict:
    d = store.get_draft(did)
    if not d:
        raise LudusError("borrador inexistente")
    if d["status"] == SHADOWED:
        # En SHADOW la decisión humana sólo etiqueta: alimenta la métrica de acuerdo.
        label = "reject" if dec.decision == DecisionKind.reject else "approve"
        store.update_draft(did, human_label=label, feedback=dec.feedback)
        store.audit(dec.actor, "shadow_labeled", did, {"label": label})
        await memoria.record_lesson(store, store.get_persona(d["persona_id"]), d, dec.decision.value,
                                    dec.feedback, dec.body if dec.decision == DecisionKind.edit else None)
        return store.get_draft(did)
    if d["status"] != PENDING:
        raise LudusError(f"el borrador está en {d['status']}, no admite decisión")

    if dec.decision == DecisionKind.reject:
        store.update_draft(did, status=REJECTED, decided_by=dec.actor, feedback=dec.feedback,
                           human_label="reject")
        store.audit(dec.actor, "rejected", did, {"feedback": dec.feedback})
        await memoria.record_lesson(store, store.get_persona(d["persona_id"]), d, "reject", dec.feedback)
        return store.get_draft(did)

    if dec.decision == DecisionKind.edit:
        if not dec.body:
            raise LudusError("edit requiere body")
        store.update_draft(did, body=dec.body)
        store.audit(dec.actor, "edited", did, {"body": dec.body})
    store.update_draft(did, human_label="approve")
    store.audit(dec.actor, "approved", did, {})
    # La lección va antes de publicar, con el texto que escribió él (d) y cómo lo dejó su editor.
    await memoria.record_lesson(store, store.get_persona(d["persona_id"]), d, dec.decision.value,
                                dec.feedback, dec.body if dec.decision == DecisionKind.edit else None)
    return await publish_draft(did, store, actor=dec.actor, public_url=public_url)


async def retract(did: str, store: Store, actor: str) -> dict:
    d = store.get_draft(did)
    if not d or d["status"] != PUBLISHED:
        raise LudusError("sólo se retira lo publicado por un driver")
    persona = store.get_persona(d["persona_id"])
    channel = Channel(d["channel"])
    await REGISTRY[channel].retract(d["external_ids"], vault.resolve(persona.channels[channel].credential_ref))
    store.update_draft(did, status=RETRACTED)
    store.audit(actor, "retracted", did, {"ids": d["external_ids"]})
    return store.get_draft(did)


async def mark_published(did: str, pub: ManualPublication, store: Store) -> dict:
    """Cierra un borrador `ready_manual`: ya salió, publicado a mano o por el Computer."""
    d = store.get_draft(did)
    if not d:
        raise LudusError("borrador inexistente")
    if d["status"] != APPROVED_MANUAL:
        raise LudusError(f"solo se marca como publicado un borrador listo para publicar a mano (está en {d['status']})")
    if store.killed():
        raise LudusError("kill switch activo")
    ids = [pub.url] if pub.url else []
    store.update_draft(did, status=PUBLISHED, external_ids=ids, published_at=iso(now()), decided_by=pub.actor)
    store.audit(pub.actor, "published", did, {"canal": d["channel"], "via": pub.via, "url": pub.url,
                                              "evidencia": pub.evidencia, "pasos": pub.pasos})
    d = store.get_draft(did)
    await memoria.record_publication(store, store.get_persona(d["persona_id"]), d, pub.url)
    return d

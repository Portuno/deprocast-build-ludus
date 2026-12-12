"""Registro de conexiones: qué red está conectada, cómo, y qué hace falta para sumarla.

Cada red se suma de a una: se escribe su driver en drivers.py, se marca aquí como "api"
y se agrega su prueba. Hasta entonces sus borradores aprobados quedan en `ready_manual`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import vault
from .drivers import REGISTRY
from .governance import CHANNEL_FLOOR
from .models import Channel, Persona


@dataclass(frozen=True)
class Connector:
    label: str
    status: str  # api (publica sola) | manual (se publica a mano) | planned
    auth: str
    credential_fields: list[str]
    docs: str
    notes: str = ""
    max_chars: int = 0
    next_step: str = ""
    floor: str = field(default="")


CONNECTORS: dict[Channel, Connector] = {
    Channel.bluesky: Connector(
        "Bluesky", "api", "App password de la cuenta (Ajustes → Privacidad y seguridad → App passwords)",
        ["identifier", "app_password"], "https://docs.bsky.app/docs/advanced-guides/posts",
        "Permite cuentas automatizadas. Declararlo en la bio y, si se quiere, con la etiqueta de bot.", 300),
    Channel.x: Connector(
        "X", "api", "Token OAuth 2.0 de usuario con tweet.read, tweet.write y users.read",
        ["access_token"], "https://docs.x.com/x-api/posts/creation-of-a-post",
        "Marcar la cuenta como automatizada (Ajustes → Tu cuenta → Automatización). La API de escritura es de pago.", 280),
    Channel.threads: Connector(
        "Threads", "api", "Token de larga duración de la API de Threads con threads_basic y threads_content_publish",
        ["access_token", "user_id (opcional)"], "https://developers.facebook.com/docs/threads/posts",
        "Requiere una app en Meta for Developers con el caso de uso Threads. Declarar la ficción en la bio.", 500),
    Channel.reddit: Connector(
        "Reddit", "manual", "App registrada (script) con usuario de bot",
        ["client_id", "client_secret", "username", "password"], "https://www.reddit.com/wiki/api",
        "Cada subreddit tiene reglas propias; nunca pasa de SUPERVISED y cada mensaje lleva pie de divulgación.", 10_000,
        "Driver de comentarios por API oficial (OAuth) con User-Agent identificado."),
    Channel.linkedin: Connector(
        "LinkedIn", "manual", "OAuth de LinkedIn con w_member_social",
        ["access_token", "author_urn"], "https://learn.microsoft.com/linkedin/marketing/community-management/shares/posts-api",
        "Los perfiles personales son de personas reales: para un personaje, mejor una página de empresa.", 3000,
        "Driver de posts para una página (Posts API)."),
    Channel.facebook: Connector(
        "Facebook", "manual", "Token de página con pages_manage_posts",
        ["page_id", "page_access_token"], "https://developers.facebook.com/docs/pages-api/posts",
        "Un personaje debe ser una página, no un perfil personal.", 5000, "Driver de Pages API."),
    Channel.instagram: Connector(
        "Instagram", "api",
        "Cuenta profesional (creador o empresa) y app de Meta con «API de Instagram con inicio de sesión de Instagram»: "
        "token de larga duración con instagram_business_basic e instagram_business_content_publish",
        ["access_token", "ig_user_id (opcional)"],
        "https://developers.facebook.com/docs/instagram-platform/content-publishing",
        "Solo imagen por ahora: la del encargo o una tarjeta que genera Ludus. Máximo 100 publicaciones por API "
        "en 24 h. El token dura 60 días. La API no permite borrar: se retira desde la app.", 2200,
        "Reels: render de vídeo 9:16 y media_type=REELS."),
    Channel.tiktok: Connector(
        "TikTok", "planned", "Content Posting API (requiere auditoría de la app)",
        ["access_token"], "https://developers.tiktok.com/doc/content-posting-api-get-started",
        "Sin auditoría, lo publicado queda privado. Etiqueta de contenido IA obligatoria.", 2200,
        "Render de vídeo y alta de la app en TikTok for Developers."),
    Channel.youtube: Connector(
        "YouTube", "planned", "OAuth de Google con youtube.upload",
        ["client_id", "client_secret", "refresh_token"], "https://developers.google.com/youtube/v3/docs/videos/insert",
        "Marcar «contenido alterado o sintético» al subir.", 5000, "Render de vídeo y subida por Data API."),
    Channel.forum: Connector(
        "Foros", "manual", "Cuenta del foro", ["username", "password"], "",
        "La mayoría prohíbe bots: pedir permiso a la administración antes de cada foro.", 10_000,
        "Un driver por foro, solo con permiso escrito."),
}


def describe() -> list[dict]:
    out = []
    for ch, c in CONNECTORS.items():
        d = asdict(c) | {"channel": ch.value, "has_driver": ch in REGISTRY}
        d["floor"] = CHANNEL_FLOOR[ch].value if ch in CHANNEL_FLOOR else ""
        out.append(d)
    return out


def persona_status(p: Persona) -> list[dict]:
    """Estado de cada puerta del personaje: habilitada, declarada, credencial presente."""
    out = []
    for ch, c in CONNECTORS.items():
        cfg = p.channels.get(ch)
        has_cred = False
        if cfg and cfg.credential_ref:
            try:
                vault.resolve(cfg.credential_ref)
                has_cred = True
            except Exception:
                has_cred = False
        out.append({
            "channel": ch.value, "label": c.label, "status": c.status,
            "configured": cfg is not None, "enabled": bool(cfg and cfg.enabled),
            "handle": cfg.handle if cfg else "", "profile_disclosed": bool(cfg and cfg.profile_disclosed),
            "credential_ref": cfg.credential_ref if cfg else "", "credential_present": has_cred,
        })
    return out


async def check(p: Persona, ch: Channel) -> dict:
    cfg = p.channels.get(ch)
    if not cfg:
        return {"ok": False, "error": "el personaje no tiene configurado este canal"}
    driver = REGISTRY.get(ch)
    if not driver:
        return {"ok": False, "error": f"{CONNECTORS[ch].label} todavía no tiene driver: se publica a mano"}
    try:
        creds = vault.resolve(cfg.credential_ref)
    except Exception as e:
        return {"ok": False, "error": f"falta la credencial «{cfg.credential_ref}»: {e}"}
    try:
        return await driver.check(creds)
    except Exception as e:  # nunca devolvemos el secreto, solo el tipo de error
        return {"ok": False, "error": vault.redact(f"{type(e).__name__}: {str(e)[:300]}")}

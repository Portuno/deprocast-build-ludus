"""Registro de conexiones: qué red está conectada, cómo, y qué hace falta para sumarla.

Cada red se suma de a una: se escribe su driver en drivers.py, se marca aquí como "api"
y se agrega su prueba. Hasta entonces sus borradores aprobados quedan en `ready_manual`.
`steps` y `secret_example` alimentan la guía del panel: lo que una persona hace para conectarla.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import computer, rodaje, vault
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
    account: str = ""  # qué cuenta tiene que existir (perfil, página, canal…)
    steps: tuple[str, ...] = ()  # lo que hace una persona para conectarla, en orden
    secret_example: dict = field(default_factory=dict)  # forma del JSON de la variable, sin valores reales


CONNECTORS: dict[Channel, Connector] = {
    Channel.bluesky: Connector(
        "Bluesky", "api", "App password de la cuenta", ["identifier", "app_password"],
        "https://docs.bsky.app/docs/advanced-guides/posts",
        "Permite cuentas automatizadas. Declararlo en la bio y, si se quiere, con la etiqueta de bot.", 300,
        account="Cuenta propia del personaje en bsky.app",
        steps=("Crear la cuenta en bsky.app con el correo del personaje.",
               "Bio: «Personaje de ficción · cuenta automatizada con IA».",
               "Ajustes → Privacidad y seguridad → Contraseñas de app → crear una.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"identifier": "personaje.bsky.social", "app_password": "xxxx-xxxx-xxxx-xxxx"}),
    Channel.x: Connector(
        "X", "api", "Token OAuth 2.0 de usuario con tweet.read, tweet.write y users.read", ["access_token"],
        "https://docs.x.com/x-api/posts/creation-of-a-post",
        "La API de escritura es de pago. El token de usuario OAuth 2.0 caduca a las 2 h si no se renueva: "
        "por ahora conviene generar uno con offline.access y renovarlo a mano.", 280,
        "Renovación automática del token (refresh_token).",
        account="Cuenta del personaje en x.com, marcada como automatizada",
        steps=("Crear la cuenta en x.com con el correo del personaje.",
               "Ajustes → Tu cuenta → Información de la cuenta → Automatización: vincularla a tu cuenta.",
               "En developer.x.com crear proyecto y app; activar OAuth 2.0 (app de tipo «Web App»).",
               "Autorizar la app con la cuenta del personaje (scopes tweet.read tweet.write users.read offline.access).",
               "Cargar el access_token en el servidor y pulsar «Probar»."),
        secret_example={"access_token": "…"}),
    Channel.threads: Connector(
        "Threads", "api", "Token de larga duración de la API de Threads con threads_basic y threads_content_publish",
        ["access_token", "user_id (opcional)"], "https://developers.facebook.com/docs/threads/posts",
        "Comparte app de Meta con Instagram y Facebook. El token dura 60 días.", 500,
        account="Perfil de Threads (va atado a la cuenta de Instagram del personaje)",
        steps=("Tener la cuenta de Instagram del personaje y activar su perfil de Threads.",
               "En developers.facebook.com crear una app con el caso de uso «Acceder a la API de Threads».",
               "Agregar la cuenta del personaje como probador de Threads y aceptar la invitación desde Threads.",
               "Generar el token desde el explorador de la app y canjearlo por uno de larga duración.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"access_token": "THAA…"}),
    Channel.instagram: Connector(
        "Instagram", "api",
        "Cuenta profesional y app de Meta con «API de Instagram con inicio de sesión de Instagram»: "
        "token de larga duración con instagram_business_basic e instagram_business_content_publish",
        ["access_token", "ig_user_id (opcional)"],
        "https://developers.facebook.com/docs/instagram-platform/content-publishing",
        "Solo imagen por ahora: la del encargo o una tarjeta que genera Ludus (necesita LUDUS_PUBLIC_URL). "
        "Máximo 100 publicaciones por API en 24 h. El token dura 60 días. La API no permite borrar.", 2200,
        "Reels: render de vídeo 9:16 y media_type=REELS.",
        account="Cuenta profesional (creador) de Instagram",
        steps=("Crear la cuenta y pasarla a profesional (creador) desde Ajustes → Tipo de cuenta.",
               "Bio: «Personaje de ficción · creado con IA».",
               "En la misma app de Meta, agregar el producto Instagram → «API con inicio de sesión de Instagram».",
               "Agregar la cuenta como probador, aceptar la invitación y generar el token desde la app.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"access_token": "IGAA…"}),
    Channel.facebook: Connector(
        "Facebook", "api", "Token de página con pages_manage_posts y pages_read_engagement",
        ["page_id", "page_access_token"], "https://developers.facebook.com/docs/pages-api/posts",
        "Un personaje es una página, nunca un perfil personal. Con la app en modo desarrollo alcanza para "
        "páginas que administrás vos.", 5000,
        account="Página de Facebook del personaje (creada desde tu perfil)",
        steps=("Desde tu perfil: Páginas → Crear página; categoría «Personaje de ficción».",
               "En la descripción, declarar que es ficción con IA.",
               "En la app de Meta, agregar el caso de uso «Administrar todo en tu página».",
               "Explorador de la Graph API: token de usuario con pages_manage_posts y pages_read_engagement, "
               "pedir /me/accounts y copiar el access_token y el id de la página (con token de usuario "
               "de larga duración, el de página no caduca).",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"page_id": "1234567890", "page_access_token": "EAA…"}),
    Channel.linkedin: Connector(
        "LinkedIn", "api", "OAuth de LinkedIn con w_organization_social (página) o w_member_social (perfil)",
        ["access_token", "author_urn", "api_version (opcional)"],
        "https://learn.microsoft.com/linkedin/marketing/community-management/shares/posts-api",
        "Los perfiles personales son de personas reales: el personaje va como página de empresa. Publicar como "
        "página requiere que LinkedIn apruebe el producto Community Management API. El token dura 60 días.", 3000,
        account="Página de empresa en LinkedIn, administrada por vos",
        steps=("Crear la página de empresa del personaje (con «ficción» en la descripción).",
               "En linkedin.com/developers crear una app asociada a esa página.",
               "Pedir el producto «Community Management API» y esperar la aprobación.",
               "Generar el token con w_organization_social (OAuth 2.0 tools de la app).",
               "author_urn = urn:li:organization:<id de la página>. Cargar en el servidor y «Probar»."),
        secret_example={"access_token": "AQV…", "author_urn": "urn:li:organization:123456"}),
    Channel.reddit: Connector(
        "Reddit", "api", "App «script» de la cuenta del personaje (OAuth, contraseña)",
        ["client_id", "client_secret", "username", "password"], "https://www.reddit.com/dev/api",
        "Nunca pasa de SUPERVISED y cada mensaje lleva pie de divulgación. Reddit revisa a mano el acceso a la API: "
        "puede pedir un formulario antes de dejarte crear la app. Cada subreddit tiene reglas: leerlas antes.", 10_000,
        account="Cuenta de Reddit del personaje",
        steps=("Crear la cuenta; en el perfil, declarar que es un personaje de ficción con IA.",
               "reddit.com/prefs/apps → crear app de tipo «script» (si pide solicitar acceso, completar el formulario).",
               "Poner en `communities` del canal el subreddit donde abre posts (p. ej. r/tusubreddit), con permiso de su moderación.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"client_id": "…", "client_secret": "…", "username": "personaje", "password": "…"}),
    Channel.mastodon: Connector(
        "Mastodon", "api", "Token de una app de la cuenta con write:statuses y read:accounts",
        ["instance", "access_token"], "https://docs.joinmastodon.org/methods/statuses/",
        "El fediverso acepta bots declarados: marcar «Esta es una cuenta automatizada». Elegir una instancia "
        "cuyas reglas permitan bots.", 500,
        account="Cuenta en una instancia que admita bots",
        steps=("Crear la cuenta en una instancia que permita bots (leer sus reglas).",
               "Preferencias → Perfil: marcar «Esta es una cuenta automatizada» y declarar la ficción en la bio.",
               "Preferencias → Desarrollo → Nueva aplicación con write:statuses y read:accounts; copiar el token.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"instance": "https://mastodon.example", "access_token": "…"}),
    Channel.telegram: Connector(
        "Telegram", "api", "Bot de @BotFather, administrador de un canal del personaje",
        ["bot_token", "chat_id"], "https://core.telegram.org/bots/api#sendmessage",
        "Es el canal más sencillo y sin aprobación: un canal público del personaje donde publica su bot. "
        "Distinto del bot de avisos de Ludus (TELEGRAM_BOT_TOKEN).", 4000,
        account="Canal de Telegram del personaje",
        steps=("En Telegram, hablar con @BotFather → /newbot; guardar el token.",
               "Crear un canal (p. ej. @galturn_sombras) con la ficción declarada en la descripción.",
               "Agregar el bot como administrador del canal con permiso para publicar y borrar.",
               "chat_id = @nombre_del_canal. Cargar en el servidor y «Probar»."),
        secret_example={"bot_token": "123456:ABC…", "chat_id": "@canal_del_personaje"}),
    Channel.discord: Connector(
        "Discord", "api", "Webhook de un canal del servidor", ["webhook_url"],
        "https://discord.com/developers/docs/resources/webhook#execute-webhook",
        "Solo en servidores tuyos o con permiso. El webhook no puede mencionar a nadie (Ludus lo bloquea).", 2000,
        account="Canal en un servidor de Discord",
        steps=("En el servidor: Ajustes del canal → Integraciones → Webhooks → Nuevo webhook.",
               "Ponerle el nombre y el retrato del personaje; copiar la URL.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"webhook_url": "https://discord.com/api/webhooks/…/…"}),
    Channel.forum: Connector(
        "Foros (Discourse)", "api", "Clave de API del foro para el usuario del personaje",
        ["base_url", "api_key", "api_username"], "https://docs.discourse.org/#tag/Posts/operation/createTopicPostPM",
        "Solo foros hechos con Discourse y con permiso escrito de la administración, que es quien da la clave. "
        "Foros como Forocoches no tienen API y prohíben bots: quedan fuera. Nunca pasa de SUPERVISED.", 10_000,
        account="Usuario del personaje en un foro Discourse",
        steps=("Pedir permiso por escrito a la administración del foro.",
               "Que te creen o te den una clave de API para el usuario del personaje.",
               "En `communities` del canal, el id numérico de la categoría donde abre temas.",
               "Cargar la variable en el servidor (en NaN, Sensitive) y pulsar «Probar»."),
        secret_example={"base_url": "https://foro.example", "api_key": "…", "api_username": "personaje"}),
    Channel.tiktok: Connector(
        "TikTok", "planned", "Content Posting API (requiere auditoría de la app)",
        ["access_token"], "https://developers.tiktok.com/doc/content-posting-api-get-started",
        "Sin auditoría, lo publicado queda privado. Etiqueta de contenido IA obligatoria.", 2200,
        "Render de vídeo y alta de la app en TikTok for Developers.",
        account="Cuenta de TikTok del personaje",
        steps=("Crear la cuenta y declarar la ficción en la bio (podés ir haciéndolo ya).",
               "Esperar a que Ludus genere vídeo; después, alta de la app en TikTok for Developers."),
        secret_example={"access_token": "…"}),
    Channel.youtube: Connector(
        "YouTube", "planned", "OAuth de Google con youtube.upload",
        ["client_id", "client_secret", "refresh_token"], "https://developers.google.com/youtube/v3/docs/videos/insert",
        "Marcar «contenido alterado o sintético» al subir.", 5000, "Render de vídeo y subida por Data API.",
        account="Canal de YouTube del personaje (cuenta de marca)",
        steps=("Crear el canal como cuenta de marca y declarar la ficción (podés ir haciéndolo ya).",
               "Esperar a que Ludus genere vídeo; después, proyecto en Google Cloud con YouTube Data API."),
        secret_example={"client_id": "…", "client_secret": "…", "refresh_token": "…"}),
}

# Orden de los estados de una puerta, de más lejos a más cerca de publicar.
CELL_STATES = {
    "sin_puerta": "El personaje no tiene esta red en su ficha",
    "apagada": "Configurada pero desactivada",
    "sin_driver": "Ludus todavía no publica en esta red",
    "falta_credencial": "Falta cargar la credencial en el servidor",
    "falta_bio": "Falta confirmar que el perfil declara la ficción",
    "computer_no": "Marcada para el Computer, pero en esta red el Computer no actúa (usar la API o a mano)",
    "por_computer": "La publica el Computer en tu máquina, con tu aprobación en cada envío",
    "lista": "Lista para publicar (según el modo)",
}


def env_var(ref: str) -> str:
    return f"LUDUS_SECRET_{ref.upper()}" if ref else ""


def suggested_ref(p: Persona, ch: Channel) -> str:
    return f"{p.id.split('_')[-1]}_{ch.value}"


def describe() -> list[dict]:
    out = []
    for ch, c in CONNECTORS.items():
        d = asdict(c) | {"channel": ch.value, "has_driver": ch in REGISTRY, "steps": list(c.steps)}
        d["floor"] = CHANNEL_FLOOR[ch].value if ch in CHANNEL_FLOOR else ""
        d["reglas"] = rodaje.guia(ch)  # cómo declararse, límites, lo prohibido y el rodaje de una cuenta nueva
        site = computer.site_for(ch)
        d["computer"] = {"policy": site.policy, "note": site.note, "account": site.account} if site else None
        out.append(d)
    return out


def _cell(p: Persona, ch: Channel) -> dict:
    c = CONNECTORS[ch]
    cfg = p.channels.get(ch)
    ref = cfg.credential_ref if cfg and cfg.credential_ref else suggested_ref(p, ch)
    has_cred = False
    if cfg and cfg.credential_ref:
        try:
            vault.resolve(cfg.credential_ref)
            has_cred = True
        except Exception:
            has_cred = False
    if cfg is None:
        state = "sin_puerta"
    elif not cfg.enabled:
        state = "apagada"
    elif cfg.via == "computer":
        site = computer.site_for(ch)
        ok = bool(site and site.policy in computer.RUNNABLE)
        state = ("por_computer" if cfg.profile_disclosed else "falta_bio") if ok else "computer_no"
    elif ch not in REGISTRY:
        state = "sin_driver"
    elif not has_cred:
        state = "falta_credencial"
    elif not cfg.profile_disclosed:
        state = "falta_bio"
    else:
        state = "lista"
    return {
        "channel": ch.value, "label": c.label, "status": c.status,
        "configured": cfg is not None, "enabled": bool(cfg and cfg.enabled),
        "handle": cfg.handle if cfg else "", "profile_disclosed": bool(cfg and cfg.profile_disclosed),
        "credential_ref": cfg.credential_ref if cfg else "", "credential_present": has_cred,
        "credential_source": ("servidor" if vault.en_entorno(cfg.credential_ref) else "panel") if has_cred else "",
        "env_var": env_var(ref) if not (cfg and cfg.via == "computer") else "", "via": cfg.via if cfg else "api",
        "suggested_ref": suggested_ref(p, ch), "secret_example": c.secret_example,
        "state": state, "state_label": CELL_STATES[state],
    }


def persona_status(p: Persona) -> list[dict]:
    """Estado de cada puerta del personaje: habilitada, declarada, credencial presente."""
    return [_cell(p, ch) for ch in CONNECTORS]


def matrix(personas: list[Persona]) -> dict:
    """Vista central: personajes × redes, con el estado de cada cruce."""
    return {
        "redes": [{"channel": ch.value, "label": c.label, "status": c.status} for ch, c in CONNECTORS.items()],
        "estados": CELL_STATES,
        "personajes": [{"id": p.id, "nombre": p.name, "modo": p.mode.value,
                        "puertas": {x["channel"]: x for x in persona_status(p)}} for p in personas],
    }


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

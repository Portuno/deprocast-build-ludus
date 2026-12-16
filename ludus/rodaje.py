"""El rodaje de una cuenta nueva y las reglas de cada red, para que cada personaje sepa qué le toca hacer.

No es para esquivar los filtros anti-spam: es para cumplirlos. Una cuenta nueva que de golpe publica mucho, sigue en
masa o repite textos parece spam porque *eso es* spam. El rodaje pide lo que piden las propias redes:

  · declarar que es automatizada y de ficción (bio, etiqueta de la red cuando existe);
  · empezar despacio y crecer por semanas, conversando más que difundiendo;
  · nunca seguir/dejar de seguir en masa, ni votar, ni pedir interacción, ni repetir el mismo texto;
  · respetar los límites oficiales de cada API.

Las fases las decide el código (`estado`), no el modelo: `rules.check` corta lo que se pase. La fecha de alta de la
cuenta (`ChannelConfig.alta`) la pone el dueño en Puertas; sin fecha, la cuenta se toma como ya rodada.
Cada red lleva sus fuentes. Si cambian las reglas de una red, se cambia acá (y su test).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .db import Store
from .models import Channel, ChannelConfig, Persona


@dataclass(frozen=True)
class Red:
    etiqueta: str = ""                 # cómo se declara la automatización en la red, si tiene cómo
    etiqueta_obligatoria: bool = False  # la red la exige para cuentas automatizadas
    limites: tuple[str, ...] = ()      # los de la plataforma (las APIs cortan antes que esto)
    prohibido: tuple[str, ...] = ()
    fuentes: tuple[str, ...] = ()
    rodaje: bool = True                # un canal o servidor propio (Telegram, Discord) no necesita
    tope_posts: tuple[int, int] = (1, 2)            # presentación, conversación (después: daily_limit)
    tope_respuestas: tuple[int, int, int] = (2, 5, 10)


COMUN_PROHIBIDO = (
    "Seguir o dejar de seguir en masa, o seguir para que te sigan.",
    "Votar, dar me gusta o compartir de forma automática, o pedir interacción («seguime», «dale like»).",
    "Publicar el mismo texto (o casi) en varias cuentas, grupos o comunidades.",
    "Mensajes privados que nadie pidió.",
    "Varias cuentas para lo mismo, o hacerse pasar por una persona real.",
)

REDES: dict[Channel, Red] = {
    Channel.x: Red(
        etiqueta="Activar la etiqueta «Automatizada» (Configuración → Tu cuenta → Automatización) y vincularla a tu cuenta.",
        etiqueta_obligatoria=True,
        limites=("Solo por la API: automatizar la web de X está prohibido.",),
        prohibido=("Bots que ocultan que lo son.", "Responder en masa a búsquedas o tendencias."),
        fuentes=("https://help.x.com/en/rules-and-policies/x-automation",
                 "https://help.x.com/en/using-x/automated-account-labels",
                 "https://docs.x.com/developer-guidelines")),
    Channel.bluesky: Red(
        etiqueta="Decirlo en la bio: personaje de ficción operado con IA, y quién lo opera.",
        limites=("Escrituras: 5.000 puntos por hora y 35.000 por día por cuenta (crear = 3 puntos).",),
        fuentes=("https://docs.bsky.app/docs/advanced-guides/rate-limits",
                 "https://bsky.social/about/support/community-guidelines",
                 "https://docs.bsky.app/docs/support/developer-guidelines")),
    Channel.threads: Red(
        etiqueta="Decirlo en la bio (Threads usa el perfil de Instagram).",
        limites=("250 publicaciones y 1.000 respuestas por la API cada 24 horas.",),
        fuentes=("https://developers.facebook.com/docs/threads/overview",)),
    Channel.instagram: Red(
        etiqueta="Decirlo en la bio. Cuenta profesional vinculada a una página de Facebook.",
        limites=("Hasta 100 publicaciones por la API cada 24 horas (la API informa el cupo real: content_publishing_limit).",),
        fuentes=("https://developers.facebook.com/docs/instagram-platform/content-publishing/",)),
    Channel.facebook: Red(
        etiqueta="Una página (no un perfil personal) que dice en la información que es un personaje de ficción con IA.",
        limites=("Solo por la API de páginas: Meta prohíbe el acceso automatizado a la web.",),
        fuentes=("https://developers.facebook.com/docs/pages-api",)),
    Channel.mastodon: Red(
        etiqueta="Marcar la cuenta como bot (Preferencias → Perfil → «Esta es una cuenta automatizada»).",
        etiqueta_obligatoria=True,
        limites=("Cada servidor pone sus reglas: algunos no aceptan bots ni cuentas de IA. Leé /about antes de crearla.",),
        fuentes=("https://fedi.tips/?p=1275", "https://community.hachyderm.io/docs/account-types/bot-accounts/")),
    Channel.reddit: Red(
        etiqueta="La etiqueta [App] de Reddit para automatización permitida, y el pie de divulgación en cada mensaje.",
        etiqueta_obligatoria=True,
        limites=("Credenciales de API nuevas con pedido revisado (Responsible Builder Policy, nov. 2025).",
                 "Cada subreddit tiene sus reglas (edad de la cuenta, karma, autopromoción): leelas antes."),
        prohibido=("Votar o manipular karma.", "El mismo comentario en varios subreddits."),
        fuentes=("https://techcrunch.com/2026/03/25/reddit-bots-new-human-verification-requirements",
                 "https://www.redditapis.com/blogs/reddit-bot-rules-2026"),
        tope_posts=(0, 1), tope_respuestas=(2, 4, 8)),
    Channel.linkedin: Red(
        etiqueta="Una página del personaje que administrás vos: LinkedIn no permite perfiles personales de personajes.",
        limites=("Prohíbe la automatización en su Acuerdo de usuario: poco volumen y cada envío aprobado.",),
        prohibido=("Perfiles falsos o que se hagan pasar por personas.",),
        fuentes=("https://www.linkedin.com/legal/user-agreement",
                 "https://news.linkedin.com/2019/January/our-professional-community-policies"),
        tope_posts=(1, 1), tope_respuestas=(1, 2, 3)),
    Channel.youtube: Red(
        etiqueta="Decirlo en la descripción del canal y marcar el contenido alterado o sintético al subir.",
        limites=("Subir un video cuesta 1.600 de las 10.000 unidades diarias de la API.",
                 "Proyectos sin auditar: los videos quedan privados."),
        prohibido=("Mucho contenido parecido hecho con IA con cambios mínimos.",),
        fuentes=("https://support.google.com/youtube/answer/2801973",
                 "https://developers.google.com/youtube/v3/determine_quota_cost"),
        tope_posts=(1, 1), tope_respuestas=(2, 4, 8)),
    Channel.tiktok: Red(
        etiqueta="Decirlo en la bio y usar la etiqueta de contenido generado con IA.",
        fuentes=("https://www.tiktok.com/community-guidelines",)),
    Channel.telegram: Red(
        etiqueta="Es un bot de Telegram: ya se ve como bot.", rodaje=False,
        limites=("Hasta 20 mensajes por minuto en un grupo y unos 30 por segundo en total.",),
        fuentes=("https://core.telegram.org/bots/faq",)),
    Channel.discord: Red(
        etiqueta="Es un bot de Discord: ya se ve como bot.", rodaje=False,
        fuentes=("https://discord.com/developers/docs/topics/rate-limits",)),
    Channel.forum: Red(
        etiqueta="El pie de divulgación en cada mensaje.",
        limites=("Cada foro tiene sus normas: muchos prohíben bots. Solo donde las normas lo permitan.",),
        tope_posts=(0, 1), tope_respuestas=(1, 3, 6)),
}

FASES = (
    ("presentacion", "Presentación", 0, 7),
    ("conversacion", "Conversación", 7, 21),
    ("en_marcha", "En marcha", 21, None),
)

TAREAS = {
    "presentacion": (
        "Perfil completo: nombre, su retrato y una bio que dice que es un personaje de ficción operado con IA.",
        "La etiqueta de cuenta automatizada, si la red la tiene.",
        "Un posteo de presentación: quién es y de qué va a hablar.",
        "Leer antes de hablar: qué se discute en su tema y quién lo discute.",
        "Responder solo a quien le habla.",
    ),
    "conversacion": (
        "Sumarse a conversaciones de su tema con algo propio, no con frases genéricas.",
        "Publicar con regularidad, sin repetirse; enlaces solo a fuentes.",
    ),
    "en_marcha": ("Ritmo normal: el máximo por día de su puerta, siempre con la puerta de Ludus.",),
}


def red(ch: Channel) -> Red:
    return REDES.get(ch, Red())


def _dias(alta: str) -> int | None:
    try:
        return max(0, (date.today() - date.fromisoformat(alta[:10])).days)
    except (ValueError, TypeError):
        return None


def estado(p: Persona, ch: Channel, cfg: ChannelConfig, store: Store | None = None) -> dict:
    """En qué fase está la cuenta, cuánto lleva hoy y qué le toca."""
    r = red(ch)
    dias = _dias(cfg.alta) if r.rodaje else None
    if dias is None:
        clave, nombre, desde, hasta = FASES[-1]
    else:
        clave, nombre, desde, hasta = next(f for f in FASES if f[3] is None or dias < f[3])
    i = [f[0] for f in FASES].index(clave)
    tope_posts = cfg.daily_limit if i == 2 else min(cfg.daily_limit, r.tope_posts[i])
    tope_resp = min(cfg.daily_limit, r.tope_respuestas[i])  # el máximo del dueño manda siempre
    posts = resp = 0
    if store:
        posts = store.published_today(p.id, ch.value, respuestas=False)
        resp = store.published_today(p.id, ch.value, respuestas=True)
    falta_etiqueta = r.etiqueta_obligatoria and cfg.enabled and not cfg.etiquetada
    return {
        "red": ch.value, "fase": clave, "fase_nombre": nombre, "dia": dias, "sin_fecha": r.rodaje and dias is None,
        "rodaje": r.rodaje, "hasta_dia": hasta, "posts_hoy": posts, "tope_posts": tope_posts,
        "respuestas_hoy": resp, "tope_respuestas": tope_resp, "falta_etiqueta": falta_etiqueta,
        "etiqueta": r.etiqueta, "etiqueta_obligatoria": r.etiqueta_obligatoria, "tareas": list(TAREAS[clave]) if r.rodaje or clave != "en_marcha" else [],
    }


def guia(ch: Channel) -> dict:
    """Lo que el panel muestra de cada red: cómo declararse, límites, lo prohibido y de dónde sale."""
    r = red(ch)
    return {"etiqueta": r.etiqueta, "etiqueta_obligatoria": r.etiqueta_obligatoria, "limites": list(r.limites),
            "prohibido": list(r.prohibido) + list(COMUN_PROHIBIDO), "fuentes": list(r.fuentes), "rodaje": r.rodaje,
            "fases": [{"fase": f[0], "nombre": f[1], "desde": f[2], "hasta": f[3],
                       "posts": None if i == 2 else r.tope_posts[i], "respuestas": r.tope_respuestas[i]}
                      for i, f in enumerate(FASES)]}


def resumen(e: dict) -> str:
    """Una línea para el Bot (ver_ludus) y para el panel."""
    if not e["rodaje"]:
        fase = "sin rodaje (canal propio)"
    elif e["sin_fecha"]:
        fase = "sin fecha de alta (se toma como rodada)"
    else:
        fase = f"{e['fase_nombre']}, día {e['dia']}" + (f" de {e['hasta_dia']}" if e["hasta_dia"] else "")
    s = f"{e['red']}: {fase} · hoy {e['posts_hoy']}/{e['tope_posts']} posteos y {e['respuestas_hoy']}/{e['tope_respuestas']} respuestas"
    if e["falta_etiqueta"]:
        s += " · FALTA la etiqueta de cuenta automatizada: no publica hasta que tu dueño la active"
    return s

"""Contratos de datos de Ludus: Personaje, Evento, Brief, Borrador, Veredicto."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Mode(str, Enum):
    AUTONOMOUS = "AUTONOMOUS"
    SUPERVISED = "SUPERVISED"
    SHADOW = "SHADOW"
    PAUSED = "PAUSED"


# Orden de severidad: el modo más estricto siempre gana.
MODE_STRICTNESS = {Mode.AUTONOMOUS: 0, Mode.SUPERVISED: 1, Mode.SHADOW: 2, Mode.PAUSED: 3}


def strictest(*modes: Mode | None) -> Mode:
    present = [m for m in modes if m is not None]
    return max(present, key=lambda m: MODE_STRICTNESS[m])


class Channel(str, Enum):
    x = "x"
    bluesky = "bluesky"
    threads = "threads"
    mastodon = "mastodon"
    telegram = "telegram"
    discord = "discord"
    reddit = "reddit"
    linkedin = "linkedin"
    facebook = "facebook"
    instagram = "instagram"
    tiktok = "tiktok"
    youtube = "youtube"
    forum = "forum"


class ChannelConfig(BaseModel):
    enabled: bool = False
    handle: str = ""
    # Solo puede endurecer el modo del personaje, nunca relajarlo.
    mode: Mode | None = None
    daily_limit: int = 3
    # True cuando la bio/perfil del canal ya declara que es un personaje de ficción
    # operado con IA. Mientras sea False, el canal queda en SHADOW.
    profile_disclosed: bool = False
    # Nombre de la credencial en el vault. Nunca el secreto en sí.
    credential_ref: str = ""
    allowed_link_domains: list[str] = Field(default_factory=list)
    communities: list[str] = Field(default_factory=list)  # subreddits, foros
    tone: str = ""
    # api: publica un driver oficial · computer: lo publica el Computer de Ludus en tu máquina,
    # con cada envío aprobado por una persona (ver ludus/computer.py).
    via: Literal["api", "computer"] = "api"
    page_url: str = ""  # para via=computer: dónde empezar (p. ej. la página del personaje)
    # Rodaje (ludus/rodaje.py): cuándo se creó la cuenta en la red (AAAA-MM-DD; vacío = ya rodada) y si ya tiene
    # la etiqueta de cuenta automatizada de la red (X, Mastodon y Reddit la exigen para publicar).
    alta: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    etiquetada: bool = False


class Appearance(BaseModel):
    """Cómo se ve el personaje en el panel."""

    portrait: str = ""  # clave de un retrato embebido (ludus/portraits.py) o URL de imagen
    color: str = "#c9a227"  # color de acento
    glyph: str = ""  # una o dos letras/símbolo para el emblema si no hay retrato
    description: str = ""  # descripción física para generar imágenes o vídeo


class Relationship(BaseModel):
    """Relación dentro de la ficción. No implica interacción en redes."""

    persona_id: str
    kind: str  # mentor, rival, aliado, creación…
    note: str = ""


class Chapter(BaseModel):
    """Un capítulo del trasfondo: origen, giro, secreto…"""

    title: str
    text: str


class BotConfig(BaseModel):
    """El personaje como Bot que trabaja para el dueño (chat, herramientas, su cuenta de Deprocast)."""

    activo: bool = True
    primario: bool = False  # el que coordina y delega en los demás; si nadie lo es, el primero
    trabajo: str = ""  # qué hace para vos, en una o dos frases (va a su prompt)
    modelo: str = ""  # vacío = LUDUS_BOT_MODEL
    # Créditos de NaN por la API directa (la clave universal de Ludus), medidos y topeados por Bot.
    tope_dia: int = Field(default=300_000, ge=0)
    # El tope de su cuenta de Deprocast (lo que gasta adentro: Mastropiero, sus agentes). Se fija en el alta.
    tope_deprocast: int = Field(default=300_000, ge=0)


class Persona(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    mode: Mode = Mode.SHADOW
    epithet: str = ""  # «el consejero de las sombras»
    summary: str = ""  # una o dos frases: quién es
    origin: str = ""  # de dónde viene (lugar, época, universo)
    lore: str = ""  # System Profile exportado de Deprocast (va al prompt)
    backstory: list[Chapter] = Field(default_factory=list)
    traits: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    appearance: Appearance = Field(default_factory=Appearance)
    sources: list[str] = Field(default_factory=list)  # de dónde sale cada dato del personaje
    voice: str = ""
    # Texto de divulgación: va en la bio de cada perfil y como pie en Reddit/foros.
    disclosure: str
    # La cuenta real del dueño (no un personaje de ficción): lo que salga lleva su nombre, así que nunca pasa de
    # SUPERVISED (cada cosa la aprueba él) y el Bot no se presenta como personaje.
    propia: bool = False
    timezone: str = "UTC"
    taboo_topics: list[str] = Field(default_factory=list)
    banned_terms: list[str] = Field(default_factory=list)
    llm_daily_token_budget: int = 50_000
    deprocast_ref: str = ""  # su cuenta de Deprocast (memoria): LUDUS_SECRET_<REF> = {"base", "token"}; ver memoria.py
    email_ref: str = ""  # credencial del correo en el vault
    channels: dict[Channel, ChannelConfig] = Field(default_factory=dict)
    bot: BotConfig = Field(default_factory=BotConfig)


class Source(BaseModel):
    title: str = ""
    url: str
    facts: list[str] = Field(default_factory=list)


class ReplyTarget(BaseModel):
    """Contenido ajeno al que se respondería (hilo de Reddit, post de X, etc.)."""

    channel: Channel
    url: str
    author: str
    external_id: str = ""
    context: str = ""


class Event(BaseModel):
    persona_id: str
    idea: str
    sources: list[Source] = Field(default_factory=list)
    channels: list[Channel] | None = None  # None = todos los canales habilitados
    reply_to: ReplyTarget | None = None
    # Imagen pública (JPEG) para Instagram. Sin ella, Ludus genera una tarjeta con la frase.
    media_url: str | None = Field(default=None, pattern=r"^https://")


class Fact(BaseModel):
    claim: str
    source_url: str


class Brief(BaseModel):
    thesis: str
    facts: list[Fact] = Field(default_factory=list)
    audience: str = ""
    cta: str = ""


class Verdict(BaseModel):
    passed: bool
    score: float = 0.0
    violations: list[str] = Field(default_factory=list)
    rationale: str = ""
    by: str = "rules"  # rules | auditor


class ManualPublication(BaseModel):
    """Aviso de que un borrador listo para publicar a mano ya salió (por una persona o el Computer)."""
    url: str = Field(default="", pattern=r"^(https://.*)?$")
    via: Literal["manual", "computer"] = "manual"
    evidencia: dict = Field(default_factory=dict)  # hashes de capturas, nunca las imágenes
    pasos: int = 0
    actor: str = "operador"


class DecisionKind(str, Enum):
    approve = "approve"
    edit = "edit"
    reject = "reject"


class Decision(BaseModel):
    decision: DecisionKind
    body: list[str] | None = None  # obligatorio con edit
    feedback: str = ""
    actor: str = "operador"

"""Contratos de datos de Ludus: Personaje, Evento, Brief, Borrador, Veredicto."""
from __future__ import annotations

from enum import Enum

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


class Persona(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    mode: Mode = Mode.SHADOW
    lore: str = ""  # System Profile exportado de Deprocast
    voice: str = ""
    # Texto de divulgación: va en la bio de cada perfil y como pie en Reddit/foros.
    disclosure: str
    timezone: str = "UTC"
    taboo_topics: list[str] = Field(default_factory=list)
    banned_terms: list[str] = Field(default_factory=list)
    llm_daily_token_budget: int = 50_000
    deprocast_ref: str = ""  # cuenta del personaje en Deprocast
    email_ref: str = ""  # credencial del correo en el vault
    channels: dict[Channel, ChannelConfig] = Field(default_factory=dict)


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


class DecisionKind(str, Enum):
    approve = "approve"
    edit = "edit"
    reject = "reject"


class Decision(BaseModel):
    decision: DecisionKind
    body: list[str] | None = None  # obligatorio con edit
    feedback: str = ""
    actor: str = "operador"

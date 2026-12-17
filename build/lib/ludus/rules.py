"""Reglas deterministas: la capa barata que corre antes del auditor LLM, y otra vez al aprobar."""
from __future__ import annotations

import difflib
import re
from urllib.parse import urlparse

from . import rodaje
from .adapters import SPECS, footer
from .db import Store
from .models import Channel, ChannelConfig, Persona, ReplyTarget, Verdict

URL_RE = re.compile(r"https?://[^\s)>\]]+")
GLOBAL_BANNED = ["como persona real", "no soy un bot", "no soy una ia"]


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def check(persona: Persona, channel: Channel, cfg: ChannelConfig, parts: list[str],
          store: Store, reply_to: ReplyTarget | None = None) -> Verdict:
    v: list[str] = []
    spec = SPECS[channel]
    text = "\n".join(parts)

    if not parts:
        v.append("vacio")
    if len(parts) > spec.max_parts:
        v.append(f"demasiadas_partes:{len(parts)}>{spec.max_parts}")
    for i, p in enumerate(parts):
        if len(p) > spec.max_chars:
            v.append(f"parte_{i + 1}_larga:{len(p)}>{spec.max_chars}")

    # Enlaces: sólo dominios permitidos explícitamente en el canal.
    allowed = {d.lower() for d in cfg.allowed_link_domains}
    for url in URL_RE.findall(text):
        host = (urlparse(url).hostname or "").lower()
        if not any(host == d or host.endswith("." + d) for d in allowed):
            v.append(f"enlace_no_permitido:{host}")

    low = _norm(text)
    for term in [*persona.banned_terms, *GLOBAL_BANNED]:
        if _norm(term) and _norm(term) in low:
            v.append(f"termino_prohibido:{term}")
    for topic in persona.taboo_topics:
        if _norm(topic) and _norm(topic) in low:
            v.append(f"tema_vedado:{topic}")

    # Divulgación: en Reddit/foros el pie va en cada mensaje; en el resto, en la bio.
    if spec.footer_disclosure and parts and not parts[-1].endswith(footer(persona)):
        v.append("falta_pie_de_divulgacion")
    # (La divulgación en la bio la impone governance: sin ella el canal queda en SHADOW.)

    for prev in store.recent_bodies(persona.id, channel.value, 30):
        if difflib.SequenceMatcher(None, _norm(prev), low).ratio() > 0.9:
            v.append("duplicado")
            break

    # Topes del día según el rodaje de la cuenta (ludus/rodaje.py): posteos y respuestas por separado.
    rod = rodaje.estado(persona, channel, cfg, store)
    if reply_to:
        if rod["respuestas_hoy"] >= rod["tope_respuestas"]:
            v.append("limite_diario_alcanzado")
    elif rod["posts_hoy"] >= rod["tope_posts"]:
        v.append("limite_diario_alcanzado" if rod["fase"] == "en_marcha" else f"rodaje_{rod['fase']}")
    if rod["falta_etiqueta"]:
        v.append("falta_etiqueta_automatizada")

    # Los personajes de Ludus no se responden ni se amplifican entre sí.
    if reply_to and reply_to.author.lower().lstrip("@") in store.roster_handles(reply_to.channel):
        v.append("interaccion_entre_personajes")

    return Verdict(passed=not v, score=1.0 if not v else 0.0, violations=v, by="rules")

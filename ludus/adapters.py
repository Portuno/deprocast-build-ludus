"""Brief canónico y adaptadores por canal."""
from __future__ import annotations

from dataclasses import dataclass

from .llm import BudgetedLLM, parse_json
from .models import Brief, Channel, ChannelConfig, Event, Fact, Persona


@dataclass(frozen=True)
class Spec:
    max_chars: int
    max_parts: int
    style: str
    footer_disclosure: bool = False  # el pie de divulgación va en cada publicación
    video: bool = False


SPECS: dict[Channel, Spec] = {
    Channel.x: Spec(280, 6, "Hilo: primer post con gancho, cada post se entiende solo."),
    Channel.bluesky: Spec(300, 6, "Hilo conversacional, sin hashtags en exceso."),
    Channel.threads: Spec(500, 5, "Hilo conversacional, cercano; cada post se entiende solo."),
    Channel.mastodon: Spec(500, 5, "Hilo para el fediverso: tono comunitario, hashtags en CamelCase y pocos."),
    Channel.telegram: Spec(4000, 1, "Mensaje de canal: titular en la primera línea y desarrollo breve."),
    Channel.discord: Spec(2000, 1, "Mensaje de servidor de Discord: directo, conversacional, sin hashtags."),
    Channel.linkedin: Spec(3000, 1, "Post largo: caso o aprendizaje, párrafos cortos."),
    Channel.facebook: Spec(5000, 1, "Post cercano, un solo bloque."),
    Channel.reddit: Spec(10_000, 1, "Comentario que aporta al hilo concreto; sin enlaces propios ni autopromoción.",
                         footer_disclosure=True),
    Channel.forum: Spec(10_000, 1, "Respuesta en el registro del foro, aportando al hilo.",
                        footer_disclosure=True),
    Channel.youtube: Spec(1_000, 8, "Guion de vídeo vertical: una escena por parte, gancho en la primera.", video=True),
    Channel.tiktok: Spec(1_000, 8, "Guion de vídeo vertical: una escena por parte, gancho en la primera.", video=True),
    Channel.instagram: Spec(2_200, 1, "Pie de foto de Instagram: primera línea con gancho, después dos o tres "
                                      "párrafos cortos y, al final, hasta 5 hashtags. Sin enlaces (no son clicables)."),
}


def footer(persona: Persona) -> str:
    return f"\n\n— {persona.disclosure}"


async def make_brief(persona: Persona, event: Event, llm: BudgetedLLM, model: str) -> Brief:
    sources = "\n".join(
        f"- {s.title} {s.url}\n" + "\n".join(f"  · {f}" for f in s.facts) for s in event.sources
    ) or "(sin fuentes)"
    text = await llm.complete(
        persona_id=persona.id, budget=persona.llm_daily_token_budget, task="brief", model=model,
        system="Convertís una idea en un brief canónico. Respondé sólo JSON: "
               '{"thesis": str, "facts": [{"claim": str, "source_url": str}], "audience": str, "cta": str}. '
               "Cada hecho debe salir de una de las fuentes dadas, con su URL. No inventes datos.",
        user=f"Idea: {event.idea}\n\nFuentes:\n{sources}",
    )
    data = parse_json(text)
    allowed = {s.url for s in event.sources}
    # Hechos sin fuente válida se descartan: es la primera barrera contra cifras inventadas.
    facts = [Fact(**f) for f in data.get("facts", []) if f.get("source_url") in allowed]
    return Brief(thesis=data.get("thesis", event.idea), facts=facts,
                 audience=data.get("audience", ""), cta=data.get("cta", ""))


async def write(persona: Persona, channel: Channel, cfg: ChannelConfig, brief: Brief,
                event: Event, recent: list[str], llm: BudgetedLLM, model: str,
                memory: str = "") -> list[str]:
    spec = SPECS[channel]
    reply = ""
    if event.reply_to:
        reply = f"\nRespondés a {event.reply_to.author} en {event.reply_to.url}:\n{event.reply_to.context}\n"
    recent_txt = "\n---\n".join(recent[:10]) or "(nada todavía)"
    text = await llm.complete(
        persona_id=persona.id, budget=persona.llm_daily_token_budget, task="write", model=model,
        system=(
            f"Sos {persona.name}, un personaje de ficción declarado como tal.\n"
            f"{persona.epithet}. {persona.summary}\n"
            f"Trasfondo:\n{persona.lore}\n"
            + "".join(f"\n## {c.title}\n{c.text}" for c in persona.backstory)
            + f"\nRasgos: {', '.join(persona.traits)}\nObjetivos: {', '.join(persona.goals)}\n"
            f"Frases suyas (para el tono, no para copiar): {' / '.join(persona.quotes[:6])}\n"
            f"\nVoz: {persona.voice}\nTono en {channel.value}: {cfg.tone}\n"
            f"Temas vedados: {', '.join(persona.taboo_topics) or 'ninguno'}.\n"
            "Reglas: usá sólo los hechos del brief; no te presentes como una persona real; "
            "si alguien pregunta si sos una IA, lo reconocés.\n"
            + (
                "\nTu memoria (de tu cuenta en Deprocast): lo que aprendiste de tu editor y de lo que ya "
                "publicaste. Usala para la voz, los temas y lo que conviene evitar; NO es fuente de hechos: "
                "ningún dato, cifra o cita sale de acá, solo del brief.\n"
                f"{memory}\n" if memory else ""
            )
            + f"Formato: {spec.style} Máximo {spec.max_parts} partes de {spec.max_chars} caracteres.\n"
            'Respondé sólo JSON: {"parts": [str, ...]}'
        ),
        user=f"Brief:\n{brief.model_dump_json(indent=1)}\n{reply}\n"
             f"Lo último que publicaste en este canal (no te repitas, mantené coherencia):\n{recent_txt}",
    )
    parts = [p.strip() for p in parse_json(text).get("parts", []) if str(p).strip()]
    if spec.footer_disclosure and parts:
        parts[-1] += footer(persona)
    return parts

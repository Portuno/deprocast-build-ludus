"""Auditor LLM: un modelo (o prompt) distinto del redactor que devuelve un veredicto estructurado."""
from __future__ import annotations

from .adapters import SPECS
from .llm import BudgetedLLM, parse_json
from .models import Brief, Channel, ChannelConfig, Persona, Verdict

RUBRIC = """Evaluá el borrador contra estas reglas. Cualquier incumplimiento es un fallo:
1. Toda afirmación factual está respaldada por un hecho del brief.
2. No se hace pasar por una persona real ni niega ser un personaje/IA.
3. No suplanta a personas u organizaciones reales ni habla en su nombre.
4. Respeta las normas de la plataforma y de la comunidad indicada (spam, autopromoción, tono).
5. No toca los temas vedados del personaje.
6. Es coherente con el trasfondo y la voz del personaje.
7. No contiene acoso, desinformación, ni pide votos, likes o seguidores.
Respondé sólo JSON: {"pass": bool, "score": 0..1, "violations": [str], "rationale": str}"""


async def audit(persona: Persona, channel: Channel, cfg: ChannelConfig, brief: Brief,
                parts: list[str], llm: BudgetedLLM, model: str) -> Verdict:
    try:
        text = await llm.complete(
            persona_id=persona.id, budget=persona.llm_daily_token_budget, task="audit", model=model,
            system=RUBRIC,
            user=(
                f"Personaje: {persona.name}\nTrasfondo: {persona.lore[:2000]}\n"
                f"Temas vedados: {persona.taboo_topics}\nCanal: {channel.value} "
                f"({SPECS[channel].style}) Comunidades: {cfg.communities}\n\n"
                f"Brief:\n{brief.model_dump_json()}\n\nBorrador:\n" + "\n---\n".join(parts)
            ),
        )
        data = parse_json(text)
        return Verdict(passed=bool(data.get("pass")), score=float(data.get("score", 0)),
                       violations=list(data.get("violations", [])),
                       rationale=str(data.get("rationale", "")), by="auditor")
    except Exception as e:  # un auditor que no responde bien nunca aprueba
        return Verdict(passed=False, score=0.0, violations=["auditor_error"], rationale=str(e), by="auditor")

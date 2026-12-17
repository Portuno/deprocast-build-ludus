"""Cliente LLM con presupuesto diario de tokens por personaje.

`OpenAICompatibleLLM` habla con cualquier endpoint /v1/chat/completions. Hay que confirmar
que NaN Builders exponga uno; si usa otro formato, sólo cambia esta clase.
`FakeLLM` es determinista: sirve para tests y para probar SHADOW sin gastar tokens.
"""
from __future__ import annotations

import json
import re
from typing import Protocol

import httpx

from .db import Store


class BudgetExceeded(RuntimeError):
    pass


class LLM(Protocol):
    async def complete(self, *, task: str, model: str, system: str, user: str) -> tuple[str, int]:
        """Devuelve (texto, tokens_consumidos). `task` es brief | write | audit."""
        ...


class OpenAICompatibleLLM:
    def __init__(self, base_url: str, api_key: str, timeout: float = 60):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    async def complete(self, *, task: str, model: str, system: str, user: str) -> tuple[str, int]:
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await c.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": model,
                    "messages": [{"role": "system", "content": system},
                                 {"role": "user", "content": user}],
                    "temperature": 0.2 if task == "audit" else 0.8,
                },
            )
            r.raise_for_status()
            data = r.json()
        text = data["choices"][0]["message"]["content"]
        tokens = int(data.get("usage", {}).get("total_tokens", len(system + user + text) // 4))
        return text, tokens


class FakeLLM:
    """Respuestas fijas por tarea. Se puede forzar el veredicto del auditor."""

    def __init__(self, audit_pass: bool = True, audit_score: float = 0.95, write_text: str | None = None):
        self.audit_pass = audit_pass
        self.audit_score = audit_score
        self.write_text = write_text

    async def complete(self, *, task: str, model: str, system: str, user: str) -> tuple[str, int]:
        if task == "brief":
            urls = re.findall(r"https?://\S+", user)
            facts = [{"claim": "Dato de ejemplo", "source_url": urls[0]}] if urls else []
            idea = re.search(r"Idea: (.*)", user)
            out = {"thesis": idea.group(1).strip() if idea else "Tesis de prueba",
                   "facts": facts, "audience": "general", "cta": ""}
        elif task == "write":
            m = re.search(r'"thesis": ("(?:[^"\\]|\\.)*")', user)
            thesis = json.loads(m.group(1)) if m else "Idea"
            text = self.write_text or f"{thesis} (borrador de demostración: LLM simulado)"
            out = {"parts": [text[:250]]}
        else:
            out = {"pass": self.audit_pass, "score": self.audit_score,
                   "violations": [] if self.audit_pass else ["regla_de_prueba"],
                   "rationale": "veredicto simulado"}
        return json.dumps(out), 50


class BudgetedLLM:
    """Envuelve un LLM y descuenta tokens del presupuesto diario del personaje."""

    def __init__(self, inner: LLM, store: Store):
        self.inner = inner
        self.store = store

    async def complete(self, *, persona_id: str, budget: int, task: str, model: str,
                       system: str, user: str) -> str:
        if self.store.tokens_today(persona_id) >= budget:
            raise BudgetExceeded(f"{persona_id} agotó su presupuesto diario de tokens ({budget})")
        text, tokens = await self.inner.complete(task=task, model=model, system=system, user=user)
        self.store.add_tokens(persona_id, tokens)
        return text


def parse_json(text: str) -> dict:
    """Extrae el primer objeto JSON de una respuesta (tolera ```json ... ```)."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("la respuesta no contiene JSON")
    return json.loads(m.group(0))

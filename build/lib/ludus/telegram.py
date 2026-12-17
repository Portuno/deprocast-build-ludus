"""Tarjetas de revisión en Telegram con botones Aprobar / Rechazar."""
from __future__ import annotations

import httpx

from .config import Settings


def card_text(d: dict) -> str:
    v = d["verdict"]
    body = "\n---\n".join(d["body"])
    flags = ", ".join(v["violations"]) or "sin observaciones"
    return (f"🏛 Ludus · {d['persona_id']} · {d['channel']} · {d['mode']}\n"
            f"Veredicto ({v['by']}): {'OK' if v['passed'] else 'FALLA'} {v['score']:.2f} — {flags}\n\n"
            f"{body[:3500]}")


def make_notifier(s: Settings):
    if not (s.telegram_token and s.telegram_chat_id):
        return None

    async def notify(d: dict) -> None:
        kb = {"inline_keyboard": [[
            {"text": "✅ Aprobar", "callback_data": f"ludus:{d['id']}:approve"},
            {"text": "❌ Rechazar", "callback_data": f"ludus:{d['id']}:reject"},
        ]]}
        async with httpx.AsyncClient(timeout=15) as c:
            await c.post(f"https://api.telegram.org/bot{s.telegram_token}/sendMessage",
                         json={"chat_id": s.telegram_chat_id, "text": card_text(d), "reply_markup": kb})

    return notify


def parse_callback(update: dict, s: Settings) -> tuple[str, str, str] | None:
    """Devuelve (draft_id, decision, actor) si el callback viene del chat autorizado."""
    cq = update.get("callback_query")
    if not cq:
        return None
    chat_id = str(cq.get("message", {}).get("chat", {}).get("id", ""))
    if chat_id != str(s.telegram_chat_id):
        return None
    parts = (cq.get("data") or "").split(":")
    if len(parts) != 3 or parts[0] != "ludus" or parts[2] not in ("approve", "reject"):
        return None
    actor = "telegram:" + str(cq.get("from", {}).get("username") or cq.get("from", {}).get("id"))
    return parts[1], parts[2], actor

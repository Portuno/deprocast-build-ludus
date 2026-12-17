"""Configuración por variables de entorno (se leen en cada llamada, útil para tests)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    tenants_dir: Path
    admin_token: str
    # LLM: cualquier endpoint compatible con /v1/chat/completions (NaN Builders, OpenRouter, local...).
    llm_base_url: str
    llm_api_key: str
    writer_model: str
    auditor_model: str
    # Gobernanza
    review_ttl_hours: int
    autonomous_min_score: float
    promotion_min_labels: int
    promotion_min_agreement: float
    # URL pública de Ludus (para que Meta descargue las imágenes de Instagram)
    public_url: str
    # Telegram
    telegram_token: str
    telegram_chat_id: str
    telegram_webhook_secret: str
    # Dirección pública de la estación del Computer (sin token), para el panel
    computer_url: str = ""


ROOT = Path(__file__).resolve().parent.parent


def on_vercel() -> bool:
    return bool(os.environ.get("VERCEL"))


def get_settings() -> Settings:
    e = os.environ.get
    # En Vercel el disco es de sólo lectura salvo /tmp, y /tmp se pierde al reiniciar la función.
    default_db = "/tmp/ludus.db" if on_vercel() else "ludus.db"
    return Settings(
        db_path=Path(e("LUDUS_DB", default_db)),
        tenants_dir=Path(e("LUDUS_TENANTS", str(ROOT / "tenants"))),
        admin_token=e("LUDUS_ADMIN_TOKEN", ""),
        llm_base_url=e("LUDUS_LLM_BASE_URL", ""),
        llm_api_key=e("LUDUS_LLM_API_KEY", ""),
        writer_model=e("LUDUS_WRITER_MODEL", "writer"),
        auditor_model=e("LUDUS_AUDITOR_MODEL", "auditor"),
        review_ttl_hours=int(e("LUDUS_REVIEW_TTL_HOURS", "24")),
        autonomous_min_score=float(e("LUDUS_AUTONOMOUS_MIN_SCORE", "0.8")),
        promotion_min_labels=int(e("LUDUS_PROMOTION_MIN_LABELS", "30")),
        promotion_min_agreement=float(e("LUDUS_PROMOTION_MIN_AGREEMENT", "0.9")),
        public_url=(e("LUDUS_PUBLIC_URL")
                    or (f"https://{e('VERCEL_PROJECT_PRODUCTION_URL')}" if e("VERCEL_PROJECT_PRODUCTION_URL") else "")).rstrip("/"),
        telegram_token=e("LUDUS_TELEGRAM_TOKEN", ""),
        telegram_chat_id=e("LUDUS_TELEGRAM_CHAT_ID", ""),
        telegram_webhook_secret=e("LUDUS_TELEGRAM_WEBHOOK_SECRET", ""),
        computer_url=e("LUDUS_COMPUTER_URL", "").rstrip("/"),
    )

"""Personaje de ejemplo para arrancar una instancia vacía (por ejemplo, un despliegue de demo)."""

GALTURN = {
    "id": "joaquin_galturn",
    "name": "Joaquín K. Galturn",
    "mode": "SHADOW",
    "lore": "PEGAR AQUÍ el System Profile que exporta Deprocast.",
    "voice": "Afilado, técnico, uso ocasional de minúsculas.",
    "disclosure": "Joaquín K. Galturn es un personaje de ficción de Deprocast, operado con IA.",
    "llm_daily_token_budget": 50000,
    "channels": {
        "bluesky": {"enabled": True, "handle": "galturn.bsky.social", "daily_limit": 3,
                    "credential_ref": "galturn_bluesky"},
        "x": {"enabled": True, "handle": "galturn", "daily_limit": 3, "credential_ref": "galturn_x"},
        "linkedin": {"enabled": True, "daily_limit": 1},
        "reddit": {"enabled": True, "handle": "galturn_bot", "daily_limit": 2,
                   "communities": ["r/worldbuilding"]},
        "youtube": {"enabled": False},
    },
}

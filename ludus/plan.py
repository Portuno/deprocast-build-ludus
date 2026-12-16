"""El plan de Ludus: las seis fases y la lista viva de lo que falta.

`fases()` es la hoja de ruta (estática, se edita aquí). `pendientes()` mira el estado real
(configuración, personajes, puertas, borradores) y dice qué toca y a quién: «vos» es la
persona que maneja Ludus, «ludus» es trabajo de código.
"""
from __future__ import annotations

from . import bots, connections, cuentas, governance, memoria
from .config import Settings
from .db import PENDING, Store
from .models import Mode

# [P] Propuesta de Claude, en seis fases como pide la convención de Deprocast.
FASES: list[dict] = [
    {"n": 1, "nombre": "Cimientos", "estado": "hecho",
     "que": "Personajes con trasfondo, tubería borrador → reglas → auditor → gobernanza, auditoría encadenada, "
            "panel, MCP para otros agentes."},
    {"n": 2, "nombre": "Puertas", "estado": "hecho",
     "que": "Drivers por API oficial: Bluesky, X, Threads, Instagram, Facebook, LinkedIn, Reddit, Mastodon, "
            "Telegram, Discord y foros Discourse. Matriz de conexiones y guía paso a paso en el panel."},
    {"n": 3, "nombre": "Llaves", "estado": "en curso",
     "que": "Crear las cuentas de cada personaje, declarar la ficción en cada bio, sacar los tokens y "
            "cargarlos en el servidor (NaN, Sensitive). Probar cada puerta desde el panel. Es la fase de la persona, no del código."},
    {"n": 4, "nombre": "Memoria y trabajo", "estado": "en curso",
     "que": "Cada personaje con su cuenta en Deprocast y su tope diario de tokens: ahí entran sus publicaciones "
            "y cada decisión de su editor, y su Mastropiero arma el perfil vivo que lee antes de escribir "
            "(hecho; ver MEMORIA.md). Los personajes también son Bots que trabajan para vos: chat, cola, loop de "
            "agente con la API directa de NaN y créditos topeados por Bot, Bot a Bot, tarjetas de opciones y alta "
            "automática de su cuenta de Deprocast (hecho, versión web; ver BOTS.md). Hecho también: carpeta de "
            "archivos, rutinas (cron), permisos con reglas y shell por Bot. Los Bots se crean y se vinculan desde el panel, y cada uno tiene su Computer en la estación. Sigue: la app de escritorio. "
            "Falta además: base persistente para Ludus (Postgres en Neon o Supabase) para que "
            "modos, borradores y auditoría sobrevivan a los reinicios de Vercel, bóveda cifrada y renovación "
            "automática de tokens (Instagram, Threads, LinkedIn, X)."},
    {"n": 5, "nombre": "Oídos y rutina", "estado": "pendiente",
     "que": "Leer menciones y respuestas para contestar, calendario por personaje y un cron que encargue "
            "solo. Hasta acá cada publicación nace de un encargo."},
    {"n": 6, "nombre": "Cuerpo y casa", "estado": "pendiente",
     "que": "Vídeo (Reels, TikTok, YouTube) e integración en Deprocast como edificio, junto a la Academia, "
            "la Fragua y el Panteón."},
]


def fases() -> list[dict]:
    return FASES


def _item(quien: str, prioridad: int, titulo: str, detalle: str = "", **extra) -> dict:
    return {"quien": quien, "prioridad": prioridad, "titulo": titulo, "detalle": detalle, **extra}


def pendientes(store: Store, s: Settings, llm_real: bool) -> list[dict]:
    out: list[dict] = []
    if not s.admin_token:
        out.append(_item("vos", 1, "Proteger el panel con LUDUS_ADMIN_TOKEN",
                         "Sin token, cualquiera con la URL puede operar Ludus."))
    if not llm_real:
        out.append(_item("vos", 1, "Conectar el LLM real",
                         "Cargar LUDUS_LLM_BASE_URL y LUDUS_LLM_API_KEY (NaN Builders u otro compatible) y redeploy."))
    if not bots.nan_settings(s)[1]:
        out.append(_item("vos", 2, "Darles a los Bots la API de NaN",
                         "Cargar LUDUS_NAN_API_KEY (Sensitive): la clave universal con la que trabajan todos los Bots. "
                         "Cada uno gasta contra su propio tope (bot.tope_dia)."))
    r = cuentas.ready()
    if not (r["dueno"] and r["clave"]):
        out.append(_item("vos", 3, "Alta automática de las cuentas de Deprocast de los Bots",
                         " · ".join(x for x in [
                             not r["dueno"] and f"En tu Deprocast: app «Ludus» con el permiso «cuentas» → {r['env_dueno']}",
                             r["dueno"] and not r["clave"] and f"{r['env_clave']}: una frase al azar de 24+ caracteres (cifra sus tokens)",
                         ] if x)))
    if store.killed():
        out.append(_item("vos", 1, "El kill switch está activado", "Nada se genera ni se publica hasta apagarlo en Sistema."))
    if str(s.db_path).startswith("/tmp"):
        out.append(_item("vos", 2, "Base persistente para Ludus",
                         "Hoy la base vive en /tmp: un reinicio borra modos, borradores, chats, rutinas y archivos de "
                         "los Bots. Llevá Ludus a una app de NaN (o a un servidor) con disco en /data: ver BOTS.md, "
                         "«Dónde corre». Lo permanente de cada personaje va en tenants/*.json."))
    if not s.public_url:
        out.append(_item("vos", 3, "Definir LUDUS_PUBLIC_URL",
                         "Instagram necesita una URL pública para descargar las tarjetas."))

    pend = store.list_drafts(PENDING)
    if pend:
        out.append(_item("vos", 2, f"Revisar {len(pend)} borrador(es) pendiente(s)",
                         "Están en Borradores; caducan a las 24 h."))

    for p in store.list_personas():
        if p.mode != Mode.PAUSED and memoria.creds_for(p) is None:
            out.append(_item("vos", 3, f"{p.name}: armarle su cuenta de Deprocast (memoria)",
                             " · ".join(memoria.steps(p)[:4]), personaje=p.id))
        elif memoria.creds_for(p) and not memoria.load(store, p.id).get("texto"):
            out.append(_item("vos", 5, f"{p.name}: sincronizar su perfil vivo",
                             "Expediente → Memoria → «Sincronizar perfil» (gasta tokens de su tope en Deprocast).",
                             personaje=p.id))
        for cell in connections.persona_status(p):
            st, ch = cell["state"], cell["channel"]
            con = connections.CONNECTORS[connections.Channel(ch)]
            base = {"personaje": p.id, "canal": ch}
            if st == "falta_credencial":
                out.append(_item("vos", 3, f"{p.name} · {con.label}: crear la cuenta y cargar la credencial",
                                 f"Variable {cell['env_var']} en el servidor (marcada como Sensitive). "
                                 f"Pasos en Conexiones → {con.label}.", **base))
            elif st == "falta_bio":
                out.append(_item("vos", 4, f"{p.name} · {con.label}: confirmar la bio declarada",
                                 "Si el perfil ya dice que es un personaje de ficción con IA, marcar "
                                 "profile_disclosed en su ficha. Mientras no, todo queda en sombras.", **base))
            elif st == "lista":
                out.append(_item("vos", 5, f"{p.name} · {con.label}: probar la conexión",
                                 "Botón «Probar» en la matriz; no publica nada.", **base))
            elif st == "por_computer":
                site = connections.computer.CHANNEL_SITE.get(connections.Channel(ch), ch)
                out.append(_item("vos", 4, f"{p.name} · {con.label}: sesión del Computer",
                                 f"Una vez, en tu máquina: python -m ludus.computer login {p.id} {site}. "
                                 "Después, para publicar lo aprobado: python -m ludus.computer cola.", **base))
            elif st == "computer_no":
                out.append(_item("vos", 3, f"{p.name} · {con.label}: el Computer no actúa en esta red",
                                 "Cambiar `via` a \"api\" en su ficha: esta red tiene API o prohíbe automatizar.", **base))
            elif st == "sin_driver" and cell["enabled"]:
                out.append(_item("ludus", 6, f"{p.name} · {con.label}: sin driver todavía",
                                 con.next_step or "Sus borradores aprobados quedan para publicar a mano.", **base))
        if p.mode in (Mode.SHADOW, Mode.SUPERVISED):
            n, rate = governance.agreement(store, p.id)
            ok, _ = governance.can_promote(store, p.id, Mode.AUTONOMOUS, s.promotion_min_labels,
                                           s.promotion_min_agreement)
            if ok:
                out.append(_item("vos", 4, f"{p.name} puede ganar autonomía",
                                 f"Acuerdo {rate:.0%} sobre {n} etiquetas: el panel ya permite pasarlo a «Por su cuenta».",
                                 personaje=p.id))
            else:
                out.append(_item("vos", 5, f"{p.name}: etiquetar borradores",
                                 f"Lleva {n} de {s.promotion_min_labels} etiquetas humanas. Aprobar o rechazar "
                                 "sus borradores (también los de sombras) mide si el auditor piensa como vos.",
                                 personaje=p.id))
    out.sort(key=lambda x: x["prioridad"])
    return out

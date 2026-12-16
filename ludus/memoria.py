"""La memoria de cada personaje vive en Deprocast, no en Ludus.

Cada personaje tiene su propia cuenta en Deprocast (deprocastweb), con su tope diario de tokens,
y adentro una app conectada para Ludus con permisos `leer`, `cargar` y `mensaje`. Ludus guarda
solo una copia de trabajo del perfil: si Vercel reinicia, se vuelve a pedir.

El ciclo:

  1. Al publicar, la publicación entra a su corpus en Deprocast (con URL y canal).
  2. Cada decisión de su editor (aprobar, editar, rechazar, con el motivo) entra como lección.
  3. «Sincronizar» le habla al Mastropiero de su cuenta: que lea las lecciones nuevas, las anote
     en la memoria del personaje y devuelva su perfil vivo (quién es, qué aprendió, qué evitar).
  4. Al escribir, el personaje recibe ese perfil y lo que su corpus tenga sobre la idea.
     Orienta la voz y los temas, pero nunca entra como hecho citable: los hechos siguen
     saliendo solo de las fuentes del encargo.

Credencial (en la bóveda, nunca en la ficha): `deprocast_ref` → LUDUS_SECRET_<REF> =
  {"base": "https://<servidor>/u/<id>", "token": "dpc_…"}
o, sin eso, la de su alta automática como Bot (ver cuentas.py): cifrada en la base de Ludus.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import httpx

from . import cuentas, vault
from .db import Store
from .models import Persona

TIMEOUT = 8.0  # lo rápido (cargar, buscar): si Deprocast no contesta, Ludus sigue sin memoria
MSG_TIMEOUT = 100.0  # un mensaje a Mastropiero puede tardar hasta 90 s antes de pasar a «pensando»
PERFIL_MAX = 2500

SYNC_PROMPT = (
    "Soy {name}, un personaje de ficción que escribe en redes desde Ludus. Buscá en mi corpus las piezas "
    "con etiqueta «leccion» y «publicacion» que todavía no hayas leído y anotá en mi memoria lo que me sirva: "
    "qué le gusta y qué no a mi editor, qué temas y tonos funcionan, qué tengo que evitar. "
    "Después contestame SOLO con mi perfil vivo, en viñetas cortas y en este orden: "
    "«Quién soy», «Lo que aprendí», «Lo que evito», «Temas que me funcionan». Sin ids ni citas. "
    "No inventes nada que no esté en mi memoria o en mi corpus."
)


class MemoryError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def manual_creds(p: Persona) -> dict | None:
    """La credencial puesta a mano: deprocast_ref → LUDUS_SECRET_<REF> en la bóveda."""
    if not p.deprocast_ref:
        return None
    try:
        c = vault.resolve(p.deprocast_ref)
    except Exception:
        return None
    base = str(c.get("base", ""))
    if not base.startswith("https://") and not base.startswith("http://127.0.0.1"):
        return None
    return c if c.get("token") else None


def creds_for(p: Persona) -> dict | None:
    """Su credencial: la manual gana; si no, la de su alta automática como Bot (cuentas.py)."""
    return manual_creds(p) or cuentas.stored(p.id)


class Deprocast:
    """Cliente de la puerta de apps de una cuenta de Deprocast."""

    def __init__(self, creds: dict):
        self.base = str(creds["base"]).rstrip("/")
        self.h = {"Authorization": f"Bearer {creds['token']}"}

    async def yo(self) -> dict:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{self.base}/api/apps/yo", headers=self.h)
            r.raise_for_status()
            return r.json()

    async def cargar(self, items: list[dict]) -> list[dict]:
        out: list[dict] = []
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            for i in range(0, len(items), 50):
                r = await c.post(f"{self.base}/api/apps/cargar", headers=self.h, json={"items": items[i:i + 50]})
                r.raise_for_status()
                out += r.json().get("resultados", [])
        return out

    async def mcp(self, tool: str, args: dict) -> object:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(f"{self.base}/mcp", headers=self.h, json=body)
            r.raise_for_status()
        j = r.json()
        if "error" in j:
            raise MemoryError(j["error"].get("message", "error MCP"))
        res = j.get("result", {})
        if res.get("isError"):
            raise MemoryError((res.get("content") or [{}])[0].get("text", "error"))
        if "structuredContent" in res:
            return res["structuredContent"]
        text = (res.get("content") or [{}])[0].get("text", "")
        try:
            return json.loads(text)
        except (ValueError, TypeError):
            return text

    async def mensaje(self, texto: str, mid: str) -> dict:
        """Le habla al Mastropiero de la cuenta. Devuelve {"estado": listo|pensando, "respuesta", "desde"}."""
        async with httpx.AsyncClient(timeout=MSG_TIMEOUT) as c:
            for intento in range(4):
                r = await c.post(f"{self.base}/api/apps/mensaje", headers=self.h, json={"texto": texto, "id": mid})
                if r.status_code == 409 and intento < 3:  # está contestando otro mensaje
                    await asyncio.sleep(3)
                    continue
                r.raise_for_status()
                return r.json()
        raise MemoryError("Mastropiero sigue ocupado")

    async def respuesta(self, desde: int) -> dict:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{self.base}/api/apps/mensaje", headers=self.h, params={"desde": desde})
            r.raise_for_status()
            return r.json()


# ---------- estado local (copia de trabajo) ----------

def _key(pid: str) -> str:
    return f"perfil:{pid}"


def load(store: Store, pid: str) -> dict:
    raw = store.get_flag(_key(pid))
    return json.loads(raw) if raw else {}


def save(store: Store, pid: str, **kw) -> dict:
    cur = load(store, pid) | kw
    store.set_flag(_key(pid), json.dumps(cur, ensure_ascii=False))
    return cur


PERMISOS = ["leer", "cargar", "mensaje"]
RECUERDOS_MAX = 25  # los más nuevos que se le pasan al escribir


def steps(p: Persona) -> list[str]:
    """Cómo armarle la cuenta. Lo normal es el alta automática como Bot (cuentas.py); a mano queda de respaldo."""
    r = cuentas.ready()
    if r["dueno"] and r["clave"]:
        return [f"Bots → {p.name} → «Crear su cuenta» (o se crea sola con su primer mensaje). Queda con su tope "
                f"de {p.bot.tope_deprocast:,} tokens por día en Deprocast.".replace(",", ".")]
    auto = []
    if not r["dueno"]:
        auto.append("En tu Deprocast (dueño) → «Apps conectadas»: nueva app «Ludus» con el permiso «cuentas». "
                    f"En el servidor (Sensitive): {r['env_dueno']} = {{\"base\": \"https://<tu-servidor>\", \"token\": \"dpc_…\"}}")
    if not r["clave"]:
        auto.append(f"En el servidor (Sensitive): {r['env_clave']} = una frase al azar de 24+ caracteres "
                    "(cifra los tokens de las cuentas de los Bots en la base de Ludus).")
    auto.append(f"Bots → {p.name} → «Crear su cuenta». Se da de alta sola, con su tope y su token.")
    return auto + manual_steps(p)


def manual_steps(p: Persona) -> list[str]:
    """El camino a mano (una invitación y una app en su cuenta), si no se usa el alta automática."""
    ref = p.deprocast_ref or f"{p.id}_deprocast"
    return [
        f"A mano, en vez de lo anterior: en tu Deprocast (dueño), «Usuarios», invitá una cuenta para {p.name}. Es su casa: su memoria, su corpus y su Mastropiero.",
        "Ponele su tope diario de tokens (lo que puede gastar su memoria por día). Empezá bajo, por ejemplo 50.000.",
        f"Entrá como {p.name} → «Apps conectadas» → nueva app «Ludus» con permisos leer, cargar, mensaje y memoria (memoria: lee su perfil sin gastar tokens). Copiá el token dpc_… (se muestra una vez).",
        f'En Vercel (Sensitive): LUDUS_SECRET_{ref.upper()} = {{"base": "https://<tu-servidor>/u/<id-de-la-cuenta>", "token": "dpc_…"}}',
        f"En su ficha: \"deprocast_ref\": \"{ref}\". Después «Probar» y «Sincronizar».",
    ]


async def probe(store: Store, p: Persona) -> dict:
    """Comprueba la cuenta sin gastar tokens: quién es la app y qué permisos tiene."""
    creds = creds_for(p)
    if not creds:
        return {"ok": False, "error": "sin cuenta: creala desde Bots («Crear su cuenta») o conectala a mano (deprocast_ref)"}
    try:
        yo = await Deprocast(creds).yo()
    except Exception as e:
        return {"ok": False, "error": vault.redact(f"{type(e).__name__}: {str(e)[:200]}")}
    permisos = yo.get("permisos") or []
    faltan = [x for x in PERMISOS if x not in permisos]
    directa = "memoria" in permisos
    store.audit("operador", "memoria_probada", p.id, {"ok": not faltan, "faltan": faltan, "directa": directa})
    return {"ok": not faltan, "app": yo.get("app"), "permisos": permisos, "memoria_directa": directa,
            **({"error": f"a la app le faltan permisos: {', '.join(faltan)}"} if faltan else {}),
            **({} if directa else {"aviso": "sin el permiso «memoria» no lee sus recuerdos directo: "
                                             "solo el perfil que devuelve «Sincronizar» (que gasta tokens)"})}


def status(store: Store, p: Persona) -> dict:
    st = load(store, p.id)
    return {"conectada": creds_for(p) is not None, "ref": p.deprocast_ref, "pasos": steps(p),
            "automatica": cuentas.public(p.id),
            "env_var": f"LUDUS_SECRET_{p.deprocast_ref.upper()}" if p.deprocast_ref else "",
            "perfil": st.get("texto", ""), "actualizado": st.get("actualizado", ""),
            "pensando": st.get("desde") is not None, "ultimo_error": st.get("error", ""),
            "lecciones_enviadas": st.get("lecciones", 0), "publicaciones_enviadas": st.get("publicaciones", 0)}


# ---------- lo que va a Deprocast ----------

async def _safe(store: Store, p: Persona, what: str, coro) -> object | None:
    """La memoria nunca frena a Ludus: si Deprocast falla, se anota y se sigue."""
    try:
        return await coro
    except Exception as e:
        err = vault.redact(f"{type(e).__name__}: {str(e)[:200]}")
        save(store, p.id, error=f"{what}: {err}")
        store.audit("memoria", "memoria_error", p.id, {"que": what, "error": err})
        return None


async def record_publication(store: Store, p: Persona, d: dict, url: str = "") -> None:
    creds = creds_for(p)
    if not creds:
        return
    text = "\n\n".join(d["body"])
    item = {"id": f"ludus-pub-{d['id']}", "titulo": f"Publicación en {d['channel']} · {d['created_at'][:10]}",
            "contenido": text + (f"\n\n{url}" if url else ""), "resumen": text[:200],
            "tipo": "publicacion", "nivel": "generado", "etiquetas": ["ludus", "publicacion", d["channel"]],
            "fecha": d["created_at"][:10], **({"fuentes": [url]} if url else {})}
    if await _safe(store, p, "publicación", Deprocast(creds).cargar([item])) is not None:
        save(store, p.id, publicaciones=load(store, p.id).get("publicaciones", 0) + 1, error="")


async def record_lesson(store: Store, p: Persona, d: dict, decision: str, feedback: str = "",
                        edited: list[str] | None = None) -> None:
    """Lo que decidió su editor sobre un borrador. Es lo que más enseña."""
    creds = creds_for(p)
    if not creds:
        return
    verb = {"approve": "aprobó", "edit": "editó y aprobó", "reject": "rechazó"}.get(decision, decision)
    lines = [f"Mi editor {verb} un borrador mío para {d['channel']}.", "", "Lo que escribí:", "\n\n".join(d["body"])]
    if edited:
        lines += ["", "Cómo lo dejó:", "\n\n".join(edited)]
    if feedback:
        lines += ["", f"Por qué: {feedback}"]
    item = {"id": f"ludus-leccion-{d['id']}", "titulo": f"Lección · {verb} · {d['channel']}",
            "contenido": "\n".join(lines), "resumen": (feedback or verb)[:200], "tipo": "leccion",
            "nivel": "investigacion", "etiquetas": ["ludus", "leccion", d["channel"], decision],
            "fecha": d["created_at"][:10]}
    if await _safe(store, p, "lección", Deprocast(creds).cargar([item])) is not None:
        save(store, p.id, lecciones=load(store, p.id).get("lecciones", 0) + 1, error="")


# ---------- perfil vivo ----------

def _clip(text: str) -> str:
    text = str(text or "").strip()
    return text if len(text) <= PERFIL_MAX else text[:PERFIL_MAX].rsplit("\n", 1)[0] + "\n…"


async def sync(store: Store, p: Persona) -> dict:
    """Pide a su Mastropiero que procese lo nuevo y devuelva el perfil vivo."""
    creds = creds_for(p)
    if not creds:
        raise MemoryError(f"{p.name} no tiene cuenta de Deprocast conectada (deprocast_ref y su credencial)")
    dp = Deprocast(creds)
    r = await dp.mensaje(SYNC_PROMPT.format(name=p.name), f"ludus-sync-{p.id}-{_now()[:16]}")
    return _absorb(store, p, r)


async def poll(store: Store, p: Persona) -> dict:
    st = load(store, p.id)
    creds = creds_for(p)
    if st.get("desde") is None or not creds:
        return status(store, p)
    r = await _safe(store, p, "seguimiento", Deprocast(creds).respuesta(int(st["desde"])))
    if r is None:  # el «desde» vence en una hora: si ya no sirve, se deja de esperar
        save(store, p.id, desde=None)
        return status(store, p)
    return _absorb(store, p, r)


def _absorb(store: Store, p: Persona, r: dict) -> dict:
    if r.get("estado") == "repetido":  # ya se pidió hace un momento: su respuesta llega por «pensando»
        return status(store, p)
    if r.get("estado") == "pensando" or r.get("pensando"):
        # El POST trae «desde»; el GET de seguimiento no (se sigue con el que había).
        save(store, p.id, desde=r.get("desde", load(store, p.id).get("desde")))
    elif r.get("respuesta"):
        save(store, p.id, texto=_clip(r["respuesta"]), actualizado=_now(), desde=None, error="")
        store.audit("memoria", "perfil_actualizado", p.id, {"caracteres": len(r["respuesta"])})
    else:
        err = vault.redact(str(r.get("error") or "Mastropiero no devolvió el perfil"))[:200]
        save(store, p.id, desde=None, error=err)
    return status(store, p)


async def recall(p: Persona) -> list[dict] | None:
    """Sus recuerdos vigentes, directo de su memoria en Deprocast (permiso «memoria», sin gastar tokens).

    None si no se puede (sin cuenta, sin el permiso o sin red): entonces queda solo el perfil de «Sincronizar».
    No se audita como error: no tener el permiso es una forma válida de conectarla.
    """
    creds = creds_for(p)
    if not creds:
        return None
    try:
        rows = await Deprocast(creds).mcp("leer_memoria", {})
    except Exception:
        return None
    if not isinstance(rows, list):
        return None
    return [{"tipo": r.get("tipo") or "", "horizonte": r.get("horizonte") or "", "fecha": r.get("fecha") or "",
             "texto": str(r.get("texto") or "")[:400]} for r in rows if isinstance(r, dict) and r.get("texto")]


async def view(store: Store, p: Persona) -> dict:
    """Lo que muestra el panel: el estado (siguiendo un «pensando») y sus recuerdos, si los puede leer."""
    out = await poll(store, p)
    out["recuerdos"] = await recall(p)
    return out


async def context(store: Store, p: Persona, idea: str) -> str:
    """Lo que el personaje recuerda para escribir sobre `idea`. Vacío si no hay memoria."""
    st = load(store, p.id)
    parts = []
    if st.get("texto"):
        parts.append("Tu perfil vivo:\n" + st["texto"])
    recuerdos = await recall(p)
    if recuerdos:
        parts.append("Lo que anota tu memoria (lo más nuevo primero):\n" + "\n".join(
            f"- ({r['tipo']}) {r['texto']}" for r in recuerdos[:RECUERDOS_MAX]))
    creds = creds_for(p)
    if creds and idea.strip():
        hits = await _safe(store, p, "búsqueda", Deprocast(creds).mcp("buscar_corpus", {"consulta": idea[:300], "limite": 4}))
        rows = hits if isinstance(hits, list) else (hits or {}).get("piezas", []) if isinstance(hits, dict) else []
        notes = []
        for h in rows[:4]:
            if isinstance(h, dict):
                t = h.get("titulo") or ""
                x = h.get("fragmento") or h.get("extracto") or ""
                notes.append(f"- {t}: {str(x)[:240]}".strip())
        if notes:
            parts.append("De tu corpus, sobre esta idea:\n" + "\n".join(notes))
    return "\n\n".join(parts)

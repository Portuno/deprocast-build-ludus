"""El Computer de Ludus: un navegador por cuenta, que un agente usa y vos podés tomar.

Para las redes donde la API no alcanza (hoy, LinkedIn), Ludus maneja un Chromium real con
un perfil persistente, como haría una persona. Reglas, en este orden:

  1. Política por sitio (`SITES`). Si la red tiene API oficial, se usa la API. Si sus normas
     prohíben bots y no hay forma razonable, no se entra.
  2. Nunca se guarda una contraseña. Iniciás sesión vos una vez (`login`), en la ventana; la
     sesión queda en el perfil, fuera del repo y con permisos 700.
  3. El agente solo elige *dónde* hacer clic. El texto que escribe es exactamente el del
     borrador aprobado: no puede inventar nada.
  4. Login, 2FA, captcha o cualquier duda: se detiene y te pide que tomes el control.
     No resuelve captchas ni esconde que es un navegador automatizado.
  5. Cada acción deja evidencia: capturas antes y después, URL, texto y hora, con su hash
     en la auditoría encadenada de Ludus.

Corre en tu máquina (o un servidor con pantalla), no en Vercel:

    python -m ludus.computer login joaquin_galturn linkedin
    python -m ludus.computer leer joaquin_galturn linkedin
    python -m ludus.computer cola --ludus https://tu-ludus.vercel.app

Requiere `pip install -e '.[computer]'` (Playwright).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

from .models import Channel


# ---------- política por sitio ----------

@dataclass(frozen=True)
class Site:
    label: str
    domains: tuple[str, ...]
    home: str
    login: str
    # permitido | tu_cuenta (solo con tu propia sesión) | usar_api | prohibido
    policy: str
    # personaje: perfil del navegador del personaje · operador: tu propio perfil
    account: str = "personaje"
    note: str = ""
    login_markers: tuple[str, ...] = ("/login", "/checkpoint", "/authwall", "/uas/")


SITES: dict[str, Site] = {
    "linkedin": Site(
        "LinkedIn", ("linkedin.com",), "https://www.linkedin.com/feed/", "https://www.linkedin.com/login",
        "tu_cuenta", "operador",
        "LinkedIn exige personas reales: un perfil personal de un personaje es una cuenta falsa y se cierra. "
        "Lo viable es tu propia sesión, publicando como la página del personaje que administrás, con cada "
        "acción aprobada y poco volumen. Su Acuerdo de usuario prohíbe la automatización: el riesgo recae "
        "en tu cuenta, igual que con cualquier agente de navegador."),
    "x": Site("X", ("x.com", "twitter.com"), "https://x.com/home", "https://x.com/i/flow/login", "usar_api",
              note="Las reglas de automatización de X prohíben automatizar la web. Tiene API."),
    "facebook": Site("Facebook", ("facebook.com",), "https://www.facebook.com/", "https://www.facebook.com/login",
                     "usar_api", note="Meta prohíbe el acceso automatizado sin permiso. Tiene API de páginas."),
    "instagram": Site("Instagram", ("instagram.com",), "https://www.instagram.com/", "https://www.instagram.com/accounts/login/",
                      "usar_api", note="Meta prohíbe el acceso automatizado sin permiso. Tiene API."),
    "threads": Site("Threads", ("threads.net", "threads.com"), "https://www.threads.net/", "https://www.threads.net/login",
                    "usar_api", note="Tiene API oficial."),
    "bluesky": Site("Bluesky", ("bsky.app",), "https://bsky.app/", "https://bsky.app/", "usar_api",
                    note="API abierta y gratuita: no hace falta navegador."),
    "reddit": Site("Reddit", ("reddit.com",), "https://www.reddit.com/", "https://www.reddit.com/login",
                   "usar_api", note="Tiene API; automatizar la web va contra sus normas."),
    # Navegar a mano: cualquier sitio público, en el perfil de su navegador. El agente acá no hace nada
    # (no está en RUNNABLE): ni lee ni publica. Es tu navegador, como en tu computadora.
    "web": Site("Web (navegar a mano)", (), "about:blank", "about:blank", "a_mano", note="Solo vos, con tu mano."),
    "forocoches": Site("Forocoches", ("forocoches.com",), "https://forocoches.com/", "https://forocoches.com/",
                       "prohibido", note="Prohíbe bots y multicuentas."),
}

SITE_CHANNEL = {"linkedin": Channel.linkedin, "x": Channel.x, "facebook": Channel.facebook,
                "instagram": Channel.instagram, "threads": Channel.threads, "bluesky": Channel.bluesky,
                "reddit": Channel.reddit, "forocoches": Channel.forum}
CHANNEL_SITE = {v: k for k, v in SITE_CHANNEL.items()}

RUNNABLE = {"permitido", "tu_cuenta"}


class ComputerError(RuntimeError):
    pass


def site_for(channel: Channel) -> Site | None:
    key = CHANNEL_SITE.get(channel)
    return SITES.get(key) if key else None


def check_policy(site_key: str, write: bool) -> Site:
    site = SITES.get(site_key)
    if not site:
        raise ComputerError(f"sitio desconocido «{site_key}». Hay que sumarlo a SITES con su política.")
    if site.policy == "prohibido" or (write and site.policy not in RUNNABLE):
        raise ComputerError(f"{site.label}: el Computer no actúa acá ({site.policy}). {site.note}")
    return site


def on_site(url: str, site: Site) -> bool:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if not site.domains:  # «web»: cualquier sitio público
        return u.scheme in ("http", "https") and ip_literal_publica(host)
    return any(host == d or host.endswith("." + d) for d in site.domains)


_INTERNOS = ("localhost", "localhost.localdomain", "metadata.google.internal", "metadata")


def ip_literal_publica(host: str) -> bool:
    """Sin DNS (barato, para cada pedido): ni nombres internos ni IPs privadas escritas a mano."""
    host = host.strip("[]").lower()
    if not host or host in _INTERNOS or host.endswith((".internal", ".local", ".localhost")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." in host  # un nombre: lo resuelve host_publico al navegar
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
                or ip.is_unspecified)


def host_publico(host: str) -> bool:
    """Con DNS: todas las direcciones del nombre son públicas (que el navegador no llegue a la red interna)."""
    if not ip_literal_publica(host):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for *_, sa in infos:
        ip = ipaddress.ip_address(sa[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return bool(infos)


def site_for_url(url: str) -> str:
    """El sitio de SITES de una URL; si no es de ninguno, «web»."""
    for k, s in SITES.items():
        if s.domains and on_site(url, s):
            return k
    return "web"


# ---------- memoria del contenedor ----------

def _leer_num(path: str) -> int | None:
    try:
        v = Path(path).read_text().strip()
    except OSError:
        return None
    return int(v) if v.isdigit() else None


def memoria() -> dict | None:
    """Límite y uso de memoria del contenedor (cgroup v2 o v1), en MB. None si no hay límite o no se sabe."""
    for lim_p, uso_p in (("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current"),
                         ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes")):
        lim, uso = _leer_num(lim_p), _leer_num(uso_p)
        if lim and uso is not None and lim < 1 << 50:  # «sin límite» en v1 es un número gigante
            return {"limite_mb": lim >> 20, "uso_mb": uso >> 20}
    return None


MIN_LIBRE_MB = int(os.environ.get("LUDUS_COMPUTER_MIN_MB", "450"))


def hay_memoria() -> None:
    """Antes de abrir un navegador: si no alcanza, avisar en vez de que el sistema mate el contenedor entero."""
    m = memoria()
    if m and m["limite_mb"] - m["uso_mb"] < MIN_LIBRE_MB:
        raise ComputerError(
            f"no hay memoria para abrir otro navegador: el contenedor tiene {m['limite_mb']} MB y ya usa {m['uso_mb']} MB "
            f"(un Chromium con LinkedIn necesita unos {MIN_LIBRE_MB} MB). Cerrá otro Computer o subile la memoria a la "
            "app en NaN (1 GB o más; con 2 Computers abiertos, 2 GB).")


# ---------- dónde viven los perfiles y la evidencia ----------

def home_dir() -> Path:
    return Path(os.environ.get("LUDUS_COMPUTER_DIR", "~/.ludus")).expanduser()


def profile_dir(persona_id: str, site: Site) -> Path:
    who = "operador" if site.account == "operador" else persona_id
    p = home_dir() / "navegador" / who
    p.mkdir(parents=True, exist_ok=True)
    os.chmod(p, 0o700)  # las cookies de sesión son tan sensibles como una contraseña
    return p


def evidence_dir() -> Path:
    p = home_dir() / "evidencia"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------- observar la página ----------

INDEX_JS = r"""
() => {
  const sel = 'a[href], button, input, textarea, select, [contenteditable="true"], [role="button"], [role="textbox"], [role="link"], [role="menuitem"]';
  document.querySelectorAll('[data-ludus-ref]').forEach(e => e.removeAttribute('data-ludus-ref'));
  const out = []; let n = 0;
  for (const e of document.querySelectorAll(sel)) {
    const r = e.getBoundingClientRect(), st = getComputedStyle(e);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    if (r.bottom < 0 || r.top > innerHeight * 3) continue;
    const ref = ++n; e.setAttribute('data-ludus-ref', String(ref));
    const name = (e.getAttribute('aria-label') || e.innerText || e.value || e.placeholder || e.title || e.getAttribute('href') || '').trim().replace(/\s+/g, ' ').slice(0, 80);
    const role = e.getAttribute('role') || (e.isContentEditable ? 'textbox' : e.tagName.toLowerCase());
    out.push({ ref, role, name, disabled: !!e.disabled });
    if (n >= 150) break;
  }
  return out;
}
"""


async def observe(page) -> dict:
    els = await page.evaluate(INDEX_JS)
    text = await page.evaluate("() => document.body ? document.body.innerText : ''")
    return {"url": page.url, "title": await page.title(), "elements": els,
            "text": re.sub(r"\n{3,}", "\n\n", text)[:3000]}


def render_observation(o: dict) -> str:
    lines = [f"URL: {o['url']}", f"Título: {o['title']}", "Elementos:"]
    lines += [f"[{e['ref']}] {e['role']} «{e['name']}»" + (" (deshabilitado)" if e["disabled"] else "") for e in o["elements"]]
    lines += ["Texto visible:", o["text"]]
    return "\n".join(lines)


# ---------- el bucle del agente ----------

SYSTEM = """Manejás un navegador por encargo de Ludus. Tu único trabajo es elegir el próximo paso.
Respondé SOLO un objeto JSON, uno de estos:
{"accion": "click", "ref": N}            hacer clic en el elemento N
{"accion": "escribir", "ref": N}         escribir en N el texto aprobado (no lo escribas vos: Ludus lo pone)
{"accion": "enviar", "ref": N}           el clic final que publica; solo después de escribir
{"accion": "ir", "url": "https://..."}   navegar, solo dentro del mismo sitio
{"accion": "ayuda", "motivo": "..."}     login, 2FA, captcha, algo raro: pedir que una persona tome el control
{"accion": "listo"}                      el objetivo está cumplido
{"accion": "imposible", "motivo": "..."} no se puede hacer
Nunca resuelvas captchas, nunca aceptes permisos nuevos, nunca toques ajustes de la cuenta, nunca
interactúes con otra cosa que lo que pide el objetivo. Ante la duda, "ayuda"."""

Ask = Callable[[str], Awaitable[bool]]


@dataclass
class Run:
    persona_id: str
    site: str
    goal: str
    kind: str  # leer | publicar | comentar
    text: str = ""
    draft_id: str | None = None
    steps: list[dict] = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    result: str = ""
    final_url: str = ""
    read: str = ""


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ComputerError(f"el modelo no devolvió JSON: {text[:200]}")
    return json.loads(m.group(0))


async def _shot(page, run: Run, tag: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = evidence_dir() / f"{ts}_{run.persona_id}_{run.site}_{tag}.png"
    data = await page.screenshot(full_page=False)
    path.write_bytes(data)
    run.evidence[tag] = {"archivo": str(path), "sha256": hashlib.sha256(data).hexdigest(), "url": page.url, "ts": ts}


async def drive(page, run: Run, llm, model: str, *, takeover: Ask, confirm: Ask, max_steps: int = 15,
                gate: Callable[[], Awaitable[None]] | None = None,
                on_step: Callable[[dict], Any] | None = None) -> Run:
    """Lleva la página hasta cumplir `run.goal`. Devuelve la corrida con pasos y evidencia.

    `gate` se espera antes de cada paso: si una persona tomó el control, el agente aguarda.
    `on_step` recibe cada paso (para mostrarlo en vivo).
    """
    site = SITES[run.site]

    def log(step: dict) -> None:
        run.steps.append(step)
        if on_step:
            on_step(step)

    def err(step: dict, msg: str) -> None:
        step["error"] = msg
        if on_step:
            on_step({"accion": step.get("accion"), "error": msg})

    write = run.kind != "leer"
    typed = False
    await _shot(page, run, "antes")
    for _ in range(max_steps):
        if gate:
            await gate()
        if any(mk in urlparse(page.url).path for mk in site.login_markers):
            log({"accion": "ayuda", "motivo": "pantalla de inicio de sesión"})
            if not await takeover(f"{site.label} pide iniciar sesión. Hacelo en la ventana y confirmá."):
                run.result = "cancelado"
                return run
            continue
        obs = await observe(page)
        user = (f"Objetivo: {run.goal}\n" + (f"Texto aprobado (lo escribe Ludus): «{run.text}»\n" if write else "")
                + f"Pasos hechos: {json.dumps(run.steps[-6:], ensure_ascii=False)}\n\n{render_observation(obs)}")
        raw, _ = await llm.complete(task="computer", model=model, system=SYSTEM, user=user)
        step = _parse(raw)
        act = step.get("accion")
        log(step)
        refs = {e["ref"] for e in obs["elements"]}
        if act in ("click", "escribir", "enviar") and step.get("ref") not in refs:
            err(step, "ref inexistente")
            continue
        loc = page.locator(f'[data-ludus-ref="{step.get("ref")}"]')
        if act == "click":
            await loc.click()
        elif act == "escribir":
            if not write:
                raise ComputerError("una lectura no escribe")
            await loc.fill(run.text)  # sirve para inputs, textareas y contenteditable
            typed = True
        elif act == "enviar":
            if not write or not typed:
                err(step, "no se envía sin haber escrito el texto aprobado")
                continue
            await _shot(page, run, "antes_de_enviar")
            if not await confirm(f"¿Publico en {site.label}?\n«{run.text}»"):
                run.result = "cancelado"
                return run
            if gate:
                await gate()
            await loc.click()
            await page.wait_for_timeout(1500)
            await _shot(page, run, "despues")
            run.result, run.final_url = "publicado", page.url
            return run
        elif act == "ir":
            if not on_site(step.get("url", ""), site):
                err(step, "fuera del sitio")
                continue
            await page.goto(step["url"])
        elif act == "ayuda":
            if not await takeover(f"El agente pide ayuda: {step.get('motivo', '')}"):
                run.result = "cancelado"
                return run
        elif act == "listo":
            if write:
                err(step, "falta «enviar»")
                continue
            run.read = obs["text"]
            await _shot(page, run, "despues")
            run.result, run.final_url = "leido", page.url
            return run
        elif act == "imposible":
            run.result = "imposible: " + str(step.get("motivo", ""))
            return run
        await page.wait_for_load_state("domcontentloaded")
    run.result = "sin terminar: se agotaron los pasos"
    return run


# ---------- abrir el navegador ----------

async def open_context(pw, persona_id: str, site: Site, headless: bool = False):
    # En un contenedor /dev/shm es chico y la memoria es justa: sin GPU, sin extensiones ni tareas de fondo,
    # y pocos procesos de pestañas.
    kw: dict[str, Any] = {"headless": headless, "viewport": {"width": 1280, "height": 900}, "locale": "es-AR",
                          "args": ["--disable-dev-shm-usage", "--disable-gpu", "--disable-extensions",
                                   "--disable-background-networking", "--disable-component-update",
                                   "--renderer-process-limit=2"]}
    if os.environ.get("LUDUS_CHROMIUM"):
        kw["executable_path"] = os.environ["LUDUS_CHROMIUM"]
    return await pw.chromium.launch_persistent_context(str(profile_dir(persona_id, site)), **kw)


# ---------- radar de LinkedIn: leer y sugerir, nunca hacer clic ----------
# Lee tu feed o tus sugerencias de contactos para que el Bot elija qué vale la pena. No toca ningún botón:
# «Me gusta», «Conectar» y comentar los hace una persona (LinkedIn prohíbe automatizarlos).

RADAR_URLS = {"posteos": "https://www.linkedin.com/feed/", "personas": "https://www.linkedin.com/mynetwork/grow/"}
RADAR_MAX = 25
RADAR_BAJADAS = 3  # cuántas veces baja la página (lo que vería una persona en un vistazo)

RADAR_JS = r"""
(que) => {
  const limpio = t => (t || "").replace(/\s+\n/g, "\n").replace(/\n{2,}/g, "\n").trim();
  const out = [], vistos = new Set();
  if (que === "posteos") {
    const tarjetas = new Map();
    document.querySelectorAll('[data-urn^="urn:li:activity:"], [data-id^="urn:li:activity:"]').forEach(e => {
      const urn = e.getAttribute("data-urn") || e.getAttribute("data-id");
      tarjetas.set("https://www.linkedin.com/feed/update/" + urn + "/", e);
    });
    document.querySelectorAll('a[href*="/feed/update/urn:li:activity:"], a[href*="/posts/"]').forEach(a => {
      const url = a.href.split("?")[0];
      if (!tarjetas.has(url)) tarjetas.set(url, a.closest("[data-urn], [data-id], article, li") || a.parentElement);
    });
    for (const [url, e] of tarjetas) {
      if (vistos.has(url) || !e) continue;
      const texto = limpio(e.innerText);
      if (/\b(Promocionado|Promoted|Patrocinado)/.test(texto.slice(0, 300))) continue;
      const autor = e.querySelector('a[href*="/in/"], a[href*="/company/"]');
      vistos.add(url);
      out.push({ url, quien: limpio(autor ? (autor.getAttribute("aria-label") || autor.innerText) : "").split("\n")[0],
                 texto: texto.slice(0, 900) });
    }
  } else {
    document.querySelectorAll('a[href*="/in/"]').forEach(a => {
      const m = a.href.match(/^https:\/\/([a-z]+\.)?linkedin\.com\/in\/([^/?#]+)/);
      if (!m) return;
      const url = "https://www.linkedin.com/in/" + m[2] + "/";
      if (vistos.has(url)) return;
      const card = a.closest('li, [role="listitem"], section') || a.parentElement;
      const texto = limpio(card ? card.innerText : a.innerText);
      if (!texto) return;
      vistos.add(url);
      out.push({ url, quien: limpio(a.getAttribute("aria-label") || a.innerText).split("\n")[0], texto: texto.slice(0, 400) });
    });
  }
  return out.slice(0, 60);
}
"""


def limpiar_radar(raw: Any, que: str) -> list[dict]:
    """Lo que vuelve de la página es dato ajeno: solo URLs de LinkedIn con la forma esperada, y texto acotado."""
    patron = (r"^https://www\.linkedin\.com/(feed/update/urn:li:activity:\d+/|posts/[^\s?#]+)$" if que == "posteos"
              else r"^https://www\.linkedin\.com/in/[^/\s?#]+/$")
    out, vistos = [], set()
    for x in raw if isinstance(raw, list) else []:
        if not isinstance(x, dict):
            continue
        url = str(x.get("url", "")).strip()
        if not re.match(patron, url) or url in vistos:
            continue
        vistos.add(url)
        out.append({"url": url, "quien": str(x.get("quien", "")).strip()[:120], "texto": str(x.get("texto", "")).strip()[:900]})
        if len(out) >= RADAR_MAX:
            break
    return out


async def radar(page, que: str, gate: Callable[[], Awaitable[None]] | None = None, pausa: float = 1.5) -> dict:
    """Mira la página que ya está abierta en el radar y devuelve los candidatos. Solo baja la página."""
    site = SITES["linkedin"]
    await asyncio.sleep(pausa)
    if any(mk in urlparse(page.url).path for mk in site.login_markers):
        return {"resultado": "login", "url": page.url}
    for _ in range(RADAR_BAJADAS):
        if gate:
            await gate()  # si tomaste el control, espera
        await page.mouse.wheel(0, 1400)
        await asyncio.sleep(pausa)
    items = limpiar_radar(await page.evaluate(RADAR_JS, que), que)
    return {"resultado": "leido", "que": que, "items": items, "url": page.url}


def goal_for(kind: str, site: Site, url: str | None, page_name: str = "") -> str:
    if kind == "leer":
        return f"Leer lo que hay en {url or site.home}. Cuando el contenido principal esté visible, «listo»."
    who = f" como la página «{page_name}»" if page_name else ""
    if kind == "comentar":
        return f"Comentar{who} en la publicación de {url} con el texto aprobado y enviarlo."
    return f"Publicar{who} una publicación nueva con el texto aprobado y enviarla."


# ---------- CLI ----------

async def _ask_terminal(msg: str) -> bool:
    ans = await asyncio.to_thread(input, f"\n{msg}\n[Enter = seguir · n = cancelar] ")
    return ans.strip().lower() not in ("n", "no")


async def _cmd_login(a) -> None:
    from playwright.async_api import async_playwright
    site = check_policy(a.sitio, write=False)
    async with async_playwright() as pw:
        ctx = await open_context(pw, a.persona, site)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(site.login)
        print(f"Iniciá sesión en {site.label} en la ventana (con 2FA si lo pide).")
        if site.account == "operador":
            print("Usá TU cuenta: el personaje publica como la página que administrás.")
        await asyncio.to_thread(input, "Cuando veas el inicio, apretá Enter para guardar la sesión. ")
        await ctx.close()
    print(f"Sesión guardada en {profile_dir(a.persona, site)} (no se guardó ninguna contraseña).")


def _llm():
    from .config import get_settings
    from .llm import OpenAICompatibleLLM
    s = get_settings()
    if not s.llm_base_url:
        raise SystemExit("Falta LUDUS_LLM_BASE_URL y LUDUS_LLM_API_KEY en el entorno.")
    return OpenAICompatibleLLM(s.llm_base_url, s.llm_api_key), os.environ.get("LUDUS_COMPUTER_MODEL", s.auditor_model)


async def _cmd_leer(a) -> None:
    from playwright.async_api import async_playwright
    site = check_policy(a.sitio, write=False)
    llm, model = _llm()
    async with async_playwright() as pw:
        ctx = await open_context(pw, a.persona, site, headless=a.headless)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(a.url or site.home)
        run = await drive(page, Run(a.persona, a.sitio, goal_for("leer", site, a.url), "leer"), llm, model,
                          takeover=_ask_terminal, confirm=_ask_terminal)
        await ctx.close()
    print(run.result)
    print(run.read[:2000])


class LudusAPI:
    """Habla con un Ludus (local o en Vercel) por HTTP con el token de admin."""

    def __init__(self, base: str, token: str):
        import httpx
        self.c = httpx.AsyncClient(base_url=base.rstrip("/"), timeout=30,
                                   headers={"Authorization": f"Bearer {token}"} if token else {})

    async def get(self, path: str, **params):
        r = await self.c.get(path, params=params)
        r.raise_for_status()
        return r.json()

    async def post(self, path: str, body: dict):
        r = await self.c.post(path, json=body)
        r.raise_for_status()
        return r.json()


async def process_queue(api: LudusAPI, llm, model: str, open_page, *, takeover: Ask, confirm: Ask, limit: int = 3,
                        gate=None, on_step=None, persona: str = "") -> list[dict]:
    """Publica con el Computer los borradores aprobados de canales con `via: computer` (de uno, con `persona`)."""
    if (await api.get("/status")).get("kill_switch"):
        return [{"resultado": "kill switch activo: no se hace nada"}]
    out: list[dict] = []
    for d in await api.get("/drafts", status="ready_manual"):
        if len(out) >= limit:
            break
        if persona and d["persona_id"] != persona:
            continue
        ficha = (await api.get(f"/personas/{d['persona_id']}"))["persona"]
        cfg = ficha["channels"].get(d["channel"], {})
        site = site_for(Channel(d["channel"]))
        if cfg.get("via") != "computer" or not site:
            continue
        key = CHANNEL_SITE[Channel(d["channel"])]
        try:
            check_policy(key, write=True)
        except ComputerError as e:
            out.append({"borrador": d["id"], "resultado": str(e)})
            continue
        text = "\n\n".join(d["body"])
        reply = d.get("reply_to") or {}
        kind = "comentar" if reply.get("url") else "publicar"
        page, close = await open_page(d["persona_id"], site, reply.get("url") or cfg.get("page_url") or site.home)
        try:
            run = await drive(page, Run(d["persona_id"], key, goal_for(kind, site, reply.get("url"), cfg.get("handle", "")),
                                        kind, text, d["id"]), llm, model, takeover=takeover, confirm=confirm,
                        gate=gate, on_step=on_step)
        finally:
            await close()
        row = {"borrador": d["id"], "resultado": run.result, "url": run.final_url}
        if run.result == "publicado":
            ev = {k: {"sha256": v["sha256"], "url": v["url"], "ts": v["ts"]} for k, v in run.evidence.items()}
            await api.post(f"/drafts/{d['id']}/published", {"url": run.final_url, "via": "computer",
                                                             "evidencia": ev, "pasos": len(run.steps)})
        out.append(row)
    return out


async def _cmd_cola(a) -> None:
    from playwright.async_api import async_playwright
    llm, model = _llm()
    api = LudusAPI(a.ludus, os.environ.get("LUDUS_ADMIN_TOKEN", ""))
    async with async_playwright() as pw:
        async def open_page(pid, site, url):
            ctx = await open_context(pw, pid, site, headless=a.headless)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto(url)
            return page, ctx.close
        res = await process_queue(api, llm, model, open_page, takeover=_ask_terminal,
                                  confirm=_ask_terminal, limit=a.max)
    print(json.dumps(res, ensure_ascii=False, indent=1))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ludus.computer", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("login", help="abrir la ventana para que inicies sesión una vez")
    p.add_argument("persona"); p.add_argument("sitio", choices=sorted(SITES))
    p = sub.add_parser("leer", help="leer el feed o una URL (no escribe nada)")
    p.add_argument("persona"); p.add_argument("sitio", choices=sorted(SITES)); p.add_argument("url", nargs="?")
    p.add_argument("--headless", action="store_true")
    p = sub.add_parser("cola", help="publicar los borradores aprobados de canales con via=computer")
    p.add_argument("--ludus", default=os.environ.get("LUDUS_URL", "http://127.0.0.1:8000"))
    p.add_argument("--max", type=int, default=3)
    p.add_argument("--headless", action="store_true")
    p = sub.add_parser("estacion", help="servir el Computer para verlo y manejarlo desde el panel")
    p.add_argument("--puerto", type=int, default=8770)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--ludus", default=os.environ.get("LUDUS_URL", ""), help="URL del panel de Ludus (para la cola y el iframe)")
    p.add_argument("--panel", action="append", default=[], help="otro origen que puede embeber la estación")
    p.add_argument("--ventana", action="store_true", help="mostrar también la ventana de Chromium en esta máquina")
    p.add_argument("--publica", default=os.environ.get("LUDUS_COMPUTER_PUBLIC_URL", ""),
                   help="URL HTTPS pública de la estación (la del túnel)")
    sub.add_parser("sitios", help="ver la política de cada sitio")
    a = ap.parse_args(argv)
    if a.cmd == "estacion":
        from .estacion import serve
        return serve(a)
    if a.cmd == "sitios":
        for k, s in SITES.items():
            print(f"{k:11} {s.policy:10} {s.note}")
        return
    try:
        asyncio.run({"login": _cmd_login, "leer": _cmd_leer, "cola": _cmd_cola}[a.cmd](a))
    except ComputerError as e:
        sys.exit(str(e))


def describe() -> list[dict]:
    return [asdict(s) | {"sitio": k, "canal": SITE_CHANNEL[k].value if k in SITE_CHANNEL else None} for k, s in SITES.items()]


if __name__ == "__main__":
    main()

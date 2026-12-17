"""La estación del Computer: el navegador del agente, visible y manejable desde el panel.

    python -m ludus.computer estacion --ludus https://tu-ludus.vercel.app

Levanta un servidor chico (por defecto solo en 127.0.0.1:8770). Cada personaje tiene su Computer
(`Sesion`): su navegador con su perfil, su pantalla y su control. Cada panel mira uno a la vez y
cambia con `mirar`. Transmite la pantalla (screencast de CDP) por WebSocket y recibe de vuelta:

  · órdenes: abrir una cuenta, leer, publicar lo aprobado, detener;
  · el control: «tomar» pausa al agente y te deja usar mouse y teclado; «devolver» lo reanuda;
  · respuestas: el agente pregunta antes de cada envío y cuando necesita que tomes el control.

Ludus pide lecturas por `POST /leer` (herramienta `computer_leer` de los Bots), con el mismo token.

El panel de Ludus la muestra en un iframe (vista Computer). Seguridad:
  · token aleatorio por arranque, que viaja en el fragmento de la URL (#t=…) y nunca en logs;
  · el WebSocket solo acepta conexiones del mismo origen que la página de la estación;
  · solo se deja embeber desde el panel indicado (CSP frame-ancestors);
  · lo que escribís (incluida una contraseña en un login) va directo al navegador: no se guarda.
    Fuera de 127.0.0.1, ponela detrás de HTTPS.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import secrets
import time
from collections import deque
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus, urlparse

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse

from . import computer
from .computer import ComputerError, Run

SPECIAL_KEYS = {"Enter", "Backspace", "Tab", "Escape", "Delete", "ArrowLeft", "ArrowRight", "ArrowUp",
                "ArrowDown", "Home", "End", "PageUp", "PageDown"}
SHORTCUTS = {"Control+a", "Control+c", "Control+v", "Control+x", "Control+z", "Meta+a", "Meta+c", "Meta+v",
             "Meta+x", "Meta+z", "Shift+Tab", "Shift+Enter"}


PERSONA = re.compile(r"^[a-z0-9_]{1,64}$")

# ---------- la barra: direcciones, búsquedas y comandos instantáneos ----------
# Idea tomada de freefall (MIT): lo que se puede hacer sin modelo se hace al instante.

BUSCADOR = "https://duckduckgo.com/?q="
PAGINA = 0.85  # «bajá» mueve casi una pantalla: queda un poco de contexto
_NUM = {"una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}
_INSTANTE = [
    (re.compile(r"^(atr[aá]s|volv[eé]r?|volv[eé])$"), "atras"),
    (re.compile(r"^(adelante|avanz[aá]r?)$"), "adelante"),
    (re.compile(r"^(recarg[aá]r?|actualiz[aá]r?|f5)$"), "recargar"),
    (re.compile(r"^(baj[aá]r?|abajo|scroll|m[aá]s abajo)( (\d+|una|un|dos|tres|cuatro|cinco))?( p[aá]ginas?| veces)?$"), "bajar"),
    (re.compile(r"^(sub[ií]r?|arriba|m[aá]s arriba)( (\d+|una|un|dos|tres|cuatro|cinco))?( p[aá]ginas?| veces)?$"), "subir"),
    (re.compile(r"^(al principio|arriba de todo|inicio de la p[aá]gina)$"), "tope"),
]


def instantaneo(texto: str) -> dict | None:
    """Un comando de la barra que no necesita modelo, o None (entonces es dirección o búsqueda)."""
    t = " ".join(texto.lower().strip().rstrip(".!").split())
    for rx, hacer in _INSTANTE:
        if m := rx.match(t):
            cmd = {"hacer": hacer, "dicho": t}
            if hacer in ("bajar", "subir") and m.group(3):
                n = m.group(3)
                cmd["n"] = min(10, int(n) if n.isdigit() else _NUM[n])
            return cmd
    return None


def parece_url(texto: str) -> bool:
    """«google.com», «https://…», «localhost:3000» sí; «clima en madrid» o «buscar algo» no."""
    t = texto.strip()
    if re.match(r"^https?://", t, re.I):
        return True
    return " " not in t and bool(re.match(r"^[\w.-]+\.[a-z]{2,}(:\d+)?(/.*)?$|^[\w.-]+:\d+(/.*)?$", t, re.I))


class Sesion:
    """El Computer de un personaje: su navegador, su pantalla y quién maneja.
    El agente y la persona lo comparten; los demás personajes tienen el suyo."""

    def __init__(self, station: "Station", persona: str):
        self.st, self.persona = station, persona
        self.ctx = self.page = self.cdp = None
        self.site, self.perfil = "", ""
        self.control = "libre"  # libre | agente | humano
        self.notas: list[str] = []  # correcciones del dueño para la tarea en curso
        self.agent_ok = asyncio.Event()
        self.agent_ok.set()
        self.task: asyncio.Task | None = None
        self.question: dict | None = None
        self._answer: asyncio.Future | None = None
        self.log: deque = deque(maxlen=200)
        self.last_frame: bytes | None = None
        self.ultimo: dict | None = None  # resultado del último trabajo (lo lee POST /leer)
        self.usado = time.monotonic()

    @property
    def llm(self):
        return self.st.llm

    def ocupada(self) -> bool:
        return bool(self.task and not self.task.done()) or self.control == "humano" or self.question is not None

    # ---------- difusión ----------

    def state(self) -> dict:
        st = self.st
        return {"t": "estado", "control": self.control, "persona": self.persona, "sitio": self.site,
                "url": self.page.url if self.page else "", "trabajando": bool(self.task and not self.task.done()),
                "pregunta": self.question, "agente": bool(st.llm), "ludus": bool(st.api),
                "sitios": [{"sitio": k, "label": s.label, "policy": s.policy} for k, s in computer.SITES.items()
                           if s.policy != "prohibido"],
                "sesiones": st.resumen(), "memoria": computer.memoria()}

    async def _send(self, msg: dict | bytes) -> None:
        await self.st._send(self.persona, msg)

    async def broadcast_state(self) -> None:
        await self._send(self.state())
        await self.st._send_resumen(self.persona)

    def _emit(self, msg: dict) -> None:
        self.log.append(msg)
        asyncio.get_running_loop().create_task(self._send(msg))

    # ---------- navegador ----------

    async def open(self, site_key: str, url: str | None = None, write: bool = False, humano: bool = False):
        if humano and url:
            # Lo que escribe una persona en la barra: cualquier sitio público, en el sitio que le corresponde.
            # Si no parece una dirección, se busca (como en cualquier navegador).
            if not parece_url(url):
                url = BUSCADOR + quote_plus(url.removeprefix("buscar ").strip())
            url = url if re.match(r"^https?://", url, re.I) else "https://" + url.lstrip("/")
            cur = computer.SITES.get(site_key)
            if not (cur and cur.domains and computer.on_site(url, cur)):
                site_key = computer.site_for_url(url)
        site = computer.check_policy(site_key, write=write)
        if url and not site.domains:
            if not computer.on_site(url, site) or not await asyncio.to_thread(computer.host_publico, urlparse(url).hostname or ""):
                raise ComputerError("esa dirección no es un sitio público (el Computer no entra a la red interna)")
        elif url and not computer.on_site(url, site):
            raise ComputerError(f"esa URL no es de {site.label}")
        self.usado = time.monotonic()
        await self._send({"t": "info", "texto": f"Abriendo {site.label} para {self.persona}…"})
        if self.ctx and self.site != site_key:
            await self.close()
        if self.ctx is None:
            perfil = str(computer.profile_dir(self.persona, site))
            await self.st._hacer_lugar(self, perfil)
            computer.hay_memoria()
            pw = await self.st._playwright()
            self.ctx = await computer.open_context(pw, self.persona, site, headless=self.st.headless)
            if not site.domains:  # «web»: nada de direcciones internas, ni en redirecciones ni en recursos
                async def solo_publico(route):
                    host = urlparse(route.request.url).hostname or ""
                    if route.request.url.startswith(("http://", "https://")) and not computer.ip_literal_publica(host):
                        await route.abort("blockedbyclient")
                    else:
                        await route.fallback()
                await self.ctx.route("**/*", solo_publico)
            if self.st.on_context:
                await self.st.on_context(self.ctx)
            self.ctx.on("page", lambda p: asyncio.get_running_loop().create_task(self._attach(p)))
            self.site, self.perfil = site_key, perfil
            page = self.ctx.pages[0] if self.ctx.pages else await self.ctx.new_page()
        else:
            page = self.page
        failure = None
        try:
            await page.goto(url or site.home, timeout=45_000)
        except Exception as e:
            failure = e
        await self._attach(page)  # aunque falle la carga, que se vea la pantalla (y el error)
        if failure:
            raise ComputerError(f"{site.label} no cargó: {str(failure).splitlines()[0][:200]}")
        return page

    async def _attach(self, page) -> None:
        if self.cdp:
            try:
                await self.cdp.send("Page.stopScreencast")
                await self.cdp.detach()
            except Exception:
                pass
        self.page = page
        page.on("framenavigated", lambda f: asyncio.get_running_loop().create_task(self.broadcast_state())
                if f == page.main_frame else None)
        self.cdp = await page.context.new_cdp_session(page)
        cdp = self.cdp

        async def ack(sid) -> None:
            try:
                await cdp.send("Page.screencastFrameAck", {"sessionId": sid})
            except Exception:
                pass  # la página se cerró entre el cuadro y el acuse

        def on_frame(p: dict) -> None:
            import base64
            asyncio.get_running_loop().create_task(ack(p["sessionId"]))
            self.last_frame = base64.b64decode(p["data"])
            asyncio.get_running_loop().create_task(self._send(self.last_frame))

        cdp.on("Page.screencastFrame", on_frame)
        try:
            await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 900})
        except Exception:
            # Algunas páginas (p. ej. las de error de Chromium) no aceptan screencast:
            # caemos a una captura por segundo mientras esa página siga en pantalla.
            asyncio.get_running_loop().create_task(self._poll(page))
        # Una página quieta no manda cuadros nuevos: enviamos uno ya.
        await self._snapshot(page)
        await self.broadcast_state()

    async def _snapshot(self, page) -> None:
        try:
            self.last_frame = await page.screenshot(type="jpeg", quality=60)
            await self._send(self.last_frame)
        except Exception:
            pass

    async def _poll(self, page) -> None:
        while self.page is page and not page.is_closed():
            await self._snapshot(page)
            await asyncio.sleep(1)

    async def close(self) -> None:
        if self.ctx:
            try:
                await self.ctx.close()  # el perfil persistente guarda la sesión al cerrar
            except Exception:
                pass
        self.ctx = self.page = self.cdp = None
        self.site = self.perfil = ""
        self.last_frame = None
        await self.broadcast_state()

    # ---------- control compartido ----------

    async def gate(self) -> None:
        await self.agent_ok.wait()

    async def take(self) -> None:
        self.control = "humano"
        self.agent_ok.clear()
        await self.broadcast_state()

    async def give_back(self) -> None:
        self.control = "agente" if self.task and not self.task.done() else "libre"
        self.agent_ok.set()
        await self.broadcast_state()

    async def _ask(self, kind: str, text: str) -> bool:
        self.question = {"tipo": kind, "texto": text}
        self._answer = asyncio.get_running_loop().create_future()
        await self.broadcast_state()
        try:
            return bool(await self._answer)
        finally:
            self.question, self._answer = None, None
            await self.broadcast_state()

    async def ask_takeover(self, text: str) -> bool:
        await self.take()
        ok = await self._ask("control", text)
        await self.give_back()
        return ok

    async def ask_confirm(self, text: str) -> bool:
        return await self._ask("confirmar", text)

    def answer(self, value: bool) -> None:
        if self._answer and not self._answer.done():
            self._answer.set_result(value)

    # ---------- trabajos del agente ----------

    def _need_agent(self) -> None:
        if not self.llm:
            raise ComputerError("la estación no tiene LLM: definí LUDUS_LLM_BASE_URL y LUDUS_LLM_API_KEY")
        if self.task and not self.task.done():
            raise ComputerError(f"el agente ya está trabajando en el Computer de {self.persona}")

    def nota(self, texto: str) -> None:
        """Una corrección del dueño para el agente, a mitad de tarea (idea de Skydive). Entra en el paso siguiente."""
        texto = " ".join(str(texto).split())[:computer.NOTA_LARGO]
        if not texto:
            return
        if not (self.task and not self.task.done()):
            raise ComputerError("no hay una tarea en curso: la nota es para corregir al agente mientras trabaja")
        self.notas = (self.notas + [texto])[-computer.NOTAS_MAX:]
        self._emit({"t": "info", "texto": f"✎ Nota para el agente: {texto}"})

    def _start(self, coro) -> None:
        self.notas = []

        async def wrapped():
            if self.control != "humano":  # si lo tenés vos, el agente espera a que lo devuelvas
                self.control = "agente"
                self.agent_ok.set()
            await self.broadcast_state()
            try:
                await coro
            except asyncio.CancelledError:
                self.ultimo = {"resultado": "detenido"}
                self._emit({"t": "resultado", "texto": "detenido"})
            except Exception as e:
                self.ultimo = {"resultado": "error", "error": f"{type(e).__name__}: {str(e)[:300]}"}
                self._emit({"t": "error", "texto": self.ultimo["error"]})
            finally:
                self.control = "libre"
                self.notas = []
                self.agent_ok.set()
                self.usado = time.monotonic()
                await self.broadcast_state()
        self.ultimo = None
        self.task = asyncio.get_running_loop().create_task(wrapped())

    def _step(self, step: dict) -> None:
        self._emit({"t": "paso"} | step)

    async def read(self, site_key: str, url: str | None, pedido_por: str = "") -> asyncio.Task:
        self._need_agent()
        page = await self.open(site_key, url)
        site = computer.SITES[site_key]
        if pedido_por:
            self._emit({"t": "info", "texto": f"Lectura pedida por {pedido_por}"})

        async def job():
            run = await computer.drive(page, Run(self.persona, site_key, computer.goal_for("leer", site, url), "leer"),
                                       self.llm, self.st.model, takeover=self.ask_takeover, confirm=self.ask_confirm,
                                       gate=self.gate, on_step=self._step, notas=lambda: self.notas)
            self.ultimo = {"resultado": run.result, "lectura": run.read[:20_000], "url": run.final_url or page.url,
                           "tiempos": run.tiempos}
            self._emit({"t": "resultado", "texto": run.result, "lectura": run.read[:3000], "tiempos": run.tiempos})
        self._start(job())
        return self.task

    async def radar(self, que: str, pedido_por: str = "") -> asyncio.Task:
        """Radar de LinkedIn: abre tu feed o tus sugerencias y junta candidatos. No usa el LLM ni toca botones."""
        if que not in computer.RADAR_URLS:
            raise ComputerError("radar: «posteos» o «personas»")
        if self.control == "humano" or (self.task and not self.task.done()):
            raise ComputerError("su Computer está ocupado (lo estás usando vos o está trabajando): probá en un rato")
        page = await self.open("linkedin", computer.RADAR_URLS[que])
        self._emit({"t": "info", "texto": f"Radar: mirando {que}" + (f", pedido por {pedido_por}" if pedido_por else "")})

        async def job():
            self.ultimo = await computer.radar(page, que, gate=self.gate)
            n = len(self.ultimo.get("items", []))
            self._emit({"t": "resultado", "texto": f"radar: {n} candidatos" if self.ultimo["resultado"] == "leido"
                        else "radar: hay que iniciar sesión en LinkedIn"})
        self._start(job())
        return self.task

    async def queue(self, limit: int = 3, ensayo: bool = False) -> None:
        """Publica lo aprobado de este personaje (canales con via: computer). Con `ensayo`, llega hasta «enviar» y no publica."""
        self._need_agent()
        if not self.st.api:
            raise ComputerError("la estación no conoce Ludus: arrancala con --ludus y LUDUS_ADMIN_TOKEN")

        async def open_page(pid, site, url):
            key = next(k for k, s in computer.SITES.items() if s is site)
            page = await self.open(key, url, write=True)

            async def noop():
                pass
            return page, noop

        async def job():
            res = await computer.process_queue(self.st.api, self.llm, self.st.model, open_page, takeover=self.ask_takeover,
                                               confirm=self.ask_confirm, limit=limit, gate=self.gate, on_step=self._step,
                                               persona=self.persona, ensayo=ensayo, notas=lambda: self.notas)
            self.ultimo = {"resultado": f"cola: {len(res)} borrador(es)", "cola": res}
            self._emit({"t": "resultado", "texto": self.ultimo["resultado"], "cola": res})
        self._start(job())

    async def stop_task(self) -> None:
        if self.task and not self.task.done():
            self.answer(False)
            self.task.cancel()
            try:
                await self.task
            except BaseException:
                pass

    # ---------- entrada de la persona ----------

    async def human_input(self, m: dict) -> None:
        if not self.page:
            return
        if self.control == "agente":
            # Tocar es tomar (idea de Skydive): un clic, una tecla o la rueda pausan al agente en `gate()` y llegan.
            # Mover el mouse no cuenta.
            if m.get("t") == "mouse" and m.get("kind") == "move":
                return
            await self.take()
            self._emit({"t": "info", "texto": "Tomaste el control: el agente quedó en pausa. «Devolver al agente» lo reanuda."})
        self.usado = time.monotonic()
        vp = self.page.viewport_size or {"width": 1280, "height": 900}
        t = m.get("t")
        if t == "mouse":
            x = max(0.0, min(1.0, float(m.get("x", 0)))) * vp["width"]
            y = max(0.0, min(1.0, float(m.get("y", 0)))) * vp["height"]
            kind = m.get("kind")
            btn = m.get("button", "left") if m.get("button") in ("left", "right", "middle") else "left"
            if kind == "click":
                await self.page.mouse.click(x, y, button=btn, click_count=int(m.get("clicks", 1)) or 1)
            elif kind == "move":
                await self.page.mouse.move(x, y)
            elif kind == "wheel":
                await self.page.mouse.move(x, y)
                await self.page.mouse.wheel(float(m.get("dx", 0)), float(m.get("dy", 0)))
        elif t == "texto":
            await self.page.keyboard.insert_text(str(m.get("text", ""))[:5000])
        elif t == "tecla":
            key = str(m.get("key", ""))
            if key in SPECIAL_KEYS or key in SHORTCUTS:
                await self.page.keyboard.press(key)
        elif t == "ir":
            url = str(m.get("url", "")).strip()
            if (ya := instantaneo(url)) is not None:
                await self._instantaneo(ya)
                return
            site = computer.SITES.get(self.site)
            if site and site.domains and computer.on_site(url, site):
                await self.page.goto(url)
            elif url:  # otro sitio: se abre en el que le corresponde (o en «web»)
                await self.open(self.site or "web", url, humano=True)
        elif t == "atras":
            await self.page.go_back()

    async def _instantaneo(self, cmd: dict) -> None:
        """Comandos de la barra que no necesitan modelo ni red (idea de freefall): atrás, bajá, recargar…"""
        page, h = self.page, cmd["hacer"]
        alto = (page.viewport_size or {"height": 900})["height"]
        if h == "atras":
            await page.go_back()
        elif h == "adelante":
            await page.go_forward()
        elif h == "recargar":
            await page.reload()
        elif h in ("bajar", "subir"):
            await page.mouse.wheel(0, (1 if h == "bajar" else -1) * alto * PAGINA * cmd.get("n", 1))
        elif h == "tope":
            await page.evaluate("() => window.scrollTo(0, 0)")
        self._emit({"t": "info", "texto": f"⚡ {cmd['dicho']}"})

    async def handle(self, m: dict) -> None:
        t = m.get("t")
        if t == "abrir":
            await self.open(m.get("sitio") or "web", (m.get("url") or "").strip() or None, humano=True)
        elif t == "leer":
            await self.read(m["sitio"], m.get("url") or None)
        elif t == "cola":
            await self.queue(int(m.get("max", 3)), ensayo=bool(m.get("ensayo")))
        elif t == "tomar":
            await self.take()
        elif t == "devolver":
            await self.give_back()
        elif t == "responder":
            self.answer(bool(m.get("valor")))
        elif t == "detener":
            await self.stop_task()
        elif t == "nota":
            self.nota(m.get("texto", ""))
        elif t == "cerrar":
            await self.stop_task()
            await self.close()
        elif t in ("mouse", "texto", "tecla", "ir", "atras"):
            await self.human_input(m)


class Station:
    """Un Computer por personaje. Cada panel conectado mira uno a la vez (`mirar`)."""

    def __init__(self, llm=None, model: str = "", api=None, headless: bool = True,
                 on_context: Callable[[Any], Awaitable[None]] | None = None, max_abiertas: int | None = None):
        self.llm, self.model, self.api, self.headless = llm, model, api, headless
        self.on_context = on_context  # para tests: interceptar rutas
        self.max_abiertas = max_abiertas or int(os.environ.get("LUDUS_COMPUTER_MAX", "4"))
        self.pw = None
        self.sesiones: dict[str, Sesion] = {}
        self.mira: dict[Any, str] = {}  # cliente → personaje que está mirando

    def sesion(self, persona: str) -> Sesion:
        persona = str(persona or "").strip()
        if not PERSONA.match(persona):
            raise ComputerError("personaje inválido: minúsculas, números y _")
        if persona not in self.sesiones:
            if len(self.sesiones) >= 50:
                raise ComputerError("demasiados Computers en esta estación")
            self.sesiones[persona] = Sesion(self, persona)
        return self.sesiones[persona]

    def resumen(self) -> list[dict]:
        return [{"persona": s.persona, "sitio": s.site, "abierta": bool(s.ctx), "control": s.control,
                 "trabajando": bool(s.task and not s.task.done()), "pregunta": s.question is not None}
                for s in self.sesiones.values() if s.ctx or s.task or s.question]

    async def _playwright(self):
        if self.pw is None:
            from playwright.async_api import async_playwright
            self.pw = await async_playwright().start()
        return self.pw

    async def _hacer_lugar(self, para: Sesion, perfil: str) -> None:
        """Un perfil de navegador no se abre dos veces (LinkedIn usa el tuyo para todos) y hay un tope
        de navegadores abiertos: se cierra el que esté libre hace más tiempo; si están todos ocupados, no."""
        for s in list(self.sesiones.values()):
            if s is not para and s.ctx and s.perfil == perfil:
                if s.ocupada():
                    raise ComputerError(f"ese perfil está en uso en el Computer de {s.persona}: esperá o cerralo")
                await s.close()
        abiertas = [s for s in self.sesiones.values() if s.ctx and s is not para]
        while len(abiertas) >= self.max_abiertas:
            libres = sorted((s for s in abiertas if not s.ocupada()), key=lambda s: s.usado)
            if not libres:
                raise ComputerError(f"hay {len(abiertas)} Computers trabajando (tope LUDUS_COMPUTER_MAX): esperá a que uno termine")
            await libres[0].close()
            abiertas.remove(libres[0])

    # ---------- clientes ----------

    async def _send(self, persona: str, msg: dict | bytes) -> None:
        for c, p in list(self.mira.items()):
            if p != persona:
                continue
            try:
                await (c.send_bytes(msg) if isinstance(msg, bytes) else c.send_json(msg))
            except Exception:
                self.mira.pop(c, None)

    async def _send_resumen(self, persona: str) -> None:
        msg = {"t": "sesiones", "lista": self.resumen()}
        for c, p in list(self.mira.items()):
            if p == persona:
                continue  # ese ya lo recibió dentro de su estado
            try:
                await c.send_json(msg)
            except Exception:
                self.mira.pop(c, None)

    async def join(self, client, persona: str) -> None:
        s = self.sesion(persona)
        self.mira[client] = s.persona
        await client.send_json(s.state())
        for m in list(s.log)[-40:]:
            await client.send_json(m)
        if s.last_frame:
            await client.send_bytes(s.last_frame)

    def leave(self, client) -> None:
        self.mira.pop(client, None)

    async def handle(self, client, m: dict) -> None:
        t = m.get("t")
        try:
            if t == "mirar" or (m.get("persona") and m.get("persona") != self.mira.get(client)):
                await self.join(client, m.get("persona", ""))
                if t == "mirar":
                    return
            s = self.sesion(self.mira.get(client, ""))
            await s.handle(m)
        except (ComputerError, KeyError, ValueError) as e:
            await client.send_json({"t": "error", "texto": str(e)})
        except Exception as e:  # p. ej. el sitio no carga: se avisa sin tumbar la conexión
            await client.send_json({"t": "error", "texto": f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"})

    async def leer(self, persona: str, sitio: str, url: str | None, espera: float, pedido_por: str = "") -> dict:
        """Lo que pide Ludus por HTTP (la herramienta computer_leer de un Bot). Solo en sitios donde el
        Computer puede actuar; la lectura se ve en vivo en su Computer y respeta el takeover."""
        site = computer.check_policy(sitio, write=False)
        if site.policy not in computer.RUNNABLE:
            raise ComputerError(f"{site.label}: un Bot no usa el Computer acá ({site.policy}). {site.note}")
        s = self.sesion(persona)
        task = await s.read(sitio, url, pedido_por)
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=espera)
        except asyncio.TimeoutError:
            msg = "esperando que tomes el control en su Computer" if s.question else "todavía leyendo"
            return {"resultado": "sigue", "detalle": msg}
        return s.ultimo or {"resultado": "sin resultado"}

    async def radar(self, persona: str, que: str, espera: float, pedido_por: str = "") -> dict:
        """El radar de LinkedIn de un Bot (herramienta radar_linkedin). Solo lee: nunca hace clic en nada."""
        site = computer.check_policy("linkedin", write=False)
        if site.policy not in computer.RUNNABLE:
            raise ComputerError(f"{site.label}: el Computer no actúa acá ({site.policy})")
        s = self.sesion(persona)
        task = await s.radar(que, pedido_por)
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=espera)
        except asyncio.TimeoutError:
            return {"resultado": "sigue", "detalle": "todavía mirando"}
        return s.ultimo or {"resultado": "sin resultado"}

    async def shutdown(self) -> None:
        for s in list(self.sesiones.values()):
            await s.stop_task()
            await s.close()
        if self.pw:
            await self.pw.stop()
            self.pw = None


# ---------- servidor ----------

LOOPBACK = ("127.0.0.1", "localhost", "::1")


# ---------- integrada en Ludus (NaN, Docker): sin otra máquina ----------

def integrable() -> bool:
    """¿Puede Ludus llevar su propia estación? Hace falta Playwright con su Chromium (la imagen de la raíz los trae)
    y un proceso que siga vivo (no Vercel). LUDUS_COMPUTER=0 la apaga."""
    if os.environ.get("LUDUS_COMPUTER", "1") == "0" or os.environ.get("VERCEL"):
        return False
    try:
        import playwright.async_api  # noqa: F401
        import websockets  # noqa: F401  (uvicorn lo necesita para el WebSocket)
    except ImportError:
        return False
    return True


def token_integrado(admin_token: str) -> str:
    """El token de la estación integrada: LUDUS_COMPUTER_TOKEN si está, si no uno derivado del token del dueño
    (nunca se imprime; el panel lo pide a /computer/acceso con su token). Sin token del dueño, uno al azar."""
    import base64
    import hashlib
    if len(os.environ.get("LUDUS_COMPUTER_TOKEN", "")) >= 24:
        return os.environ["LUDUS_COMPUTER_TOKEN"]
    if not admin_token:
        return secrets.token_urlsafe(32)
    mac = hmac.new(admin_token.encode(), b"ludus/computer/v1", hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")
DEFAULT_PERSONA = "joaquin_galturn"


def origin_of(url: str) -> str:
    u = urlparse(url or "")
    return f"{u.scheme}://{u.netloc}" if u.scheme in ("http", "https") and u.netloc else ""


def resolve_token(host: str) -> tuple[str, bool]:
    """Devuelve (token, generado). Fuera de esta máquina el token es obligatorio, fijo y largo:
    si cambiara en cada reinicio, el panel perdería la estación; si fuera corto, se podría adivinar."""
    tok = os.environ.get("LUDUS_COMPUTER_TOKEN", "")
    if host in LOOPBACK:
        return (tok, False) if tok else (secrets.token_urlsafe(18), True)
    if len(tok) < 24:
        raise SystemExit("Para escuchar fuera de 127.0.0.1 definí LUDUS_COMPUTER_TOKEN (24+ caracteres; "
                         "por ejemplo: python -c 'import secrets; print(secrets.token_urlsafe(32))').")
    return tok, False


def create_app(station: Station, token: str, panel_origins: list[str], public_origin: str = ""):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_):
        yield
        await station.shutdown()

    app = FastAPI(title="Ludus · estación del Computer", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    ancestors = " ".join(["'self'"] + [o for o in panel_origins if o])

    @app.get("/", response_class=HTMLResponse)
    def page():
        return HTMLResponse(PAGE, headers={
            "Content-Security-Policy": f"default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                                       f"script-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; "
                                       f"frame-ancestors {ancestors}",
            "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    @app.get("/salud")
    def health(request: Request):
        # El panel consulta si la estación está en línea; no expone nada más.
        origin = request.headers.get("origin", "")
        headers = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if origin in panel_origins else {}
        return JSONResponse({"ok": True, "estacion": "ludus"}, headers=headers)

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        host = socket.headers.get("host", "")
        origin = socket.headers.get("origin", "")
        # Solo desde la página de la propia estación (directa o por el túnel).
        if origin and urlparse(origin).netloc != host and origin != public_origin:
            await socket.close(code=4403)
            return
        await socket.accept()
        try:
            hello = json.loads(await asyncio.wait_for(socket.receive_text(), timeout=10))
        except Exception:
            await socket.close(code=4401)
            return
        if hello.get("t") != "hola" or not hmac.compare_digest(str(hello.get("token", "")), token):
            await asyncio.sleep(1)  # frena a quien pruebe tokens
            await socket.close(code=4401)
            return
        persona = str(hello.get("persona") or "")
        try:
            await station.join(socket, persona if PERSONA.match(persona) else DEFAULT_PERSONA)
            while True:
                msg = json.loads(await socket.receive_text())
                if isinstance(msg, dict):
                    await station.handle(socket, msg)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            station.leave(socket)

    @app.post("/leer")
    async def leer(request: Request):
        """Ludus pide una lectura en el Computer de un personaje (herramienta computer_leer de su Bot).
        Va con el mismo token; desde un navegador no se puede llamar (no hay CORS)."""
        if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {token}"):
            await asyncio.sleep(1)
            return JSONResponse({"error": "token inválido"}, status_code=401)
        try:
            b = await request.json()
            espera = max(1.0, min(float(b.get("espera", 240)), 600.0))
            return await station.leer(str(b.get("persona", "")), str(b.get("sitio", "")), b.get("url") or None,
                                      espera, pedido_por=str(b.get("pedido_por", ""))[:80])
        except (ComputerError, ValueError, TypeError, AttributeError) as e:
            return JSONResponse({"error": str(e)[:300]}, status_code=409)

    @app.post("/radar")
    async def radar(request: Request):
        """El radar de LinkedIn de un Bot, para una estación aparte. Mismo token que /leer."""
        if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {token}"):
            await asyncio.sleep(1)
            return JSONResponse({"error": "token inválido"}, status_code=401)
        try:
            b = await request.json()
            espera = max(1.0, min(float(b.get("espera", 120)), 300.0))
            return await station.radar(str(b.get("persona", "")), str(b.get("que", "")), espera,
                                       pedido_por=str(b.get("pedido_por", ""))[:80])
        except (ComputerError, ValueError, TypeError, AttributeError) as e:
            return JSONResponse({"error": str(e)[:300]}, status_code=409)

    return app


def serve(args) -> None:
    import uvicorn
    token, generated = resolve_token(args.host)
    public = origin_of(args.publica)
    llm = model = None
    try:
        llm, model = computer._llm()
    except SystemExit:
        print("Aviso: sin LLM (LUDUS_LLM_BASE_URL/API_KEY). Podés abrir cuentas y tomar el control; el agente no.")
    api = computer.LudusAPI(args.ludus, os.environ.get("LUDUS_ADMIN_TOKEN", "")) if args.ludus else None
    origins = [o for o in (origin_of(u) for u in [args.ludus, *args.panel]) if o]
    station = Station(llm, model or "", api, headless=not args.ventana)
    app = create_app(station, token, origins, public)
    base = public or f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.puerto}"
    if args.host not in LOOPBACK and not public.startswith("https://"):
        print("Ojo: la estación escucha fuera de esta máquina sin URL pública HTTPS (--publica). Usá un túnel.")
    # Un token elegido por vos no se imprime: los logs de un servidor no son lugar para secretos.
    shown = f"{base}/#t={token}" if generated else f"{base}/#t=<tu LUDUS_COMPUTER_TOKEN>"
    print(f"\nEstación lista. En el panel de Ludus (vista Computer), conectá:\n\n  {shown}\n", flush=True)
    uvicorn.run(app, host=args.host, port=args.puerto, log_level="warning", proxy_headers=True,
                forwarded_allow_ips="*" if public else "127.0.0.1")


PAGE = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ludus · Computer</title>
<style>
  :root { color-scheme: dark; --bg:#14120f; --card:#1d1a16; --line:#332e26; --ink:#ece6da; --muted:#a39b8b; --gold:#c9a227; --ok:#5fb98a; --bad:#e0685c; --warn:#e2a23b }
  [hidden] { display:none !important }
  * { box-sizing:border-box } body { margin:0; font:14px/1.5 system-ui,sans-serif; background:var(--bg); color:var(--ink) }
  .bar { display:flex; gap:8px; flex-wrap:wrap; align-items:center; padding:10px 12px; border-bottom:1px solid var(--line) }
  button, input, select { font:inherit; color:var(--ink); background:var(--card); border:1px solid var(--line); border-radius:8px; padding:6px 10px }
  button { cursor:pointer } button:disabled { opacity:.4; cursor:not-allowed } button.gold { background:var(--gold); color:#16130a; border-color:var(--gold); font-weight:600 }
  .pill { border-radius:999px; padding:2px 10px; border:1px solid var(--line); font-size:12px }
  .pill.agente { color:var(--warn); border-color:var(--warn) } .pill.humano { color:var(--ok); border-color:var(--ok) }
  .wrap { display:grid; grid-template-columns:minmax(0,1fr) 300px; gap:12px; padding:12px }
  @media (max-width:900px) { .wrap { grid-template-columns:1fr } }
  .screen { position:relative; background:#000; border:1px solid var(--line); border-radius:10px; overflow:hidden; outline:none }
  .screen.humano { border-color:var(--ok); box-shadow:0 0 0 2px color-mix(in srgb, var(--ok) 40%, transparent) }
  .screen img { display:block; width:100%; height:auto; user-select:none; -webkit-user-drag:none }
  .screen .empty { padding:80px 20px; text-align:center; color:var(--muted) }
  .side { display:flex; flex-direction:column; gap:12px }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px }
  .q { border-color:var(--gold) } .q p { white-space:pre-wrap; margin:0 0 10px }
  .log { max-height:46vh; overflow:auto; font-size:12px; color:var(--muted) } .log div { padding:3px 0; border-bottom:1px solid var(--line) }
  .err { color:var(--bad) } .url { color:var(--muted); font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:40ch }
  .hint { color:var(--muted); font-size:12px }
</style></head><body>
<div class="bar">
  <b style="letter-spacing:.2em;color:var(--gold)">COMPUTER</b>
  <span id="ctl" class="pill">desconectado</span>
  <input id="persona" value="joaquin_galturn" size="16" aria-label="personaje" list="personas">
  <datalist id="personas"></datalist>
  <select id="sitio" aria-label="sitio"></select>
  <input id="url" placeholder="Dirección, búsqueda o «bajá», «atrás», «recargar»" size="34" aria-label="URL">
  <button id="abrir">Abrir</button>
  <button id="leer">Leer (agente)</button>
  <button id="cola" class="gold">Publicar lo aprobado</button>
  <label title="Llega hasta «enviar», lo marca en la pantalla y no publica"><input type="checkbox" id="ensayo"> ensayo</label>
  <button id="detener">Detener</button>
  <span id="where" class="url"></span>
</div>
<div class="bar" id="otros" hidden style="padding-top:0;border:none"></div>
<div class="wrap">
  <div>
    <div id="screen" class="screen" tabindex="0"><div class="empty" id="empty">Abrí una cuenta para ver su navegador.</div><img id="img" alt="Pantalla del Computer" hidden></div>
    <div class="bar" style="border:none;padding:8px 0">
      <button id="tomar">Tomar el control</button><button id="devolver">Devolver al agente</button>
      <button id="atras">← Atrás</button><button id="cerrar">Cerrar navegador</button>
      <span class="hint">Hacé clic en la pantalla y escribí: si el agente está trabajando, tocar lo pausa. Esc dos veces lo detiene. Pegar (Ctrl+V) también funciona.</span>
      <span class="hint" id="mem"></span>
    </div>
  </div>
  <div class="side">
    <div id="q" class="card q" hidden><p id="qtext"></p><button id="si" class="gold"></button> <button id="no"></button></div>
    <div class="card" id="notaCard" hidden><b>Corregir al agente</b>
      <input id="nota" maxlength="500" placeholder="p. ej. «no, la segunda publicación»" aria-label="Nota para el agente" style="width:100%;margin:6px 0">
      <button id="mandarNota">Mandar</button> <span class="hint">La ve en el paso siguiente. No cambia el texto aprobado.</span></div>
    <div class="card"><b>Lo que hace</b><div id="log" class="log"></div></div>
    <div class="card" id="leido" hidden><b>Lo que leyó</b><div id="lectura" class="log" style="white-space:pre-wrap"></div></div>
  </div>
</div>
<script>
const $ = s => document.querySelector(s);
const hp = new URLSearchParams(location.hash.slice(1)), token = hp.get("t") || "";
if (hp.get("p")) $("#persona").value = hp.get("p");
const fijo = hp.get("p") && hp.get("fijo") === "1";  // embebida en la ficha de un Bot: solo su Computer
if (fijo) $("#persona").disabled = true;
let ws, st = {}, lastUrl = null, moveAt = 0, abrirUna = hp.get("u");
const send = m => ws && ws.readyState === 1 && ws.send(JSON.stringify(m));
const line = (txt, cls) => { const d = document.createElement("div"); d.textContent = txt; if (cls) d.className = cls; $("#log").prepend(d); };
function connect() {
  ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + location.pathname.replace(/\/+$/, "") + "/ws");
  ws.binaryType = "blob";
  ws.onopen = () => { send({ t: "hola", token, persona: $("#persona").value.trim() });
    // Abierta desde una sugerencia del radar (#u=…): ir ahí una sola vez, no en cada reconexión.
    if (abrirUna) { send({ t: "abrir", persona: $("#persona").value.trim(), sitio: "web", url: abrirUna }); abrirUna = null; } };
  ws.onclose = e => { $("#ctl").textContent = e.code === 4401 ? "token inválido" : "desconectado"; $("#ctl").className = "pill"; if (e.code !== 4401) setTimeout(connect, 2000); };
  ws.onmessage = ev => {
    if (ev.data instanceof Blob) {
      const u = URL.createObjectURL(ev.data); $("#img").src = u; $("#img").hidden = false; $("#empty").hidden = true;
      if (lastUrl) URL.revokeObjectURL(lastUrl); lastUrl = u; return;
    }
    const m = JSON.parse(ev.data);
    if (m.t === "estado") { if (m.persona !== $("#persona").value.trim()) $("#log").replaceChildren(); return paint(m); }
    if (m.t === "sesiones") return others(m.lista);
    if (m.t === "paso") line((m.error ? "✕ " : "→ ") + m.accion + (m.ref ? " [" + m.ref + "]" : "") + (m.url ? " " + m.url : "") + (m.motivo ? ": " + m.motivo : "") + (m.lote ? " · " + m.lote : "") + (m.compuerta ? " (" + m.compuerta + ")" : "") + (m.ms ? " · modelo " + (m.ms.modelo / 1000).toFixed(1) + " s" : "") + (m.error ? " — " + m.error : ""), m.error ? "err" : "");
    if (m.t === "error") line("Error: " + m.texto, "err");
    if (m.t === "info") line(m.texto);
    if (m.t === "resultado") { line("✓ " + m.texto + (m.tiempos && m.tiempos.llamadas ? " · " + m.tiempos.llamadas + " llamada(s) al modelo, " + ((m.tiempos.ver + m.tiempos.modelo + m.tiempos.hacer) / 1000).toFixed(1) + " s" : "")); if (m.lectura) { $("#leido").hidden = false; $("#lectura").textContent = m.lectura; } if (m.cola) m.cola.forEach(r => line("  " + r.borrador + ": " + r.resultado)); }
  };
}
function others(lista) {
  const box = $("#otros"), mine = $("#persona").value.trim();
  const dl = $("#personas"); lista.forEach(s => { if (![...dl.options].some(o => o.value === s.persona)) dl.append(new Option(s.persona, s.persona)); });
  const rest = fijo ? [] : lista.filter(s => s.persona !== mine);
  box.hidden = !rest.length; box.replaceChildren();
  if (!rest.length) return;
  const lbl = document.createElement("span"); lbl.className = "hint"; lbl.textContent = "Otros Computers:"; box.append(lbl);
  rest.forEach(s => { const b = document.createElement("button");
    b.textContent = s.persona + (s.pregunta ? " · ⚠ te pregunta" : s.trabajando ? " · trabajando" : s.sitio ? " · " + s.sitio : "");
    b.onclick = () => { $("#persona").value = s.persona; $("#img").hidden = true; $("#empty").hidden = false; send({ t: "mirar", persona: s.persona }); };
    box.append(b); });
}
function paint(m) {
  st = m; if (m.persona && !fijo) $("#persona").value = m.persona;
  others(m.sesiones || []);
  if (!m.url) { $("#img").hidden = true; $("#empty").hidden = false; }
  const names = { libre: "libre", agente: "el agente maneja", humano: "manejás vos" };
  $("#ctl").textContent = names[m.control] || m.control; $("#ctl").className = "pill " + m.control;
  $("#screen").className = "screen " + m.control;
  $("#where").textContent = m.url ? (m.persona + " · " + m.url) : "";
  if (m.url && document.activeElement !== $("#url")) $("#url").value = m.url === "about:blank" ? "" : m.url;
  if (m.sitio && [...$("#sitio").options].some(o => o.value === m.sitio)) $("#sitio").value = m.sitio;
  $("#mem").textContent = m.memoria ? `· Memoria: ${m.memoria.uso_mb} de ${m.memoria.limite_mb} MB` : "";
  const sel = $("#sitio");
  if (!sel.options.length) { m.sitios.forEach(s => sel.append(new Option(s.label + (s.policy === "usar_api" ? " (a mano)" : ""), s.sitio)));
    if (!m.sitio) sel.value = hp.get("s") || "web"; }
  const agenteAca = (m.sitios.find(s => s.sitio === sel.value) || {}).policy;
  $("#leer").disabled = !m.agente || m.trabajando || !["permitido", "tu_cuenta"].includes(agenteAca); $("#cola").disabled = !m.agente || !m.ludus || m.trabajando;
  $("#cola").title = m.ludus ? "" : "Arrancá la estación con --ludus";
  $("#notaCard").hidden = !m.trabajando;
  $("#detener").disabled = !m.trabajando; $("#tomar").disabled = m.control === "humano" || !m.url; $("#devolver").disabled = m.control !== "humano";
  const q = m.pregunta;
  $("#q").hidden = !q;
  if (q) {
    $("#qtext").textContent = q.texto;
    $("#si").textContent = q.tipo === "confirmar" ? "Sí, publicar" : "Listo, sigue el agente";
    $("#no").textContent = "Cancelar";
  }
}
const sel = () => ({ persona: $("#persona").value.trim(), sitio: $("#sitio").value, url: $("#url").value.trim() });
$("#abrir").onclick = () => send({ t: "abrir", ...sel() });
$("#url").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); send({ t: st.url ? "ir" : "abrir", ...sel() }); } });
$("#sitio").addEventListener("change", () => { $("#url").value = ""; if (st.sitios) paint(st); });
$("#leer").onclick = () => send({ t: "leer", ...sel() });
$("#cola").onclick = () => send({ t: "cola", persona: $("#persona").value.trim(), ensayo: $("#ensayo").checked });
$("#persona").addEventListener("change", () => send({ t: "mirar", persona: $("#persona").value.trim() }));
$("#detener").onclick = () => send({ t: "detener" });
$("#tomar").onclick = () => { send({ t: "tomar" }); $("#screen").focus(); };
$("#devolver").onclick = () => send({ t: "devolver" });
$("#atras").onclick = () => send({ t: "atras" });
$("#cerrar").onclick = () => confirm("¿Cerrar el navegador? La sesión queda guardada.") && send({ t: "cerrar" });
$("#si").onclick = () => send({ t: "responder", valor: true });
$("#no").onclick = () => send({ t: "responder", valor: false });
const pos = e => { const r = $("#img").getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height }; };
// Tocar la pantalla mientras trabaja el agente lo pausa (lo decide la estación); mover el mouse no.
const mine = () => true;
const mandarNota = () => { const t = $("#nota").value.trim(); if (t) { send({ t: "nota", texto: t }); $("#nota").value = ""; } };
$("#mandarNota").onclick = mandarNota;
$("#nota").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); mandarNota(); } });
let escAt = 0;
$("#img").addEventListener("click", e => { if (!mine()) return; $("#screen").focus(); send({ t: "mouse", kind: "click", clicks: e.detail > 1 ? 2 : 1, ...pos(e) }); });
$("#img").addEventListener("contextmenu", e => { e.preventDefault(); if (mine()) send({ t: "mouse", kind: "click", button: "right", ...pos(e) }); });
$("#img").addEventListener("mousemove", e => { if (st.control === "agente" || Date.now() - moveAt < 60) return; moveAt = Date.now(); send({ t: "mouse", kind: "move", ...pos(e) }); });
$("#img").addEventListener("wheel", e => { if (!mine()) return; e.preventDefault(); send({ t: "mouse", kind: "wheel", dx: e.deltaX, dy: e.deltaY, ...pos(e) }); }, { passive: false });
$("#screen").addEventListener("keydown", e => {
  if (!mine()) return;
  if (e.key === "Escape" && st.trabajando) {  // Esc dos veces: detener al agente
    if (Date.now() - escAt < 800) { send({ t: "detener" }); escAt = 0; e.preventDefault(); return; }
    escAt = Date.now();
  }
  const mod = (e.ctrlKey ? "Control+" : "") + (e.metaKey ? "Meta+" : "") + (e.shiftKey && e.key.length > 1 ? "Shift+" : "");
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v") return;  // lo maneja «paste»
  if (e.key.length === 1 && !e.ctrlKey && !e.metaKey) { send({ t: "texto", text: e.key }); e.preventDefault(); return; }
  send({ t: "tecla", key: mod + (e.key.length === 1 ? e.key.toLowerCase() : e.key) }); e.preventDefault();
});
$("#screen").addEventListener("paste", e => { if (!mine()) return; const t = e.clipboardData.getData("text"); if (t) send({ t: "texto", text: t }); e.preventDefault(); });
connect();
</script></body></html>
"""

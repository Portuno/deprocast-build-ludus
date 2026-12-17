"""API de Ludus (FastAPI) + panel de revisión en /."""
from __future__ import annotations

import asyncio
import hmac
import os
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel

from . import dashboard as dashboard_page
from . import archivos, bots, cards, computer, casa, connections, cuentas, estacion, llaves, radar, rodaje, governance, mcp, memoria, mudanza, permisos, personas, pipeline, plan, seed, shell, telegram, vault
from .portraits import PORTRAITS
from .config import Settings, get_settings, on_vercel
from .db import PENDING, Store
from .llm import LLM, BudgetedLLM, FakeLLM, OpenAICompatibleLLM
from .models import Channel, Decision, DecisionKind, Event, ManualPublication, Mode, Persona


class ModeChange(BaseModel):
    mode: Mode
    actor: str = "operador"
    reason: str = ""


class KillSwitch(BaseModel):
    on: bool
    actor: str = "operador"


class BotMessage(BaseModel):
    texto: str
    esperar: bool = False  # True: contesta con la respuesta (sirve en Vercel y para otros agentes)
    actor: str = "operador"


class RoutineIn(BaseModel):
    nombre: str | None = None
    cron: str | None = None  # 5 campos, en la zona horaria del personaje
    tarea: str | None = None
    activa: bool | None = None
    actor: str = "operador"


class EstacionIn(BaseModel):
    url: str
    token: str


class RadarIn(BaseModel):
    estado: str  # hecho | saltado
    actor: str = "operador"


class LlaveIn(BaseModel):
    datos: dict  # los campos de la llave (la forma de secret_example de cada red)
    actor: str = "operador"


class RuleIn(BaseModel):
    tipo: str  # preguntar | permitir | bloquear
    herramienta: str = "*"
    patron: str = ""  # «si contiene…» (con * y ? como comodín; «=valor» es exacto)
    texto: str = ""  # en tus palabras
    actor: str = "operador"


class PermitIn(BaseModel):
    decision: str  # una_vez | siempre | negar
    actor: str = "operador"
    esperar: bool = False


class FileIn(BaseModel):
    contenido: str
    agregar: bool = False
    actor: str = "operador"


class BotChoice(BaseModel):
    opcion: str
    esperar: bool = False
    actor: str = "operador"


def create_app(store: Store | None = None, llm: LLM | None = None, s: Settings | None = None,
               chat: bots.ChatFn | None = None) -> FastAPI:
    s = s or get_settings()
    store = store or Store(s.db_path)
    if llm is None:
        llm = OpenAICompatibleLLM(s.llm_base_url, s.llm_api_key) if s.llm_base_url else FakeLLM()
    bllm = BudgetedLLM(llm, store)
    seed_if_empty(store, s)
    shell.no_volcable()  # un comando de la shell de un Bot no puede leer nuestras claves en /proc
    notify = telegram.make_notifier(s)
    cuentas.install(store)
    llaves.install(store)
    if chat is None:
        nan_base, nan_key = bots.nan_settings(s)
        chat = bots.NanChat(nan_base, nan_key) if nan_key else None
    engine = bots.Bots(store, chat, bllm, s, notify)
    engine.recover()  # lo que corría cuando se cortó: se avisa y no se repite
    # El Computer adentro de Ludus (NaN, Docker): un navegador por Bot sin otra máquina. Ver deploy/estacion.
    station = station_token = None
    if estacion.integrable():
        station_token = estacion.token_integrado(s.admin_token)
        station = estacion.Station(None if isinstance(llm, FakeLLM) else llm,
                                   os.environ.get("LUDUS_COMPUTER_MODEL", s.auditor_model),
                                   api=computer.LudusAPI(f"http://127.0.0.1:{os.environ.get('PORT', '3000')}", s.admin_token),
                                   # en tu compu (`python -m ludus.local`) el navegador se ve también como ventana
                                   headless=os.environ.get("LUDUS_COMPUTER_VENTANA") != "1",
                                   max_abiertas=int(os.environ.get("LUDUS_COMPUTER_MAX", "2")))
        engine.station = station

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # Las rutinas: en el servidor, un ciclo interno; en Vercel no hay fondo (GET /rutinas/latido).
        task = None
        if not on_vercel() and os.environ.get("LUDUS_RUTINAS", "1") != "0":
            task = asyncio.create_task(engine.scheduler())
        yield
        if task:
            task.cancel()
        if station:
            await station.shutdown()  # cierra los navegadores: los perfiles guardan sus sesiones

    app = FastAPI(title="Ludus", version=mcp.SERVER_INFO["version"], lifespan=lifespan)
    app.state.bots = engine
    if station:
        app.mount("/estacion", estacion.create_app(station, station_token, [], estacion.origin_of(s.public_url)))
    mcp_tools = mcp.build_tools(store, bllm, s, notify, engine=engine)
    mcp_token = os.environ.get("LUDUS_MCP_TOKEN") or s.admin_token

    def admin(authorization: str = Header(default="")) -> None:
        if s.admin_token and not hmac.compare_digest(authorization, f"Bearer {s.admin_token}"):
            raise HTTPException(401, "token inválido")

    @app.exception_handler(pipeline.LudusError)
    async def ludus_error(_: Request, e: pipeline.LudusError):
        return JSONResponse({"detail": str(e)}, status_code=409)

    @app.get("/", response_class=HTMLResponse)
    def dashboard():
        return dashboard_page.HTML

    @app.get("/health")
    def health():
        # La versión que corre: el commit que bajó el arranque en la nube (ludus/nube.py), o «imagen»/«local».
        return {"ok": True, "version": os.environ.get("LUDUS_COMMIT", "local")[:7]}

    @app.get("/retratos/{key}.svg")
    def portrait(key: str):
        svg = PORTRAITS.get(key) or _404()
        return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/media/{did}.jpg")
    def media(did: str):
        """Imagen pública de un borrador de Instagram (Meta la descarga al publicar)."""
        d = store.get_draft(did)
        if not d or d["channel"] != "instagram" or not (d.get("media") or {}).get("card"):
            _404()
        p = store.get_persona(d["persona_id"]) or _404()
        return Response(cards.render(p, "\n\n".join(d["body"])), media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=300"})

    # ---------- MCP ----------
    @app.post("/mcp")
    async def mcp_endpoint(request: Request, authorization: str = Header(default="")):
        if mcp_token and not hmac.compare_digest(authorization, f"Bearer {mcp_token}"):
            return JSONResponse({"error": "token inválido"}, status_code=401,
                                headers={"WWW-Authenticate": "Bearer"})
        try:
            msg = await request.json()
        except Exception:
            return JSONResponse(mcp._error(None, -32700, "Parse error"), status_code=400)
        out = await mcp.handle(msg, mcp_tools)
        if out is None:
            return Response(status_code=202)
        return JSONResponse(out)

    @app.get("/mcp")
    def mcp_get():
        # Sin stream de servidor a cliente: este servidor solo responde a POST.
        return Response(status_code=405, headers={"Allow": "POST"})

    @app.get("/mcp/info", dependencies=[Depends(admin)])
    def mcp_info(request: Request):
        # Detrás de un proxy (NaN, Cloudflare) base_url puede salir en http: la dirección pública manda.
        base = s.public_url or str(request.base_url)
        return {"url": base.rstrip("/") + "/mcp", "auth": bool(mcp_token),
                "tools": [{"name": t.name, "title": t.title, "description": t.description}
                          for t in mcp_tools.values()],
                "puede_aprobar": os.environ.get("LUDUS_MCP_PUEDE_APROBAR") == "1"}

    # ---------- personajes ----------
    @app.get("/personas", dependencies=[Depends(admin)])
    def list_personas():
        return [p.model_dump(mode="json") for p in store.list_personas()]

    @app.post("/personas/sync", dependencies=[Depends(admin)])
    def sync_folder():
        return personas.sync_dir(store, s.tenants_dir)

    @app.put("/personas/{pid}", dependencies=[Depends(admin)])
    def put_persona(pid: str, p: Persona, tasks: BackgroundTasks):
        if p.id != pid:
            raise HTTPException(400, "id no coincide")
        prev = store.get_persona(pid)
        personas.upsert(store, p, actor="api")
        if prev and prev.bot.tope_deprocast != p.bot.tope_deprocast:
            tasks.add_task(cuentas.fijar_tope, store, p, "panel")  # su cuenta de Deprocast toma el tope nuevo ya
        return store.get_persona(pid).model_dump(mode="json")

    @app.get("/personas/{pid}", dependencies=[Depends(admin)])
    def get_persona(pid: str):
        p = store.get_persona(pid) or _404()
        n, rate = governance.agreement(store, pid)
        return {"persona": p.model_dump(mode="json"), "connections": connections.persona_status(p),
                "rodaje": {ch.value: rodaje.estado(p, ch, cfg, store) for ch, cfg in p.channels.items()},
                "agreement": {"labeled": n, "agreement": rate}, "tokens_today": store.tokens_today(pid)}

    @app.get("/personas/{pid}/diario", dependencies=[Depends(admin)])
    def persona_diary(pid: str, limit: int = 50):
        store.get_persona(pid) or _404()
        return mcp.diary(store, pid, limit)

    @app.get("/personas/{pid}/connections", dependencies=[Depends(admin)])
    def persona_connections(pid: str):
        return connections.persona_status(store.get_persona(pid) or _404())

    @app.post("/personas/{pid}/connections/{channel}/check", dependencies=[Depends(admin)])
    async def check_connection(pid: str, channel: Channel):
        p = store.get_persona(pid) or _404()
        r = await connections.check(p, channel)
        store.audit("operador", "connection_checked", pid, {"canal": channel.value, "ok": r.get("ok", False)})
        return r

    # ---------- memoria (vive en la cuenta de Deprocast de cada personaje) ----------
    @app.get("/personas/{pid}/memoria", dependencies=[Depends(admin)])
    async def persona_memory(pid: str):
        p = store.get_persona(pid) or _404()
        return await memoria.view(store, p)  # si estaba «pensando», pregunta si ya contestó; y sus recuerdos

    @app.post("/personas/{pid}/memoria/probar", dependencies=[Depends(admin)])
    async def probe_memory(pid: str):
        return await memoria.probe(store, store.get_persona(pid) or _404())

    @app.post("/personas/{pid}/memoria/sincronizar", dependencies=[Depends(admin)])
    async def sync_memory(pid: str):
        p = store.get_persona(pid) or _404()
        if store.killed():
            raise HTTPException(409, "kill switch activo")
        try:
            return await memoria.sync(store, p)
        except memoria.MemoryError as e:
            raise HTTPException(409, str(e))
        except httpx.HTTPError as e:
            raise HTTPException(502, vault.redact(f"Deprocast no respondió: {type(e).__name__}: {str(e)[:200]}"))

    @app.get("/connections", dependencies=[Depends(admin)])
    def list_connections():
        return connections.describe()

    @app.get("/connections/matrix", dependencies=[Depends(admin)])
    def connections_matrix():
        return connections.matrix(store.list_personas())

    @app.get("/plan", dependencies=[Depends(admin)])
    def get_plan():
        return {"fases": plan.fases(),
                "pendientes": plan.pendientes(store, s, llm_real=not isinstance(llm, FakeLLM))}

    @app.post("/personas/{pid}/mode", dependencies=[Depends(admin)])
    def change_mode(pid: str, body: ModeChange):
        p = store.get_persona(pid) or _404()
        ok, why = governance.can_promote(store, pid, body.mode, s.promotion_min_labels, s.promotion_min_agreement)
        if not ok:
            raise HTTPException(409, why)
        store.upsert_persona(p.model_copy(update={"mode": body.mode}))
        store.audit(body.actor, "mode_changed", pid, {"de": p.mode.value, "a": body.mode.value,
                                                      "motivo": body.reason, "control": why})
        return {"id": pid, "mode": body.mode, "control": why}

    @app.get("/personas/{pid}/agreement", dependencies=[Depends(admin)])
    def persona_agreement(pid: str):
        n, rate = governance.agreement(store, pid)
        return {"labeled": n, "agreement": rate, "tokens_today": store.tokens_today(pid)}

    # ---------- eventos y revisiones ----------
    @app.post("/events", dependencies=[Depends(admin)])
    async def post_event(ev: Event):
        return await pipeline.run_event(ev, store, bllm, s, notify)

    @app.get("/drafts", dependencies=[Depends(admin)])
    def drafts(status: str | None = None, persona_id: str | None = None):
        store.expire_reviews()
        return store.list_drafts(status, persona_id)

    @app.get("/reviews/pending", dependencies=[Depends(admin)])
    def pending():
        store.expire_reviews()
        return store.list_drafts(PENDING)

    @app.post("/reviews/{did}/decision", dependencies=[Depends(admin)])
    async def decide(did: str, dec: Decision):
        store.expire_reviews()
        return await pipeline.apply_decision(did, dec, store, s.public_url)

    @app.post("/drafts/{did}/retract", dependencies=[Depends(admin)])
    async def retract(did: str):
        return await pipeline.retract(did, store, actor="operador")

    @app.post("/drafts/{did}/published", dependencies=[Depends(admin)])
    async def mark_published(did: str, pub: ManualPublication):
        return await pipeline.mark_published(did, pub, store)

    @app.get("/computer", dependencies=[Depends(admin)])
    def computer_sites():
        return computer.describe()

    # ---------- Bots: los personajes que trabajan para vos ----------
    def _bot_error(e: Exception):
        raise HTTPException(409 if isinstance(e, (bots.BotError, cuentas.CuentaError)) else 400, str(e))

    @app.get("/bots", dependencies=[Depends(admin)])
    async def list_bots(deprocast: bool = False):
        prim = engine.primary()
        return {"bots": [await engine.summary(p, con_deprocast=deprocast) for p in engine.roster()],
                "primario": prim.id if prim else None,
                "listo": {"nan": engine.chat is not None, "modelo": engine.modelo, "cuentas": cuentas.ready(),
                          "kill_switch": store.killed(),
                          "computer": bool(station or engine.computer()),
                          "computer_ocupado": bool(station and any(x.ocupada() for x in station.sesiones.values())),
                          # En Vercel no hay trabajo después de la respuesta: el panel espera la respuesta en el pedido.
                          "esperar": on_vercel()}}

    @app.get("/bots/eventos", dependencies=[Depends(admin)])
    async def bot_events():
        """En vivo (SSE): mensajes nuevos y en qué anda cada Bot. Se lee con fetch (lleva el token)."""
        return StreamingResponse(engine.bus.stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.get("/bots/{pid}", dependencies=[Depends(admin)])
    async def get_bot(pid: str):
        p = store.get_persona(pid) or _404()
        return await engine.summary(p, con_deprocast=True)

    @app.get("/bots/{pid}/mensajes", dependencies=[Depends(admin)])
    def bot_messages(pid: str, despues: int = 0, limite: int = 200):
        store.get_persona(pid) or _404()
        return {"mensajes": engine.messages(pid, after=despues, limit=max(1, min(limite, 500))), **engine.state_of(pid)}

    @app.post("/bots/{pid}/mensajes", dependencies=[Depends(admin)])
    async def bot_say(pid: str, body: BotMessage, tasks: BackgroundTasks):
        store.get_persona(pid) or _404()
        try:
            if body.esperar:
                return await engine.ask_and_wait(pid, body.texto, body.actor)
            m = engine.post(pid, body.texto, body.actor)
        except bots.BotError as e:
            _bot_error(e)
        tasks.add_task(engine.run, pid)
        return {"mensaje": m}

    @app.post("/bots/{pid}/opciones/{mid}", dependencies=[Depends(admin)])
    async def bot_choose(pid: str, mid: int, body: BotChoice, tasks: BackgroundTasks):
        store.get_persona(pid) or _404()
        try:
            m = engine.choose(pid, mid, body.opcion, body.actor)
        except bots.BotError as e:
            _bot_error(e)
        if body.esperar:
            await engine.run(pid)
            return {"mensaje": m, "respuestas": [x for x in engine.messages(pid, after=m["id"])
                                                 if x["rol"] in (bots.BOT, bots.CARD, bots.SYSTEM)]}
        tasks.add_task(engine.run, pid)
        return {"mensaje": m}

    # ---------- permisos ----------
    @app.get("/bots/{pid}/reglas", dependencies=[Depends(admin)])
    def bot_rules(pid: str):
        _bot_or_404(pid)
        return {"reglas": engine.reglas.listar(pid), "defecto": permisos.DEFECTO,
                "herramientas": sorted(bots.TOOL_NAMES), "shell": shell.disponible()}

    @app.post("/bots/{pid}/reglas", dependencies=[Depends(admin)])
    def bot_rule_new(pid: str, body: RuleIn):
        _bot_or_404(pid)
        try:
            r = engine.reglas.guardar(pid, body.tipo, body.herramienta, body.patron, body.texto, body.actor,
                                      validas=bots.TOOL_NAMES)
        except permisos.ReglaError as e:
            raise HTTPException(409, str(e))
        engine.bus.publish({"tipo": "reglas", "persona_id": pid})
        return r

    @app.delete("/bots/{pid}/reglas/{rid}", dependencies=[Depends(admin)])
    def bot_rule_delete(pid: str, rid: int):
        _bot_or_404(pid)
        try:
            r = engine.reglas.borrar(pid, rid)
        except permisos.ReglaError as e:
            raise HTTPException(404, str(e))
        engine.bus.publish({"tipo": "reglas", "persona_id": pid})
        return r

    @app.post("/bots/{pid}/permisos/{mid}", dependencies=[Depends(admin)])
    async def bot_permit(pid: str, mid: int, body: PermitIn, tasks: BackgroundTasks):
        _bot_or_404(pid)
        try:
            r = engine.decide(pid, mid, body.decision, body.actor)
        except bots.BotError as e:
            _bot_error(e)
        if body.esperar or on_vercel():
            await engine.run(pid)
            r["respuestas"] = [x for x in engine.messages(pid, after=r["mensaje"]["id"])
                               if x["rol"] in (bots.BOT, bots.CARD, bots.SYSTEM, bots.PERMIT, bots.TOOL, bots.RADAR)]
        else:
            tasks.add_task(engine.run, pid)
        if r["permiso"]["datos"].get("regla_creada"):
            engine.bus.publish({"tipo": "reglas", "persona_id": pid})
        return r

    @app.get("/bots/{pid}/radar", dependencies=[Depends(admin)])
    def bot_radar(pid: str, limite: int = 50):
        """Las sugerencias del radar de LinkedIn (el clic lo hace el dueño) y los topes del día."""
        _bot_or_404(pid)
        return {"sugerencias": radar.listar(store, pid, max(1, min(limite, 200))), **radar.resumen(store, pid)}

    @app.post("/bots/{pid}/radar/{rid}", dependencies=[Depends(admin)])
    def bot_radar_mark(pid: str, rid: int, body: RadarIn):
        """Marcar una sugerencia: «hecho» (hiciste el clic) o «saltado»."""
        _bot_or_404(pid)
        try:
            r = radar.marcar(store, pid, rid, body.estado, body.actor)
        except radar.RadarError as e:
            raise HTTPException(409, str(e))
        except KeyError:
            raise HTTPException(404, "no existe esa sugerencia")
        engine.bus.publish({"tipo": "radar", "persona_id": pid, "sugerencia": r})
        return r

    @app.post("/bots/{pid}/detener", dependencies=[Depends(admin)])
    def bot_stop(pid: str):
        store.get_persona(pid) or _404()
        return engine.stop(pid)

    @app.post("/bots/{pid}/cuenta", dependencies=[Depends(admin)])
    async def bot_account(pid: str):
        """Alta (o rotación del token) de su cuenta de Deprocast, desde la tuya (permiso «cuentas»)."""
        p = store.get_persona(pid) or _404()
        try:
            return await cuentas.provision(store, p)
        except cuentas.CuentaError as e:
            _bot_error(e)

    # ---------- rutinas de los Bots ----------
    def _bot_or_404(pid: str):
        p = store.get_persona(pid) or _404()
        if not p.bot.activo:
            _404()
        return p

    @app.get("/bots/{pid}/rutinas", dependencies=[Depends(admin)])
    def bot_routines(pid: str):
        _bot_or_404(pid)
        return {"rutinas": engine.routines(pid)}

    @app.post("/bots/{pid}/rutinas", dependencies=[Depends(admin)])
    def bot_routine_new(pid: str, body: RoutineIn):
        _bot_or_404(pid)
        try:
            return engine.save_routine(pid, body.model_dump(exclude={"actor"}), actor=body.actor)
        except bots.BotError as e:
            _bot_error(e)

    @app.post("/bots/{pid}/rutinas/{rid}", dependencies=[Depends(admin)])
    def bot_routine_edit(pid: str, rid: int, body: RoutineIn):
        _bot_or_404(pid)
        try:
            return engine.save_routine(pid, body.model_dump(exclude={"actor"}), actor=body.actor, rid=rid)
        except bots.BotError as e:
            _bot_error(e)

    @app.delete("/bots/{pid}/rutinas/{rid}", dependencies=[Depends(admin)])
    def bot_routine_delete(pid: str, rid: int):
        _bot_or_404(pid)
        try:
            return engine.delete_routine(pid, rid)
        except bots.BotError as e:
            _bot_error(e)

    @app.post("/bots/{pid}/rutinas/{rid}/probar", dependencies=[Depends(admin)])
    async def bot_routine_try(pid: str, rid: int, tasks: BackgroundTasks, esperar: bool = False):
        """La corre ahora (sin cambiar su horario)."""
        _bot_or_404(pid)
        try:
            m = engine.fire_routine(pid, rid, actor="operador", manual=True)
        except bots.BotError as e:
            _bot_error(e)
        if esperar or on_vercel():
            await engine.run(pid)
            return {"mensaje": m, "respuestas": [x for x in engine.messages(pid, after=m["id"])
                                                 if x["rol"] in (bots.BOT, bots.CARD, bots.SYSTEM)]}
        tasks.add_task(engine.run, pid)
        return {"mensaje": m}

    @app.get("/rutinas/latido")
    async def routines_heartbeat(authorization: str = Header(default="")):
        """Para un cron externo (Vercel Cron manda «Bearer CRON_SECRET»): corre las rutinas que tocan."""
        secret = os.environ.get("CRON_SECRET", "")
        ok = (bool(secret) and hmac.compare_digest(authorization, f"Bearer {secret}")) or not s.admin_token \
            or hmac.compare_digest(authorization, f"Bearer {s.admin_token}")
        if not ok:
            raise HTTPException(401, "token inválido")
        return {"corrieron": await engine.heartbeat()}

    # ---------- archivos de los Bots ----------
    def _files(pid: str) -> archivos.Espacio:
        _bot_or_404(pid)
        return engine.espacio(pid)

    @app.get("/bots/{pid}/archivos", dependencies=[Depends(admin)])
    def bot_files(pid: str):
        e = _files(pid)
        return {"archivos": e.listar(), "uso": e.uso()}

    @app.get("/bots/{pid}/archivos/{ruta:path}", dependencies=[Depends(admin)])
    def bot_file(pid: str, ruta: str, desde: int = 0, descargar: bool = False):
        e = _files(pid)
        try:
            if descargar:
                p = e._path(ruta)
                if not p.is_file():
                    raise archivos.ArchivoError(f"no existe «{ruta}»")
                # Siempre como texto y adjunto: lo escribe un Bot y nunca se interpreta como página.
                return PlainTextResponse(p.read_text("utf-8", errors="replace"), headers={
                    "Content-Disposition": f"attachment; filename*=UTF-8''{_quote(p.name)}",
                    "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})
            return e.leer(ruta, desde)
        except archivos.ArchivoError as err:
            raise HTTPException(404 if "no existe" in str(err) else 400, str(err))

    @app.put("/bots/{pid}/archivos/{ruta:path}", dependencies=[Depends(admin)])
    def bot_file_write(pid: str, ruta: str, body: FileIn):
        e = _files(pid)
        try:
            r = e.escribir(ruta, body.contenido, body.agregar)
        except archivos.ArchivoError as err:
            raise HTTPException(400, str(err))
        store.audit(body.actor, "bot_archivo", f"{pid}:{r['ruta']}", {"bytes": r["bytes"]})
        engine.bus.publish({"tipo": "archivos", "persona_id": pid})
        return r

    @app.delete("/bots/{pid}/archivos/{ruta:path}", dependencies=[Depends(admin)])
    def bot_file_delete(pid: str, ruta: str):
        e = _files(pid)
        try:
            r = e.borrar(ruta)
        except archivos.ArchivoError as err:
            raise HTTPException(404 if "no existe" in str(err) else 400, str(err))
        store.audit("operador", "bot_archivo_borrado", f"{pid}:{ruta}", {})
        engine.bus.publish({"tipo": "archivos", "persona_id": pid})
        return r

    # ---------- control ----------
    @app.post("/killswitch", dependencies=[Depends(admin)])
    def killswitch(body: KillSwitch):
        store.set_flag("kill_switch", "on" if body.on else "off")
        if not body.on and store.get_flag(mudanza.FLAG):  # volver a prenderlo deshace la marca de mudanza
            store.conn.execute("DELETE FROM flags WHERE key=?", (mudanza.FLAG,))
            store.conn.commit()
        store.audit(body.actor, "kill_switch", None, {"on": body.on})
        return {"kill_switch": body.on}

    @app.get("/status", dependencies=[Depends(admin)])
    def status():
        return {"kill_switch": store.killed(), "pending": len(store.list_drafts(PENDING)),
                "audit_ok": store.verify_audit(), "auth": bool(s.admin_token),
                "llm": "simulado" if isinstance(llm, FakeLLM) else "real",
                "storage_ephemeral": str(s.db_path).startswith("/tmp"),
                "computer_url": s.computer_url if s.computer_url.startswith("https://") else "",
                "computer_integrado": station is not None,
                "mudado": store.get_flag(mudanza.FLAG) or ""}

    @app.get("/respaldo", dependencies=[Depends(admin)])
    def respaldo(background: BackgroundTasks, cerrar: bool = False):
        """Todo este Ludus en un .tar.gz (base y carpetas de los Bots) para mudarlo. Con `cerrar`, queda apagado."""
        if not s.admin_token:
            raise HTTPException(403, "sin LUDUS_ADMIN_TOKEN no se baja la base entera")
        tmp = Path(tempfile.mkdtemp(prefix="ludus-respaldo-")) / "ludus-respaldo.tar.gz"
        # Se audita antes de copiar, así la base mudada recuerda de dónde vino. El apagado va después:
        # la copia tiene que llegar prendida.
        store.audit("dueño", "respaldo", None, {"cerrar": cerrar})
        mudanza.armar(store, s.db_path, tmp, os.environ.get("LUDUS_COMMIT", ""))
        if cerrar:
            mudanza.cerrar(store)
        background.add_task(shutil.rmtree, tmp.parent, True)
        return FileResponse(tmp, media_type="application/gzip", filename="ludus-respaldo.tar.gz",
                            headers={"Cache-Control": "no-store"})

    @app.get("/llaves", dependencies=[Depends(admin)])
    def keys_list():
        """Las llaves cargadas desde el panel: nombre, campos y fecha. Nunca los valores."""
        return {"llaves": llaves.listar(), "cifrado": cuentas._clave() is not None}

    @app.put("/llaves/{ref}", dependencies=[Depends(admin)])
    def key_put(ref: str, body: LlaveIn):
        """Guarda (o reemplaza) una llave, cifrada. Solo el panel: no va por MCP."""
        try:
            return llaves.guardar(ref, body.datos, body.actor)
        except llaves.LlaveError as e:
            raise HTTPException(409, str(e))

    @app.delete("/llaves/{ref}", dependencies=[Depends(admin)])
    def key_delete(ref: str):
        if not llaves.borrar(ref):
            raise HTTPException(404, "no hay una llave guardada con ese nombre")
        return {"ok": True}

    @app.get("/computer/estacion", dependencies=[Depends(admin)])
    def home_station():
        """¿Hay un Computer de casa conectado? (ludus/casa.py). Sin token."""
        return casa.estado(store)

    @app.put("/computer/estacion", dependencies=[Depends(admin)])
    def home_station_put(body: EstacionIn):
        """Lo llama `python -m ludus.casa` al prender tu Computer de casa (y cada pocos minutos)."""
        try:
            return casa.registrar(store, body.url, body.token)
        except llaves.LlaveError as e:
            raise HTTPException(409, str(e))

    @app.delete("/computer/estacion", dependencies=[Depends(admin)])
    def home_station_delete():
        return {"ok": casa.baja(store)}

    @app.get("/computer/acceso", dependencies=[Depends(admin)])
    def computer_access():
        """La dirección de la estación, con su token: la de casa si está prendida, si no la de adentro.
        Solo para el panel: no va por MCP (da el control)."""
        ext = casa.registrada(store)
        if ext:
            return {"url": f"{ext[0]}/#t={ext[1]}", "casa": True, "agente": True, "memoria": None}
        if not station:
            raise HTTPException(404, "este Ludus no trae el Computer (falta Playwright, o LUDUS_COMPUTER=0)")
        return {"url": f"/estacion/#t={station_token}", "max": station.max_abiertas, "agente": bool(station.llm),
                "memoria": computer.memoria()}

    @app.get("/audit", dependencies=[Depends(admin)])
    def audit(limit: int = 200):
        return {"chain_ok": store.verify_audit(), "entries": store.audit_log(limit)}

    @app.post("/telegram/webhook")
    async def tg_webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
        if not s.telegram_webhook_secret or not hmac.compare_digest(
                x_telegram_bot_api_secret_token, s.telegram_webhook_secret):
            raise HTTPException(401)
        parsed = telegram.parse_callback(await request.json(), s)
        if not parsed:
            return {"ok": True}
        did, decision, actor = parsed
        store.expire_reviews()
        try:
            await pipeline.apply_decision(did, Decision(decision=DecisionKind(decision), actor=actor), store,
                                          s.public_url)
        except pipeline.LudusError as e:
            store.audit(actor, "telegram_decision_failed", did, {"error": str(e)})
        return {"ok": True}

    return app


def seed_if_empty(store: Store, s: Settings) -> None:
    """Una instancia vacía (p. ej. un arranque en frío en Vercel) carga tenants/ o el ejemplo."""
    if store.list_personas():
        return
    if s.tenants_dir.is_dir():
        personas.sync_dir(store, s.tenants_dir)
    if not store.list_personas():
        personas.upsert(store, Persona.model_validate(seed.GALTURN), actor="seed")


def _quote(name: str) -> str:
    from urllib.parse import quote
    return quote(name, safe="")


def _404():
    raise HTTPException(404, "no existe")


def build() -> FastAPI:
    return create_app()

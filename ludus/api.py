"""API de Ludus (FastAPI) + panel de revisión en /."""
from __future__ import annotations

import hmac

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import dashboard as dashboard_page
from . import governance, personas, pipeline, seed, telegram
from .config import Settings, get_settings, on_vercel
from .db import PENDING, Store
from .llm import LLM, BudgetedLLM, FakeLLM, OpenAICompatibleLLM
from .models import Decision, DecisionKind, Event, Mode, Persona


class ModeChange(BaseModel):
    mode: Mode
    actor: str = "operador"
    reason: str = ""


class KillSwitch(BaseModel):
    on: bool
    actor: str = "operador"


def create_app(store: Store | None = None, llm: LLM | None = None, s: Settings | None = None) -> FastAPI:
    s = s or get_settings()
    store = store or Store(s.db_path)
    if llm is None:
        llm = OpenAICompatibleLLM(s.llm_base_url, s.llm_api_key) if s.llm_base_url else FakeLLM()
    bllm = BudgetedLLM(llm, store)
    seed_if_empty(store, s)
    notify = telegram.make_notifier(s)
    app = FastAPI(title="Ludus", version="0.1.0")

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
        return {"ok": True}

    # ---------- personajes ----------
    @app.get("/personas", dependencies=[Depends(admin)])
    def list_personas():
        return [p.model_dump(mode="json") for p in store.list_personas()]

    @app.post("/personas/sync", dependencies=[Depends(admin)])
    def sync_folder():
        return personas.sync_dir(store, s.tenants_dir)

    @app.put("/personas/{pid}", dependencies=[Depends(admin)])
    def put_persona(pid: str, p: Persona):
        if p.id != pid:
            raise HTTPException(400, "id no coincide")
        personas.upsert(store, p, actor="api")
        return store.get_persona(pid).model_dump(mode="json")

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
        return await pipeline.apply_decision(did, dec, store)

    @app.post("/drafts/{did}/retract", dependencies=[Depends(admin)])
    async def retract(did: str):
        return await pipeline.retract(did, store, actor="operador")

    # ---------- control ----------
    @app.post("/killswitch", dependencies=[Depends(admin)])
    def killswitch(body: KillSwitch):
        store.set_flag("kill_switch", "on" if body.on else "off")
        store.audit(body.actor, "kill_switch", None, {"on": body.on})
        return {"kill_switch": body.on}

    @app.get("/status", dependencies=[Depends(admin)])
    def status():
        return {"kill_switch": store.killed(), "pending": len(store.list_drafts(PENDING)),
                "audit_ok": store.verify_audit(), "auth": bool(s.admin_token),
                "llm": "simulado" if isinstance(llm, FakeLLM) else "real",
                "storage_ephemeral": on_vercel() and str(s.db_path).startswith("/tmp")}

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
            await pipeline.apply_decision(did, Decision(decision=DecisionKind(decision), actor=actor), store)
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


def _404():
    raise HTTPException(404, "no existe")


def build() -> FastAPI:
    return create_app()

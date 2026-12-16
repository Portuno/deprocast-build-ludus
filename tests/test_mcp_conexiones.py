import json

import httpx
import pytest
from fastapi.testclient import TestClient

from ludus import drivers, mcp
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from ludus.models import Channel, ChannelConfig, Mode, Persona, ReplyTarget
from ludus.seed import GALTURN

OPEN_ROUTES = {"/", "/health", "/mcp", "/mcp/info", "/retratos/{key}.svg", "/media/{did}.jpg", "/telegram/webhook",
               "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.delenv("LUDUS_MCP_TOKEN", raising=False)
    monkeypatch.delenv("LUDUS_MCP_PUEDE_APROBAR", raising=False)
    monkeypatch.setenv("LUDUS_TENANTS", str(tmp_path / "no-existe"))
    store = Store(tmp_path / "t.db")
    app = create_app(store=store, llm=FakeLLM(), s=get_settings())
    return TestClient(app), store, app


def rpc(c, method, params=None, rid=1, headers=None):
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}, headers=headers or {})
    return r


def call(c, name, args=None):
    r = rpc(c, "tools/call", {"name": name, "arguments": args or {}}).json()["result"]
    return r, (None if r.get("isError") else json.loads(r["content"][0]["text"]))


def test_seed_loads_galturn_with_backstory(ctx):
    c, store, _ = ctx
    p = store.get_persona("joaquin_galturn")
    assert p.epithet and len(p.backstory) == 4 and p.appearance.portrait == "joaquin_galturn"
    assert c.get("/retratos/joaquin_galturn.svg").headers["content-type"].startswith("image/svg+xml")
    ficha = c.get("/personas/joaquin_galturn").json()
    assert {g["channel"] for g in ficha["connections"]} >= {"threads", "x", "bluesky"}


def test_mcp_handshake_and_tools(ctx):
    c, _, _ = ctx
    init = rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).json()
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["serverInfo"]["name"] == "ludus"
    assert c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    names = {t["name"] for t in rpc(c, "tools/list").json()["result"]["tools"]}
    assert {"ludus_encargar", "ludus_ver_personaje", "ludus_decidir", "ludus_conexiones"} <= names
    assert rpc(c, "nada/que/ver").json()["error"]["code"] == -32601
    assert c.get("/mcp").status_code == 405


def test_mcp_cubre_la_api(ctx):
    """Si agregás un endpoint y no su herramienta MCP, este test falla."""
    _, _, app = ctx
    routes = {f"{sorted(r.methods - {'HEAD'})[0]} {r.path}" for r in app.routes
              if getattr(r, "methods", None) and r.path not in OPEN_ROUTES}
    missing = routes - set(mcp.COVERAGE) - set(mcp.SIN_MCP)
    assert not missing, f"endpoints sin herramienta MCP: {missing}"
    tools = set(mcp.build_tools(*[None] * 3))
    assert set(mcp.COVERAGE.values()) <= tools


def test_mcp_flow_encargar_y_decidir(ctx):
    c, store, _ = ctx
    _, listado = call(c, "ludus_listar_personajes")
    assert listado[0]["id"] == "joaquin_galturn"
    _, out = call(c, "ludus_encargar", {"persona_id": "joaquin_galturn", "idea": "Hola desde otro agente", "channels": ["threads"]})
    d = out["borradores"][0]
    assert d["channel"] == "threads" and d["status"] == "shadowed"  # bio sin declarar → sombras
    _, labeled = call(c, "ludus_decidir", {"borrador_id": d["id"], "decision": "approve", "agente": "grok"})
    assert labeled["human_label"] == "approve"
    _, diario = call(c, "ludus_diario", {"persona_id": "joaquin_galturn"})
    assert diario[0]["borrador"] == d["id"]


def test_mcp_no_puede_aprobar_pendientes_ni_subir_modo(ctx):
    c, store, _ = ctx
    p = store.get_persona("joaquin_galturn")
    p.channels[Channel.linkedin] = ChannelConfig(enabled=True, profile_disclosed=True, daily_limit=3)
    store.upsert_persona(p.model_copy(update={"mode": Mode.SUPERVISED}))
    _, out = call(c, "ludus_encargar", {"persona_id": "joaquin_galturn", "idea": "Algo", "channels": ["linkedin"]})
    did = out["borradores"][0]["id"]
    res, _ = call(c, "ludus_decidir", {"borrador_id": did, "decision": "approve"})
    assert res["isError"] and "LUDUS_MCP_PUEDE_APROBAR" in res["content"][0]["text"]
    res, _ = call(c, "ludus_cambiar_modo", {"persona_id": "joaquin_galturn", "modo": "AUTONOMOUS"})
    assert res["isError"]
    _, ok = call(c, "ludus_cambiar_modo", {"persona_id": "joaquin_galturn", "modo": "SHADOW"})
    assert ok["modo"] == "SHADOW"
    res, _ = call(c, "ludus_kill_switch", {"activar": False})
    assert res["isError"]


def test_mcp_token(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_MCP_TOKEN", "m1")
    monkeypatch.setenv("LUDUS_TENANTS", str(tmp_path / "x"))
    c = TestClient(create_app(store=Store(tmp_path / "t.db"), llm=FakeLLM(), s=get_settings()))
    assert rpc(c, "ping").status_code == 401
    assert rpc(c, "ping", headers={"Authorization": "Bearer m1"}).json()["result"] == {}


def test_mcp_guardar_personaje_entra_en_sombras(ctx):
    c, store, _ = ctx
    nuevo = {"id": "otra", "name": "Otra", "mode": "AUTONOMOUS", "disclosure": "ficción", "epithet": "la nueva"}
    _, r = call(c, "ludus_guardar_personaje", {"personaje": nuevo})
    assert r["modo"] == "SHADOW" and store.get_persona("otra").epithet == "la nueva"


_REAL_CLIENT = httpx.AsyncClient


def _mock_httpx(monkeypatch, handler):
    monkeypatch.setattr(drivers.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))


async def test_threads_driver_publica_hilo(monkeypatch):
    calls = []

    def handler(req: httpx.Request):
        calls.append((req.method, req.url.path, dict(req.url.params)))
        if req.url.path.endswith("/threads"):
            return httpx.Response(200, json={"id": f"c{len(calls)}"})
        return httpx.Response(200, json={"id": f"m{len(calls)}"})

    _mock_httpx(monkeypatch, handler)
    ids = await drivers.ThreadsDriver().publish(["uno", "dos"], {"access_token": "T"}, None)
    assert ids == ["m2", "m4"]
    assert calls[0][2]["media_type"] == "TEXT" and "reply_to_id" not in calls[0][2]
    assert calls[2][2]["reply_to_id"] == "m2"  # la segunda parte responde a la primera
    assert calls[1][1] == "/v1.0/me/threads_publish" and calls[1][2]["creation_id"] == "c1"


async def test_threads_responde_a_un_post(monkeypatch):
    seen = []
    _mock_httpx(monkeypatch, lambda req: (seen.append(dict(req.url.params)), httpx.Response(200, json={"id": "x"}))[1])
    await drivers.ThreadsDriver().publish(["hola"], {"access_token": "T"},
                                          ReplyTarget(channel=Channel.threads, url="u", author="a", external_id="999"))
    assert seen[0]["reply_to_id"] == "999"


async def test_probar_conexion_no_filtra_el_token(ctx, monkeypatch):
    c, store, _ = ctx
    monkeypatch.setenv("LUDUS_SECRET_GALTURN_THREADS", json.dumps({"access_token": "SECRETO123"}))
    _mock_httpx(monkeypatch, lambda req: httpx.Response(400, json={"error": "bad"}))
    r = c.post("/personas/joaquin_galturn/connections/threads/check").json()
    assert r["ok"] is False and "SECRETO123" not in json.dumps(r)
    assert "SECRETO123" not in json.dumps(c.get("/audit").json())
    _mock_httpx(monkeypatch, lambda req: httpx.Response(200, json={"id": "1", "username": "galturn"}))
    assert c.post("/personas/joaquin_galturn/connections/threads/check").json() == {"ok": True, "account": "@galturn", "id": "1"}


def test_conexiones_registro(ctx):
    c, _, _ = ctx
    cs = {x["channel"]: x for x in c.get("/connections").json()}
    assert cs["threads"]["status"] == "api" and cs["threads"]["has_driver"]
    assert cs["reddit"]["floor"] == "SUPERVISED"
    assert set(cs) == {ch.value for ch in Channel}
    assert all(x["steps"] for x in cs.values())


def test_seed_coincide_con_tenants():
    data = json.loads(open("tenants/galturn.example.json").read())
    assert data == GALTURN
    Persona.model_validate(data)


# ---------- Instagram ----------

def test_instagram_genera_tarjeta_publica(ctx):
    c, store, _ = ctx
    p = store.get_persona("joaquin_galturn")
    _, out = call(c, "ludus_encargar", {"persona_id": p.id, "idea": "La ciudad tiene la memoria corta", "channels": ["instagram"]})
    d = out["borradores"][0]
    assert d["channel"] == "instagram" and d["media"] == {"card": True}
    r = c.get(f"/media/{d['id']}.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:3] == b"\xff\xd8\xff"
    from PIL import Image
    import io
    assert Image.open(io.BytesIO(r.content)).size == (1080, 1350)
    # un borrador de otra red no expone imagen
    _, out = call(c, "ludus_encargar", {"persona_id": p.id, "idea": "Otra cosa", "channels": ["x"]})
    assert c.get(f"/media/{out['borradores'][0]['id']}.jpg").status_code == 404


def test_instagram_con_imagen_propia(ctx):
    c, _, _ = ctx
    _, out = call(c, "ludus_encargar", {"persona_id": "joaquin_galturn", "idea": "Foto", "channels": ["instagram"],
                                        "media_url": "https://example.com/foto.jpg"})
    assert out["borradores"][0]["media"] == {"image_url": "https://example.com/foto.jpg"}
    res, _ = call(c, "ludus_encargar", {"persona_id": "joaquin_galturn", "idea": "x", "media_url": "http://inseguro"})
    assert res["isError"]


async def test_instagram_driver_contenedor_y_publicacion(monkeypatch):
    calls = []

    def handler(req: httpx.Request):
        calls.append((req.method, req.url.path, dict(req.url.params)))
        path = req.url.path
        if path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "1784", "username": "galturn"})
        if path.endswith("/media"):
            return httpx.Response(200, json={"id": "C1"})
        if path.endswith("/C1"):
            return httpx.Response(200, json={"status_code": "IN_PROGRESS" if len(calls) < 4 else "FINISHED"})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "M9"})
        return httpx.Response(404)

    _mock_httpx(monkeypatch, handler)
    monkeypatch.setattr(drivers.InstagramDriver, "POLL_SECONDS", 0)
    ids = await drivers.InstagramDriver().publish(["pie de foto"], {"access_token": "T"}, None,
                                                  media={"image_url": "https://ludus.test/media/x.jpg"})
    assert ids == ["M9"]
    media_call = next(c for c in calls if c[1].endswith("/media"))
    assert media_call[1] == "/v23.0/1784/media" and media_call[2]["image_url"] == "https://ludus.test/media/x.jpg"
    assert media_call[2]["caption"] == "pie de foto"
    assert calls[-1][2]["creation_id"] == "C1"
    with pytest.raises(ValueError):
        await drivers.InstagramDriver().publish(["solo texto"], {"access_token": "T"}, None)


def test_instagram_publica_tarjeta_con_url_publica(tmp_path, monkeypatch):
    sent = {}

    class Spy:
        async def publish(self, parts, creds, reply_to, media=None, cfg=None):
            sent["media"] = media
            return ["M1"]

    monkeypatch.setenv("LUDUS_PUBLIC_URL", "https://ludus.example")
    monkeypatch.setenv("LUDUS_TENANTS", str(tmp_path / "x"))
    monkeypatch.setenv("LUDUS_SECRET_GALTURN_INSTAGRAM", json.dumps({"access_token": "T"}))
    monkeypatch.setitem(drivers.REGISTRY, Channel.instagram, Spy())
    store = Store(tmp_path / "t.db")
    c = TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings()))
    p = store.get_persona("joaquin_galturn")
    p.channels[Channel.instagram].profile_disclosed = True
    store.upsert_persona(p.model_copy(update={"mode": Mode.SUPERVISED}))
    d = c.post("/events", json={"persona_id": p.id, "idea": "Hola", "channels": ["instagram"]}).json()[0]
    r = c.post(f"/reviews/{d['id']}/decision", json={"decision": "approve"}).json()
    assert r["status"] == "published"
    assert sent["media"] == {"image_url": f"https://ludus.example/media/{d['id']}.jpg"}


def test_instagram_sin_url_publica_avisa(tmp_path, monkeypatch):
    monkeypatch.delenv("LUDUS_PUBLIC_URL", raising=False)
    monkeypatch.delenv("VERCEL_PROJECT_PRODUCTION_URL", raising=False)
    monkeypatch.setenv("LUDUS_TENANTS", str(tmp_path / "x"))
    monkeypatch.setenv("LUDUS_SECRET_GALTURN_INSTAGRAM", json.dumps({"access_token": "T"}))
    store = Store(tmp_path / "t.db")
    c = TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings()))
    p = store.get_persona("joaquin_galturn")
    p.channels[Channel.instagram].profile_disclosed = True
    store.upsert_persona(p.model_copy(update={"mode": Mode.SUPERVISED}))
    d = c.post("/events", json={"persona_id": p.id, "idea": "Hola", "channels": ["instagram"]}).json()[0]
    r = c.post(f"/reviews/{d['id']}/decision", json={"decision": "approve"})
    assert r.status_code == 409 and "LUDUS_PUBLIC_URL" in r.json()["detail"]

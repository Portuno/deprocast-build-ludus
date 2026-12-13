"""Drivers de Facebook, LinkedIn, Reddit, Mastodon, Telegram, Discord y Discourse, sin red real."""
import json
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from ludus import connections, drivers, vault
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from ludus.models import Channel, ChannelConfig, ReplyTarget

_REAL_CLIENT = httpx.AsyncClient


class Recorder:
    def __init__(self, responder):
        self.calls: list[httpx.Request] = []
        self.responder = responder

    def __call__(self, req: httpx.Request):
        self.calls.append(req)
        return self.responder(req)


def mock(monkeypatch, responder) -> Recorder:
    rec = Recorder(responder)
    monkeypatch.setattr(drivers.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=httpx.MockTransport(rec), **kw))
    return rec


def form(req: httpx.Request) -> dict:
    from urllib.parse import parse_qsl
    return dict(parse_qsl(req.content.decode()))


def reply(ch, eid):
    return ReplyTarget(channel=ch, url="https://x", author="a", external_id=eid)


# ---------- Facebook ----------

async def test_facebook_feed_foto_y_comentario(monkeypatch):
    rec = mock(monkeypatch, lambda r: httpx.Response(200, json={"id": "P_1", "post_id": "PG_P1"}
                                                     if r.url.path.endswith("/photos") else {"id": "PG_1"}))
    fb = drivers.FacebookPageDriver()
    creds = {"page_id": "PG", "page_access_token": "T"}
    assert await fb.publish(["hola", "chau"], creds, None) == ["PG_1"]
    assert rec.calls[0].url.path == "/v23.0/PG/feed" and form(rec.calls[0])["message"] == "hola\n\nchau"
    assert await fb.publish(["foto"], creds, None, media={"image_url": "https://i/x.jpg"}) == ["PG_P1"]
    assert rec.calls[1].url.path == "/v23.0/PG/photos" and form(rec.calls[1])["url"] == "https://i/x.jpg"
    await fb.publish(["resp"], creds, reply(Channel.facebook, "PG_9"))
    assert rec.calls[2].url.path == "/v23.0/PG_9/comments"
    await fb.retract(["PG_1"], creds)
    assert rec.calls[3].method == "DELETE" and rec.calls[3].url.path == "/v23.0/PG_1"


# ---------- LinkedIn ----------

def test_linkedin_escapa_y_version():
    assert drivers.linkedin_escape("hola (mundo) #tag @x_y") == r"hola \(mundo\) \#tag \@x\_y"
    assert drivers.linkedin_version(datetime(2026, 1, 15)) == "202511"
    assert drivers.linkedin_version(datetime(2026, 12, 1)) == "202610"


async def test_linkedin_publica_como_pagina(monkeypatch):
    rec = mock(monkeypatch, lambda r: httpx.Response(201, headers={"x-restli-id": "urn:li:share:77"})
               if r.method == "POST" else httpx.Response(204))
    li = drivers.LinkedInDriver()
    creds = {"access_token": "T", "author_urn": "urn:li:organization:5", "api_version": "202601"}
    assert await li.publish(["Hola (todos)"], creds, None) == ["urn:li:share:77"]
    req = rec.calls[0]
    body = json.loads(req.content)
    assert req.headers["LinkedIn-Version"] == "202601" and req.headers["X-Restli-Protocol-Version"] == "2.0.0"
    assert body["author"] == "urn:li:organization:5" and body["commentary"] == r"Hola \(todos\)"
    await li.retract(["urn:li:share:77"], creds)
    assert rec.calls[1].url.raw_path == b"/rest/posts/urn%3Ali%3Ashare%3A77"


# ---------- Reddit ----------

def _reddit(r: httpx.Request):
    if r.url.host == "www.reddit.com":
        return httpx.Response(200, json={"access_token": "A", "token_type": "bearer"})
    if r.url.path == "/api/comment":
        return httpx.Response(200, json={"json": {"errors": [], "data": {"things": [{"data": {"name": "t1_c"}}]}}})
    if r.url.path == "/api/submit":
        return httpx.Response(200, json={"json": {"errors": [], "data": {"name": "t3_s"}}})
    if r.url.path == "/api/v1/me":
        return httpx.Response(200, json={"name": "galturn", "id": "u1"})
    return httpx.Response(200, json={})


REDDIT = {"client_id": "C", "client_secret": "S", "username": "galturn", "password": "P"}


async def test_reddit_comenta_y_abre_post(monkeypatch):
    rec = mock(monkeypatch, _reddit)
    rd = drivers.RedditDriver()
    assert await rd.publish(["respuesta"], REDDIT, reply(Channel.reddit, "t3_abc")) == ["t1_c"]
    assert rec.calls[1].headers["Authorization"] == "bearer A"
    assert "by /u/galturn" in rec.calls[1].headers["User-Agent"]
    assert form(rec.calls[1])["thing_id"] == "t3_abc"
    cfg = ChannelConfig(communities=["r/ficcion"])
    assert await rd.publish(["Título del post\nCuerpo"], REDDIT, None, cfg=cfg) == ["t3_s"]
    sub = form(rec.calls[3])
    assert sub["sr"] == "ficcion" and sub["title"] == "Título del post" and sub["kind"] == "self"
    with pytest.raises(ValueError):
        await rd.publish(["x"], REDDIT, None, cfg=ChannelConfig())
    assert (await rd.check(REDDIT))["account"] == "u/galturn"


async def test_reddit_errores_de_api(monkeypatch):
    def h(r):
        if r.url.host == "www.reddit.com":
            return httpx.Response(200, json={"access_token": "A"})
        return httpx.Response(200, json={"json": {"errors": [["RATELIMIT", "espera", "ratelimit"]]}})
    mock(monkeypatch, h)
    with pytest.raises(RuntimeError, match="RATELIMIT"):
        await drivers.RedditDriver().publish(["x"], REDDIT, reply(Channel.reddit, "t3_a"))


# ---------- Mastodon ----------

async def test_mastodon_hilo(monkeypatch):
    n = iter(range(100))
    rec = mock(monkeypatch, lambda r: httpx.Response(200, json={"id": f"s{next(n)}", "acct": "g", "bot": True}))
    m = drivers.MastodonDriver()
    creds = {"instance": "https://masto.test/", "access_token": "T"}
    assert await m.publish(["uno", "dos"], creds, None) == ["s0", "s1"]
    assert json.loads(rec.calls[1].content)["in_reply_to_id"] == "s0"
    assert rec.calls[0].url.path == "/api/v1/statuses" and rec.calls[0].headers["Idempotency-Key"].startswith("ludus-")
    assert (await m.check(creds))["bot"] is True


# ---------- Telegram ----------

async def test_telegram_canal(monkeypatch):
    def h(r):
        method = r.url.path.rsplit("/", 1)[-1]
        res = {"getMe": {"username": "galturn_bot"}, "getChat": {"id": -100, "title": "Sombras"}}.get(method, {"message_id": 42})
        return httpx.Response(200, json={"ok": True, "result": res})
    rec = mock(monkeypatch, h)
    t = drivers.TelegramDriver()
    creds = {"bot_token": "123:ABC", "chat_id": "@sombras"}
    assert await t.publish(["hola"], creds, None) == ["42"]
    assert rec.calls[0].url.path == "/bot123:ABC/sendMessage"
    assert await t.publish(["pie"], creds, None, media={"image_url": "https://i/x.jpg"}) == ["42"]
    assert rec.calls[1].url.path.endswith("/sendPhoto") and json.loads(rec.calls[1].content)["caption"] == "pie"
    assert (await t.check(creds))["account"] == "@galturn_bot → Sombras"


async def test_telegram_error_no_filtra_token(monkeypatch):
    mock(monkeypatch, lambda r: httpx.Response(401, json={"ok": False, "description": "Unauthorized"}))
    with pytest.raises(RuntimeError) as e:
        await drivers.TelegramDriver().check({"bot_token": "999:SECRETO", "chat_id": "@x"})
    assert "SECRETO" not in str(e.value)
    assert vault.redact("https://api.telegram.org/bot999:SECRETO/getMe") == "https://api.telegram.org/bot***/getMe"


# ---------- Discord ----------

async def test_discord_webhook(monkeypatch):
    rec = mock(monkeypatch, lambda r: httpx.Response(200, json={"id": "777", "name": "Galturn", "channel_id": "9"}))
    d = drivers.DiscordWebhookDriver()
    creds = {"webhook_url": "https://discord.com/api/webhooks/1/TOK"}
    assert await d.publish(["@everyone hola"], creds, None) == ["777"]
    body = json.loads(rec.calls[0].content)
    assert rec.calls[0].url.params["wait"] == "true" and body["allowed_mentions"] == {"parse": []}
    await d.retract(["777"], creds)
    assert rec.calls[1].method == "DELETE" and rec.calls[1].url.path == "/api/webhooks/1/TOK/messages/777"
    assert "TOK" not in vault.redact("Client error for url 'https://discord.com/api/webhooks/1/TOK?wait=true'")


# ---------- Discourse ----------

async def test_discourse_tema_y_respuesta(monkeypatch):
    rec = mock(monkeypatch, lambda r: httpx.Response(200, json={"id": 55, "topic_id": 8}))
    f = drivers.DiscourseDriver()
    creds = {"base_url": "https://foro.test", "api_key": "K", "api_username": "galturn"}
    assert await f.publish(["Un título largo para el tema\nCuerpo"], creds, None,
                           cfg=ChannelConfig(communities=["4"])) == ["55"]
    body = json.loads(rec.calls[0].content)
    assert body["title"] == "Un título largo para el tema" and body["category"] == 4
    assert rec.calls[0].headers["Api-Key"] == "K" and rec.calls[0].headers["Api-Username"] == "galturn"
    await f.publish(["respuesta"], creds, reply(Channel.forum, "8"))
    assert json.loads(rec.calls[1].content) == {"raw": "respuesta", "topic_id": 8}


# ---------- Centralización: matriz y plan ----------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.setenv("LUDUS_TENANTS", str(tmp_path / "no-existe"))
    for k in ("LUDUS_SECRET_GALTURN_BLUESKY", "LUDUS_PUBLIC_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        monkeypatch.delenv(k, raising=False)
    store = Store(tmp_path / "t.db")
    return TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings())), store


def test_matriz_de_conexiones(client, monkeypatch):
    c, store = client
    m = c.get("/connections/matrix").json()
    assert {r["channel"] for r in m["redes"]} == {ch.value for ch in Channel}
    g = m["personajes"][0]["puertas"]
    assert g["bluesky"]["state"] == "falta_credencial" and g["bluesky"]["env_var"] == "LUDUS_SECRET_GALTURN_BLUESKY"
    assert g["mastodon"]["state"] == "apagada" and g["mastodon"]["env_var"] == "LUDUS_SECRET_GALTURN_MASTODON"
    assert g["youtube"]["state"] in ("sin_driver", "apagada")
    monkeypatch.setenv("LUDUS_SECRET_GALTURN_BLUESKY", json.dumps({"identifier": "a", "app_password": "b"}))
    assert c.get("/connections/matrix").json()["personajes"][0]["puertas"]["bluesky"]["state"] == "falta_bio"
    p = store.get_persona("joaquin_galturn")
    p.channels[Channel.bluesky].profile_disclosed = True
    store.upsert_persona(p)
    assert c.get("/connections/matrix").json()["personajes"][0]["puertas"]["bluesky"]["state"] == "lista"


def test_plan_dice_que_falta(client):
    c, _ = client
    pl = c.get("/plan").json()
    assert [f["n"] for f in pl["fases"]] == [1, 2, 3, 4, 5, 6]
    titulos = " | ".join(x["titulo"] for x in pl["pendientes"])
    assert "LUDUS_ADMIN_TOKEN" in titulos and "LLM real" in titulos and "LUDUS_PUBLIC_URL" in titulos
    assert any(x.get("canal") == "bluesky" and "LUDUS_SECRET_GALTURN_BLUESKY" in x["detalle"] for x in pl["pendientes"])
    prios = [x["prioridad"] for x in pl["pendientes"]]
    assert prios == sorted(prios)
    # el MCP devuelve lo mismo
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "ludus_plan", "arguments": {}}}).json()["result"]
    assert json.loads(r["content"][0]["text"]) == pl


def test_todas_las_redes_con_driver_tienen_pasos():
    for ch, con in connections.CONNECTORS.items():
        assert con.steps, ch
        assert (ch in drivers.REGISTRY) == (con.status == "api"), ch

"""El Computer: política por sitio, bucle del agente contra un sitio falso, y su paso por la gobernanza."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from ludus import computer
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from ludus.models import Channel, Mode

FEED = """<!doctype html><meta charset="utf-8"><title>Feed</title>
<button id="start">Empezar una publicación</button>
<a href="/settings">Ajustes de la cuenta</a>
<div id="box" style="display:none">
  <div contenteditable="true" role="textbox" aria-label="Texto de la publicación" style="min-height:40px"></div>
  <button id="send">Publicar</button>
</div>
<div id="posts"></div>
<script>
start.onclick = () => box.style.display = "block";
send.onclick = () => { const p = document.createElement("p"); p.className = "post";
  p.textContent = document.querySelector("[role=textbox]").innerText; posts.append(p); box.style.display = "none"; };
</script>"""


class ScriptLLM:
    """Elige el elemento por su nombre, como lo haría un modelo, siguiendo un guion."""

    def __init__(self, script):
        self.script = list(script)
        self.seen = []

    async def complete(self, *, task, model, system, user):
        self.seen.append(user)
        act, name = self.script.pop(0)
        if act in ("listo", "ayuda", "imposible"):
            return json.dumps({"accion": act, "motivo": name or ""}), 10
        if act == "ir":
            return json.dumps({"accion": "ir", "url": name}), 10
        m = re.search(r"\[(\d+)\] \S+ «[^»]*" + re.escape(name), user)
        return json.dumps({"accion": act, "ref": int(m.group(1)) if m else 999}), 10


async def _yes(_):
    return True


async def _no(_):
    return False


@pytest.fixture
async def page(tmp_path, monkeypatch):
    pw_mod = pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "computer"))
    async with pw_mod.async_playwright() as pw:
        b = await pw.chromium.launch()
        ctx = await b.new_context()

        async def fake(route):
            path = route.request.url.split("linkedin.com", 1)[-1]
            body = "<title>Login</title><input placeholder=correo>" if path.startswith("/login") else FEED
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
        await ctx.route(re.compile(r"https://www\.linkedin\.com/.*"), fake)
        pg = await ctx.new_page()
        await pg.goto("https://www.linkedin.com/feed/")
        yield pg
        await b.close()


def test_politica_por_sitio():
    assert computer.check_policy("linkedin", write=True).account == "operador"
    with pytest.raises(computer.ComputerError, match="API"):
        computer.check_policy("x", write=True)
    computer.check_policy("bluesky", write=False)  # leer sí; publicar va por API
    with pytest.raises(computer.ComputerError):
        computer.check_policy("forocoches", write=False)
    assert computer.on_site("https://www.linkedin.com/feed/", computer.SITES["linkedin"])
    assert not computer.on_site("https://linkedin.com.evil.example/", computer.SITES["linkedin"])


async def test_publica_el_texto_aprobado_con_evidencia(page, tmp_path):
    llm = ScriptLLM([("click", "Empezar una publicación"), ("escribir", "Texto de la publicación"), ("enviar", "Publicar")])
    asked = []

    async def confirm(msg):
        asked.append(msg)
        return True
    run = computer.Run("joaquin_galturn", "linkedin", "Publicar", "publicar", "La ciudad tiene memoria corta.", "d1")
    run = await computer.drive(page, run, llm, "m", takeover=_yes, confirm=confirm)
    assert run.result == "publicado"
    assert await page.locator(".post").inner_text() == "La ciudad tiene memoria corta."
    assert len(asked) == 1 and "memoria corta" in asked[0]  # siempre pregunta antes de enviar
    assert {"antes", "antes_de_enviar", "despues"} <= set(run.evidence)
    assert all(len(v["sha256"]) == 64 and v["archivo"].startswith(str(tmp_path)) for v in run.evidence.values())


async def test_no_envia_sin_confirmacion_ni_sin_escribir(page):
    run = computer.Run("g", "linkedin", "Publicar", "publicar", "Hola")
    llm = ScriptLLM([("enviar", "Empezar una publicación"), ("click", "Empezar una publicación"), ("escribir", "Texto"), ("enviar", "Publicar")])
    run = await computer.drive(page, run, llm, "m", takeover=_yes, confirm=_no)
    assert run.steps[0]["error"].startswith("no se envía")
    assert run.result == "cancelado" and await page.locator(".post").count() == 0


async def test_no_sale_del_sitio_y_pide_ayuda_en_el_login(page):
    llm = ScriptLLM([("ir", "https://evil.example/"), ("ir", "https://www.linkedin.com/login"), ("listo", "")])
    taken = []

    async def takeover(msg):
        taken.append(msg)
        await page.goto("https://www.linkedin.com/feed/")  # la persona inicia sesión
        return True
    run = await computer.drive(page, computer.Run("g", "linkedin", "Leer", "leer"), llm, "m", takeover=takeover, confirm=_no)
    assert run.steps[0]["error"] == "fuera del sitio"
    assert taken and "iniciar sesión" in taken[0]
    assert run.result == "leido" and "Empezar una publicación" in run.read


async def test_la_cola_publica_y_marca_en_ludus(page):
    class FakeAPI:
        posted = []

        async def get(self, path, **params):
            if path == "/status":
                return {"kill_switch": False}
            if path == "/drafts":
                return [{"id": "d9", "persona_id": "g", "channel": "linkedin", "body": ["Uno", "Dos"], "reply_to": None},
                        {"id": "d8", "persona_id": "g", "channel": "x", "body": ["x"], "reply_to": None}]
            return {"persona": {"channels": {"linkedin": {"via": "computer", "handle": "Galturn"}, "x": {"via": "api"}}}}

        async def post(self, path, body):
            self.posted.append((path, body))

    async def open_page(pid, site, url):
        async def close():
            pass
        return page, close

    api = FakeAPI()
    llm = ScriptLLM([("click", "Empezar"), ("escribir", "Texto"), ("enviar", "Publicar")])
    res = await computer.process_queue(api, llm, "m", open_page, takeover=_yes, confirm=_yes)
    assert res == [{"borrador": "d9", "resultado": "publicado", "url": "https://www.linkedin.com/feed/"}]
    path, body = api.posted[0]
    assert path == "/drafts/d9/published" and body["via"] == "computer"
    assert "archivo" not in json.dumps(body)  # a Ludus solo van hashes, las capturas quedan en tu máquina
    assert "página «Galturn»" in llm.seen[0]


def test_via_computer_siempre_bajo_tutela_y_se_cierra_con_evidencia(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.setenv("LUDUS_TENANTS", str(tmp_path / "x"))
    store = Store(tmp_path / "t.db")
    c = TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings()))
    p = store.get_persona("joaquin_galturn")
    cfg = p.channels[Channel.linkedin]
    cfg.via, cfg.profile_disclosed = "computer", True
    store.upsert_persona(p.model_copy(update={"mode": Mode.AUTONOMOUS}))
    d = c.post("/events", json={"persona_id": p.id, "idea": "Hola", "channels": ["linkedin"]}).json()[0]
    assert d["status"] == "pending_review"  # aunque el personaje sea autónomo
    assert c.post(f"/drafts/{d['id']}/published", json={"url": "https://www.linkedin.com/x"}).status_code == 409
    r = c.post(f"/reviews/{d['id']}/decision", json={"decision": "approve"}).json()
    assert r["status"] == "ready_manual"  # LinkedIn tiene driver, pero via=computer no lo usa
    ev = {"despues": {"sha256": "a" * 64}}
    r = c.post(f"/drafts/{d['id']}/published", json={"url": "https://www.linkedin.com/x", "via": "computer", "evidencia": ev}).json()
    assert r["status"] == "published" and r["external_ids"] == ["https://www.linkedin.com/x"]
    last = c.get("/audit").json()["entries"][0]
    assert last["action"] == "published" and last["payload"]["evidencia"] == ev
    cell = {x["channel"]: x for x in c.get(f"/personas/{p.id}/connections").json()}["linkedin"]
    assert cell["state"] == "por_computer" and cell["env_var"] == ""
    sitios = {s["sitio"]: s for s in c.get("/computer").json()}
    assert sitios["linkedin"]["policy"] == "tu_cuenta" and sitios["x"]["policy"] == "usar_api"

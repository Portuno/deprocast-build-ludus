"""La estación del Computer: transmisión, control compartido, preguntas al panel y seguridad del WebSocket."""
import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ludus import estacion

from test_computer import FEED, ScriptLLM


class Sink:
    """Hace de panel conectado: junta lo que manda la estación."""

    def __init__(self):
        self.json, self.frames = [], []

    async def send_json(self, m):
        self.json.append(m)

    async def send_bytes(self, b):
        self.frames.append(b)

    def last(self, t):
        return next((m for m in reversed(self.json) if m.get("t") == t), None)


async def _route(ctx):
    async def fake(route):
        path = route.request.url.split("linkedin.com", 1)[-1]
        body = '<meta charset="utf-8"><title>Login</title><input placeholder=correo>' if path.startswith("/login") else FEED
        await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
    await ctx.route(re.compile(r"https://www\.linkedin\.com/.*"), fake)


async def until(cond, timeout=8.0):
    for _ in range(int(timeout / 0.05)):
        if cond():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("no pasó a tiempo")


@pytest.fixture
async def station(tmp_path, monkeypatch):
    pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    st = estacion.Station(on_context=_route)
    sink = Sink()
    await st.join(sink, "g")
    yield Mirador(st, sink), sink
    await st.shutdown()


class Mirador:
    """Lo que hace un panel: mira un Computer y le manda órdenes."""

    def __init__(self, st, sink):
        self.st, self.sink = st, sink

    async def handle(self, m):
        await self.st.handle(self.sink, m)

    def __getattr__(self, k):  # page, question, control… del Computer que mira
        return getattr(self.st.sesion(self.st.mira[self.sink]), k)

    def __setattr__(self, k, v):
        if k in ("st", "sink"):
            object.__setattr__(self, k, v)
        else:
            setattr(self.st, k, v)


async def test_abre_y_transmite_la_pantalla(station):
    st, sink = station
    await st.handle({"t": "abrir", "persona": "g", "sitio": "linkedin"})
    assert sink.frames and sink.frames[-1][:3] == b"\xff\xd8\xff"  # JPEG
    assert sink.last("estado")["url"] == "https://www.linkedin.com/feed/"
    # una persona puede ir a cualquier sitio público, pero nunca a la red interna
    for interna in ("http://127.0.0.1:3000/bots", "http://169.254.169.254/latest/meta-data/", "localhost:8000"):
        await st.handle({"t": "abrir", "persona": "g", "sitio": "linkedin", "url": interna})
        assert "no es un sitio público" in sink.last("error")["texto"], interna
    await st.handle({"t": "abrir", "persona": "g", "sitio": "forocoches"})
    assert "no actúa" in sink.last("error")["texto"]


async def test_la_persona_maneja_mouse_y_teclado(station):
    st, sink = station
    await st.handle({"t": "abrir", "persona": "g", "sitio": "linkedin"})
    vp = st.page.viewport_size

    async def click_on(sel):
        b = await st.page.locator(sel).bounding_box()
        await st.handle({"t": "mouse", "kind": "click", "x": (b["x"] + b["width"] / 2) / vp["width"],
                         "y": (b["y"] + b["height"] / 2) / vp["height"]})
    await click_on("#start")
    assert await st.page.locator("#box").is_visible()
    await click_on("[role=textbox]")
    await st.handle({"t": "texto", "text": "Escrito a mano"})
    await st.handle({"t": "tecla", "key": "rm -rf"})  # teclas fuera de la lista se ignoran
    await click_on("#send")
    assert await st.page.locator(".post").inner_text() == "Escrito a mano"


async def test_el_agente_pregunta_y_la_persona_puede_tomar_el_control(station):
    st, sink = station
    posted = []

    class FakeAPI:
        async def get(self, path, **params):
            if path == "/status":
                return {"kill_switch": False}
            if path == "/drafts":
                return [{"id": "d1", "persona_id": "g", "channel": "linkedin", "body": ["Hola desde la estación"], "reply_to": None}]
            return {"persona": {"channels": {"linkedin": {"via": "computer"}}}}

        async def post(self, path, body):
            posted.append((path, body))

    st.llm, st.model, st.api = ScriptLLM([("click", "Empezar"), ("escribir", "Texto"), ("enviar", "Publicar")]), "m", FakeAPI()
    await st.handle({"t": "abrir", "persona": "g", "sitio": "linkedin"})
    await st.handle({"t": "tomar"})  # tomás el control antes de que arranque
    await st.handle({"t": "cola"})
    await asyncio.sleep(0.3)
    assert not any(m.get("t") == "paso" for m in sink.json)  # en pausa: el agente espera
    await st.handle({"t": "mouse", "kind": "move", "x": 0.5, "y": 0.5})
    await st.handle({"t": "devolver"})
    await until(lambda: st.question is not None)
    assert st.question["tipo"] == "confirmar" and "Hola desde la estación" in st.question["texto"]
    await st.handle({"t": "mouse", "kind": "move", "x": 0.9, "y": 0.9})  # mover el mouse no toma el control
    assert sink.last("estado")["control"] == "agente"
    await st.handle({"t": "mouse", "kind": "click", "x": 0.9, "y": 0.9})  # tocar sí: el agente queda en pausa
    assert sink.last("estado")["control"] == "humano" and "Tomaste el control" in sink.last("info")["texto"]
    await st.handle({"t": "responder", "valor": True})
    await asyncio.sleep(0.3)
    assert not posted  # dijiste que sí, pero el control lo tenés vos: no hace el clic final
    await st.handle({"t": "devolver"})
    await until(lambda: sink.last("resultado") is not None)
    assert posted and posted[0][0] == "/drafts/d1/published"
    assert sink.last("estado")["control"] == "libre"
    assert [m["accion"] for m in sink.json if m.get("t") == "paso"] == ["click", "escribir", "enviar"]


async def test_login_pide_tomar_el_control(station):
    st, sink = station
    st.llm, st.model = ScriptLLM([("listo", "")]), "m"
    await st.handle({"t": "leer", "persona": "g", "sitio": "linkedin", "url": "https://www.linkedin.com/login"})
    await until(lambda: st.question is not None)
    assert st.question["tipo"] == "control" and st.control == "humano"
    await st.handle({"t": "ir", "url": "https://www.linkedin.com/feed/"})  # la persona inicia sesión
    await st.handle({"t": "responder", "valor": True})
    await until(lambda: sink.last("resultado") is not None)
    assert sink.last("resultado")["texto"] == "leido"


def test_websocket_pide_token_y_mismo_origen():
    st = estacion.Station()
    app = estacion.create_app(st, "secreto", ["https://ludus.example"])
    c = TestClient(app)
    page = c.get("/")
    assert "frame-ancestors 'self' https://ludus.example" in page.headers["content-security-policy"]
    with c.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"t": "hola", "token": "otro"}))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
        assert e.value.code == 4401
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws", headers={"origin": "https://malo.example"}) as ws:
            ws.receive_text()
    with c.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"t": "hola", "token": "secreto", "persona": "nandu_perez"}))
        m = ws.receive_json()
        assert m["t"] == "estado" and m["control"] == "libre" and m["persona"] == "nandu_perez"
        assert "forocoches" not in {s["sitio"] for s in m["sitios"]}
        ws.send_text(json.dumps({"t": "mirar", "persona": "../otro"}))
        assert "personaje inválido" in ws.receive_json()["texto"]
    assert c.post("/leer", json={"persona": "g", "sitio": "linkedin"}).status_code == 401
    assert c.post("/leer", json={"persona": "g", "sitio": "linkedin"}, headers={"authorization": "Bearer otro"}).status_code == 401
    r = c.post("/leer", json={"persona": "g", "sitio": "x"}, headers={"authorization": "Bearer secreto"})
    assert r.status_code == 409 and "un Bot no usa el Computer" in r.json()["error"]


def test_token_obligatorio_fuera_de_esta_maquina(monkeypatch):
    monkeypatch.delenv("LUDUS_COMPUTER_TOKEN", raising=False)
    tok, generated = estacion.resolve_token("127.0.0.1")
    assert generated and len(tok) >= 24
    with pytest.raises(SystemExit, match="LUDUS_COMPUTER_TOKEN"):
        estacion.resolve_token("0.0.0.0")
    monkeypatch.setenv("LUDUS_COMPUTER_TOKEN", "corto")
    with pytest.raises(SystemExit):
        estacion.resolve_token("0.0.0.0")
    monkeypatch.setenv("LUDUS_COMPUTER_TOKEN", "x" * 32)
    assert estacion.resolve_token("0.0.0.0") == ("x" * 32, False)


def test_detras_del_tunel_y_salud_para_el_panel():
    app = estacion.create_app(estacion.Station(), "s" * 32, ["https://ludus.example"], "https://computer.example")
    c = TestClient(app)
    r = c.get("/salud", headers={"origin": "https://ludus.example"})
    assert r.json()["ok"] and r.headers["access-control-allow-origin"] == "https://ludus.example"
    assert "access-control-allow-origin" not in c.get("/salud", headers={"origin": "https://otro.example"}).headers
    # el túnel puede reescribir el Host: se acepta el origen público declarado
    with c.websocket_connect("/ws", headers={"origin": "https://computer.example", "host": "estacion:8770"}) as ws:
        ws.send_text(json.dumps({"t": "hola", "token": "s" * 32}))
        assert ws.receive_json()["t"] == "estado"
    assert estacion.origin_of("https://computer.example/algo#t=1") == "https://computer.example"
    assert estacion.origin_of("javascript:alert(1)") == ""


async def test_un_computer_por_personaje(tmp_path, monkeypatch):
    """Cada personaje tiene su Computer: lo que pasa en uno no llega a quien mira otro."""
    pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    st = estacion.Station(on_context=_route, max_abiertas=1)
    a, b = Sink(), Sink()
    await st.join(a, "ana")
    await st.join(b, "beto")
    try:
        await st.handle(a, {"t": "abrir", "sitio": "linkedin"})
        assert a.frames and not b.frames
        assert st.sesion("ana").state()["url"] and not st.sesion("beto").page
        assert b.last("sesiones")["lista"][0]["persona"] == "ana"  # beto ve que ana tiene uno abierto
        await st.handle(a, {"t": "tomar"})
        assert st.sesion("ana").control == "humano" and st.sesion("beto").control == "libre"
        # LinkedIn usa tu perfil para todos: mientras ana lo usa, beto no lo abre
        await st.handle(b, {"t": "abrir", "sitio": "linkedin"})
        assert "en uso en el Computer de ana" in b.last("error")["texto"]
        await st.handle(a, {"t": "devolver"})
        await st.handle(b, {"t": "abrir", "sitio": "linkedin"})  # libre: se cierra el de ana y abre el de beto
        assert st.sesion("beto").page and not st.sesion("ana").ctx
        # cambiar de Computer desde el mismo panel
        await st.handle(a, {"t": "mirar", "persona": "beto"})
        assert st.mira[a] == "beto" and a.last("estado")["persona"] == "beto"
    finally:
        await st.shutdown()


async def test_ludus_pide_una_lectura_por_http(tmp_path, monkeypatch):
    pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    st = estacion.Station(llm=ScriptLLM([("listo", "")]), model="m", on_context=_route)
    sink = Sink()
    await st.join(sink, "g")
    try:
        r = await st.leer("g", "linkedin", "https://www.linkedin.com/feed/", espera=20, pedido_por="Bot g")
        assert r["resultado"] == "leido" and "Empezar" in r["lectura"]
        assert any(m.get("texto") == "Lectura pedida por Bot g" for m in sink.json)
        with pytest.raises(estacion.ComputerError, match="no es de LinkedIn"):
            await st.leer("g", "linkedin", "https://evil.example/", espera=5)
        # pide login: la lectura queda esperando que tomes el control y Ludus recibe «sigue»
        st.llm = ScriptLLM([("listo", "")])
        r = await st.leer("g", "linkedin", "https://www.linkedin.com/login", espera=1)
        assert r["resultado"] == "sigue" and "tomes el control" in r["detalle"]
    finally:
        await st.shutdown()


def test_estacion_integrada_en_ludus(tmp_path, monkeypatch):
    """Ludus monta su propia estación: el panel pide el acceso con su token y el WebSocket abre el Computer del Bot."""
    pytest.importorskip("playwright.async_api")
    from ludus import mcp
    from ludus.api import create_app
    from ludus.config import get_settings
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "a" * 30)
    monkeypatch.delenv("LUDUS_COMPUTER_TOKEN", raising=False)
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    c = TestClient(create_app(s=get_settings()))
    assert c.get("/computer/acceso").status_code == 401
    h = {"Authorization": "Bearer " + "a" * 30}
    acc = c.get("/computer/acceso", headers=h).json()
    tok = acc["url"].split("#t=")[1]
    assert acc["url"].startswith("/estacion/#t=") and len(tok) >= 40 and "a" * 30 not in tok
    assert tok == estacion.token_integrado("a" * 30) != estacion.token_integrado("b" * 30)
    assert c.get("/status", headers=h).json()["computer_integrado"] is True
    assert "GET /computer/acceso" in mcp.SIN_MCP
    assert "frame-ancestors 'self'" in c.get("/estacion/").headers["content-security-policy"]
    with c.websocket_connect("/estacion/ws") as ws:
        ws.send_text(json.dumps({"t": "hola", "token": tok, "persona": "joaquin_galturn"}))
        assert ws.receive_json()["persona"] == "joaquin_galturn"
    monkeypatch.setenv("LUDUS_COMPUTER", "0")
    c2 = TestClient(create_app(s=get_settings()))
    assert c2.get("/computer/acceso", headers=h).status_code == 404


async def test_la_persona_navega_cualquier_sitio_publico(tmp_path, monkeypatch):
    pytest.importorskip("playwright.async_api")
    from ludus import computer
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    monkeypatch.setattr(computer, "host_publico", lambda h: h == "sitio.example")
    pedidos = []

    async def rutas(ctx):
        async def fake(route):
            pedidos.append(route.request.url)
            await route.fulfill(status=200, content_type="text/html", body='<title>Sitio</title><img src="http://10.0.0.5/x.png">')
        await _route(ctx)
        await ctx.route(re.compile(r"https://sitio\.example/.*"), fake)

    st = estacion.Station(on_context=rutas)
    sink = Sink()
    await st.join(sink, "g")
    m = Mirador(st, sink)
    try:
        await m.handle({"t": "abrir", "persona": "g", "sitio": "linkedin", "url": "sitio.example/hola"})
        e = sink.last("estado")
        assert e["sitio"] == "web" and e["url"] == "https://sitio.example/hola"
        assert "memoria" in e
        # desde «web», escribir una URL de LinkedIn la abre en su sitio (con su perfil)
        await m.handle({"t": "ir", "persona": "g", "url": "https://www.linkedin.com/feed/"})
        assert sink.last("estado")["sitio"] == "linkedin"
        # el agente no lee ni publica en «web»
        with pytest.raises(computer.ComputerError):
            await st.leer("g", "web", "https://sitio.example/", 5)
        # sin memoria, avisa en vez de abrir
        monkeypatch.setattr(computer, "memoria", lambda: {"limite_mb": 512, "uso_mb": 300})
        await m.handle({"t": "abrir", "persona": "h", "sitio": "web", "url": "https://sitio.example/"})
        assert "no hay memoria" in sink.last("error")["texto"]
    finally:
        await st.shutdown()


async def test_la_barra_entiende_comandos_y_busquedas(tmp_path, monkeypatch):
    pytest.importorskip("playwright.async_api")
    from ludus import computer
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    monkeypatch.setattr(computer, "host_publico", lambda h: h in ("sitio.example", "duckduckgo.com"))

    async def rutas(ctx):
        async def fake(route):
            await route.fulfill(status=200, content_type="text/html",
                                body='<title>Largo</title><div style="height:6000px">arriba</div>')
        await ctx.route(re.compile(r"https://(sitio\.example|duckduckgo\.com)/.*"), fake)

    st = estacion.Station(on_context=rutas)
    sink = Sink()
    await st.join(sink, "g")
    m = Mirador(st, sink)
    try:
        await m.handle({"t": "abrir", "persona": "g", "sitio": "web", "url": "sitio.example/"})
        await m.handle({"t": "ir", "persona": "g", "url": "bajá 2 páginas"})
        await until(lambda: "bajá 2 páginas" in (sink.last("info") or {}).get("texto", ""))
        assert await m.page.evaluate("() => scrollY") > 1000
        await m.handle({"t": "ir", "persona": "g", "url": "al principio"})
        assert await m.page.evaluate("() => scrollY") == 0
        # lo que no es dirección ni comando se busca
        await m.handle({"t": "ir", "persona": "g", "url": "clima en madrid"})
        assert sink.last("estado")["url"].startswith("https://duckduckgo.com/?q=clima+en+madrid")
        await m.handle({"t": "ir", "persona": "g", "url": "atrás"})
        await until(lambda: m.page.url.startswith("https://sitio.example/"))
    finally:
        await st.shutdown()


async def test_el_duenio_corrige_al_agente_a_mitad_de_camino(station):
    st, sink = station
    st.llm, st.model = ScriptLLM([("listo", "")]), "m"
    await st.handle({"t": "abrir", "persona": "g", "sitio": "linkedin"})
    await st.handle({"t": "nota", "texto": "algo"})
    assert "no hay una tarea en curso" in sink.last("error")["texto"]
    await st.handle({"t": "tomar"})  # en pausa, para escribirle antes del primer paso
    await st.handle({"t": "leer", "sitio": "linkedin"})
    await st.handle({"t": "nota", "texto": "  no,   mirá la segunda publicación  "})
    await until(lambda: "Nota para el agente: no, mirá la segunda publicación" in sink.last("info")["texto"])
    await st.handle({"t": "devolver"})
    await until(lambda: sink.last("resultado") is not None)
    assert "Correcciones del dueño" in st.llm.seen[0] and "- no, mirá la segunda publicación" in st.llm.seen[0]
    assert st.notas == []  # terminada la tarea, las notas se borran

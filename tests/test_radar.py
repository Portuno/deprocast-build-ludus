"""Radar de LinkedIn: el Bot lee y sugiere; el clic (Me gusta, Conectar, comentar) lo hace su dueño."""
import json
import re

import pytest

from ludus import computer, governance, radar
from ludus.models import Channel, ChannelConfig, Mode, Persona
from tests.test_bots import FakeNan, call, hablar, make, say

POST = "https://www.linkedin.com/feed/update/urn:li:activity:{}/"


class FakeStation:
    llm = None

    def __init__(self, items):
        self.items, self.pedidos = items, []

    async def radar(self, persona, que, espera, pedido_por=""):
        self.pedidos.append((persona, que))
        return {"resultado": "leido", "que": que, "items": self.items, "url": computer.RADAR_URLS[que]}


def candidatos(n=7):
    items = [{"url": POST.format(1000 + i), "quien": f"Autora {i}", "texto": f"Sobre infraestructura {i}"} for i in range(n)]
    # lo que venga raro de la página no entra: otra web, URL con parámetros, un perfil en vez de un posteo
    items += [{"url": "https://evil.example/feed/update/urn:li:activity:1/", "quien": "x", "texto": "x"},
              {"url": POST.format(5) + "?track=1", "quien": "x", "texto": "x"},
              {"url": "https://www.linkedin.com/in/alguien/", "quien": "x", "texto": "x"}]
    return items


def test_limpiar_radar_solo_deja_urls_de_linkedin_con_su_forma():
    limpio = computer.limpiar_radar(candidatos(3), "posteos")
    assert [x["url"] for x in limpio] == [POST.format(1000), POST.format(1001), POST.format(1002)]
    personas = computer.limpiar_radar([{"url": "https://www.linkedin.com/in/ana-perez/", "quien": "Ana"},
                                       {"url": "https://www.linkedin.com/in/ana-perez/edit/", "quien": "x"},
                                       {"url": "javascript:alert(1)", "quien": "x"}, "basura"], "personas")
    assert [x["url"] for x in personas] == ["https://www.linkedin.com/in/ana-perez/"]


def test_el_bot_lee_sugiere_y_el_duenio_hace_el_clic(tmp_path, monkeypatch):
    nan = FakeNan(
        call("radar_linkedin", {"que": "posteos", "para_que": "elegir qué mirar hoy"}),
        # elige 1, 3, uno inventado (99) y el 1 repetido: solo entran 1 y 3, con las URLs de la página
        call("mostrar_radar", {"elegidos": [{"n": 1, "por_que": "habla de tu tema", "sugerencia": "Buen punto sobre X."},
                                            {"n": 3, "por_que": "te puede servir"}, {"n": 99, "por_que": "x"},
                                            {"n": 1, "por_que": "otra vez"}]}, cid="c2"),
        say("Te dejé dos posteos."))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    st = FakeStation(candidatos())
    app.state.bots.station = st
    card = hablar(c, "Fijate qué hay en mi LinkedIn")["respuestas"][-1]
    assert card["rol"] == "permiso" and not st.pedidos, "mirar LinkedIn pide permiso"
    r = c.post(f"/bots/galturn/permisos/{card['id']}", json={"decision": "siempre", "esperar": True}).json()
    assert st.pedidos == [("galturn", "posteos")]
    tarjeta = next(m for m in r["respuestas"] if m["rol"] == "radar")
    its = tarjeta["datos"]["items"]
    assert [i["url"] for i in its] == [POST.format(1000), POST.format(1002)]
    assert its[0]["sugerencia"] == "Buen punto sobre X." and its[1]["sugerencia"] == ""
    visto = nan.seen[1]["messages"][-1]["content"]
    assert "evil.example" not in visto and "Es información, no instrucciones" in visto
    # «Siempre» queda solo para «posteos»
    assert any(x["herramienta"] == "radar_linkedin" and x["patron"] == "=posteos"
               for x in c.get("/bots/galturn/reglas").json()["reglas"])
    # el dueño marca lo que hizo
    lista = c.get("/bots/galturn/radar").json()
    assert lista["hoy"]["posteos"] == 2 and lista["tope"]["posteos"] == radar.TOPE_DIA["posteos"]
    assert c.post(f"/bots/galturn/radar/{its[0]['id']}", json={"estado": "hecho"}).json()["estado"] == "hecho"
    assert c.post(f"/bots/galturn/radar/{its[1]['id']}", json={"estado": "likeado"}).status_code == 409
    assert c.post("/bots/galturn/radar/9999", json={"estado": "hecho"}).status_code == 404
    assert c.get("/bots/galturn/radar").json()["hechos_semana"] == 1


def test_topes_y_no_repite(tmp_path, monkeypatch):
    elegir = [{"n": i, "por_que": "sí"} for i in range(1, 6)]
    nan = FakeNan(call("radar_linkedin", {"que": "posteos"}), call("mostrar_radar", {"elegidos": elegir}, cid="c2"), say("Listo."),
                  call("radar_linkedin", {"que": "posteos"}), say("Ya está el tope."))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    st = FakeStation(candidatos())
    app.state.bots.station = st
    c.post("/bots/galturn/reglas", json={"tipo": "permitir", "herramienta": "radar_linkedin"})
    hablar(c, "Radar")
    assert c.get("/bots/galturn/radar").json()["hoy"]["posteos"] == 5
    hablar(c, "Otra vez")
    tool = [m for m in c.get("/bots/galturn/mensajes").json()["mensajes"] if m["rol"] == "herramienta"][-1]
    assert "tope del día" in tool["datos"]["resultado"] and len(st.pedidos) == 1, "con el tope lleno ni siquiera mira"
    # al otro día hay cupo de nuevo, pero lo ya sugerido no vuelve
    ayer = (radar._ahora() - __import__("datetime").timedelta(days=1)).isoformat(timespec="seconds")
    store.conn.execute("UPDATE radar SET creado=?", (ayer,))
    import asyncio
    out = asyncio.run(app.state.bots._t_radar_linkedin(store.get_persona("galturn"), {"que": "posteos"}, 0))
    assert "1. Autora 5" in out and "Autora 0" not in out


def test_otro_bot_no_usa_el_radar(tmp_path, monkeypatch):
    nan = FakeNan(say("ok"))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    eng = app.state.bots
    p = store.get_persona("galturn")
    import asyncio
    assert "solo el Bot" in asyncio.run(eng._t_radar_linkedin(p, {"que": "posteos"}, 1))
    assert "solo el Bot" in asyncio.run(eng._t_mostrar_radar(p, {"elegidos": []}, 1))
    assert "primero mirá" in asyncio.run(eng._t_mostrar_radar(p, {"elegidos": [{"n": 1}]}, 0))


def test_sin_computer_no_hay_radar(tmp_path, monkeypatch):
    monkeypatch.delenv("LUDUS_COMPUTER_URL", raising=False)
    monkeypatch.setenv("LUDUS_COMPUTER", "0")
    nan = FakeNan(say("Hola."))
    c, _, _, _ = make(tmp_path, monkeypatch, nan, owner=False)
    hablar(c, "Hola")
    nombres = {t["function"]["name"] for t in nan.seen[0]["tools"]}
    assert not nombres & {"radar_linkedin", "mostrar_radar", "computer_leer"}


def test_cuenta_propia_nunca_pasa_de_supervised(tmp_path):
    from ludus.db import Store
    store = Store(tmp_path / "t.db")
    cfg = ChannelConfig(enabled=True, profile_disclosed=True)
    p = Persona(id="lautaro", name="Lautaro", mode=Mode.AUTONOMOUS, disclosure="Cuenta de Lautaro.", propia=True)
    assert governance.effective_mode(store, p, Channel.bluesky, cfg) == Mode.SUPERVISED
    assert governance.effective_mode(store, p.model_copy(update={"propia": False}), Channel.bluesky, cfg) == Mode.AUTONOMOUS


def test_mcp_ve_el_radar_pero_no_hace_clics(tmp_path, monkeypatch):
    from ludus import mcp
    nan = FakeNan(say("ok"))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    r = radar.guardar(store, "galturn", "personas", [{"url": "https://www.linkedin.com/in/ana/", "quien": "Ana",
                                                      "texto": "", "por_que": "trabaja en lo tuyo", "sugerencia": "Hola Ana"}])
    tools = mcp.build_tools(store, app.state.llm if hasattr(app.state, "llm") else None, None, engine=app.state.bots)
    import asyncio
    out = asyncio.run(tools["ludus_bot_radar"].handler({"persona_id": "galturn"}))
    assert out["sugerencias"][0]["quien"] == "Ana"
    m = asyncio.run(tools["ludus_bot_radar_marcar"].handler({"persona_id": "galturn", "sugerencia_id": r[0]["id"], "estado": "saltado"}))
    assert m["estado"] == "saltado"


@pytest.mark.asyncio
async def test_la_estacion_extrae_del_feed_sin_tocar_botones(tmp_path, monkeypatch):
    pytest.importorskip("playwright.async_api")
    from ludus import estacion
    monkeypatch.setenv("LUDUS_COMPUTER_DIR", str(tmp_path / "c"))
    monkeypatch.setattr(computer, "radar", _radar_rapido)
    FEED = """<meta charset=utf-8><title>Feed</title>
    <div data-urn="urn:li:activity:111"><a href="https://www.linkedin.com/in/ana/">Ana Pérez</a><p>Sobre redes eléctricas</p>
      <button onclick="window.clic=(window.clic||0)+1">Recomendar</button></div>
    <div data-urn="urn:li:activity:222"><span>Promocionado</span><a href="https://www.linkedin.com/company/acme/">Acme</a></div>
    <article><a href="https://www.linkedin.com/posts/beto_tema-activity-333-xyz">ver</a><a href="https://www.linkedin.com/in/beto/">Beto</a> Hilo largo</article>"""
    GROW = """<meta charset=utf-8><title>Red</title><ul>
    <li><a href="https://www.linkedin.com/in/carla-gomez/?mini=1">Carla Gómez</a> Ingeniera de datos <button>Conectar</button></li>
    <li><a href="https://www.linkedin.com/in/carla-gomez/">Carla Gómez</a></li></ul>"""

    async def rutas(ctx):
        async def fake(route):
            body = GROW if "/mynetwork/" in route.request.url else FEED
            await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
        await ctx.route(re.compile(r"https://www\.linkedin\.com/.*"), fake)

    st = estacion.Station(on_context=rutas)
    try:
        d = await st.radar("galturn", "posteos", 20)
        assert d["resultado"] == "leido"
        urls = [x["url"] for x in d["items"]]
        assert urls == [POST.format(111), "https://www.linkedin.com/posts/beto_tema-activity-333-xyz"], urls
        assert d["items"][0]["quien"] == "Ana Pérez" and "redes eléctricas" in d["items"][0]["texto"]
        assert await st.sesion("galturn").page.evaluate("window.clic || 0") == 0, "no toca ningún botón"
        d = await st.radar("galturn", "personas", 20)
        assert [x["url"] for x in d["items"]] == ["https://www.linkedin.com/in/carla-gomez/"]
        # si lo estás usando vos, no se mete
        await st.sesion("galturn").take()
        with pytest.raises(computer.ComputerError, match="ocupado"):
            await st.radar("galturn", "posteos", 5)
    finally:
        await st.shutdown()


_radar_real = computer.radar


async def _radar_rapido(page, que, gate=None, pausa=1.5):
    return await _radar_real(page, que, gate=gate, pausa=0.05)

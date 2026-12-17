"""El Computer de casa: se registra en Ludus mientras está prendido y los Bots lo usan en vez del de adentro."""
import json
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from ludus import casa
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from tests.test_bots import FakeNan, call, hablar, make, say

URL = "https://abc-def.trycloudflare.com"
TOK = "t" * 40


def app(tmp_path, monkeypatch, clave=True):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.setenv("LUDUS_COMPUTER", "0")
    if clave:
        monkeypatch.setenv("LUDUS_CLAVE_BOVEDA", "una-frase-larga-para-la-boveda-de-prueba")
    store = Store(tmp_path / "t.db")
    return TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings())), store


def test_registrar_dar_de_baja_y_vencer(tmp_path, monkeypatch):
    c, store = app(tmp_path, monkeypatch)
    assert c.get("/computer/estacion").json()["conectada"] is False
    assert c.put("/computer/estacion", json={"url": "http://inseguro.example", "token": TOK}).status_code == 409
    assert c.put("/computer/estacion", json={"url": URL, "token": "corto"}).status_code == 409
    r = c.put("/computer/estacion", json={"url": URL + "/", "token": TOK}).json()
    assert r == {"conectada": True, "url": URL, "visto": r["visto"]}
    acc = c.get("/computer/acceso").json()
    assert acc["casa"] and acc["url"] == f"{URL}/#t={TOK}"
    # el token nunca aparece en el estado ni en la auditoría
    assert TOK not in c.get("/computer/estacion").text and TOK not in c.get("/audit").text
    # el latido con lo mismo no llena la auditoría
    n = len(c.get("/audit").json())
    c.put("/computer/estacion", json={"url": URL, "token": TOK})
    assert len(c.get("/audit").json()) == n
    # si la compu se apaga de golpe, a los minutos deja de usarse sola
    viejo = (datetime.now(timezone.utc) - casa.VIGENCIA - timedelta(minutes=1)).isoformat(timespec="seconds")
    store.set_flag(casa.FLAG_VISTO, viejo)
    assert casa.registrada(store) is None and c.get("/computer/acceso").status_code == 404
    c.put("/computer/estacion", json={"url": URL, "token": TOK})
    assert c.delete("/computer/estacion").json()["ok"] and casa.registrada(store) is None


def test_sin_clave_no_registra(tmp_path, monkeypatch):
    monkeypatch.delenv("LUDUS_SECRET_DEPROCAST_DUENO", raising=False)
    monkeypatch.delenv("LUDUS_CLAVE_BOVEDA", raising=False)
    c, _ = app(tmp_path, monkeypatch, clave=False)
    r = c.put("/computer/estacion", json={"url": URL, "token": TOK})
    assert r.status_code == 409 and "LUDUS_CLAVE_BOVEDA" in r.json()["detail"]


def test_el_bot_usa_el_computer_de_casa(tmp_path, monkeypatch):
    from tests.test_bots import _REAL_CLIENT
    monkeypatch.setenv("LUDUS_CLAVE_BOVEDA", "una-frase-larga-para-la-boveda-de-prueba")
    nan = FakeNan(call("radar_linkedin", {"que": "personas"}), say("Miré."))
    c, store, fake, _ = make(tmp_path, monkeypatch, nan, owner=False)
    casa.registrar(store, URL, TOK)
    c.post("/bots/galturn/reglas", json={"tipo": "permitir", "herramienta": "radar_linkedin"})
    pedidos = []

    def estacion(req):
        if req.url.host != "abc-def.trycloudflare.com":
            return fake(req)
        pedidos.append((str(req.url), req.headers["authorization"], json.loads(req.content)))
        return httpx.Response(200, json={"resultado": "leido", "que": "personas",
                                         "items": [{"url": "https://www.linkedin.com/in/ana/", "quien": "Ana", "texto": "x"}]})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _REAL_CLIENT(**{**kw, "transport": httpx.MockTransport(estacion)}))
    hablar(c, "Mirá gente para conectar")
    assert pedidos and pedidos[0][0] == URL + "/radar" and pedidos[0][1] == "Bearer " + TOK
    assert pedidos[0][2]["persona"] == "galturn" and pedidos[0][2]["que"] == "personas"
    assert "1. Ana" in nan.seen[1]["messages"][-1]["content"]
    assert TOK not in json.dumps(store.audit_log())


def test_la_direccion_del_tunel():
    linea = "2026-12-17T10:00:00Z INF |  https://palabras-al-azar-123.trycloudflare.com                    |"
    assert casa.TUNEL_RE.search(linea).group(0) == "https://palabras-al-azar-123.trycloudflare.com"

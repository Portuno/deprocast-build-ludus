"""La memoria de los personajes en Deprocast, con un Deprocast simulado (sin red real)."""
import json

import httpx
from fastapi.testclient import TestClient

from ludus import memoria
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from ludus.models import ChannelConfig, Mode, Persona

_REAL_CLIENT = httpx.AsyncClient
CREDS = {"base": "https://deprocast.test/u/7", "token": "dpc_supersecreto123"}
EVENT = {"persona_id": "galturn", "idea": "La niebla del puerto",
         "sources": [{"title": "Fuente", "url": "https://example.com/a", "facts": ["dato"]}]}
DISCLOSED = ChannelConfig(enabled=True, profile_disclosed=True, daily_limit=5, etiquetada=True)


class FakeDeprocast:
    """Lo mínimo de la puerta de apps de deprocastweb (src/servidor-app.ts, atenderApp y /mcp)."""

    def __init__(self, permisos=("leer", "cargar", "mensaje", "memoria"), pensar=False, caido=False):
        self.calls: list[httpx.Request] = []
        self.cargas: list[dict] = []
        self.permisos = list(permisos)
        self.pensar = pensar
        self.caido = caido

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        if self.caido:
            raise httpx.ConnectError("sin red")
        assert req.headers["authorization"] == f"Bearer {CREDS['token']}"
        path = req.url.path.removeprefix("/u/7")
        if path == "/api/apps/yo":
            return httpx.Response(200, json={"app": "Ludus", "permisos": self.permisos})
        if path == "/api/apps/cargar":
            items = json.loads(req.content)["items"]
            self.cargas += items
            return httpx.Response(201, json={"resultados": [{"piezaId": i + 1, "estado": "nueva", "proyecto": None, "avisos": []}
                                                            for i, _ in enumerate(items)]})
        if path == "/api/apps/mensaje" and req.method == "POST":
            if self.pensar:
                return httpx.Response(202, json={"estado": "pensando", "desde": 41, "pensando": True, "respuesta": ""})
            return httpx.Response(200, json={"estado": "listo", "desde": 41, "respuesta": PERFIL})
        if path == "/api/apps/mensaje" and req.method == "GET":
            assert req.url.params["desde"] == "41"
            return httpx.Response(200, json={"pensando": False, "respuesta": PERFIL, "hechas": [], "error": None, "ultimo": 45})
        if path == "/mcp":
            body = json.loads(req.content)
            name = body["params"]["name"]
            assert body["method"] == "tools/call"
            if name == "leer_memoria":  # src/mcp.ts: solo con el permiso «memoria»
                if "memoria" not in self.permisos:
                    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "No existe la herramienta leer_memoria"}})
                rec = [{"id": 9, "fecha": "2026-12-13", "tipo": "preferencia", "horizonte": None, "texto": "Prefiere frases cortas y humor seco"}]
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1,
                                                 "result": {"content": [{"type": "text", "text": json.dumps(rec)}], "isError": False}})
            assert name == "buscar_corpus"
            hits = [{"id": 3, "titulo": "Lección · rechazó · linkedin", "extracto": "Por qué: demasiado solemne"}]
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1,
                                             "result": {"content": [{"type": "text", "text": json.dumps(hits)}], "isError": False}})
        return httpx.Response(404, json={"error": "Ruta desconocida"})


PERFIL = "Quién soy\n- Galturn, cronista del puerto\nLo que aprendí\n- A mi editor no le gusta lo solemne"


class SpyLLM(FakeLLM):
    def __init__(self):
        super().__init__()
        self.systems: dict[str, str] = {}

    async def complete(self, *, task, model, system, user):
        self.systems[task] = system
        return await super().complete(task=task, model=model, system=system, user=user)


def make(tmp_path, monkeypatch, fake: FakeDeprocast | None, mode=Mode.SUPERVISED, ref="galturn_deprocast", llm=None):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.setenv("LUDUS_SECRET_GALTURN_DEPROCAST", json.dumps(CREDS))
    if fake:
        monkeypatch.setattr(memoria.httpx, "AsyncClient",
                            lambda **kw: _REAL_CLIENT(transport=httpx.MockTransport(fake), **kw))
    store = Store(tmp_path / "t.db")
    store.upsert_persona(Persona(id="galturn", name="Galturn", mode=mode, deprocast_ref=ref,
                                 disclosure="Personaje de ficción operado con IA.",
                                 llm_daily_token_budget=10_000, channels={"youtube": DISCLOSED}))
    return TestClient(create_app(store=store, llm=llm or FakeLLM(), s=get_settings())), store


def test_sin_cuenta_no_toca_deprocast(tmp_path, monkeypatch):
    fake = FakeDeprocast()
    c, _ = make(tmp_path, monkeypatch, fake, ref="")
    d = c.post("/events", json=EVENT).json()[0]
    c.post(f"/reviews/{d['id']}/decision", json={"decision": "reject", "feedback": "no"})
    assert fake.calls == []
    m = c.get("/personas/galturn/memoria").json()
    assert m["conectada"] is False and len(m["pasos"]) == 7  # 2 del alta automática + 5 a mano
    assert "cuentas" in m["pasos"][0] and m["automatica"] is None
    assert c.post("/personas/galturn/memoria/sincronizar").status_code == 409


def test_probar_sin_gastar_tokens_y_permisos(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, FakeDeprocast(permisos=["leer"]))
    r = c.post("/personas/galturn/memoria/probar").json()
    assert r["ok"] is False and "cargar" in r["error"] and r["app"] == "Ludus"


def test_lecciones_y_publicaciones_van_a_su_corpus(tmp_path, monkeypatch):
    fake = FakeDeprocast()
    c, _ = make(tmp_path, monkeypatch, fake)
    d1, d2 = (c.post("/events", json=EVENT).json()[0] for _ in range(2))
    c.post(f"/reviews/{d1['id']}/decision", json={"decision": "reject", "feedback": "demasiado solemne"})
    r = c.post(f"/reviews/{d2['id']}/decision",
               json={"decision": "edit", "body": ["Más liviano, niebla y todo."], "feedback": "aflojá"}).json()
    assert r["status"] == "ready_manual"
    c.post(f"/drafts/{d2['id']}/published", json={"url": "https://youtube.com/post/1", "via": "manual"})

    ids = [x["id"] for x in fake.cargas]
    assert ids == [f"ludus-leccion-{d1['id']}", f"ludus-leccion-{d2['id']}", f"ludus-pub-{d2['id']}"]
    rechazo, edicion, pub = fake.cargas
    assert "rechazó" in rechazo["contenido"] and "Por qué: demasiado solemne" in rechazo["contenido"]
    assert "Cómo lo dejó:\nMás liviano" in edicion["contenido"] and "edit" in edicion["etiquetas"]
    assert pub["fuentes"] == ["https://youtube.com/post/1"] and pub["nivel"] == "generado"
    assert pub["contenido"].startswith("Más liviano")  # lo publicado es lo editado
    m = c.get("/personas/galturn/memoria").json()
    assert m["lecciones_enviadas"] == 2 and m["publicaciones_enviadas"] == 1


def test_sincronizar_y_escribir_con_memoria(tmp_path, monkeypatch):
    llm = SpyLLM()
    c, store = make(tmp_path, monkeypatch, FakeDeprocast(), llm=llm)
    m = c.post("/personas/galturn/memoria/sincronizar").json()
    assert m["perfil"] == PERFIL and m["pensando"] is False and m["actualizado"]
    c.post("/events", json=EVENT)
    w = llm.systems["write"]
    assert "A mi editor no le gusta lo solemne" in w and "demasiado solemne" in w  # perfil + corpus
    assert "(preferencia) Prefiere frases cortas y humor seco" in w  # recuerdos directos (permiso «memoria»)
    assert "NO es fuente de hechos" in w
    assert "Tu memoria" not in llm.systems["brief"]  # los hechos siguen saliendo solo de las fuentes
    assert any(e["action"] == "memoria_usada" for e in store.audit_log(50))


def test_sincronizar_que_tarda_queda_pensando(tmp_path, monkeypatch):
    fake = FakeDeprocast(pensar=True)
    c, _ = make(tmp_path, monkeypatch, fake)
    assert c.post("/personas/galturn/memoria/sincronizar").json()["pensando"] is True
    m = c.get("/personas/galturn/memoria").json()  # el GET pregunta si ya contestó
    assert m["pensando"] is False and m["perfil"] == PERFIL


def test_deprocast_caido_no_frena_a_ludus_ni_filtra_el_token(tmp_path, monkeypatch):
    c, store = make(tmp_path, monkeypatch, FakeDeprocast(caido=True))
    d = c.post("/events", json=EVENT).json()[0]
    r = c.post(f"/reviews/{d['id']}/decision", json={"decision": "approve"}).json()
    assert r["status"] == "ready_manual"
    m = c.get("/personas/galturn/memoria").json()
    assert "ConnectError" in m["ultimo_error"]
    log = json.dumps(store.audit_log(100))
    assert "memoria_error" in log and "dpc_supersecreto123" not in log
    assert c.post("/personas/galturn/memoria/sincronizar").status_code == 502


def test_mcp_memoria(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, FakeDeprocast())

    def call(name, args):
        r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": name, "arguments": args}}).json()["result"]
        return json.loads(r["content"][0]["text"])

    assert call("ludus_memoria", {"persona_id": "galturn", "probar": True})["ok"] is True
    assert call("ludus_sincronizar_memoria", {"persona_id": "galturn"})["perfil"] == PERFIL
    assert call("ludus_memoria", {"persona_id": "galturn"})["conectada"] is True


def test_redact_token_de_deprocast():
    from ludus import vault
    assert vault.redact("fallo con Bearer dpc_abc-123 en /x") == "fallo con Bearer dpc_*** en /x"


def test_sin_permiso_memoria_sigue_con_el_perfil_y_avisa(tmp_path, monkeypatch):
    llm = SpyLLM()
    c, store = make(tmp_path, monkeypatch, FakeDeprocast(permisos=["leer", "cargar", "mensaje"]), llm=llm)
    r = c.post("/personas/galturn/memoria/probar").json()
    assert r["ok"] is True and r["memoria_directa"] is False and "memoria" in r["aviso"]
    c.post("/personas/galturn/memoria/sincronizar")
    m = c.get("/personas/galturn/memoria").json()
    assert m["recuerdos"] is None and m["perfil"] == PERFIL
    c.post("/events", json=EVENT)
    assert "Lo que anota tu memoria" not in llm.systems["write"] and "Tu perfil vivo" in llm.systems["write"]
    assert not any(e["action"] == "memoria_error" for e in store.audit_log(100))  # no es un error


def test_recuerdos_en_el_panel(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, FakeDeprocast())
    m = c.get("/personas/galturn/memoria").json()
    assert m["recuerdos"] == [{"tipo": "preferencia", "horizonte": "", "fecha": "2026-12-13", "texto": "Prefiere frases cortas y humor seco"}]
    assert c.post("/personas/galturn/memoria/probar").json()["memoria_directa"] is True

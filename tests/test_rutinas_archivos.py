"""Rutinas (cron por Bot) y la carpeta de trabajo de cada Bot. Sin red: NaN simulado."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ludus import archivos, bots, rutinas
from tests.test_bots import FakeNan, call, hablar, make, say


# ---------------------------------------------------------------- cron

def at(s, tz="UTC"):
    return datetime.fromisoformat(s).replace(tzinfo=ZoneInfo(tz))


def test_cron_basico():
    c = rutinas.Cron("0 9 * * 1-5")
    assert c.next(at("2026-12-18T09:00")) == at("2026-12-21T09:00"), "viernes 9:00 → lunes 9:00"
    assert c.next(at("2026-12-16T08:59")) == at("2026-12-16T09:00")
    assert rutinas.Cron("*/15 * * * *").next(at("2026-12-16T10:07")) == at("2026-12-16T10:15")
    assert rutinas.Cron("30 8 1 * *").next(at("2026-12-16T00:00")) == at("2027-01-01T08:30")
    assert rutinas.Cron("0 12 * * 7").next(at("2026-12-16T00:00")) == at("2026-12-20T12:00"), "7 = domingo"
    # día del mes O día de la semana, como cron clásico
    assert rutinas.Cron("0 0 13 * 5").next(at("2026-12-16T00:00")) == at("2026-12-18T00:00")
    assert rutinas.Cron("@diaria").expr == "0 9 * * *"
    assert rutinas.Cron("0 0 29 2 *").next(at("2026-03-01T00:00")) == at("2028-02-29T00:00")


@pytest.mark.parametrize("expr", ["", "* * * *", "60 * * * *", "0 25 * * *", "0 9 * * 8", "a b c d e", "5-1 * * * *", "*/0 * * * *"])
def test_cron_invalido(expr):
    with pytest.raises(rutinas.CronError):
        rutinas.Cron(expr)


def test_cron_no_mas_seguido_que_10_min():
    with pytest.raises(rutinas.CronError, match="seguido"):
        rutinas.check("*/5 * * * *")
    rutinas.check("*/10 * * * *")
    assert rutinas.describe("0 9 * * 1-5") == "de lunes a viernes a las 09:00"
    assert rutinas.describe("15 * * * *") == "cada hora, a los 15 minutos"


# ---------------------------------------------------------------- rutinas

def test_rutina_del_duenio_corre_sola_y_se_reprograma(tmp_path, monkeypatch):
    nan = FakeNan(say("Resumen del día: tranquilo."))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    eng = app.state.bots
    r = c.post("/bots/galturn/rutinas", json={"nombre": "Resumen", "cron": "0 9 * * *", "tarea": "Resumí el día"}).json()
    assert r["activa"] is True and r["horario"] == "todos los días a las 09:00" and r["proxima"]
    prox = datetime.fromisoformat(r["proxima"])
    assert eng.tick(prox - timedelta(minutes=1)) == [], "todavía no toca"
    assert eng.tick(prox + timedelta(minutes=3)) == ["galturn"]
    asyncio.run(eng.run("galturn"))
    msgs = eng.messages("galturn")
    assert [m["rol"] for m in msgs] == ["rutina", "bot"] and msgs[0]["estado"] == "hecho"
    sent = nan.seen[0]["messages"][-1]["content"]
    assert sent.startswith("[Rutina «Resumen», que programó tu dueño") and sent.endswith("Resumí el día")
    after = c.get("/bots/galturn/rutinas").json()["rutinas"][0]
    assert after["corridas"] == 1 and datetime.fromisoformat(after["proxima"]) == prox + timedelta(days=1)
    assert eng.tick(prox + timedelta(minutes=4)) == [], "una vez por horario, aunque el servidor haya estado apagado"


def test_el_bot_propone_y_solo_el_duenio_activa(tmp_path, monkeypatch):
    nan = FakeNan(call("programar_rutina", {"nombre": "Ronda", "cron": "0 8 * * 1", "tarea": "Revisá las noticias del puerto"}),
                  say("Te la propuse."))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    hablar(c, "Fijate si conviene una ronda semanal")
    r = c.get("/bots/galturn/rutinas").json()["rutinas"][0]
    assert r["activa"] is False and r["propuesta_por"] == "galturn" and r["proxima"] is None
    assert "Queda en pausa hasta que tu dueño la active" in nan.seen[1]["messages"][-1]["content"]
    assert app.state.bots.tick(datetime.now(timezone.utc) + timedelta(days=30)) == [], "propuesta: no corre"
    assert c.get("/bots").json()["bots"][0]["rutinas"] == {"activas": 0, "propuestas": 1}
    on = c.post(f"/bots/galturn/rutinas/{r['id']}", json={"activa": True}).json()
    assert on["activa"] is True and on["proxima"] and on["tarea"] == "Revisá las noticias del puerto"
    acts = [e["action"] for e in store.audit_log()]
    assert "rutina_propuesta" in acts and "rutina_activada" in acts


def test_otro_bot_no_programa_ni_borra(tmp_path, monkeypatch):
    c, store, _, app = make(tmp_path, monkeypatch, FakeNan(), owner=False)
    eng, p = app.state.bots, store.get_persona("galturn")
    assert "solo tu dueño" in asyncio.run(eng._tool(p, "programar_rutina", {"nombre": "x", "cron": "0 9 * * *", "tarea": "x"}, 1))
    eng.espacio("galturn").escribir("a.txt", "hola")
    assert "solo tu dueño" in asyncio.run(eng._tool(p, "borrar_archivo", {"ruta": "a.txt"}, 1))
    assert eng.espacio("galturn").leer("a.txt")["contenido"] == "hola"


def test_rutina_invalida_y_tope(tmp_path, monkeypatch):
    c, store, _, _ = make(tmp_path, monkeypatch, FakeNan(), owner=False)
    assert c.post("/bots/galturn/rutinas", json={"nombre": "x", "cron": "* * * * *", "tarea": "x"}).status_code == 409
    assert c.post("/bots/galturn/rutinas", json={"nombre": "", "cron": "0 9 * * *", "tarea": "x"}).status_code == 409
    for i in range(rutinas.MAX_RUTINAS):
        assert c.post("/bots/galturn/rutinas", json={"nombre": f"r{i}", "cron": "0 9 * * *", "tarea": "x"}).status_code == 200
    assert "ya hay" in c.post("/bots/galturn/rutinas", json={"nombre": "otra", "cron": "0 9 * * *", "tarea": "x"}).json()["detail"]


def test_kill_switch_saltea_rutinas(tmp_path, monkeypatch):
    nan = FakeNan()
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    r = c.post("/bots/galturn/rutinas", json={"nombre": "R", "cron": "0 9 * * *", "tarea": "x"}).json()
    c.post("/killswitch", json={"on": True})
    assert app.state.bots.tick(datetime.fromisoformat(r["proxima"]) + timedelta(minutes=1)) == []
    assert app.state.bots.messages("galturn") == [] and nan.seen == []
    assert any(e["action"] == "rutina_salteada" for e in store.audit_log())


def test_probar_borrar_y_latido(tmp_path, monkeypatch):
    nan = FakeNan(say("probada"), say("por latido"))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    r = c.post("/bots/galturn/rutinas", json={"nombre": "R", "cron": "0 9 * * *", "tarea": "Hacé la ronda"}).json()
    out = c.post(f"/bots/galturn/rutinas/{r['id']}/probar?esperar=true").json()
    assert out["mensaje"]["rol"] == "rutina" and out["respuestas"][-1]["texto"] == "probada"
    assert c.get("/bots/galturn/rutinas").json()["rutinas"][0]["proxima"] == r["proxima"], "probar no cambia el horario"
    # El latido (cron externo) corre lo que ya toca, y espera a que termine.
    store.conn.execute("UPDATE bot_rutinas SET proxima='2000-01-01T00:00:00+00:00'")
    store.conn.commit()
    monkeypatch.setenv("CRON_SECRET", "secreto-del-cron")
    assert c.get("/rutinas/latido").json() == {"corrieron": ["galturn"]}  # sin LUDUS_ADMIN_TOKEN el panel está abierto
    assert app.state.bots.messages("galturn")[-1]["texto"] == "por latido"
    assert c.delete(f"/bots/galturn/rutinas/{r['id']}").json() == {"borrada": r["id"]}
    assert c.get("/bots/galturn/rutinas").json()["rutinas"] == []


def test_latido_pide_token(tmp_path, monkeypatch):
    c, store, _, app = make(tmp_path, monkeypatch, FakeNan(), owner=False)
    monkeypatch.setenv("CRON_SECRET", "secreto-del-cron")
    from ludus.api import create_app
    from ludus.config import get_settings
    from ludus.llm import FakeLLM
    from fastapi.testclient import TestClient
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "token-del-panel-largo")
    c2 = TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings(), chat=FakeNan()))
    assert c2.get("/rutinas/latido").status_code == 401
    assert c2.get("/rutinas/latido", headers={"Authorization": "Bearer secreto-del-cron"}).status_code == 200
    assert c2.get("/rutinas/latido", headers={"Authorization": "Bearer token-del-panel-largo"}).status_code == 200


# ---------------------------------------------------------------- archivos

def test_espacio_no_sale_de_su_carpeta(tmp_path):
    e = archivos.Espacio(tmp_path, "galturn")
    e.escribir("informes/semana.md", "# Semana\n")
    e.escribir("informes/semana.md", "- algo\n", agregar=True)
    assert e.leer("informes/semana.md")["contenido"] == "# Semana\n- algo\n"
    assert [x["ruta"] for x in e.listar()] == ["informes/semana.md"]
    for bad in ["../afuera.txt", "/etc/passwd", "a/../../b", ".oculto", "a//b", "", "x" * 300, "a\x00b"]:
        with pytest.raises(archivos.ArchivoError):
            e.escribir(bad, "x")
    (tmp_path / "secreto.txt").write_text("no")
    (tmp_path / "galturn" / "enlace").symlink_to(tmp_path / "secreto.txt")
    with pytest.raises(archivos.ArchivoError, match="enlaces"):
        e.leer("enlace")
    assert "enlace" not in [x["ruta"] for x in e.listar()]
    with pytest.raises(archivos.ArchivoError):
        archivos.Espacio(tmp_path, "../otro")
    e.borrar("informes/semana.md")
    assert not (tmp_path / "galturn" / "informes").exists(), "la carpeta vacía se va"


def test_espacio_topes_y_lectura_por_partes(tmp_path, monkeypatch):
    e = archivos.Espacio(tmp_path, "galturn")
    with pytest.raises(archivos.ArchivoError, match="KB"):
        e.escribir("grande.txt", "x" * (archivos.MAX_ARCHIVO + 1))
    monkeypatch.setattr(archivos, "MAX_ARCHIVOS", 2)
    e.escribir("a.txt", "1")
    e.escribir("b.txt", "2")
    with pytest.raises(archivos.ArchivoError, match="archivos"):
        e.escribir("c.txt", "3")
    e.escribir("a.txt", "reemplazo")  # reescribir uno que existe sí
    (tmp_path / "galturn" / "bin.dat").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(archivos.ArchivoError, match="UTF-8"):
        e.leer("bin.dat")
    e2 = archivos.Espacio(tmp_path, "lia")
    e2.escribir("largo.txt", "abcdefghij")
    r = e2.leer("largo.txt", 0, 4)
    assert r["contenido"] == "abcd" and r["sigue"] and r["total"] == 10
    assert e2.leer("largo.txt", 8, 4) == {"ruta": "largo.txt", "contenido": "ij", "desde": 8, "total": 10, "sigue": False}


def test_el_bot_escribe_lee_y_lista(tmp_path, monkeypatch):
    nan = FakeNan(call("escribir_archivo", {"ruta": "notas/ideas.md", "contenido": "1. La niebla"}),
                  call("listar_archivos", {}, "c2"), call("leer_archivo", {"ruta": "notas/ideas.md"}, "c3"),
                  call("leer_archivo", {"ruta": "../../etc/passwd"}, "c4"), say("Listo, quedó en notas/ideas.md."))
    c, store, _, app = make(tmp_path, monkeypatch, nan, owner=False)
    out = hablar(c, "Anotá ideas en un archivo")
    assert out["respuestas"][-1]["texto"] == "Listo, quedó en notas/ideas.md."
    assert "Guardado «notas/ideas.md»" in nan.seen[1]["messages"][-1]["content"]
    assert "- notas/ideas.md (12 B" in nan.seen[2]["messages"][-1]["content"]
    assert nan.seen[3]["messages"][-1]["content"].endswith("1. La niebla")
    assert "no se pudo: ruta inválida" in nan.seen[4]["messages"][-1]["content"]
    assert (tmp_path / "bots" / "galturn" / "notas" / "ideas.md").read_text() == "1. La niebla"
    assert c.get("/bots").json()["bots"][0]["archivos"]["archivos"] == 1
    assert any(e["action"] == "bot_archivo" for e in store.audit_log())


def test_archivos_por_api(tmp_path, monkeypatch):
    c, store, _, _ = make(tmp_path, monkeypatch, FakeNan(), owner=False)
    assert c.put("/bots/galturn/archivos/brief.md", json={"contenido": "Brief para Galturn"}).json()["bytes"] == 18
    assert c.get("/bots/galturn/archivos").json()["archivos"][0]["ruta"] == "brief.md"
    assert c.get("/bots/galturn/archivos/brief.md").json()["contenido"] == "Brief para Galturn"
    c.put("/bots/galturn/archivos/x.html", json={"contenido": "<script>alert(1)</script>"})
    d = c.get("/bots/galturn/archivos/x.html?descargar=true")
    assert d.headers["content-type"].startswith("text/plain") and d.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in d.headers["content-disposition"] and d.headers["content-security-policy"] == "sandbox"
    assert c.get("/bots/galturn/archivos/no.md").status_code == 404
    assert c.put("/bots/galturn/archivos/.env", json={"contenido": "x"}).status_code == 400
    assert c.delete("/bots/galturn/archivos/brief.md").json() == {"borrado": "brief.md"}
    assert c.get("/bots/nadie/archivos").status_code == 404


def test_mcp_rutinas_y_archivos(tmp_path, monkeypatch):
    nan = FakeNan(say("ok"))
    c, store, _, _ = make(tmp_path, monkeypatch, nan, owner=False)

    def rpc(name, args):
        r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}).json()
        return r["result"]

    r = json.loads(rpc("ludus_bot_guardar_rutina", {"persona_id": "galturn", "nombre": "R", "cron": "0 9 * * 1-5", "tarea": "x"})["content"][0]["text"])
    assert r["activa"] is True
    bad = rpc("ludus_bot_guardar_rutina", {"persona_id": "galturn", "nombre": "R", "cron": "* * *", "tarea": "x"})
    assert bad["isError"] and "5 campos" in bad["content"][0]["text"]
    assert json.loads(rpc("ludus_bot_probar_rutina", {"persona_id": "galturn", "rutina_id": r["id"]})["content"][0]["text"])["respuestas"][-1]["texto"] == "ok"
    rpc("ludus_bot_escribir_archivo", {"persona_id": "galturn", "ruta": "a.md", "contenido": "hola"})
    assert json.loads(rpc("ludus_bot_archivos", {"persona_id": "galturn", "ruta": "a.md"})["content"][0]["text"])["contenido"] == "hola"
    assert rpc("ludus_bot_archivos", {"persona_id": "galturn", "ruta": "../x"})["isError"]
    assert json.loads(rpc("ludus_bot_borrar_rutina", {"persona_id": "galturn", "rutina_id": r["id"]})["content"][0]["text"]) == {"borrada": r["id"]}

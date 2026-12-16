"""Rodaje de cuentas nuevas y reglas de cada red: lo decide el código, no el modelo."""
import asyncio
from datetime import date, timedelta

from fastapi.testclient import TestClient

from ludus import connections, rodaje, rules
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from ludus.models import Channel, ChannelConfig, Mode, Persona, ReplyTarget


def hace(dias: int) -> str:
    return (date.today() - timedelta(days=dias)).isoformat()


def persona(**channels) -> Persona:
    return Persona(id="galturn", name="Galturn", mode=Mode.SUPERVISED,
                   disclosure="Personaje de ficción operado con IA.", channels=channels)


class Contador(Store):
    """Store con lo publicado hoy fijo, para no armar borradores a mano."""

    def __init__(self, path, posts=0, resp=0):
        super().__init__(path)
        self.hoy = {False: posts, True: resp}

    def published_today(self, persona_id, channel, respuestas=None):
        return self.hoy[False] + self.hoy[True] if respuestas is None else self.hoy[respuestas]


def test_fases_por_dias_desde_el_alta():
    cfg = lambda d: ChannelConfig(enabled=True, alta=hace(d), daily_limit=5)
    p = persona()
    assert rodaje.estado(p, Channel.bluesky, cfg(0))["fase"] == "presentacion"
    assert rodaje.estado(p, Channel.bluesky, cfg(6))["fase"] == "presentacion"
    e = rodaje.estado(p, Channel.bluesky, cfg(7))
    assert (e["fase"], e["tope_posts"], e["tope_respuestas"]) == ("conversacion", 2, 5)
    e = rodaje.estado(p, Channel.bluesky, cfg(30))
    assert (e["fase"], e["tope_posts"], e["tareas"]) == ("en_marcha", 5, list(rodaje.TAREAS["en_marcha"]))


def test_sin_fecha_es_cuenta_rodada_y_telegram_no_tiene_rodaje():
    p = persona()
    e = rodaje.estado(p, Channel.bluesky, ChannelConfig(enabled=True, daily_limit=4))
    assert e["fase"] == "en_marcha" and e["sin_fecha"] and e["tope_posts"] == 4
    t = rodaje.estado(p, Channel.telegram, ChannelConfig(enabled=True, alta=hace(0), daily_limit=4))
    assert t["fase"] == "en_marcha" and not t["rodaje"] and t["tareas"] == [] and t["tope_posts"] == 4
    assert "sin rodaje" in rodaje.resumen(t)


def test_el_tope_de_la_fase_nunca_supera_el_del_dueno():
    e = rodaje.estado(persona(), Channel.bluesky, ChannelConfig(enabled=True, alta=hace(10), daily_limit=1))
    assert e["tope_posts"] == 1
    r = rodaje.estado(persona(), Channel.reddit, ChannelConfig(enabled=True, alta=hace(0), daily_limit=5))
    assert r["tope_posts"] == 0  # en Reddit la primera semana solo conversa
    m = rodaje.estado(persona(), Channel.bluesky, ChannelConfig(enabled=True, daily_limit=3))
    assert (m["tope_posts"], m["tope_respuestas"]) == (3, 3)


def test_rules_corta_posteos_y_respuestas_por_separado(tmp_path):
    cfg = ChannelConfig(enabled=True, profile_disclosed=True, alta=hace(2), daily_limit=5)
    p = persona(bluesky=cfg)
    reply = ReplyTarget(channel=Channel.bluesky, url="https://bsky.app/x", author="alguien")
    lleno = Contador(tmp_path / "a.db", posts=1, resp=0)
    v = rules.check(p, Channel.bluesky, cfg, ["Hola, soy Galturn."], lleno)
    assert "rodaje_presentacion" in v.violations
    # el posteo del día ya salió, pero todavía puede responder a quien le habla
    v = rules.check(p, Channel.bluesky, cfg, ["Gracias por escribir."], lleno, reply_to=reply)
    assert not any(x.startswith("rodaje") or x == "limite_diario_alcanzado" for x in v.violations)
    sin_resp = Contador(tmp_path / "b.db", posts=0, resp=2)
    v = rules.check(p, Channel.bluesky, cfg, ["Gracias por escribir."], sin_resp, reply_to=reply)
    assert "limite_diario_alcanzado" in v.violations


def test_x_no_publica_sin_la_etiqueta_de_automatizada(tmp_path):
    store = Contador(tmp_path / "c.db")
    cfg = ChannelConfig(enabled=True, profile_disclosed=True)
    p = persona(x=cfg)
    assert "falta_etiqueta_automatizada" in rules.check(p, Channel.x, cfg, ["Hola."], store).violations
    e = rodaje.estado(p, Channel.x, cfg, store)
    assert e["falta_etiqueta"] and "FALTA la etiqueta" in rodaje.resumen(e)
    ok = cfg.model_copy(update={"etiquetada": True})
    assert "falta_etiqueta_automatizada" not in rules.check(p, Channel.x, ok, ["Hola."], store).violations
    # Bluesky no tiene etiqueta oficial: alcanza con la bio
    assert not rodaje.estado(p, Channel.bluesky, cfg, store)["falta_etiqueta"]


def test_cada_red_tiene_reglas_y_fuentes():
    for ch in Channel:
        g = rodaje.guia(ch)
        assert g["etiqueta"] and g["prohibido"], ch
        if ch is not Channel.forum:
            assert g["fuentes"] and all(u.startswith("https://") for u in g["fuentes"]), ch
        assert len(g["fases"]) == 3
    assert {c["channel"]: c for c in connections.describe()}["x"]["reglas"]["etiqueta_obligatoria"]


def test_la_ficha_y_el_bot_ven_su_rodaje(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    store = Store(tmp_path / "t.db")
    p = persona(bluesky=ChannelConfig(enabled=True, profile_disclosed=True, handle="galturn.bsky.social", alta=hace(1)))
    store.upsert_persona(p)
    app = create_app(store=store, llm=FakeLLM(), s=get_settings())
    c = TestClient(app)
    r = c.get("/personas/galturn").json()["rodaje"]["bluesky"]
    assert r["fase"] == "presentacion" and r["dia"] == 1 and r["tope_posts"] == 1
    visto = asyncio.run(app.state.bots._t_ver_ludus(p, {}, 0))
    assert "Rodaje: bluesky: Presentación, día 1 de 7" in visto and "Tareas de esta fase" in visto


def test_llaves_del_panel_cifradas_y_de_solo_escritura(tmp_path, monkeypatch):
    from ludus import vault
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.setenv("LUDUS_CLAVE_BOVEDA", "una-frase-larga-para-la-boveda-de-prueba")
    monkeypatch.delenv("LUDUS_SECRET_GALTURN_BLUESKY", raising=False)
    store = Store(tmp_path / "t.db")
    p = persona(bluesky=ChannelConfig(enabled=True, profile_disclosed=True, credential_ref="galturn_bluesky"))
    store.upsert_persona(p)
    c = TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings()))
    secreto = "abcd-efgh-ijkl-mnop"
    r = c.put("/llaves/galturn_bluesky", json={"datos": {"identifier": "galturn.bsky.social", "app_password": secreto}})
    assert r.status_code == 200 and r.json()["campos"] == ["app_password", "identifier"]
    # nunca sale: ni en la lista, ni en la ficha, ni en la auditoría, ni en la base en claro
    todo = c.get("/llaves").text + c.get("/personas/galturn").text + c.get("/audit").text
    assert secreto not in todo
    assert secreto not in (tmp_path / "t.db").read_bytes().decode("latin-1")
    assert vault.resolve("galturn_bluesky")["app_password"] == secreto
    g = next(x for x in c.get("/personas/galturn").json()["connections"] if x["channel"] == "bluesky")
    assert g["credential_present"] and g["credential_source"] == "panel"
    # la variable del servidor gana
    monkeypatch.setenv("LUDUS_SECRET_GALTURN_BLUESKY", '{"identifier": "otro", "app_password": "x"}')
    assert vault.resolve("galturn_bluesky")["identifier"] == "otro"
    assert c.get("/llaves").json()["llaves"][0]["pisada_por_variable"]
    # la del dueño no se carga por acá, ni refs raras
    assert c.put("/llaves/deprocast_dueno", json={"datos": {"token": "dpc_x"}}).status_code == 409
    assert c.put("/llaves/../x", json={"datos": {"a": "b"}}).status_code in (404, 409)
    assert c.put("/llaves/Mayus", json={"datos": {"a": "b"}}).status_code == 409
    assert c.delete("/llaves/galturn_bluesky").json()["ok"]
    monkeypatch.delenv("LUDUS_SECRET_GALTURN_BLUESKY")
    try:
        vault.resolve("galturn_bluesky"); assert False
    except vault.MissingCredential:
        pass


def test_sin_clave_no_guarda_llaves(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", "")
    monkeypatch.delenv("LUDUS_CLAVE_BOVEDA", raising=False)
    monkeypatch.delenv("LUDUS_SECRET_DEPROCAST_DUENO", raising=False)
    store = Store(tmp_path / "t.db")
    c = TestClient(create_app(store=store, llm=FakeLLM(), s=get_settings()))
    r = c.put("/llaves/galturn_x", json={"datos": {"access_token": "t"}})
    assert r.status_code == 409 and "LUDUS_CLAVE_BOVEDA" in r.json()["detail"]

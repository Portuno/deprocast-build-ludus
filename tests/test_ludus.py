import json

import pytest
from fastapi.testclient import TestClient

from ludus import pipeline
from ludus.api import create_app
from ludus.config import get_settings
from ludus.db import Store
from ludus.llm import FakeLLM
from ludus.models import Channel, ChannelConfig, Mode, Persona


def persona(mode=Mode.SHADOW, **channels) -> Persona:
    return Persona(id="galturn", name="Galturn", mode=mode,
                   disclosure="Personaje de ficción operado con IA.",
                   llm_daily_token_budget=10_000, channels=channels)


def make(tmp_path, monkeypatch, p: Persona, llm=None, token=""):
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", token)
    monkeypatch.setenv("LUDUS_PROMOTION_MIN_LABELS", "2")
    store = Store(tmp_path / "t.db")
    store.upsert_persona(p)
    app = create_app(store=store, llm=llm or FakeLLM(), s=get_settings())
    return TestClient(app), store


EVENT = {"persona_id": "galturn", "idea": "Algo pasó",
         "sources": [{"title": "Fuente", "url": "https://example.com/a", "facts": ["dato"]}]}

DISCLOSED = ChannelConfig(enabled=True, profile_disclosed=True, daily_limit=5, etiquetada=True)


def test_shadow_never_publishes(tmp_path, monkeypatch):
    c, store = make(tmp_path, monkeypatch, persona(Mode.SHADOW, linkedin=DISCLOSED))
    out = c.post("/events", json=EVENT).json()
    assert [d["status"] for d in out] == ["shadowed"]
    # El humano etiqueta en shadow: no publica, alimenta la métrica.
    r = c.post(f"/reviews/{out[0]['id']}/decision", json={"decision": "approve"}).json()
    assert r["status"] == "shadowed" and r["human_label"] == "approve"


def test_undisclosed_profile_forces_shadow(tmp_path, monkeypatch):
    cfg = ChannelConfig(enabled=True, profile_disclosed=False)
    c, _ = make(tmp_path, monkeypatch, persona(Mode.AUTONOMOUS, linkedin=cfg))
    assert c.post("/events", json=EVENT).json()[0]["mode"] == "SHADOW"


def test_supervised_approve_goes_manual_without_driver(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, persona(Mode.SUPERVISED, youtube=DISCLOSED))
    d = c.post("/events", json=EVENT).json()[0]
    assert d["status"] == "pending_review"
    assert [x["id"] for x in c.get("/reviews/pending").json()] == [d["id"]]
    r = c.post(f"/reviews/{d['id']}/decision", json={"decision": "approve"}).json()
    assert r["status"] == "ready_manual"


def test_edit_is_rechecked_by_rules(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, persona(Mode.SUPERVISED, linkedin=DISCLOSED))
    d = c.post("/events", json=EVENT).json()[0]
    r = c.post(f"/reviews/{d['id']}/decision",
               json={"decision": "edit", "body": ["mirá https://spam.example.net"]})
    assert r.status_code == 409 and "enlace_no_permitido" in r.json()["detail"]


def test_autonomous_publishes_only_when_auditor_passes(tmp_path, monkeypatch):
    calls = []

    class Spy:
        async def publish(self, parts, creds, reply_to, media=None, cfg=None):
            calls.append(parts); return ["id1"]

    monkeypatch.setitem(pipeline.REGISTRY, Channel.x, Spy())
    monkeypatch.setenv("LUDUS_SECRET_GX", json.dumps({"access_token": "t"}))
    cfg = ChannelConfig(enabled=True, profile_disclosed=True, credential_ref="gx", etiquetada=True)
    c, _ = make(tmp_path, monkeypatch, persona(Mode.AUTONOMOUS, x=cfg))
    assert c.post("/events", json=EVENT).json()[0]["status"] == "published"
    assert len(calls) == 1


def test_autonomous_escalates_on_auditor_fail(tmp_path, monkeypatch):
    cfg = ChannelConfig(enabled=True, profile_disclosed=True, etiquetada=True)
    c, _ = make(tmp_path, monkeypatch, persona(Mode.AUTONOMOUS, x=cfg), llm=FakeLLM(audit_pass=False))
    assert c.post("/events", json=EVENT).json()[0]["status"] == "pending_review"


def test_reddit_never_autonomous_and_gets_footer(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, persona(Mode.AUTONOMOUS, reddit=DISCLOSED))
    d = c.post("/events", json=EVENT).json()[0]
    assert d["mode"] == "SUPERVISED" and d["status"] == "pending_review"
    assert d["body"][-1].endswith("Personaje de ficción operado con IA.")


def test_no_interaction_between_characters(tmp_path, monkeypatch):
    other = Persona(id="otro", name="Otro", disclosure="ficción",
                    channels={Channel.x: ChannelConfig(enabled=True, handle="otro_ludus")})
    c, store = make(tmp_path, monkeypatch, persona(Mode.SUPERVISED, x=DISCLOSED))
    store.upsert_persona(other)
    ev = EVENT | {"reply_to": {"channel": "x", "url": "https://x.com/otro_ludus/status/1",
                               "author": "@otro_ludus", "external_id": "1"}}
    d = c.post("/events", json=ev).json()[0]
    assert "interaccion_entre_personajes" in d["verdict"]["violations"]


def test_kill_switch_stops_everything(tmp_path, monkeypatch):
    c, store = make(tmp_path, monkeypatch, persona(Mode.SUPERVISED, linkedin=DISCLOSED))
    d = c.post("/events", json=EVENT).json()[0]
    c.post("/killswitch", json={"on": True})
    assert c.post("/events", json=EVENT).json() == []
    assert c.post(f"/reviews/{d['id']}/decision", json={"decision": "approve"}).status_code == 409


def test_promotion_requires_human_agreement(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, persona(Mode.SHADOW, linkedin=DISCLOSED))
    assert c.post("/personas/galturn/mode", json={"mode": "AUTONOMOUS"}).status_code == 409
    ids = []
    for i in range(2):
        ev = EVENT | {"idea": f"idea {i}"}
        ids.append(c.post("/events", json=ev).json())
    # FakeLLM escribe lo mismo: el segundo cae por duplicado y el auditor nunca lo ve.
    flat = [d for batch in ids for d in batch]
    for d in flat:
        label = "approve" if d["verdict"]["passed"] else "reject"
        c.post(f"/reviews/{d['id']}/decision", json={"decision": label})
    r = c.post("/personas/galturn/mode", json={"mode": "AUTONOMOUS"})
    assert r.status_code == 200, r.text


def test_budget_exceeded_stops_generation(tmp_path, monkeypatch):
    p = persona(Mode.SUPERVISED, linkedin=DISCLOSED).model_copy(update={"llm_daily_token_budget": 1})
    c, store = make(tmp_path, monkeypatch, p)
    store.add_tokens("galturn", 5)
    assert c.post("/events", json=EVENT).json() == []


def test_audit_chain_and_admin_token(tmp_path, monkeypatch):
    c, store = make(tmp_path, monkeypatch, persona(Mode.SHADOW, linkedin=DISCLOSED), token="s3cret")
    assert c.post("/events", json=EVENT).status_code == 401
    h = {"Authorization": "Bearer s3cret"}
    c.post("/events", json=EVENT, headers=h)
    assert c.get("/audit", headers=h).json()["chain_ok"] is True
    with pytest.raises(Exception):
        store.conn.execute("DELETE FROM audit")


def test_new_persona_enters_in_shadow(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, persona(Mode.SHADOW))
    body = persona(Mode.AUTONOMOUS).model_dump(mode="json") | {"id": "nuevo"}
    assert c.put("/personas/nuevo", json=body).json()["mode"] == "SHADOW"

"""Ludus en tu compu: la mudanza desde la nube (respaldo, instalación, apagado) y la instalación de escritorio."""
import io
import json
import os
import stat
import tarfile

import pytest
from fastapi.testclient import TestClient

from ludus import local, mudanza
from ludus.api import create_app
from ludus.db import Store

TOKEN = "t" * 32
SECRETO = "sk-valor-que-nunca-viaja-123"


@pytest.fixture
def nube(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("LUDUS_DB", str(tmp_path / "nube" / "ludus.db"))
    monkeypatch.setenv("LUDUS_BOTS_DIR", str(tmp_path / "nube" / "bots"))
    monkeypatch.setenv("LUDUS_LLM_API_KEY", SECRETO)
    monkeypatch.setenv("LUDUS_SECRET_BLUESKY_GALTURN", SECRETO)
    monkeypatch.setenv("LUDUS_REPO", "Portuno/deprocast-build-ludus")  # de la máquina: no se lista
    monkeypatch.setenv("LUDUS_COMPUTER", "0")
    monkeypatch.setenv("LUDUS_RUTINAS", "0")
    (tmp_path / "nube").mkdir()
    carpeta = tmp_path / "nube" / "bots" / "galturn"
    carpeta.mkdir(parents=True)
    (carpeta / "informe.md").write_text("# Lo que hice hoy\n", encoding="utf-8")
    (carpeta / ".oculto").write_text("no viaja", encoding="utf-8")
    c = TestClient(create_app())
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c


def _miembros(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        return {m.name: (tar.extractfile(m).read() if m.isfile() else b"") for m in tar.getmembers()}


def test_respaldo_pide_token_y_no_lleva_valores_de_variables(nube):
    assert nube.get("/respaldo", headers={"Authorization": "Bearer otro"}).status_code == 401
    r = nube.get("/respaldo")
    assert r.status_code == 200 and r.headers["content-type"] == "application/gzip"
    m = _miembros(r.content)
    assert {"ludus.db", "manifiesto.json", "bots/galturn/informe.md"} <= set(m)
    assert "bots/galturn/.oculto" not in m
    man = json.loads(m["manifiesto.json"])
    assert man["personajes"] >= 1 and man["auditoria_ok"] is True
    assert "LUDUS_LLM_API_KEY" in man["variables"] and "LUDUS_SECRET_BLUESKY_GALTURN" in man["variables"]
    assert "LUDUS_REPO" not in man["variables"] and "LUDUS_ADMIN_TOKEN" not in man["variables"]
    assert all(SECRETO.encode() not in v for v in m.values()) and TOKEN.encode() not in m["manifiesto.json"]
    assert not nube.get("/status").json()["kill_switch"]  # sin cerrar, sigue prendido


def test_mudanza_completa_a_la_compu(nube, tmp_path):
    casa, entorno = tmp_path / "casa", tmp_path / "cfg" / "entorno"
    man = local.traer("http://127.0.0.1", TOKEN, destino=casa, entorno=entorno, client=nube)
    # allá quedó apagado y marcado
    st = nube.get("/status").json()
    assert st["kill_switch"] and st["mudado"]
    # acá está todo
    s = Store(casa / "ludus.db")
    assert len(s.conn.execute("SELECT id FROM personas").fetchall()) == man["personajes"]
    assert s.verify_audit() and man["auditoria_ok_en_destino"]
    assert any(r["action"] == "respaldo" for r in s.conn.execute("SELECT action FROM audit").fetchall())
    assert not s.killed()  # la copia llega prendida: el apagado es solo allá
    assert (casa / "bots" / "galturn" / "informe.md").read_text(encoding="utf-8").startswith("# Lo que hice")
    # las variables: el token con valor, el resto para copiar a mano, y el archivo cerrado
    vals = local.leer_entorno(entorno)
    assert vals == {"LUDUS_ADMIN_TOKEN": TOKEN}
    assert set(man["faltan"]) == {"LUDUS_LLM_API_KEY", "LUDUS_SECRET_BLUESKY_GALTURN", "LUDUS_COMPUTER", "LUDUS_RUTINAS"}
    assert set(local.pendientes_en(entorno)) == set(man["faltan"])
    assert stat.S_IMODE(os.stat(entorno).st_mode) == 0o600
    # traer otra vez no pisa: lo anterior queda al lado y las variables no se duplican
    s.conn.close()
    local.traer("http://127.0.0.1", TOKEN, cerrar=False, destino=casa, entorno=entorno, client=nube)
    assert list(casa.glob("ludus.db.antes-*")) and list(casa.glob("bots.antes-*"))
    assert entorno.read_text(encoding="utf-8").count("LUDUS_ADMIN_TOKEN=") == 1
    assert entorno.read_text(encoding="utf-8").count("# LUDUS_LLM_API_KEY=") == 1
    # volver a prender la nube deshace la marca
    nube.post("/killswitch", json={"on": False})
    assert nube.get("/status").json()["mudado"] == ""


def test_traer_con_token_malo_o_url_insegura(nube, tmp_path):
    with pytest.raises(SystemExit, match="Token inválido"):
        local.traer("http://127.0.0.1", "malo", destino=tmp_path / "c", entorno=tmp_path / "e", client=nube)
    with pytest.raises(SystemExit, match="https"):
        local.traer("http://ludus.example", TOKEN, destino=tmp_path / "c", entorno=tmp_path / "e", client=nube)
    assert not nube.get("/status").json()["kill_switch"]


def _tgz(path, entradas):
    with tarfile.open(path, "w:gz") as tar:
        for nombre, tipo in entradas:
            info = tarfile.TarInfo(nombre)
            if tipo == "link":
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
                tar.addfile(info)
            else:
                data = b"x"
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))


@pytest.mark.parametrize("entradas", [
    [("ludus.db", "f"), ("manifiesto.json", "f"), ("../afuera", "f")],
    [("ludus.db", "f"), ("manifiesto.json", "f"), ("/etc/cron.d/x", "f")],
    [("ludus.db", "f"), ("manifiesto.json", "f"), ("bots/g/enlace", "link")],
    [("ludus.db", "f"), ("manifiesto.json", "f"), ("otra_cosa.sh", "f")],
    [("manifiesto.json", "f")],
])
def test_instalar_rechaza_respaldos_raros(tmp_path, entradas):
    _tgz(tmp_path / "r.tgz", entradas)
    with pytest.raises(mudanza.MudanzaError):
        mudanza.instalar(tmp_path / "r.tgz", tmp_path / "datos")
    assert not (tmp_path / "afuera").exists()


def test_entorno_y_lugares(tmp_path, monkeypatch):
    p = tmp_path / "cfg" / "entorno"
    p.parent.mkdir()
    p.write_text('# comentario\nLUDUS_A="con comillas"\nLUDUS_B=\nminuscula=x\nLUDUS_C=1\n# LUDUS_D=\n', encoding="utf-8")
    assert local.leer_entorno(p) == {"LUDUS_A": "con comillas", "LUDUS_C": "1"}
    assert local.pendientes_en(p) == ["LUDUS_D"]
    monkeypatch.setattr(os, "environ", dict(os.environ))  # preparar_entorno escribe en el entorno: que no se escape
    monkeypatch.setenv("LUDUS_HOME", str(tmp_path / "datos"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg2"))
    monkeypatch.setenv("LUDUS_DB", "/ya/estaba.db")  # lo del entorno gana
    for k in ("LUDUS_BOTS_DIR", "LUDUS_COMPUTER_DIR", "LUDUS_COMPUTER_VENTANA", "DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(k, raising=False)
    local.preparar_entorno(9999)
    assert os.environ["LUDUS_DB"] == "/ya/estaba.db" and os.environ["PORT"] == "9999"
    assert os.environ["LUDUS_BOTS_DIR"] == str(tmp_path / "datos" / "bots")
    assert "LUDUS_COMPUTER_VENTANA" not in os.environ  # sin pantalla, el Computer no abre ventana
    monkeypatch.setenv("DISPLAY", ":0")
    local.preparar_entorno(9999)
    assert os.environ["LUDUS_COMPUTER_VENTANA"] == "1"
    assert stat.S_IMODE(os.stat(tmp_path / "datos").st_mode) == 0o700


def test_archivos_de_escritorio(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    a = local.archivos_escritorio("/home/l/.venv/bin/python", 8760)
    servicio = a[tmp_path / "cfg" / "systemd/user/ludus.service"]
    acceso = a[tmp_path / "share" / "applications/ludus.desktop"]
    assert "ExecStart=/home/l/.venv/bin/python -m ludus.local arrancar --sin-abrir --puerto 8760" in servicio
    assert "Exec=/home/l/.venv/bin/python -m ludus.local abrir --puerto 8760" in acceso and "Icon=ludus" in acceso
    assert (tmp_path / "share" / "icons/hicolor/scalable/apps/ludus.svg") in a
    with pytest.raises(SystemExit):
        local.main(["nada"])


def test_revisar_dice_que_falta_sin_mostrar_valores(tmp_path, monkeypatch):
    monkeypatch.setenv("LUDUS_HOME", str(tmp_path / "datos"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.delenv("LUDUS_ADMIN_TOKEN", raising=False)
    local.escribir_entorno(local.entorno_path(), {"LUDUS_ADMIN_TOKEN": TOKEN}, ["LUDUS_LLM_API_KEY"])
    filas = local.revisar(puerto=8799, probar_chromium=False)
    por = {que.split(" en ")[0].split(" (")[0]: (ok, arreglo) for ok, que, arreglo in filas}
    assert por["Token del dueño"][0] and not por["Base"][0]
    assert not por["Variables copiadas de NaN"][0] and "LUDUS_LLM_API_KEY" in por["Variables copiadas de NaN"][1]
    assert TOKEN not in repr(filas)

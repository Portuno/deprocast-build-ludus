"""Arranque en la nube que se actualiza solo (ludus/nube.py). Sin red: GitHub simulado con MockTransport."""
import io
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import httpx
import pytest

from ludus import nube

SHA1, SHA2 = "a" * 40, "b" * 40
PYPROJECT = (nube.PROPIO / "pyproject.toml").read_text()


def tgz(files: dict[str, str], prefix="Portuno-deprocast-build-ludus-abc", extra=None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, text in files.items():
            data = text.encode()
            ti = tarfile.TarInfo(f"{prefix}/{name}")
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        for ti in extra or []:
            tf.addfile(ti)
    return buf.getvalue()


GOOD = {"app.py": "from ludus.api import app\n", "ludus/api.py": "app = None\n", "ludus/__init__.py": "",
        "pyproject.toml": PYPROJECT, "tenants/x.json": "{}"}


class GitHub:
    def __init__(self, sha=SHA1, paquetes=None):
        self.sha, self.paquetes, self.bajadas = sha, paquetes or {}, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "github.com":
            refs = (f"001e# service=git-upload-pack\n{'c' * 40} refs/heads/main-vieja\n"
                    f"{self.sha} refs/heads/main\n{'d' * 40} refs/tags/v1\n")
            return httpx.Response(200, text=refs)
        if req.url.host == "codeload.github.com":
            sha = req.url.path.rsplit("/", 1)[1]
            self.bajadas.append(sha)
            return httpx.Response(200, content=self.paquetes.get(sha, tgz(GOOD)))
        return httpx.Response(404)


def client(gh):
    return httpx.Client(transport=httpx.MockTransport(gh))


def test_sha_de_la_rama_exacta():
    gh = GitHub()
    assert nube.sha_de_rama("Portuno/deprocast-build-ludus", "main", client(gh)) == SHA1
    assert nube.sha_de_rama("Portuno/deprocast-build-ludus", "otra", client(gh)) is None


def test_bajar_una_sola_vez_y_sin_salir_de_su_carpeta(tmp_path):
    link = tarfile.TarInfo("p/ludus/enlace"); link.type = tarfile.SYMTYPE; link.linkname = "/etc/passwd"
    gh = GitHub(paquetes={SHA1: tgz(GOOD, prefix="p", extra=[link])})
    d = nube.bajar(SHA1, tmp_path / "codigo", "Portuno/deprocast-build-ludus", client(gh), pip=lambda *a: pytest.fail("no"))
    assert d == tmp_path / "codigo" / SHA1 and nube.completa(d) and (d / "tenants" / "x.json").is_file()
    assert not (d / "ludus" / "enlace").exists(), "los enlaces no se extraen"
    nube.bajar(SHA1, tmp_path / "codigo", "Portuno/deprocast-build-ludus", client(gh))
    assert gh.bajadas == [SHA1], "si ya está completa, no la vuelve a bajar"
    # Un paquete que quiere escribir fuera de su carpeta se rechaza entero.
    evil = tarfile.TarInfo("p/../../afuera.txt"); evil.size = 0
    gh2 = GitHub(paquetes={SHA2: tgz(GOOD, prefix="p", extra=[evil])})
    with pytest.raises(tarfile.TarError):
        nube.bajar(SHA2, tmp_path / "codigo", "Portuno/deprocast-build-ludus", client(gh2))
    assert not (tmp_path / "afuera.txt").exists() and not (tmp_path / "codigo" / SHA2).exists()
    assert not (tmp_path / "codigo" / f"{SHA2}.tmp").exists()


def test_paquete_roto_no_deja_nada(tmp_path):
    gh = GitHub(paquetes={SHA1: tgz({"README.md": "hola"})})
    with pytest.raises(RuntimeError, match="app.py"):
        nube.bajar(SHA1, tmp_path, "Portuno/deprocast-build-ludus", client(gh))
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(ValueError):
        nube.bajar("../../x", tmp_path, "Portuno/deprocast-build-ludus", client(gh))


def test_dependencias_nuevas_se_instalan_aparte(tmp_path):
    otro = PYPROJECT.replace('"cryptography>=42"', '"cryptography>=42", "paquete-nuevo>=1"')
    gh = GitHub(paquetes={SHA1: tgz({**GOOD, "pyproject.toml": otro})})
    pedidos = []
    d = nube.bajar(SHA1, tmp_path, "Portuno/deprocast-build-ludus", client(gh), pip=lambda deps, t: pedidos.append((deps, t)))
    assert "paquete-nuevo>=1" in pedidos[0][0] and pedidos[0][1] == tmp_path / f"{SHA1}.tmp" / nube.DEPS
    assert nube.completa(d)
    gh2 = GitHub(paquetes={SHA2: tgz({**GOOD, "pyproject.toml": otro})})
    def falla(*a):
        raise RuntimeError("sin PyPI")
    with pytest.raises(RuntimeError, match="sin PyPI"):
        nube.bajar(SHA2, tmp_path, "Portuno/deprocast-build-ludus", client(gh2), pip=falla)
    assert not (tmp_path / SHA2).exists(), "si no se pudieron instalar, esa versión no queda"


def make(tmp_path, gh=None, **kw):
    n = nube.Nube("Portuno/deprocast-build-ludus", "main", tmp_path / "codigo", 3999, cada=0, espera_max=kw.get("espera", 60),
                  client=client(gh or GitHub()))
    n.lanzadas = []
    def correr():
        n.lanzadas.append(nube.nombre(n.codigo))
        n.arranco, n.sano = time.monotonic(), False
        n.hijo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    n.correr = correr
    return n


def test_actualiza_y_espera_a_que_los_bots_terminen(tmp_path):
    n = make(tmp_path)
    n.correr(); n.sano = True
    ocupado = [True]
    n.ocupado = lambda: ocupado[0]
    n.actualizar()
    assert n.codigo == nube.PROPIO and n.lanzadas == ["imagen"], "un Bot trabajando: no se corta"
    ocupado[0] = False
    n.actualizar()
    assert n.codigo.name == SHA1 and n.anterior == nube.PROPIO and n.lanzadas == ["imagen", SHA1]
    n.parar()


def test_espera_maxima(tmp_path):
    n = make(tmp_path, espera=0)
    n.correr(); n.sano = True
    n.ocupado = lambda: True
    n.actualizar()
    assert n.codigo.name == SHA1
    n.parar()


def test_version_que_se_cae_vuelve_atras_y_no_se_reintenta(tmp_path):
    gh = GitHub()
    n = make(tmp_path, gh)
    n.correr(); n.sano = True
    n.ocupado = lambda: False
    n.actualizar()
    n.parar()
    n.hijo = subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(3)"]); n.hijo.wait()
    n.vigilar()
    assert SHA1 in n.malas and n.codigo == nube.PROPIO and n.lanzadas[-1] == "imagen"
    assert (tmp_path / "codigo" / "actual").read_text() == "imagen"
    n.actualizar()
    assert n.codigo == nube.PROPIO, "la mala no se vuelve a probar"
    n.parar()


def test_la_que_no_contesta_health_tambien_vuelve(tmp_path, monkeypatch):
    n = make(tmp_path)
    n.correr(); n.sano = True
    n.ocupado = lambda: False
    n.actualizar()
    monkeypatch.setattr(nube, "SANO_SEG", 0)
    n.contesta = lambda: False
    n.vigilar()
    assert SHA1 in n.malas and n.codigo == nube.PROPIO
    n.parar()


def test_arranque_usa_la_ultima_bajada_si_github_no_contesta(tmp_path):
    n = make(tmp_path)
    d = nube.bajar(SHA1, tmp_path / "codigo", n.repo, n.client)
    (tmp_path / "codigo" / "actual").write_text(SHA1)
    n.client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert n.ultima_bajada() == d and n.buscar() is None
    (tmp_path / "codigo" / "actual").write_text("../../etc")
    assert n.ultima_bajada() is None


def test_limpia_y_arma_el_entorno(tmp_path):
    n = make(tmp_path)
    for s in (SHA1, SHA2, "c" * 40):
        (tmp_path / "codigo" / s).mkdir(parents=True)
    (tmp_path / "codigo" / SHA2 / nube.DEPS).mkdir()
    n.codigo, n.anterior = tmp_path / "codigo" / SHA2, tmp_path / "codigo" / SHA1
    n.limpiar()
    assert sorted(p.name for p in (tmp_path / "codigo").iterdir()) == [SHA1, SHA2]
    env = n.env()
    assert env["LUDUS_COMMIT"] == SHA2 and env["PYTHONPATH"].split(":") == [str(n.codigo), str(n.codigo / nube.DEPS)]
    assert nube.Nube("no es un repo", "main", tmp_path, 1, 0, 0).repo == ""


def test_parada_pedida_sale_con_cero(tmp_path, monkeypatch):
    n = make(tmp_path)
    n.repo = ""
    n.correr()
    n.saliendo = True
    n.hijo.terminate()
    monkeypatch.setattr(n, "correr", lambda: None)
    monkeypatch.setattr(nube.signal, "signal", lambda *a: None)
    assert n.principal() == 0

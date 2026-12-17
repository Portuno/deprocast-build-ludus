"""Arranque en la nube que se actualiza solo (como `src/arranque-nube.ts` de Deprocast).

Algunas plataformas (NaN Builders, entre ellas) no vuelven a construir la imagen con cada push. Este proceso baja de
GitHub el código más nuevo de la rama, lo deja en el disco persistente y corre ese servidor. Cada tanto mira si la rama
se movió y, si sí, baja la versión nueva y reinicia el servidor con ella:

- Espera a que ningún Bot esté trabajando antes de cambiar (hasta `LUDUS_ESPERA_MAX_MIN`, 30 min), para no cortar tareas.
- Si la versión nueva no contesta `/health` al arrancar, o se cae enseguida, vuelve a la anterior y no la reintenta.
- Si las dependencias de `pyproject.toml` cambiaron, las instala aparte en la carpeta de esa versión (`_deps`).
- Si GitHub no responde, sigue con la última bajada (o con la de la imagen).
- Guarda solo dos versiones en disco: la que corre y la anterior.

Sin `LUDUS_REPO` no baja nada: corre el servidor de la imagen.

    python -m ludus.nube        (lo llama deploy/servidor/arranque.sh)
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
import tomllib
from pathlib import Path

import httpx

PROPIO = Path(__file__).resolve().parent.parent  # el código de la imagen
REPO_OK = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
RAMA_OK = re.compile(r"^[A-Za-z0-9_./-]+$")
SANO_SEG = 90          # tiempo para contestar /health al arrancar
CAIDA_RAPIDA_SEG = 30  # si sale antes de esto, la versión es mala
MAX_TGZ = 64 * 1024 * 1024


def log(t: str) -> None:
    print(f"  ⟳ {t}", flush=True)


def sha_de_rama(repo: str, rama: str, client: httpx.Client) -> str | None:
    """El commit de la punta de la rama, por el protocolo de git (no gasta el límite de la API de GitHub)."""
    r = client.get(f"https://github.com/{repo}.git/info/refs", params={"service": "git-upload-pack"}, timeout=15)
    if r.status_code != 200:
        return None
    m = re.search(r"([0-9a-f]{40}) refs/heads/" + re.escape(rama) + r"(?![\w./-])", r.text)
    return m.group(1) if m else None


def dependencias(dir: Path) -> list[str]:
    try:
        return sorted(tomllib.loads((dir / "pyproject.toml").read_text())["project"]["dependencies"])
    except Exception:
        return []


# Las dependencias instaladas aparte van por versión de Python: si la imagen cambia de Python (p. ej. 3.13 → 3.12),
# las compiladas para la otra no sirven y se instalan de nuevo.
DEPS = f"_deps-py{sys.version_info[0]}{sys.version_info[1]}"


def completa(dir: Path) -> bool:
    return (dir / ".lista").is_file() and (dir / "app.py").is_file() and (dir / "ludus" / "api.py").is_file()


def _extraer(tgz: bytes, destino: Path) -> None:
    """Extrae el paquete de GitHub sin su primera carpeta. Nada fuera de destino, ni enlaces, ni dispositivos."""
    with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as tf:
        miembros = []
        for m in tf.getmembers():
            partes = m.name.split("/", 1)
            if len(partes) < 2 or not partes[1]:
                continue
            m.name = partes[1]
            if not (m.isfile() or m.isdir()):
                continue
            miembros.append(m)
        tf.extractall(destino, members=miembros, filter="data")


def bajar(sha: str, dir: Path, repo: str, client: httpx.Client, pip=None) -> Path:
    """Baja ese commit a <dir>/<sha> (si ya está completo, no hace nada) y le instala las dependencias que falten."""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("commit inválido")
    destino = dir / sha
    if completa(destino):
        deps = dependencias(destino)
        if deps and deps != dependencias(PROPIO) and not (destino / DEPS).is_dir():
            log(f"instalo las dependencias de {sha[:7]} para este Python")
            (pip or _pip)(deps, destino / DEPS)
        return destino
    dir.mkdir(parents=True, exist_ok=True)
    with client.stream("GET", f"https://codeload.github.com/{repo}/tar.gz/{sha}", timeout=120) as r:
        if r.status_code != 200:
            raise RuntimeError(f"GitHub respondió {r.status_code}")
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > MAX_TGZ:
                raise RuntimeError("el paquete es demasiado grande")
    tmp = dir / f"{sha}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        _extraer(bytes(buf), tmp)
        if not ((tmp / "app.py").is_file() and (tmp / "ludus" / "api.py").is_file()):
            raise RuntimeError("el paquete no trae app.py ni ludus/api.py")
        deps = dependencias(tmp)
        if deps and deps != dependencias(PROPIO):
            log(f"las dependencias cambiaron: las instalo para {sha[:7]}")
            (pip or _pip)(deps, tmp / DEPS)
        (tmp / ".lista").write_text(sha)
        shutil.rmtree(destino, ignore_errors=True)
        tmp.rename(destino)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return destino


def _pip(deps: list[str], target: Path) -> None:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir", "--disable-pip-version-check",
                        "--target", str(target), *deps], capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError("no pude instalar las dependencias: " + (r.stderr or r.stdout)[-300:])


def nombre(codigo: Path) -> str:
    return "imagen" if codigo == PROPIO else codigo.name


class Nube:
    def __init__(self, repo: str, rama: str, dir: Path, puerto: int, cada: float, espera_max: float,
                 client: httpx.Client | None = None) -> None:
        self.repo = repo if REPO_OK.match(repo or "") else ""
        self.rama = rama if RAMA_OK.match(rama or "") else "main"
        if repo and not self.repo:
            log(f"LUDUS_REPO inválido ({repo!r}): corro el código de la imagen")
        self.dir, self.puerto, self.cada, self.espera_max = dir, puerto, cada, espera_max
        self.client = client or httpx.Client(follow_redirects=True)
        self.malas: set[str] = set()
        self.hijo: subprocess.Popen | None = None
        self.codigo = PROPIO
        self.anterior = PROPIO
        self.arranco = 0.0
        self.sano = False
        self.saliendo = False
        self.pendiente_desde = 0.0

    # ---------- versiones en disco ----------
    def ultima_bajada(self) -> Path | None:
        try:
            d = self.dir / (self.dir / "actual").read_text().strip()
        except OSError:
            return None
        return d if d.parent == self.dir and completa(d) else None

    def limpiar(self) -> None:
        mantener = {nombre(self.codigo), nombre(self.anterior), "actual"}
        try:
            for d in self.dir.iterdir():
                if d.name not in mantener:
                    shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink(missing_ok=True)
        except OSError:
            pass

    def buscar(self) -> Path | None:
        if not self.repo:
            return None
        try:
            sha = sha_de_rama(self.repo, self.rama, self.client)
            if not sha or sha in self.malas:
                return None
            return bajar(sha, self.dir, self.repo, self.client)
        except Exception as e:
            log(f"no pude traer la versión nueva: {type(e).__name__}: {str(e)[:200]}")
            return None

    # ---------- el servidor ----------
    def env(self) -> dict:
        env = dict(os.environ, LUDUS_COMMIT=nombre(self.codigo), PORT=str(self.puerto))
        if self.codigo != PROPIO:
            rutas = [str(self.codigo)] + ([str(self.codigo / DEPS)] if (self.codigo / DEPS).is_dir() else [])
            env["PYTHONPATH"] = os.pathsep.join(rutas)
        return env

    def correr(self) -> None:
        if self.codigo != PROPIO:
            (self.dir / "actual").write_text(nombre(self.codigo))
        log(f"arranco el servidor ({nombre(self.codigo)[:7]})")
        self.arranco, self.sano = time.monotonic(), False
        self.hijo = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--app-dir", str(self.codigo), "--host", "0.0.0.0",
             "--port", str(self.puerto), "--workers", "1", "--proxy-headers"],
            cwd=self.codigo, env=self.env())

    def parar(self) -> None:
        h, self.hijo = self.hijo, None
        if h and h.poll() is None:
            h.terminate()
            try:
                h.wait(15)
            except subprocess.TimeoutExpired:
                h.kill()
                h.wait()

    def _get(self, path: str) -> httpx.Response | None:
        token = os.environ.get("LUDUS_ADMIN_TOKEN", "")
        try:
            return self.client.get(f"http://127.0.0.1:{self.puerto}{path}", timeout=5,
                                   headers={"Authorization": f"Bearer {token}"} if token else {})
        except httpx.HTTPError:
            return None

    def contesta(self) -> bool:
        r = self._get("/health")
        return bool(r is not None and r.status_code == 200)

    def ocupado(self) -> bool:
        """¿Algún Bot trabajando o con cola? Ante la duda (no contesta), no se espera."""
        r = self._get("/bots")
        if r is None or r.status_code != 200:
            return False
        try:
            d = r.json()
            return any(b.get("estado") != "libre" for b in d.get("bots", [])) or bool(d.get("listo", {}).get("computer_ocupado"))
        except (ValueError, AttributeError):
            return False

    def volver_atras(self, motivo: str) -> None:
        mala = nombre(self.codigo)
        self.malas.add(mala)
        log(f"la versión {mala[:7]} {motivo}: vuelvo a la anterior")
        self.parar()
        self.codigo = self.anterior if self.anterior != self.codigo else PROPIO
        self.anterior = PROPIO
        try:
            (self.dir / "actual").write_text(nombre(self.codigo))
        except OSError:
            pass
        self.correr()

    def vigilar(self) -> None:
        """Una vuelta: ¿sigue vivo?, ¿ya contesta?"""
        if not self.hijo:
            return
        code = self.hijo.poll()
        vivo = time.monotonic() - self.arranco
        if code is not None:
            if self.codigo != PROPIO and (not self.sano or vivo < CAIDA_RAPIDA_SEG):
                return self.volver_atras(f"se cayó al arrancar ({code})")
            log(f"el servidor salió ({code}): lo vuelvo a arrancar")
            time.sleep(1)
            return self.correr()
        if not self.sano:
            if self.contesta():
                self.sano = True
                log(f"el servidor contesta ({nombre(self.codigo)[:7]})")
            elif vivo > SANO_SEG and self.codigo != PROPIO:
                self.volver_atras(f"no contestó /health en {SANO_SEG} s")

    def actualizar(self) -> None:
        nueva = self.buscar()
        if not nueva or nueva == self.codigo or self.saliendo:
            self.pendiente_desde = 0.0
            return
        if self.ocupado():
            self.pendiente_desde = self.pendiente_desde or time.monotonic()
            if time.monotonic() - self.pendiente_desde < self.espera_max:
                log(f"hay versión nueva ({nueva.name[:7]}), pero un Bot está trabajando: espero")
                return
            log("pasó la espera máxima: cambio de versión igual (lo que estaba trabajando queda interrumpido)")
        log(f"hay versión nueva ({nueva.name[:7]}): reinicio el servidor con ella")
        self.pendiente_desde = 0.0
        self.parar()
        self.anterior, self.codigo = self.codigo, nueva
        self.correr()
        self.limpiar()

    def principal(self) -> int:
        def salir(sig, _frame):
            self.saliendo = True
            if self.hijo and self.hijo.poll() is None:
                self.hijo.send_signal(sig)
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, salir)

        if self.repo:
            # Si la versión nueva no anda, se vuelve a la última que corrió, no a la de la imagen (que es más vieja).
            previa = self.ultima_bajada()
            self.codigo = self.buscar() or previa or PROPIO
            self.anterior = previa if previa and previa != self.codigo else PROPIO
        self.correr()
        proxima = time.monotonic() + self.cada
        while True:
            if self.saliendo:
                h = self.hijo
                if not h:
                    return 0
                try:
                    rc = h.wait(20)
                except subprocess.TimeoutExpired:
                    h.kill()
                    rc = h.wait()
                # uvicorn sale «por la señal» (-15) después de cerrar bien: una parada pedida es salida normal.
                return 0 if rc < 0 else rc
            self.vigilar()
            if self.repo and self.sano and time.monotonic() >= proxima:
                self.actualizar()
                proxima = time.monotonic() + self.cada
            time.sleep(2)


def main() -> int:
    from .shell import no_volcable
    no_volcable()  # tiene las claves en su entorno: que un comando de la shell de un Bot no las lea en /proc
    e = os.environ.get
    n = Nube(repo=e("LUDUS_REPO", ""), rama=e("LUDUS_RAMA", "main"),
             dir=Path(e("LUDUS_CODIGO", "/data/codigo")), puerto=int(e("PORT", "3000")),
             cada=60 * float(e("LUDUS_ACTUALIZAR_MIN", "5")), espera_max=60 * float(e("LUDUS_ESPERA_MAX_MIN", "30")))
    if n.repo:
        log(f"sigo {n.repo}@{n.rama}: busco versión nueva cada {n.cada / 60:g} min")
    return n.principal()


if __name__ == "__main__":
    sys.exit(main())

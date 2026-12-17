"""Ludus en tu compu (Linux): el panel, los Bots, sus rutinas y su Computer, sin servidor en la nube.

    python -m ludus.local traer --desde https://tu-ludus.apps.nan.builders   # mudanza: trae todo y apaga la nube
    python -m ludus.local arrancar                                            # prende Ludus y abre el panel
    python -m ludus.local escritorio                                          # ícono en el menú + arranque solo
    python -m ludus.local revisar | estado | abrir | actualizar | quitar

Dónde queda cada cosa:
- Datos (base, carpetas de los Bots, perfiles del Computer): ~/.local/share/ludus (o $LUDUS_HOME).
- Variables (token del dueño, llaves del LLM, secretos): ~/.config/ludus/entorno, con permisos 600.

El panel escucha solo en 127.0.0.1: nadie de afuera lo ve. Mientras la compu está apagada, los Bots y las rutinas no
corren (es el precio de no tener servidor).
"""
from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

import httpx

PUERTO = 8760
ZIP_MAIN = "https://github.com/Portuno/deprocast-build-ludus/archive/refs/heads/main.zip"
_NOMBRE = re.compile(r"^[A-Z_][A-Z0-9_]*$")


# ---------- lugares ----------

def datos() -> Path:
    if os.environ.get("LUDUS_HOME"):
        return Path(os.environ["LUDUS_HOME"]).expanduser()
    return Path(os.environ.get("XDG_DATA_HOME") or "~/.local/share").expanduser() / "ludus"


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "ludus"


def entorno_path() -> Path:
    return config_dir() / "entorno"


# ---------- el archivo de variables ----------

def leer_entorno(path: Path) -> dict[str, str]:
    """KEY=VALOR por línea; ignora comentarios, líneas vacías y valores vacíos."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if _NOMBRE.match(k) and v:
            out[k] = v
    return out


def escribir_entorno(path: Path, valores: dict[str, str], pendientes: list[str]) -> list[str]:
    """Guarda `valores` (sin pisar los que ya estaban) y deja comentados los `pendientes` sin valor.
    Devuelve los pendientes que siguen sin valor. El archivo queda 600 y la carpeta 700."""
    actuales = leer_entorno(path)
    nuevos = {k: v for k, v in valores.items() if v and k not in actuales}
    faltan = [k for k in pendientes if k not in actuales and k not in nuevos]
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    previo = path.read_text(encoding="utf-8") if path.exists() else (
        "# Variables de Ludus en esta compu (lo que en NaN estaba en Environment). Una por línea: NOMBRE=valor.\n"
        "# Este archivo tiene secretos: no lo compartas ni lo subas a ningún lado.\n")
    lineas = [previo.rstrip("\n")]
    lineas += [f"{k}={v}" for k, v in nuevos.items()]
    ya_comentadas = set(re.findall(r"^#\s*([A-Z_][A-Z0-9_]*)=\s*$", previo, re.M))
    lineas += [f"# {k}=" for k in faltan if k not in ya_comentadas]
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    os.chmod(path, 0o600)
    return faltan


def pendientes_en(path: Path) -> list[str]:
    """Los nombres que quedaron comentados y sin valor (los que hay que copiar de NaN)."""
    if not path.exists():
        return []
    vals = leer_entorno(path)
    return [k for k in re.findall(r"^#\s*([A-Z_][A-Z0-9_]*)=\s*$", path.read_text(encoding="utf-8"), re.M)
            if k not in vals]


def preparar_entorno(puerto: int, ventana: bool = True) -> None:
    """Carga el archivo de variables y fija los lugares de esta compu (lo que ya esté en el entorno gana)."""
    for k, v in leer_entorno(entorno_path()).items():
        os.environ.setdefault(k, v)
    d = datos()
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    os.environ.setdefault("LUDUS_DB", str(d / "ludus.db"))
    os.environ.setdefault("LUDUS_BOTS_DIR", str(d / "bots"))
    os.environ.setdefault("LUDUS_COMPUTER_DIR", str(d / "computer"))
    os.environ["PORT"] = str(puerto)
    os.environ.setdefault("LUDUS_URL", f"http://127.0.0.1:{puerto}")
    # Con pantalla, el navegador del Computer también se ve como ventana (iniciar sesión es más natural).
    if ventana and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ.setdefault("LUDUS_COMPUTER_VENTANA", "1")


# ---------- mudanza ----------

def _url_ok(url: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"))


def traer(desde: str, token: str, *, cerrar: bool = True, destino: Path | None = None,
          entorno: Path | None = None, client: httpx.Client | None = None) -> dict:
    """Baja el respaldo de otro Ludus, lo instala acá y deja listo el archivo de variables."""
    from . import mudanza
    desde = desde.rstrip("/")
    if not _url_ok(desde):
        raise SystemExit("La dirección del Ludus tiene que ser https:// (o http://127.0.0.1).")
    if not token:
        raise SystemExit("Falta el token del dueño (LUDUS_ADMIN_TOKEN).")
    destino = destino or datos()
    entorno = entorno or entorno_path()
    c = client or httpx.Client(timeout=httpx.Timeout(30, read=300), follow_redirects=False)
    with tempfile.TemporaryDirectory(prefix="ludus-traer-") as tmp:
        tgz = Path(tmp) / "respaldo.tar.gz"
        with c.stream("GET", f"{desde}/respaldo", params={"cerrar": "1" if cerrar else "0"},
                      headers={"Authorization": f"Bearer {token}"}) as r:
            if r.status_code == 401:
                raise SystemExit("Token inválido para ese Ludus.")
            if r.status_code != 200:
                raise SystemExit(f"El Ludus de origen contestó {r.status_code}: {r.read()[:200].decode(errors='replace')}")
            with open(tgz, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        man = mudanza.instalar(tgz, destino)
    os.chmod(destino, 0o700)  # la base tiene las llaves cifradas: solo vos
    pendientes = [v for v in man.get("variables", []) if v != "LUDUS_ADMIN_TOKEN"]
    man["faltan"] = escribir_entorno(entorno, {"LUDUS_ADMIN_TOKEN": token}, pendientes)
    return man


# ---------- ventana, servicio y menú ----------

def salud(puerto: int, espera: float = 0) -> bool:
    fin = time.monotonic() + espera
    while True:
        try:
            if httpx.get(f"http://127.0.0.1:{puerto}/health", timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        if time.monotonic() >= fin:
            return False
        time.sleep(0.5)


def _chromium() -> str | None:
    for exe in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser", "microsoft-edge"):
        if p := shutil.which(exe):
            return p
    try:  # el Chromium que ya bajó Playwright para el Computer
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            p = pw.chromium.executable_path
        return p if p and Path(p).exists() else None
    except Exception:
        return None


def abrir_ventana(puerto: int) -> None:
    """El panel en una ventana propia (modo app de Chromium), con su perfil aparte; si no hay Chromium, el navegador."""
    url = f"http://127.0.0.1:{puerto}/"
    exe = _chromium()
    if exe:
        perfil = datos() / "ventana"
        perfil.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={perfil}", "--no-first-run",
                          "--no-default-browser-check", "--class=Ludus"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        webbrowser.open(url)


ICONO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="14" fill="#14161b"/>
<circle cx="32" cy="32" r="19" fill="none" stroke="#d4a64a" stroke-width="4"/>
<path d="M24 20v24h17" fill="none" stroke="#f3efe6" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def archivos_escritorio(python: str, puerto: int) -> dict[Path, str]:
    """Lo que `escritorio` escribe: el servicio de usuario, el acceso del menú y el ícono."""
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser()
    share = Path(os.environ.get("XDG_DATA_HOME") or "~/.local/share").expanduser()
    servicio = f"""[Unit]
Description=Ludus: tus Bots y su Computer, en esta compu
After=network-online.target graphical-session.target

[Service]
ExecStart={python} -m ludus.local arrancar --sin-abrir --puerto {puerto}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""
    acceso = f"""[Desktop Entry]
Type=Application
Name=Ludus
Comment=Tus Bots, su panel y su Computer
Exec={python} -m ludus.local abrir --puerto {puerto}
Icon=ludus
Terminal=false
Categories=Network;Office;
StartupWMClass=Ludus
"""
    return {cfg / "systemd/user/ludus.service": servicio,
            share / "applications/ludus.desktop": acceso,
            share / "icons/hicolor/scalable/apps/ludus.svg": ICONO}


def _systemctl(*args: str) -> bool:
    if not shutil.which("systemctl"):
        return False
    return subprocess.run(["systemctl", "--user", *args], check=False).returncode == 0


# ---------- comandos ----------

def _cmd_arrancar(a) -> None:
    preparar_entorno(a.puerto, ventana=not a.sin_ventana)
    if not os.environ.get("LUDUS_ADMIN_TOKEN"):
        raise SystemExit(f"Falta LUDUS_ADMIN_TOKEN. Corré `python -m ludus.local traer --desde …` o ponelo en {entorno_path()}.")
    if salud(a.puerto):
        print(f"Ludus ya está corriendo en http://127.0.0.1:{a.puerto}/")
        if not a.sin_abrir:
            abrir_ventana(a.puerto)
        return
    if faltan := pendientes_en(entorno_path()):
        print(f"Aviso: faltan valores en {entorno_path()}: {', '.join(faltan)}")
    import uvicorn
    from .api import create_app
    app = create_app()
    if not a.sin_abrir:
        threading.Thread(target=lambda: salud(a.puerto, 60) and abrir_ventana(a.puerto), daemon=True).start()
    print(f"Ludus en http://127.0.0.1:{a.puerto}/ · datos en {datos()} · Ctrl+C para cerrar")
    uvicorn.run(app, host="127.0.0.1", port=a.puerto, log_level="warning")


def _cmd_traer(a) -> None:
    if salud(a.puerto):
        raise SystemExit("Ludus está prendido en esta compu: cerralo antes de traer (`python -m ludus.local quitar` o Ctrl+C).")
    token = os.environ.get("LUDUS_ADMIN_TOKEN") or getpass.getpass("Token del dueño de ese Ludus (no se muestra): ")
    if not a.sin_cerrar and not a.si:
        print(f"Esto trae todo de {a.desde} a esta compu y deja ese Ludus APAGADO (kill switch), para que no haya dos")
        print("publicando con la misma base. Lo que haya acá en ludus.db queda guardado al lado (ludus.db.antes-…).")
        if input("¿Seguimos? [s/N] ").strip().lower() not in ("s", "si", "sí"):
            raise SystemExit("No se trajo nada.")
    man = traer(a.desde, token, cerrar=not a.sin_cerrar)
    print(f"Listo: {man['personajes']} personaje(s) en {datos()}.")
    print("Auditoría: " + ("íntegra." if man.get("auditoria_ok_en_destino") else "¡NO verifica! Revisala antes de seguir."))
    if not a.sin_cerrar:
        print(f"El Ludus de {a.desde} quedó apagado. Ya podés apagar la app en NaN.")
    if man.get("clave_boveda"):
        print("Allá había LUDUS_CLAVE_BOVEDA: sin ese mismo valor, acá no se leen los tokens de los Bots ni las llaves.")
    if man["faltan"]:
        print(f"\nCopiá de NaN (Environment) estos valores en {entorno_path()}:")
        for k in man["faltan"]:
            print(f"  {k}")
    print("\nDespués: python -m ludus.local arrancar   (o `escritorio` para tenerlo en el menú)")


def _cmd_abrir(a) -> None:
    if not salud(a.puerto):
        if _systemctl("start", "ludus.service") and salud(a.puerto, 60):
            pass
        else:  # sin servicio: lo prendemos aparte y esperamos
            subprocess.Popen([sys.executable, "-m", "ludus.local", "arrancar", "--sin-abrir", "--puerto", str(a.puerto)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            if not salud(a.puerto, 60):
                raise SystemExit("Ludus no arrancó. Probá `python -m ludus.local arrancar` para ver el error.")
    abrir_ventana(a.puerto)


def _cmd_escritorio(a) -> None:
    for path, contenido in archivos_escritorio(sys.executable, a.puerto).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contenido, encoding="utf-8")
        print(f"  {path}")
    if not a.sin_servicio and _systemctl("daemon-reload") and _systemctl("enable", "--now", "ludus.service"):
        print("Ludus queda prendido cada vez que entrás a tu sesión. «Ludus» ya está en el menú de aplicaciones.")
    else:
        print("«Ludus» ya está en el menú de aplicaciones: al abrirlo, prende Ludus si hace falta.")


def _cmd_quitar(a) -> None:
    _systemctl("disable", "--now", "ludus.service")
    for path in archivos_escritorio(sys.executable, a.puerto):
        path.unlink(missing_ok=True)
    _systemctl("daemon-reload")
    print(f"Quitado del menú y del arranque. Tus datos siguen en {datos()} y tus variables en {entorno_path()}.")


def _cmd_estado(a) -> None:
    print(f"Datos:     {datos()}" + ("" if (datos() / "ludus.db").exists() else "  (todavía sin base)"))
    print(f"Variables: {entorno_path()}" + ("" if entorno_path().exists() else "  (no existe)"))
    if faltan := pendientes_en(entorno_path()):
        print(f"Faltan:    {', '.join(faltan)}")
    print(f"Panel:     http://127.0.0.1:{a.puerto}/ · " + ("prendido" if salud(a.puerto) else "apagado"))


def revisar(puerto: int = PUERTO, desde: str = "", probar_chromium: bool = True) -> list[tuple[bool, str, str]]:
    """Qué tiene y qué le falta a esta compu para correr Ludus: (ok, qué, cómo arreglarlo)."""
    out: list[tuple[bool, str, str]] = []

    def check(ok: bool, que: str, arreglo: str = "") -> None:
        out.append((bool(ok), que, "" if ok else arreglo))

    v = sys.version_info
    check(v >= (3, 11), f"Python {v.major}.{v.minor}", "hace falta Python 3.11 o más nuevo")
    try:
        import playwright  # noqa: F401
        tiene_pw = True
    except ImportError:
        tiene_pw = False
    check(tiene_pw, "Playwright instalado", 'pip install "ludus[computer] @ …" (deploy/local/instalar.sh)')
    if tiene_pw and probar_chromium:
        error = ""
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                pw.chromium.launch().close()
        except Exception as e:
            error = str(e).splitlines()[0][:160] if str(e) else type(e).__name__
        falta_bajar = "Executable doesn't exist" in error
        check(not error, "Chromium del Computer arranca",
              "playwright install chromium" if falta_bajar
              else f"faltan librerías del sistema: sudo {Path(sys.executable).parent / 'playwright'} install-deps chromium ({error})")
    check(bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")), "Pantalla (para ver el navegador del Computer)",
          "sin pantalla el Computer funciona igual, pero sin ventana (lo ves en el panel)")
    estado_sd = subprocess.run(["systemctl", "--user", "is-system-running"], capture_output=True, text=True,
                               check=False).stdout.strip() if shutil.which("systemctl") else ""
    check(estado_sd in ("running", "degraded", "starting", "initializing"),
          "systemd de usuario (para que arranque solo)", "usá `escritorio --sin-servicio`: se prende al abrirlo del menú")
    check(_chromium() is not None, "Un Chromium para la ventana del panel", "se abre en tu navegador de siempre")
    corriendo = salud(puerto)
    if not corriendo:
        import socket
        with socket.socket() as so:
            libre = so.connect_ex(("127.0.0.1", puerto)) != 0
        check(libre, f"Puerto {puerto} libre", f"otro programa usa el {puerto}: usá --puerto con otro número")
    check(True, f"Ludus en esta compu: {'prendido' if corriendo else 'apagado'}")
    check((datos() / "ludus.db").exists(), f"Base en {datos()}", "todavía no hiciste la mudanza: `python -m ludus.local traer --desde …`")
    faltan = pendientes_en(entorno_path())
    tiene_token = bool(leer_entorno(entorno_path()).get("LUDUS_ADMIN_TOKEN") or os.environ.get("LUDUS_ADMIN_TOKEN"))
    check(tiene_token, f"Token del dueño en {entorno_path()}", "lo deja `traer`, o ponelo vos: LUDUS_ADMIN_TOKEN=…")
    check(not faltan, "Variables copiadas de NaN", f"completá en {entorno_path()}: {', '.join(faltan)}")
    if desde:
        try:
            r = httpx.get(desde.rstrip("/") + "/health", timeout=10)
            check(r.status_code == 200, f"Ludus de origen responde ({desde})", f"contestó {r.status_code}")
        except httpx.HTTPError as e:
            check(False, f"Ludus de origen responde ({desde})", f"sin conexión: {type(e).__name__}")
    return out


def _cmd_revisar(a) -> None:
    filas = revisar(a.puerto, a.desde)
    for ok, que, arreglo in filas:
        print(("✓ " if ok else "✗ ") + que + (f"\n    → {arreglo}" if arreglo else ""))
    criticos = ("Python", "Playwright", "Chromium del Computer", "Puerto", "Ludus de origen")
    if any(not ok and que.startswith(criticos) for ok, que, _ in filas):
        raise SystemExit(1)


def _cmd_actualizar(a) -> None:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", f"ludus[computer] @ {ZIP_MAIN}"], check=False)
    if r.returncode:
        raise SystemExit("No se pudo actualizar.")
    if _systemctl("is-active", "--quiet", "ludus.service"):
        _systemctl("restart", "ludus.service")
    print("Actualizado. Si lo tenías abierto a mano, cerralo y volvé a arrancarlo.")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ludus.local", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("arrancar", help="prender Ludus en esta compu y abrir el panel")
    p.add_argument("--sin-abrir", action="store_true", help="no abrir la ventana del panel")
    p.add_argument("--sin-ventana", action="store_true", help="el navegador del Computer, sin ventana")
    p = sub.add_parser("traer", help="mudanza: traer todo de otro Ludus (y apagarlo)")
    p.add_argument("--desde", required=True, help="la dirección del Ludus de origen, p. ej. el de NaN")
    p.add_argument("--sin-cerrar", action="store_true", help="dejar el de origen prendido (copia, no mudanza)")
    p.add_argument("--si", action="store_true", help="no preguntar")
    sub.add_parser("abrir", help="abrir el panel en su ventana (y prender Ludus si hace falta)")
    p = sub.add_parser("escritorio", help="«Ludus» en el menú de aplicaciones y prendido al iniciar sesión")
    p.add_argument("--sin-servicio", action="store_true", help="solo el acceso del menú, sin arrancar solo")
    sub.add_parser("quitar", help="sacar el acceso del menú y el arranque (los datos quedan)")
    sub.add_parser("estado", help="dónde están los datos y si está prendido")
    sub.add_parser("actualizar", help="bajar la última versión de Ludus")
    p = sub.add_parser("revisar", help="qué tiene y qué le falta a esta compu")
    p.add_argument("--desde", default="", help="también probar que el Ludus de origen responda")
    for sp in sub.choices.values():
        sp.add_argument("--puerto", type=int, default=PUERTO)
    a = ap.parse_args(argv)
    {"arrancar": _cmd_arrancar, "traer": _cmd_traer, "abrir": _cmd_abrir, "escritorio": _cmd_escritorio,
     "quitar": _cmd_quitar, "estado": _cmd_estado, "actualizar": _cmd_actualizar, "revisar": _cmd_revisar}[a.cmd](a)


if __name__ == "__main__":
    main()

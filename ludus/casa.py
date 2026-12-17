"""Tu Computer en casa, de a tandas.

LinkedIn rechaza los logins desde un datacenter (captcha tras captcha). La salida limpia es que su Computer corra en
tu compu, con tu conexión de siempre y una ventana de Chromium visible, solo mientras lo prendés:

    python -m ludus.casa --ludus https://tu-ludus.example

Eso:
  1. abre un túnel rápido de Cloudflare (`cloudflared`, sin cuenta ni dominio) hacia la estación local;
  2. levanta la estación (ludus/estacion.py) en 127.0.0.1, con la ventana de Chromium a la vista;
  3. se registra en Ludus (`PUT /computer/estacion`) con la dirección del túnel y un token nuevo, y repite el aviso
     cada pocos minutos. Ludus guarda el token cifrado (ludus/llaves.py) y nunca lo devuelve salvo al panel;
  4. al cerrar (Ctrl+C) se da de baja. Si la compu se apaga de golpe, Ludus deja de usarla sola a los VIGENCIA.

Mientras está registrada, el panel («Su Computer», vista Computer) y los Bots (computer_leer, radar_linkedin) usan
esta en vez de la de adentro de Ludus. Nada de disimular IPs ni navegadores: es tu compu, tu conexión y tu ventana.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone

REF = "computer_casa"  # en llaves: {"url", "token"}
FLAG_VISTO = "computer_casa_visto"
VIGENCIA = timedelta(minutes=12)
LATIDO = 240  # segundos entre avisos
URL_OK = re.compile(r"^https://[a-z0-9.-]+(:\d+)?$")
TUNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


# ---------- del lado de Ludus ----------

def registrar(store, url: str, token: str, actor: str = "operador") -> dict:
    from . import llaves
    url = url.strip().rstrip("/")
    if not URL_OK.match(url):
        raise llaves.LlaveError("la dirección de la estación tiene que ser https://host (sin ruta)")
    if len(token) < 24:
        raise llaves.LlaveError("el token de la estación tiene que tener 24 caracteres o más")
    # Si es la misma dirección y el mismo token, solo se renueva el latido (sin llenar la auditoría).
    prev = llaves.leer(REF)
    if prev != {"url": url, "token": token}:
        llaves.guardar(REF, {"url": url, "token": token}, actor)
    store.set_flag(FLAG_VISTO, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return estado(store)


def baja(store, actor: str = "operador") -> bool:
    from . import llaves
    store.set_flag(FLAG_VISTO, "")
    return llaves.borrar(REF, actor)


def registrada(store) -> tuple[str, str] | None:
    """(url, token) de tu Computer de casa si dio señales hace poco; si no, None."""
    from . import llaves
    visto = store.get_flag(FLAG_VISTO) or ""
    try:
        if datetime.now(timezone.utc) - datetime.fromisoformat(visto) > VIGENCIA:
            return None
    except ValueError:
        return None
    d = llaves.leer(REF)
    return (d["url"], d["token"]) if d and d.get("url") and d.get("token") else None


def estado(store) -> dict:
    r = registrada(store)
    return {"conectada": bool(r), "url": r[0] if r else "", "visto": store.get_flag(FLAG_VISTO) or ""}


# ---------- del lado de tu compu ----------

def _tunel(puerto: int) -> tuple[subprocess.Popen, str]:
    exe = shutil.which("cloudflared")
    if not exe:
        sys.exit("Falta cloudflared. En Windows: winget install --id Cloudflare.cloudflared  ·  en Mac: brew install "
                 "cloudflared  ·  después abrí una terminal nueva y volvé a correr esto.")
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{puerto}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    url: list[str] = []
    listo = threading.Event()

    def leer():  # cloudflared escribe la dirección en su salida de errores; después hay que seguir vaciándola
        for line in proc.stderr:
            m = TUNEL_RE.search(line)
            if m and not url:
                url.append(m.group(0))
                listo.set()
    threading.Thread(target=leer, daemon=True).start()
    if not listo.wait(60):
        proc.terminate()
        sys.exit("cloudflared no dio una dirección en 60 segundos. ¿Hay internet? Probá de nuevo.")
    return proc, url[0]


async def _avisar(api, metodo: str, cuerpo: dict | None = None) -> None:
    r = await api.c.request(metodo, "/computer/estacion", json=cuerpo)
    if r.status_code == 401:
        raise SystemExit("Ludus rechazó tu token de admin.")
    if r.status_code >= 400:
        raise SystemExit(f"Ludus no aceptó la estación: {r.text[:300]}")


async def _correr(a, admin: str) -> None:
    import uvicorn

    from . import computer, estacion
    api = computer.LudusAPI(a.ludus, admin)
    try:
        r = await api.c.get("/computer/estacion")
    except Exception as e:
        raise SystemExit(f"No llego a Ludus en {a.ludus}: {type(e).__name__}")
    if r.status_code == 401:
        raise SystemExit("Ludus rechazó tu token de admin.")
    proc, url = _tunel(a.puerto)
    token = secrets.token_urlsafe(32)  # nuevo en cada tanda; Ludus lo guarda cifrado
    llm = model = None
    try:
        llm, model = computer._llm()
    except SystemExit:
        print("Sin LLM en esta compu (LUDUS_LLM_BASE_URL/API_KEY): el radar y el login andan; «leer» y «publicar» no.")
    station = estacion.Station(llm, model or "", api, headless=a.sin_ventana)
    app = estacion.create_app(station, token, [estacion.origin_of(a.ludus)], url)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.puerto, log_level="warning",
                                           proxy_headers=True, forwarded_allow_ips="127.0.0.1"))
    tarea = asyncio.create_task(server.serve())
    try:
        while not server.started:
            if tarea.done():
                raise SystemExit(f"La estación no arrancó (¿el puerto {a.puerto} está ocupado? probá con --puerto 8771).")
            await asyncio.sleep(0.2)
        await _avisar(api, "PUT", {"url": url, "token": token})
        print(f"\nListo: tu Computer de casa está conectado a Ludus ({a.ludus}).\n"
              "Abrilo desde el panel: Bots → su ficha → «Su Computer». Para LinkedIn, iniciá sesión en la ventana.\n"
              "Para cerrar: Ctrl+C.\n", flush=True)
        while not tarea.done():
            await asyncio.wait({tarea}, timeout=LATIDO)  # Ctrl+C cierra el servidor: se sale al toque
            if tarea.done():
                break
            try:
                await _avisar(api, "PUT", {"url": url, "token": token})
            except SystemExit as e:
                print(f"Aviso: {e}", flush=True)
            except Exception:
                pass  # sin internet un rato: se reintenta en el próximo latido
    finally:
        try:
            await _avisar(api, "DELETE")
        except BaseException:
            pass
        server.should_exit = True
        await station.shutdown()
        proc.terminate()
        print("Computer de casa desconectado.", flush=True)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ludus.casa", description="Tu Computer en casa, conectado a Ludus.")
    ap.add_argument("--ludus", default=os.environ.get("LUDUS_URL", ""), help="La dirección de tu Ludus (https://…)")
    ap.add_argument("--puerto", type=int, default=8770)
    ap.add_argument("--sin-ventana", action="store_true", help="no mostrar la ventana de Chromium")
    a = ap.parse_args(argv)
    if not a.ludus.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        sys.exit("Decime dónde está tu Ludus: --ludus https://…")
    admin = os.environ.get("LUDUS_ADMIN_TOKEN") or getpass.getpass("Tu token de admin de Ludus (no se muestra): ")
    try:
        asyncio.run(_correr(a, admin.strip()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

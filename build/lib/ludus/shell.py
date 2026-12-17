"""La shell de cada Bot: comandos dentro de su carpeta de trabajo, con tu permiso.

- Corre con `/bin/sh -c` en la carpeta del Bot, como el usuario sin privilegios del contenedor (nunca root).
- Entorno mínimo: PATH, HOME (su carpeta), LANG. Ninguna variable de Ludus (claves, tokens) pasa al comando, y los
  procesos de Ludus se marcan como no volcables (`no_volcable`) para que un comando no pueda leer su entorno en /proc.
- Topes: tiempo (`LUDUS_SHELL_SEG`, 60 s), CPU, memoria y tamaño de archivo; la salida se recorta.
- Por defecto cada comando pide permiso (permisos.DEFECTO). Eso importa: el comando corre con lo mismo que puede leer
  Ludus en el disco (por ejemplo, las carpetas de los otros Bots). Leé el comando antes de permitirlo.
- `LUDUS_SHELL=0` la apaga. En Vercel no está.
"""
from __future__ import annotations

import asyncio
import os
import signal
import sys
from pathlib import Path

from .config import on_vercel

MAX_SALIDA = 20_000
MAX_COMANDO = 4_000


def disponible() -> bool:
    return os.environ.get("LUDUS_SHELL", "1") != "0" and not on_vercel() and sys.platform.startswith("linux") \
        and Path("/bin/sh").exists()


def no_volcable() -> bool:
    """Que ningún proceso del mismo usuario lea el entorno (claves) de este proceso por /proc. Solo Linux."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        PR_SET_DUMPABLE = 4
        return libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0
    except Exception:
        return False


def _limites(segundos: int) -> None:  # corre en el hijo, antes del exec
    import resource
    for lim, val in ((resource.RLIMIT_CPU, segundos + 5), (resource.RLIMIT_FSIZE, 20 * 1024 * 1024),
                     (resource.RLIMIT_AS, 2 * 1024 * 1024 * 1024), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(lim, (val, val))
        except (ValueError, OSError):
            pass


async def correr(comando: str, carpeta: Path, segundos: int | None = None) -> dict:
    """{"codigo", "salida", "recortada", "segundos_max", "tiempo_agotado"}"""
    comando = str(comando or "").strip()
    if not comando:
        raise ValueError("el comando está vacío")
    if len(comando) > MAX_COMANDO:
        raise ValueError("el comando es demasiado largo")
    if not disponible():
        raise ValueError("la shell no está disponible en este servidor")
    segundos = int(segundos or os.environ.get("LUDUS_SHELL_SEG", "60"))
    carpeta.mkdir(parents=True, exist_ok=True)
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(carpeta), "LANG": "C.UTF-8", "TERM": "dumb",
           "PYTHONDONTWRITEBYTECODE": "1"}
    proc = await asyncio.create_subprocess_exec(
        "/bin/sh", "-c", comando, cwd=str(carpeta), env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=True,
        preexec_fn=lambda: _limites(segundos))
    buf, recortada, agotado = bytearray(), False, False

    async def leer() -> None:
        nonlocal recortada
        while True:
            chunk = await proc.stdout.read(8192)
            if not chunk:
                break
            if len(buf) < MAX_SALIDA * 2:
                buf.extend(chunk)
            else:
                recortada = True

    try:
        await asyncio.wait_for(asyncio.gather(leer(), proc.wait()), segundos)
    except asyncio.TimeoutError:
        agotado = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # el grupo entero: también lo que haya lanzado
        except ProcessLookupError:
            pass
        await proc.wait()
    salida = buf.decode("utf-8", errors="replace")
    if len(salida) > MAX_SALIDA:
        salida, recortada = salida[:MAX_SALIDA], True
    return {"codigo": proc.returncode, "salida": salida, "recortada": recortada, "segundos_max": segundos,
            "tiempo_agotado": agotado}

"""Mudanza: llevar un Ludus entero (base y carpetas de los Bots) de un lugar a otro, por ejemplo de NaN a tu compu.

    GET /respaldo            (token del dueño) → un .tar.gz con:
        ludus.db             la base, copiada en caliente con la API de respaldo de SQLite
        bots/<id>/…          las carpetas de los Bots
        manifiesto.json      versión, fecha, cuántos personajes y los NOMBRES de las variables que hay que llevar
    GET /respaldo?cerrar=1   además deja este Ludus apagado (kill switch) y marcado como «mudado», para que no
                             haya dos Ludus publicando con la misma base.

No viaja:
- El valor de ninguna variable de entorno: solo sus nombres, para saber qué copiar a mano.
- Los perfiles de los navegadores del Computer: tienen sesiones abiertas y no se sacan de la máquina.
- Las capturas de evidencia: quedan en la máquina donde se tomaron.

Las llaves y los tokens de las cuentas de Bot viajan cifrados dentro de la base. Se pueden leer en destino solo con la
misma `LUDUS_CLAVE_BOVEDA` o, si no había, con el mismo `LUDUS_ADMIN_TOKEN` (`cuentas._clave`).
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import archivos
from .db import Store

FLAG = "mudado"
# Variables que dependen de la máquina: en destino se ponen solas o no hacen falta.
DE_LA_MAQUINA = {
    "LUDUS_DB", "LUDUS_BOTS_DIR", "LUDUS_COMPUTER_DIR", "LUDUS_CODIGO", "LUDUS_COMMIT", "LUDUS_REPO", "LUDUS_RAMA",
    "LUDUS_ACTUALIZAR_MIN", "LUDUS_ESPERA_MAX_MIN", "LUDUS_CHROMIUM", "LUDUS_TENANTS", "LUDUS_COMPUTER_MIN_MB",
    "LUDUS_PUBLIC_URL", "LUDUS_COMPUTER_PUBLIC_URL", "LUDUS_COMPUTER_URL", "LUDUS_URL", "LUDUS_SECRETS_FILE",
    "LUDUS_COMPUTER_TOKEN",  # en destino la estación va adentro y deriva el suyo
    "LUDUS_ADMIN_TOKEN",     # se pide aparte, al traer
}
MAX_ARCHIVO = 64 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024


class MudanzaError(RuntimeError):
    pass


def variables_a_llevar(env: dict | None = None) -> list[str]:
    """Los nombres (nunca los valores) de las variables de Ludus que este servidor tiene puestas."""
    env = os.environ if env is None else env
    return sorted(k for k, v in env.items()
                  if v and (k.startswith("LUDUS_") or k == "CRON_SECRET") and k not in DE_LA_MAQUINA)


def armar(store: Store, db_path: Path | str, destino: Path, version: str = "") -> dict:
    """Escribe el respaldo en `destino` (.tar.gz) y devuelve el manifiesto."""
    bots_dir = archivos.base_dir(db_path)
    with tempfile.TemporaryDirectory(prefix="ludus-respaldo-") as tmp:
        copia = Path(tmp) / "ludus.db"
        dst = sqlite3.connect(str(copia))
        try:
            store.conn.backup(dst)  # copia consistente aunque la base esté en uso
        finally:
            dst.close()
        n_personas = len(store.conn.execute("SELECT id FROM personas").fetchall())
        manifiesto = {
            "formato": 1,
            "creado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "version": version,
            "personajes": n_personas,
            "auditoria_ok": store.verify_audit(),
            "variables": variables_a_llevar(),
            "clave_boveda": bool(os.environ.get("LUDUS_CLAVE_BOVEDA")),
        }
        with tarfile.open(destino, "w:gz") as tar:
            tar.add(copia, arcname="ludus.db")
            if bots_dir.is_dir():
                for p in sorted(bots_dir.rglob("*")):
                    if p.is_symlink() or not (p.is_file() or p.is_dir()):
                        continue  # los enlaces no viajan (ni lo que apuntan)
                    rel = p.relative_to(bots_dir)
                    if any(part.startswith(".") for part in rel.parts):
                        continue
                    tar.add(p, arcname=str(Path("bots") / rel), recursive=False)
            data = json.dumps(manifiesto, ensure_ascii=False, indent=1).encode()
            info = tarfile.TarInfo("manifiesto.json")
            info.size, info.mtime = len(data), int(datetime.now().timestamp())
            tar.addfile(info, io.BytesIO(data))
    return manifiesto


def cerrar(store: Store, actor: str = "mudanza") -> str:
    """Deja este Ludus apagado tras la mudanza: kill switch y la marca con la fecha."""
    cuando = datetime.now(timezone.utc).isoformat(timespec="seconds")
    store.set_flag("kill_switch", "on")
    store.set_flag(FLAG, cuando)
    store.audit(actor, "mudanza", None, {"cerrado": cuando})
    return cuando


def _miembros_seguros(tar: tarfile.TarFile) -> list[tarfile.TarInfo]:
    out, total = [], 0
    for m in tar.getmembers():
        p = Path(m.name)
        if p.is_absolute() or ".." in p.parts or m.name.startswith(("/", "\\")):
            raise MudanzaError(f"ruta peligrosa en el respaldo: {m.name}")
        if not (m.isfile() or m.isdir()):
            raise MudanzaError(f"el respaldo trae algo que no es archivo ni carpeta: {m.name}")
        if not (m.name in ("ludus.db", "manifiesto.json", "bots") or p.parts[0] == "bots"):
            raise MudanzaError(f"el respaldo trae algo inesperado: {m.name}")
        if m.size > MAX_ARCHIVO:
            raise MudanzaError(f"archivo demasiado grande en el respaldo: {m.name}")
        total += m.size
        if total > MAX_TOTAL:
            raise MudanzaError("el respaldo es demasiado grande")
        out.append(m)
    return out


def instalar(tgz: Path, datos: Path) -> dict:
    """Pone el respaldo en la carpeta `datos` (ludus.db y bots/). Lo que hubiera antes queda guardado al lado."""
    datos.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz, "r:gz") as tar:
        miembros = _miembros_seguros(tar)
        nombres = {m.name for m in miembros}
        if "ludus.db" not in nombres or "manifiesto.json" not in nombres:
            raise MudanzaError("el respaldo no trae la base o el manifiesto")
        with tempfile.TemporaryDirectory(prefix="ludus-mudanza-", dir=datos) as tmp:
            tar.extractall(tmp, members=miembros, filter="data")
            nuevo = Path(tmp)
            manifiesto = json.loads((nuevo / "manifiesto.json").read_text(encoding="utf-8"))
            check = Store(nuevo / "ludus.db")
            ok = check.verify_audit()
            # El Computer de casa que el origen tenía registrado apunta allá: en destino arranca sin él.
            from .casa import FLAG_VISTO
            check.set_flag(FLAG_VISTO, "")
            check.conn.close()
            sello = datetime.now().strftime("%Y%m%d-%H%M%S")
            for nombre in ("ludus.db", "bots"):
                actual = datos / nombre
                if actual.exists():
                    actual.rename(datos / f"{nombre}.antes-{sello}")
            for extra in ("ludus.db-wal", "ludus.db-shm"):
                (datos / extra).unlink(missing_ok=True)
            shutil.move(str(nuevo / "ludus.db"), datos / "ludus.db")
            if (nuevo / "bots").is_dir():
                shutil.move(str(nuevo / "bots"), datos / "bots")
            else:
                (datos / "bots").mkdir(exist_ok=True)
    manifiesto["auditoria_ok_en_destino"] = ok
    return manifiesto

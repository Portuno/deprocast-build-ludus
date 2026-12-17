"""El espacio de trabajo de cada Bot: una carpeta suya con archivos de texto.

Ahí deja borradores largos, listas, investigaciones, planillas en CSV o notas de trabajo, y vos los
ves y bajás desde el panel. Es su mesa de trabajo, no su memoria: lo que tiene que recordar va a
su cuenta de Deprocast (`anotar`).

- Carpeta: LUDUS_BOTS_DIR/<id> (por defecto, `bots/` al lado de la base de Ludus). En Vercel vive
  en /tmp y se pierde al reiniciar; en el servidor (deploy/servidor) queda en el volumen.
- Nunca sale de su carpeta: sin rutas absolutas, sin «..», sin enlaces simbólicos.
- Solo texto UTF-8, con topes de tamaño por archivo, por Bot y de cantidad.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

MAX_ARCHIVO = 1_000_000  # bytes por archivo
MAX_TOTAL = 50_000_000  # bytes por Bot
MAX_ARCHIVOS = 500
MAX_LECTURA = 60_000  # caracteres que vuelven por lectura (el resto, por partes)
_NOMBRE = re.compile(r"^[\w .,()\[\]@+=-]+$", re.UNICODE)


class ArchivoError(ValueError):
    pass


def base_dir(db_path: Path | str) -> Path:
    env = os.environ.get("LUDUS_BOTS_DIR")
    return Path(env) if env else Path(db_path).resolve().parent / "bots"


class Espacio:
    """La carpeta de un Bot."""

    def __init__(self, root: Path | str, pid: str):
        if not re.fullmatch(r"[a-z0-9_]+", pid):
            raise ArchivoError("id de Bot inválido")
        self.root = Path(root) / pid

    # ---------- rutas ----------
    def _path(self, ruta: str, crear: bool = False) -> Path:
        r = str(ruta or "").strip().replace("\\", "/")
        p = PurePosixPath(r)
        if not r or r.startswith("/") or any(part in ("..", ".", "") for part in r.split("/")):
            raise ArchivoError("ruta inválida: va relativa a tu carpeta, sin «..» ni «/» al principio")
        if len(p.parts) > 6 or len(r) > 200:
            raise ArchivoError("ruta demasiado larga")
        if any(part.startswith(".") or not _NOMBRE.match(part) for part in p.parts):
            raise ArchivoError("nombre inválido: letras, números, espacios y . , - _ ( ) [ ] @ + =; sin empezar con punto")
        full = self.root.joinpath(*p.parts)
        if crear:
            self.root.mkdir(parents=True, exist_ok=True)
        # Ningún tramo puede ser un enlace (ni apuntar fuera de la carpeta).
        cur = self.root
        for part in p.parts:
            cur = cur / part
            if cur.is_symlink():
                raise ArchivoError("no se siguen enlaces")
        root = self.root.resolve() if self.root.exists() else self.root
        if self.root.exists() and not full.resolve().is_relative_to(root):
            raise ArchivoError("fuera de tu carpeta")
        return full

    def _rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix()

    # ---------- lectura ----------
    def listar(self, carpeta: str = "") -> list[dict]:
        if not self.root.exists():
            return []
        base = self._path(carpeta) if carpeta else self.root
        if not base.is_dir():
            raise ArchivoError("esa carpeta no existe")
        out = []
        for p in sorted(base.rglob("*")):
            if p.is_symlink() or not p.is_file():
                continue
            st = p.stat()
            out.append({"ruta": self._rel(p), "bytes": st.st_size,
                        "modificado": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds")})
        return out

    def uso(self) -> dict:
        xs = self.listar()
        return {"archivos": len(xs), "bytes": sum(x["bytes"] for x in xs), "max_bytes": MAX_TOTAL}

    def leer(self, ruta: str, desde: int = 0, cuanto: int = MAX_LECTURA) -> dict:
        p = self._path(ruta)
        if not p.is_file():
            raise ArchivoError(f"no existe «{ruta}»")
        try:
            text = p.read_text("utf-8")
        except UnicodeDecodeError:
            raise ArchivoError("no es texto UTF-8") from None
        desde = max(0, int(desde or 0))
        cuanto = max(1, min(int(cuanto or MAX_LECTURA), MAX_LECTURA))
        parte = text[desde:desde + cuanto]
        return {"ruta": self._rel(p), "contenido": parte, "desde": desde, "total": len(text),
                "sigue": desde + len(parte) < len(text)}

    # ---------- escritura ----------
    def escribir(self, ruta: str, contenido: str, agregar: bool = False) -> dict:
        contenido = str(contenido if contenido is not None else "")
        p = self._path(ruta, crear=True)
        if p.is_dir():
            raise ArchivoError("es una carpeta")
        nuevo = contenido.encode("utf-8")
        previo = p.stat().st_size if p.is_file() else 0
        tam = (previo if agregar else 0) + len(nuevo)
        if tam > MAX_ARCHIVO:
            raise ArchivoError(f"el archivo pasaría de {MAX_ARCHIVO // 1000} KB")
        u = self.uso()
        if not p.exists() and u["archivos"] >= MAX_ARCHIVOS:
            raise ArchivoError(f"ya hay {MAX_ARCHIVOS} archivos: borrá alguno")
        if u["bytes"] - previo + tam > MAX_TOTAL:
            raise ArchivoError("tu carpeta está llena: borrá algo antes")
        p.parent.mkdir(parents=True, exist_ok=True)
        if agregar and p.exists():
            with p.open("ab") as f:
                f.write(nuevo)
        else:
            tmp = p.with_name(p.name + ".tmp-ludus")
            tmp.write_bytes(nuevo)
            tmp.replace(p)
        return {"ruta": self._rel(p), "bytes": p.stat().st_size, "nuevo": previo == 0 and not agregar}

    def borrar(self, ruta: str) -> dict:
        p = self._path(ruta)
        if p.is_dir():
            if any(p.iterdir()):
                shutil.rmtree(p)
            else:
                p.rmdir()
        elif p.is_file():
            p.unlink()
        else:
            raise ArchivoError(f"no existe «{ruta}»")
        # Carpetas que quedaron vacías
        par = p.parent
        while par != self.root and par.exists() and not any(par.iterdir()):
            par.rmdir()
            par = par.parent
        return {"borrado": ruta}

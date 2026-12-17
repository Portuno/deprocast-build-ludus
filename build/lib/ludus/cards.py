"""Tarjetas de imagen para Instagram: la frase del borrador con el emblema del personaje.

Instagram no acepta publicaciones de solo texto. Si el encargo no trae imagen, Ludus
genera esta tarjeta (JPEG 1080×1350, formato 4:5) y la sirve en /media/<borrador>.jpg
para que Meta la descargue al publicar.
"""
from __future__ import annotations

import io
import re

from PIL import Image, ImageDraw, ImageFont

from . import fonts
from .models import Persona

W, H = 1080, 1350
BG = (15, 15, 19)
INK = (236, 230, 216)
MUTED = (154, 150, 139)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return (201, 162, 39)


def _font(size: int, italic: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(io.BytesIO(fonts.ITALIC if italic else fonts.REGULAR), size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        words, cur = para.split(), ""
        for w in words:
            test = f"{cur} {w}".strip()
            if draw.textlength(test, font=font) <= width:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def excerpt(text: str, limit: int = 260) -> str:
    """La parte del pie que va en la imagen: el primer párrafo, recortado con elegancia."""
    first = re.split(r"\n\s*\n", text.strip())[0]
    first = re.sub(r"#\w+", "", first).strip()
    if len(first) <= limit:
        return first
    cut = first[:limit]
    stop = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[: stop + 1] if stop > limit * 0.5 else cut.rsplit(" ", 1)[0] + "…"


def render(persona: Persona, text: str) -> bytes:
    acc = _rgb(persona.appearance.color)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # halo del color del personaje, arriba a la izquierda
    glow = Image.new("RGB", (W, H), BG)
    gd = ImageDraw.Draw(glow)
    for r in range(900, 0, -30):
        a = 1 - r / 900
        c = tuple(int(BG[i] + (acc[i] - BG[i]) * a * 0.22) for i in range(3))
        gd.ellipse((-r // 2, -r // 2, r, r), fill=c)
    img.paste(glow)
    d = ImageDraw.Draw(img)

    # emblema
    glyph = persona.appearance.glyph or "".join(w[0] for w in persona.name.split()[:2])
    d.ellipse((90, 100, 230, 240), outline=acc, width=4)
    gf = _font(70)
    gw = d.textlength(glyph, font=gf)
    d.text((160 - gw / 2, 170), glyph, font=gf, fill=acc, anchor="lm")

    # frase
    body = excerpt(text)
    size = 58 if len(body) < 120 else 48 if len(body) < 200 else 41
    f = _font(size)
    lines = _wrap(d, f"«{body}»", f, W - 180)
    line_h = int(size * 1.45)
    y = max(330, (H - len(lines) * line_h) // 2 - 40)
    for ln in lines:
        d.text((90, y), ln, font=f, fill=INK)
        y += line_h

    # firma y divulgación
    d.line((90, H - 250, 250, H - 250), fill=acc, width=4)
    d.text((90, H - 222), persona.name, font=_font(42), fill=INK)
    if persona.epithet:
        d.text((90, H - 162), persona.epithet, font=_font(32, italic=True), fill=acc)
    d.text((90, H - 90), "Personaje de ficción · creado con IA", font=_font(24), fill=MUTED)

    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()

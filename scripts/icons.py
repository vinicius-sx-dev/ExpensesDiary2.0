"""Draws the app icons from code: python scripts/icons.py caderneta|caderno|moeda|letras

Writes every size the stores and the phones ask for into mobile/assets/icon.
"""
import sys
from pathlib import Path

import cairosvg
from PIL import Image, ImageChops

FONT = Path(__file__).parents[1] / "mobile/assets/fonts/Gabarito-Bold.ttf"
OUT = Path(__file__).parents[1] / "mobile/assets/icon"
GREEN, DEEP, NIGHT, PAPER, LIME, PINK, ORANGE = "#236746", "#184A32", "#12291D", "#F6F7F0", "#DDEDD4", "#F6A9D0", "#F7AE64"


def letters(text, size, x, y, fill):
    """Outlines, so that the drawing never depends on an installed font."""
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.ttLib import TTFont

    font = TTFont(FONT)
    glyphs, cmap, scale = font.getGlyphSet(), font.getBestCmap(), size / font["head"].unitsPerEm
    out = ""
    for char in text:
        pen = SVGPathPen(glyphs)
        glyph = glyphs[cmap[ord(char)]]
        glyph.draw(pen)
        out += f'<path fill="{fill}" transform="translate({x} {y}) scale({scale} {-scale})" d="{pen.getCommands()}"/>'
        x += glyph.width * scale
    return out


def notebook(mono):
    """A diary seen from the front, with a bookmark that grows like a leaf."""
    page, spine, mark, line = ("#fff", "#000", "#000", "#000") if mono else (PAPER, LIME, PINK, GREEN)
    return f'''<rect x="212" y="152" width="600" height="720" rx="84" fill="{page}"/>
<path d="M296 152h44v720h-44a84 84 0 0 1-84-84V236a84 84 0 0 1 84-84z" fill="{spine}"/>
<path d="M560 152h148v300l-74-62-74 62z" fill="{mark}"/>
<g stroke="{line}" stroke-width="44" stroke-linecap="round"><path d="M430 580h268M430 700h168"/></g>'''


def fused(mono):
    """The chosen icon: the notebook in one colour with the coin that sprouts."""
    page, cut, disc = ("#fff", "#000", "#fff") if mono else (PAPER, NIGHT, ORANGE)
    return f'''<g transform="translate(-54 -36)"><rect x="196" y="140" width="600" height="720" rx="84" fill="{page}"/>
<path d="M288 130h40v740h-40z" fill="{cut}"/>
<path d="M530 130h144v294l-72-60-72 60z" fill="{cut}"/>
<circle cx="700" cy="720" r="236" fill="{cut}"/><circle cx="700" cy="720" r="196" fill="{disc}"/>
<g transform="translate(413 435) scale(.56)" fill="{cut}">
<path d="M512 740V524" stroke="{cut}" stroke-width="56" stroke-linecap="round"/>
<path d="M512 510c0-136 88-220 226-220 0 136-88 220-226 220z"/>
<path d="M512 610c0-110-70-178-186-178 0 110 70 178 186 178z"/></g></g>'''


def coin(mono):
    """A coin that sprouts."""
    disc, ring, leaf, other = ("#fff", "#000", "#000", "#000") if mono else (ORANGE, "#FCE7D2", DEEP, GREEN)
    return f'''<circle cx="512" cy="512" r="372" fill="{disc}"/>
<circle cx="512" cy="512" r="300" fill="none" stroke="{ring}" stroke-width="28"/>
<path d="M512 716V486" stroke="{leaf}" stroke-width="48" stroke-linecap="round" fill="none"/>
<path d="M512 500c0-122 78-196 202-196 0 122-78 196-202 196z" fill="{leaf}"/>
<path d="M512 590c0-98-62-158-164-158 0 98 62 158 164 158z" fill="{other}"/>'''


def initials(mono):
    """The two initials with the bookmark as an accent."""
    ink, mark = ("#fff", "#fff") if mono else (PAPER, PINK)
    return letters("ED", 620, 132, 790, ink) + f'<path d="M700 168h120v196l-60-48-60 48z" fill="{mark}" transform="translate(-36 -10)"/>'


DRAWINGS = {"caderneta": (fused, NIGHT), "caderno": (notebook, GREEN), "moeda": (coin, LIME), "letras": (initials, GREEN)}


def svg(drawing, background, scale=1.0, mono=False):
    shift = 512 * (1 - scale)
    content = f'<g transform="translate({shift} {shift}) scale({scale})">{drawing(mono)}</g>'
    back = f'<rect width="1024" height="1024" fill="{background}"/>' if background else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">{back}{content}</svg>'


def save(name, text, size, folder=OUT):
    folder.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(bytestring=text.encode(), write_to=str(folder / name), output_width=size, output_height=size)


def save_mono(name, text, size, folder):
    """White over transparent: black becomes a hole, as Android asks for tinted icons."""
    save(name, text, size, folder)
    red, _, _, alpha = Image.open(folder / name).convert("RGBA").split()
    hole = ImageChops.multiply(red, alpha)
    white = Image.new("L", hole.size, 255)
    Image.merge("RGBA", (white, white, white, hole)).save(folder / name)


def run(choice, folder=OUT):
    drawing, background = DRAWINGS[choice]
    save("icon.png", svg(drawing, background), 1024, folder)
    # Android cuts the borders: only the centre 61% is always visible.
    save("adaptive.png", svg(drawing, None, 0.62), 1024, folder)
    save_mono("monochrome.png", svg(drawing, None, 0.62, mono=True), 1024, folder)
    save_mono("notification.png", svg(drawing, None, 0.95, mono=True), 96, folder)
    # The splash has a light and a dark background: a closed tile works on both.
    tile = svg(drawing, None, 0.86).replace("<g ", f'<rect width="1024" height="1024" rx="230" fill="{background}"/><g ', 1)
    save("splash.png", tile, 512, folder)
    save("brand.png", svg(drawing, background), 120, folder)
    save("favicon.png", svg(drawing, background), 64, folder)
    print(choice, "->", folder)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "caderneta", Path(sys.argv[2]) if len(sys.argv) > 2 else OUT)

"""Font (TTF/OTF) and SVG export."""
from __future__ import annotations

import math
import re
import unicodedata

from fontTools.agl import UV2AGL
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from .geometry import advance, geometry_to_outline, glyph_geometry
from .model import Font, Glyph, Wordmark


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------
def glyph_name(ch: str) -> str:
    cp = ord(ch)
    if cp == 0x20:
        return "space"
    name = UV2AGL.get(cp)
    if name:
        return name
    return f"uni{cp:04X}" if cp <= 0xFFFF else f"u{cp:05X}"


def family_name(font: Font) -> str:
    name = re.sub(r"[^A-Za-z0-9 \-]", "", font.name).strip() or "FreeGlyph"
    return name[:1].upper() + name[1:]


def ps_name(font: Font) -> str:
    return re.sub(r"[^A-Za-z0-9\-]", "", family_name(font)) + "-Regular"


# --------------------------------------------------------------------------
# Font export
# --------------------------------------------------------------------------
def _clean_int_contour(pts):
    out = []
    for x, y in pts:
        p = (int(round(x)), int(round(y)))
        if not out or out[-1] != p:
            out.append(p)
    while len(out) > 1 and out[0] == out[-1]:
        out.pop()
    # drop consecutive collinear points created by rounding
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
            if cross == 0 and dot >= 0:
                out.pop(i)
                changed = True
                break
    return out if len(out) >= 3 else None


def _contour_area(pts):
    return 0.5 * sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))


def build_font(font: Font, path: str, fmt: str = "ttf") -> None:
    """Write the font as TrueType ("ttf") or CFF OpenType ("otf")."""
    truetype = fmt == "ttf"
    chars = [c for c in font.order if c in font.glyphs and len(c) == 1]
    upm = int(round(font.ascent() + font.descent()))
    upm = max(256, min(16384, upm))
    order = [".notdef"]
    cmap: dict[int, str] = {}
    names: dict[str, str] = {}
    for ch in chars:
        gname = glyph_name(ch)
        if gname in names.values():
            continue
        names[ch] = gname
        order.append(gname)
        cmap[ord(ch)] = gname
    if " " not in names:
        order.append("space")
        cmap[0x20] = "space"
    # unicase: map the other case onto an existing glyph when it isn't drawn
    for ch, gname in list(names.items()):
        for other in {ch.upper(), ch.lower()}:
            if len(other) == 1 and other != ch and ord(other) not in cmap:
                cmap[ord(other)] = gname

    metrics: dict[str, tuple[int, int]] = {}
    outlines: dict[str, list] = {}
    for ch, gname in names.items():
        g = font.glyphs[ch]
        geom = glyph_geometry(font, g)
        outline = geometry_to_outline(geom, truetype=True)
        contours = []
        for c in outline.contours:
            cc = _clean_int_contour(c)
            if cc and abs(_contour_area(cc)) >= 1:
                contours.append(cc)
        outlines[gname] = contours
        adv = int(round(advance(font, g)))
        lsb = min((x for c in contours for x, _ in c), default=0)
        metrics[gname] = (max(0, adv), lsb)

    space_w = int(round(font.col_width(True) + font.params.tracking))
    if "space" not in metrics:
        metrics["space"] = (space_w, 0)
        outlines["space"] = []

    # .notdef: a hollow box
    asc = int(round(font.ascent()))
    nd_w = int(round(upm * 0.5))
    m = max(10, upm // 20)
    outer = [(m, 0), (m, asc), (nd_w - m, asc), (nd_w - m, 0)]                 # CW
    inner = [(2 * m, m), (nd_w - 2 * m, m), (nd_w - 2 * m, asc - m), (2 * m, asc - m)]  # CCW
    outlines[".notdef"] = [outer, inner]
    metrics[".notdef"] = (nd_w, m)

    fb = FontBuilder(upm, isTTF=truetype)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)

    if truetype:
        glyf = {}
        for gname in order:
            pen = TTGlyphPen(None)
            for c in outlines.get(gname, []):
                pen.moveTo(c[0])
                for p in c[1:]:
                    pen.lineTo(p)
                pen.closePath()
            glyf[gname] = pen.glyph()
        fb.setupGlyf(glyf)
    else:
        charstrings = {}
        for gname in order:
            pen = T2CharStringPen(metrics[gname][0], None)
            for c in outlines.get(gname, []):
                c = list(reversed(c))        # CFF wants outer contours counter-clockwise
                pen.moveTo(c[0])
                for p in c[1:]:
                    pen.lineTo(p)
                pen.closePath()
            charstrings[gname] = pen.getCharString()
        fb.setupCFF(ps_name(font), {"FullName": family_name(font)}, charstrings, {})

    fb.setupHorizontalMetrics(metrics)
    all_pts = [p for cs in outlines.values() for c in cs for p in c]
    ymax = max([asc] + [y for _, y in all_pts])
    ymin = min([-int(round(font.descent()))] + [y for _, y in all_pts])
    desc = int(round(font.descent()))
    gap = int(round(upm * 0.2))
    fb.setupHorizontalHeader(ascent=ymax, descent=ymin, lineGap=gap)
    fam = family_name(font)
    fb.setupNameTable({
        "familyName": fam,
        "styleName": "Regular",
        "uniqueFontIdentifier": f"FreeGlyph:{ps_name(font)}",
        "fullName": f"{fam} Regular",
        "psName": ps_name(font),
        "version": "Version 1.000",
        "manufacturer": "Made with FreeGlyph",
        "description": "Grid font made with FreeGlyph",
    })
    xh = int(round(font.x_height()))
    fb.setupOS2(
        sTypoAscender=asc, sTypoDescender=-desc, sTypoLineGap=gap,
        usWinAscent=max(0, ymax), usWinDescent=max(0, -ymin),
        sxHeight=xh, sCapHeight=asc, achVendID="FRGL",
        version=4, fsType=0, usWeightClass=400,
        fsSelection=0x40 | 0x80,   # REGULAR | USE_TYPO_METRICS
    )
    italic_angle = -float(font.params.slant_v)
    fb.setupPost(italicAngle=italic_angle, underlinePosition=-desc // 2, underlineThickness=max(1, int(font.params.cell_h // 2)))
    fb.save(path)


# --------------------------------------------------------------------------
# SVG
# --------------------------------------------------------------------------
def layout_text(font: Font, text: str, wordmark: Wordmark | None = None):
    """Yield (glyph, x_offset, index) for each drawable character."""
    x = 0.0
    items = []
    for i, ch in enumerate(text):
        g = None
        if wordmark is not None and i in wordmark.overrides:
            g = wordmark.overrides[i]
        if g is None:
            g = font.lookup(ch)
        if wordmark is not None and i > 0:
            x += wordmark.tracking + wordmark.kerns.get(i, 0.0)
        if g is None:
            x += font.col_width(True) + font.params.tracking
            continue
        items.append((g, x, i))
        x += advance(font, g)
    return items, x


def _fmt(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def contours_to_svg_path(contours, dx=0.0, dy=0.0, flip_y=True) -> str:
    parts = []
    for c in contours:
        pts = [(x + dx, (-y if flip_y else y) + dy) for x, y in c]
        parts.append("M" + " L".join(f"{_fmt(x)} {_fmt(y)}" for x, y in pts) + " Z")
    return " ".join(parts)


def text_svg(font: Font, text: str, wordmark: Wordmark | None = None, color: str = "#111111",
             background: str | None = None, pad: float = 60.0) -> str:
    items, _ = layout_text(font, text, wordmark)
    allc = []
    for g, x, _ in items:
        outline = geometry_to_outline(glyph_geometry(font, g))
        allc.extend([[(px + x, py) for px, py in c] for c in outline.contours])
    if allc:
        xs = [p[0] for c in allc for p in c]
        ys = [p[1] for c in allc for p in c]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    else:
        minx, maxx, miny, maxy = 0, 100, 0, 100
    w, h = maxx - minx + 2 * pad, maxy - miny + 2 * pad
    d = contours_to_svg_path(allc, dx=-minx + pad, dy=maxy + pad)
    bg = f'<rect width="100%" height="100%" fill="{background}"/>' if background else ""
    title = (wordmark.name if wordmark else text) or "glyph"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_fmt(w)} {_fmt(h)}" '
            f'width="{_fmt(w)}" height="{_fmt(h)}"><title>{_xml(title)}</title>{bg}'
            f'<path fill="{color}" fill-rule="evenodd" d="{d}"/></svg>')


def _xml(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def safe_filename(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = re.sub(r"[^A-Za-z0-9_\-]+", "_", s).strip("_")
    return s or "untitled"

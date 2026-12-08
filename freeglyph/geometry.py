"""Turns grid glyphs into clean outlines.

Pipeline per glyph:  cells -> polygons -> union -> split gaps -> chamfer ->
corner rounding -> slant.  Everything is in font units with the baseline at
y = 0 and y pointing up.  The result is a list of contours (lists of (x, y)
points) with TrueType orientation: outer contours clockwise, holes
counter-clockwise.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely.validation import make_valid

from .model import Font, Glyph

ARC_STEP = math.radians(4.0)      # resolution of every curve
MIN_TURN = math.radians(14.0)     # smaller direction changes are treated as smooth


# --------------------------------------------------------------------------
# Grid layout
# --------------------------------------------------------------------------
def col_edges(font: Font, glyph: Glyph) -> list[float]:
    xs = [0.0]
    for counter in glyph.cols:
        xs.append(xs[-1] + font.col_width(counter))
    return xs


def glyph_width(font: Font, glyph: Glyph) -> float:
    return col_edges(font, glyph)[-1]


def advance(font: Font, glyph: Glyph) -> float:
    return glyph_width(font, glyph) + font.params.tracking + glyph.tracking


def cell_rect(font: Font, glyph: Glyph, col: int, row: int, xs: list[float] | None = None):
    xs = xs or col_edges(font, glyph)
    y0, y1 = font.row_span(row)
    return xs[col], y0, xs[col + 1], y1


# --------------------------------------------------------------------------
# Cell shapes
# --------------------------------------------------------------------------
def _quarter_ellipse(cx, cy, rx, ry, a0, a1):
    n = max(4, int(abs(a1 - a0) / ARC_STEP))
    # cos/sin are rounded so the arc ends land exactly on the cell corners; a 1e-16
    # miss leaves a hairline crack that outline/weight effects would open up
    return [(cx + rx * round(math.cos(a0 + (a1 - a0) * i / n), 12),
             cy + ry * round(math.sin(a0 + (a1 - a0) * i / n), 12)) for i in range(n + 1)]


# corner name -> (x, y) selector in a (x0, y0, x1, y1) rect, y up
def _corner(rect, name):
    x0, y0, x1, y1 = rect
    return {"tl": (x0, y1), "tr": (x1, y1), "bl": (x0, y0), "br": (x1, y0)}[name]


_OPPOSITE = {"tl": "br", "tr": "bl", "bl": "tr", "br": "tl"}
# angle (radians) pointing from a corner into the cell, used to sweep arcs
_ANGLE_TO = {"tl": math.pi * 0.75, "tr": math.pi * 0.25, "bl": math.pi * 1.25, "br": math.pi * 1.75}


def shape_polygon(shape: str, rect) -> Polygon | None:
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return None
    if shape == "full":
        return box(x0, y0, x1, y1)
    kind, where = shape.split("_")
    if kind == "half":
        return {
            "t": box(x0, y0 + h / 2, x1, y1), "b": box(x0, y0, x1, y0 + h / 2),
            "l": box(x0, y0, x0 + w / 2, y1), "r": box(x0 + w / 2, y0, x1, y1),
        }[where]
    corners = {"tl": (x0, y1), "tr": (x1, y1), "bl": (x0, y0), "br": (x1, y0)}
    if kind == "tri":
        # right angle at the named corner
        cx, cy = corners[where]
        ox = x1 if cx == x0 else x0
        oy = y1 if cy == y0 else y0
        return Polygon([(cx, cy), (ox, cy), (cx, oy)])
    if kind == "round":
        # quarter ellipse centred on the opposite corner, bulging towards `where`
        cx, cy = corners[_OPPOSITE[where]]
        sx = 1 if corners[where][0] > cx else -1
        sy = 1 if corners[where][1] > cy else -1
        a0 = 0.0 if sx > 0 else math.pi
        a1 = math.pi / 2 if sy > 0 else -math.pi / 2
        if sx < 0:
            a1 = math.pi / 2 if sy > 0 else 3 * math.pi / 2
        pts = _quarter_ellipse(cx, cy, w, h, a0, a1)
        return Polygon([(cx, cy)] + pts)
    if kind == "inner":
        # the cell minus a quarter ellipse centred on the named corner
        cx, cy = corners[where]
        far = corners[_OPPOSITE[where]]
        sx = 1 if far[0] > cx else -1
        sy = 1 if far[1] > cy else -1
        a0 = 0.0 if sx > 0 else math.pi
        a1 = math.pi / 2 if sy > 0 else -math.pi / 2
        if sx < 0:
            a1 = math.pi / 2 if sy > 0 else 3 * math.pi / 2
        arc = _quarter_ellipse(cx, cy, w, h, a0, a1)     # from (cx+sx*w, cy) to (cx, cy+sy*h)
        pts = arc + [far]
        return Polygon(pts)
    return None


# --------------------------------------------------------------------------
# Corner treatment
# --------------------------------------------------------------------------
def _ring_clean(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop closing duplicate, coincident and collinear points."""
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    out: list[tuple[float, float]] = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append(p)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= 1e-6:
        out.pop()
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            la, lb = math.dist(a, b), math.dist(b, c)
            if la * lb == 0 or abs(cross) / (la * lb) < 1e-9:
                # collinear only if it does not reverse direction
                dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
                if dot >= 0:
                    out.pop(i)
                    changed = True
                    break
    return out


def _turn(a, b, c):
    """Signed turn angle at b (positive = left/convex for CCW rings)."""
    ux, uy = b[0] - a[0], b[1] - a[1]
    vx, vy = c[0] - b[0], c[1] - b[1]
    return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)


def _unit(a, b):
    d = math.dist(a, b)
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d else (0.0, 0.0)


def _chamfer_ring(pts, cw: float, ch: float, ci: float = 0.0):
    if cw <= 0 and ch <= 0 and ci <= 0:
        return pts
    n = len(pts)
    if n < 3:
        return pts
    out = []
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        t = _turn(a, b, c)
        if abs(t) <= MIN_TURN or (t < 0 and ci <= 0):
            out.append(b)
            continue
        ui, uo = _unit(a, b), _unit(b, c)
        if t > 0:                  # convex corner
            din = cw if abs(ui[0]) >= abs(ui[1]) else ch
            dout = cw if abs(uo[0]) >= abs(uo[1]) else ch
        else:                      # concave corner
            din = dout = ci
        din = min(din, 0.5 * math.dist(a, b))
        dout = min(dout, 0.5 * math.dist(b, c))
        if din <= 1e-6 or dout <= 1e-6:
            out.append(b)
            continue
        out.append((b[0] - ui[0] * din, b[1] - ui[1] * din))
        out.append((b[0] + uo[0] * dout, b[1] + uo[1] * dout))
    return out


def _round_ring(pts, r_outer: float, r_inner: float):
    if r_outer <= 0 and r_inner <= 0:
        return pts
    n = len(pts)
    if n < 3:
        return pts
    out = []
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        t = _turn(a, b, c)
        convex = t > 0
        r = r_outer if convex else r_inner
        if abs(t) <= MIN_TURN or r <= 0 or abs(t) >= math.pi - 1e-3:
            out.append(b)
            continue
        half = abs(t) / 2.0
        tan_half = math.tan(half)
        lim = 0.5 * min(math.dist(a, b), math.dist(b, c))
        d = min(r * tan_half, lim)
        if d <= 1e-6:
            out.append(b)
            continue
        rr = d / tan_half
        ui, uo = _unit(a, b), _unit(b, c)
        p0 = (b[0] - ui[0] * d, b[1] - ui[1] * d)
        # centre lies on the inner side of the turn
        nx, ny = (-ui[1], ui[0]) if convex else (ui[1], -ui[0])
        cx, cy = p0[0] + nx * rr, p0[1] + ny * rr
        a0 = math.atan2(p0[1] - cy, p0[0] - cx)
        sweep = t  # signed
        steps = max(2, int(math.ceil(abs(sweep) / ARC_STEP)))
        for k in range(steps + 1):
            ang = a0 + sweep * k / steps
            out.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    return out


def _treat_polygon(poly: Polygon, p) -> Polygon:
    cw = p.cell_w * p.chamfer_w / 100.0
    ch = p.cell_h * p.chamfer_h / 100.0
    unit = min(p.cell_w, p.cell_h)
    ro = unit * p.round_outer / 100.0
    ri = unit * p.round_inner / 100.0
    ci = unit * p.chamfer_in / 100.0
    poly = orient(poly, sign=1.0)   # exterior CCW, holes CW -> filled side is always on the left

    def treat(coords):
        ring = _ring_clean(list(coords))
        if len(ring) < 3:
            return None
        ring = _chamfer_ring(ring, cw, ch, ci)
        ring = _round_ring(ring, ro, ri)
        return ring

    ext = treat(poly.exterior.coords)
    if ext is None:
        return Polygon()
    holes = [h for h in (treat(i.coords) for i in poly.interiors) if h is not None and len(h) >= 3]
    out = Polygon(ext, holes)
    if not out.is_valid:
        out = make_valid(out)
    return out


# --------------------------------------------------------------------------
# Glyph outline
# --------------------------------------------------------------------------
def _polys(geom):
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    if hasattr(geom, "geoms"):
        out = []
        for g in geom.geoms:
            out.extend(_polys(g))
        return out
    return []


def glyph_geometry(font: Font, glyph: Glyph, slant: bool = True):
    """Shapely geometry of the finished glyph (origin at the glyph's left/baseline)."""
    p = font.params
    xs = col_edges(font, glyph)
    ncols = len(glyph.cols)
    valid_rows = set(font.row_keys())
    parts = []
    corner_mode = int(round(p.corner))
    half_gap = max(0.0, p.cell_gap) / 2.0
    cells = glyph.cells
    for (c, r), shape in cells.items():
        if 0 <= c < ncols and r in valid_rows:
            if corner_mode and shape == "full":
                shape = _corner_shape(cells, c, r, corner_mode)
            poly = shape_polygon(shape, cell_rect(font, glyph, c, r, xs))
            if poly is not None and half_gap > 0:
                poly = poly.buffer(-half_gap, join_style=2, mitre_limit=3.0)
            if poly is not None and not poly.is_empty:
                parts.append(poly)
    if not parts:
        return Polygon()
    geom = unary_union(parts)

    # split gaps
    if glyph.cuts and p.split_gap > 0:
        g = p.split_gap / 2.0
        cutters = []
        for kind, c, r in glyph.cuts:
            if r not in valid_rows:
                continue
            y0, y1 = font.row_span(r)
            if kind == "v" and 0 < c < ncols:
                cutters.append(box(xs[c] - g, y0 - 0.01, xs[c] + g, y1 + 0.01))
            elif kind == "h" and 0 <= c < ncols:
                cutters.append(box(xs[c] - 0.01, y0 - g, xs[c + 1] + 0.01, y0 + g))
        if cutters:
            geom = geom.difference(unary_union(cutters))

    geom = geom.simplify(0.01, preserve_topology=True)
    treated = [_treat_polygon(poly, p) for poly in _polys(geom)]
    treated = [t for t in treated if not t.is_empty]
    if not treated:
        return Polygon()
    geom = unary_union(treated)
    geom = _apply_effects(font, geom)

    if slant and (p.slant_v or p.slant_h):
        sx = math.tan(math.radians(p.slant_v))
        sy = math.tan(math.radians(p.slant_h))
        geom = affinity.affine_transform(geom, [1, sx, sy, 1, 0, 0])
    return geom


_CORNER_ROUND = {"tl": "round_tl", "tr": "round_tr", "bl": "round_bl", "br": "round_br"}
_CORNER_CUT = {"tl": "tri_br", "tr": "tri_bl", "bl": "tri_tr", "br": "tri_tl"}


def _corner_shape(cells, c: int, r: int, mode: int) -> str:
    """Corner-cell mode: a full cell that is the outer corner of a stroke bend is
    drawn as a rounded (1) or cut (2) cell.  Stroke ends and inner cells stay full."""
    left, right = (c - 1, r) in cells, (c + 1, r) in cells
    up, down = (c, r + 1) in cells, (c, r - 1) in cells
    cands = []
    if not left and not up and right and down:
        cands.append("tl")
    if not right and not up and left and down:
        cands.append("tr")
    if not left and not down and right and up:
        cands.append("bl")
    if not right and not down and left and up:
        cands.append("br")
    if len(cands) != 1:
        return "full"
    return (_CORNER_ROUND if mode == 1 else _CORNER_CUT)[cands[0]]


def _apply_effects(font: Font, geom):
    """Weight, outline, inline, stripes and shadow, applied to the finished shape."""
    p = font.params
    if geom.is_empty:
        return geom
    rounded = p.round_outer > 0 or p.round_inner > 0
    join = 1 if rounded else 2
    if p.weight:
        geom = geom.buffer(p.weight, join_style=join, mitre_limit=2.5, quad_segs=8)
        if geom.is_empty:
            return geom
    if p.outline > 0:
        inner = geom.buffer(-p.outline, join_style=join, mitre_limit=2.5, quad_segs=8)
        if not inner.is_empty:
            geom = geom.difference(inner)
    if p.inline > 0:
        stroke = min(p.cell_w, p.cell_h) + 2 * p.weight
        inset = max(1.0, (stroke - p.inline) / 2.0)
        a = geom.buffer(-inset, join_style=join, mitre_limit=2.5, quad_segs=8)
        if not a.is_empty:
            b = a.buffer(-p.inline, join_style=join, mitre_limit=2.5, quad_segs=8)
            geom = geom.difference(a.difference(b) if not b.is_empty else a)
    n = int(round(p.stripes))
    if n > 0 and p.stripe_gap > 0 and p.stripe_reach > 0:
        bottom = -font.descent() if font.rows_below else 0.0
        bottom = min(bottom, geom.bounds[1])
        top = max(font.ascent(), geom.bounds[3])
        span = (top - bottom) * min(100.0, p.stripe_reach) / 100.0
        period = span / n
        cut = period * min(95.0, p.stripe_gap) / 100.0
        x0, _, x1, _ = geom.bounds
        bars = [box(x0 - 1, bottom + i * period + (period - cut) / 2, x1 + 1,
                    bottom + i * period + (period + cut) / 2) for i in range(n)]
        geom = geom.difference(unary_union(bars))
    if (p.shadow_x or p.shadow_y) and not geom.is_empty:
        shadow = affinity.translate(geom, p.shadow_x, p.shadow_y)
        keep_out = geom.buffer(p.shadow_gap, join_style=join, mitre_limit=2.5, quad_segs=8) if p.shadow_gap > 0 else geom
        shadow = shadow.difference(keep_out)
        geom = unary_union([geom, shadow])
    if not geom.is_valid:
        geom = make_valid(geom)
    return geom


def slant_matrix(font: Font):
    p = font.params
    return math.tan(math.radians(p.slant_v)), math.tan(math.radians(p.slant_h))


@dataclass
class Outline:
    contours: list[list[tuple[float, float]]]   # TrueType orientation (outer CW)
    bounds: tuple[float, float, float, float] | None


def geometry_to_outline(geom, truetype: bool = True) -> Outline:
    contours = []
    for poly in _polys(geom):
        if poly.area <= 1e-6:
            continue
        poly = orient(poly, sign=-1.0 if truetype else 1.0)
        for ring in [poly.exterior, *poly.interiors]:
            pts = _ring_clean(list(ring.coords))
            if len(pts) >= 3:
                contours.append(pts)
    bounds = None if geom.is_empty else geom.bounds
    return Outline(contours, bounds)


class OutlineCache:
    """Memoises glyph outlines keyed on the glyph and the font-wide parameters."""

    def __init__(self):
        self._cache: dict[str, Outline] = {}

    def font_key(self, font: Font) -> str:
        return json.dumps([font.params.to_json(), font.rows_above, font.rows_below], sort_keys=True)

    def get(self, font: Font, glyph: Glyph, fkey: str | None = None) -> Outline:
        key = (fkey or self.font_key(font)) + json.dumps(glyph.to_json(), sort_keys=True)
        out = self._cache.get(key)
        if out is None:
            out = geometry_to_outline(glyph_geometry(font, glyph))
            if len(self._cache) > 4000:
                self._cache.clear()
            self._cache[key] = out
        return out

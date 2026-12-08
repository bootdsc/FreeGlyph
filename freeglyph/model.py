"""Data model for FreeGlyph: a font is a set of glyphs drawn on a shared row grid.

Coordinates
-----------
Rows are font-wide.  ``rows_above[0]`` is the row that sits on the baseline,
``rows_above[1]`` the one above it, and so on.  ``rows_below[0]`` is the row
directly under the baseline.  A cell's row *key* is ``k >= 0`` for rows above
the baseline and ``k < 0`` for rows below (``-1`` is the first row under it).

Columns belong to each glyph.  Every row and column is either a *stroke*
track (sized by the cell width/height) or a *counter* track (sized by the
counter percentage), which is how one parameter can make a whole font bolder,
lighter, wider or narrower.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field

SHAPES = [
    "full",
    "tri_tl", "tri_tr", "tri_bl", "tri_br",
    "round_tl", "round_tr", "round_bl", "round_br",
    "inner_tl", "inner_tr", "inner_bl", "inner_br",
    "half_t", "half_b", "half_l", "half_r",
]

SHAPE_LABELS = {
    "full": "Full block",
    "tri_tl": "Triangle, top-left", "tri_tr": "Triangle, top-right",
    "tri_bl": "Triangle, bottom-left", "tri_br": "Triangle, bottom-right",
    "round_tl": "Rounded corner, top-left", "round_tr": "Rounded corner, top-right",
    "round_bl": "Rounded corner, bottom-left", "round_br": "Rounded corner, bottom-right",
    "inner_tl": "Inner curve, top-left", "inner_tr": "Inner curve, top-right",
    "inner_bl": "Inner curve, bottom-left", "inner_br": "Inner curve, bottom-right",
    "half_t": "Top half", "half_b": "Bottom half",
    "half_l": "Left half", "half_r": "Right half",
}

_FLIP_H = {"l": "r", "r": "l", "tl": "tr", "tr": "tl", "bl": "br", "br": "bl"}
_FLIP_V = {"t": "b", "b": "t", "tl": "bl", "bl": "tl", "tr": "br", "br": "tr"}


def flip_shape(shape: str, horizontal: bool) -> str:
    if "_" not in shape:
        return shape
    kind, corner = shape.split("_")
    table = _FLIP_H if horizontal else _FLIP_V
    return f"{kind}_{table.get(corner, corner)}"


@dataclass
class Glyph:
    char: str
    cols: list[bool] = field(default_factory=lambda: [False, True, False])  # True = counter column
    cells: dict[tuple[int, int], str] = field(default_factory=dict)        # (col, rowkey) -> shape
    cuts: set[tuple] = field(default_factory=set)                          # ("v", col, row) / ("h", col, row)
    tracking: float = 0.0                                                  # extra spacing in units

    def clone(self) -> "Glyph":
        return Glyph(self.char, list(self.cols), dict(self.cells), set(self.cuts), self.tracking)

    def to_json(self) -> dict:
        return {
            "char": self.char,
            "cols": [1 if c else 0 for c in self.cols],
            "cells": [[c, r, s] for (c, r), s in sorted(self.cells.items())],
            "cuts": [list(c) for c in sorted(self.cuts)],
            "tracking": self.tracking,
        }

    @staticmethod
    def from_json(d: dict) -> "Glyph":
        return Glyph(
            d["char"],
            [bool(c) for c in d.get("cols", [0])],
            {(int(c), int(r)): s for c, r, s in d.get("cells", []) if s in SHAPES},
            {tuple(c) for c in d.get("cuts", [])},
            float(d.get("tracking", 0.0)),
        )

    # ---- column editing -------------------------------------------------
    def insert_col(self, index: int, counter: bool = False) -> None:
        index = max(0, min(index, len(self.cols)))
        self.cols.insert(index, counter)
        self.cells = {((c + 1 if c >= index else c), r): s for (c, r), s in self.cells.items()}
        new_cuts = set()
        for kind, c, r in self.cuts:
            if kind == "v":
                new_cuts.add((kind, c + 1 if c >= index else c, r))
            else:
                new_cuts.add((kind, c + 1 if c >= index else c, r))
        self.cuts = new_cuts

    def delete_col(self, index: int) -> None:
        if len(self.cols) <= 1 or not 0 <= index < len(self.cols):
            return
        del self.cols[index]
        self.cells = {((c - 1 if c > index else c), r): s
                      for (c, r), s in self.cells.items() if c != index}
        new_cuts = set()
        for kind, c, r in self.cuts:
            if kind == "v":          # boundary between c-1 and c
                if c == index or c == index + 1:
                    continue
                new_cuts.add((kind, c - 1 if c > index else c, r))
            else:
                if c == index:
                    continue
                new_cuts.add((kind, c - 1 if c > index else c, r))
        self.cuts = new_cuts

    def mirror(self) -> None:
        n = len(self.cols)
        self.cols.reverse()
        self.cells = {(n - 1 - c, r): flip_shape(s, True) for (c, r), s in self.cells.items()}
        new_cuts = set()
        for kind, c, r in self.cuts:
            if kind == "v":
                new_cuts.add(("v", n - c, r))
            else:
                new_cuts.add(("h", n - 1 - c, r))
        self.cuts = new_cuts


@dataclass
class Wordmark:
    name: str
    text: str
    tracking: float = 0.0                                   # extra units between all letters
    kerns: dict[int, float] = field(default_factory=dict)   # index i -> extra units before letter i
    overrides: dict[int, Glyph] = field(default_factory=dict)  # index -> unlinked local glyph
    inverted: bool = False

    def clone(self) -> "Wordmark":
        return Wordmark(self.name, self.text, self.tracking, dict(self.kerns),
                        {k: g.clone() for k, g in self.overrides.items()}, self.inverted)

    def to_json(self) -> dict:
        return {
            "name": self.name, "text": self.text, "tracking": self.tracking,
            "kerns": {str(k): v for k, v in self.kerns.items()},
            "overrides": {str(k): g.to_json() for k, g in self.overrides.items()},
            "inverted": self.inverted,
        }

    @staticmethod
    def from_json(d: dict) -> "Wordmark":
        return Wordmark(
            d.get("name", "wordmark"), d.get("text", ""), float(d.get("tracking", 0.0)),
            {int(k): float(v) for k, v in d.get("kerns", {}).items()},
            {int(k): Glyph.from_json(v) for k, v in d.get("overrides", {}).items()},
            bool(d.get("inverted", False)),
        )

    def set_text(self, text: str) -> None:
        """Change the text, keeping kerns/overrides only where the letter is unchanged."""
        old = self.text
        self.text = text
        self.kerns = {i: v for i, v in self.kerns.items() if i < len(text) and i < len(old) and old[i] == text[i]}
        self.overrides = {i: g for i, g in self.overrides.items()
                          if i < len(text) and i < len(old) and old[i] == text[i]}


@dataclass
class FontParams:
    cell_w: float = 100.0
    cell_h: float = 100.0
    counter_w: float = 160.0     # % of cell width
    counter_h: float = 120.0     # % of cell height
    round_outer: float = 0.0     # % of the smaller cell side
    round_inner: float = 0.0
    chamfer_w: float = 0.0       # % of cell width
    chamfer_h: float = 0.0       # % of cell height
    split_gap: float = 12.0      # units
    slant_v: float = 0.0         # degrees, verticals lean right for positive
    slant_h: float = 0.0         # degrees, horizontals rise for positive
    tracking: float = 60.0       # units between glyphs
    # --- form extras
    chamfer_in: float = 0.0      # % of the smaller cell side, cuts concave corners
    corner: float = 0.0          # 0 square, 1 round corner cells, 2 cut corner cells
    # --- effects (all in units unless noted)
    weight: float = 0.0          # grow (+) or shrink (-) the finished outline
    cell_gap: float = 0.0        # gap between every cell: pixel / dot-matrix looks
    outline: float = 0.0         # > 0 hollows the glyph, leaving a line this thick
    inline: float = 0.0          # > 0 engraves a line of this width inside the strokes
    stripes: float = 0.0         # number of horizontal cuts
    stripe_gap: float = 35.0     # % of each stripe period that is cut away
    stripe_reach: float = 100.0  # % of the height (from the bottom) that gets stripes
    shadow_x: float = 0.0        # drop shadow offset
    shadow_y: float = 0.0
    shadow_gap: float = 10.0     # clear space between glyph and shadow

    def to_json(self) -> dict:
        return dict(self.__dict__)

    @staticmethod
    def from_json(d: dict) -> "FontParams":
        p = FontParams()
        for k, v in d.items():
            if hasattr(p, k):
                setattr(p, k, float(v))
        return p


@dataclass
class Font:
    name: str = "untitled"
    params: FontParams = field(default_factory=FontParams)
    rows_above: list[bool] = field(default_factory=lambda: [False, True, False, True, False, True, False])
    rows_below: list[bool] = field(default_factory=lambda: [True, False])
    xheight_rows: int = 5
    glyphs: dict[str, Glyph] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    wordmarks: list[Wordmark] = field(default_factory=list)
    test_text: str = "freeglyph"

    # ---- rows ------------------------------------------------------------
    def row_keys(self) -> list[int]:
        """Row keys from top to bottom."""
        return list(range(len(self.rows_above) - 1, -1, -1)) + [-(i + 1) for i in range(len(self.rows_below))]

    def row_is_counter(self, key: int) -> bool:
        if key >= 0:
            return self.rows_above[key]
        return self.rows_below[-key - 1]

    def set_row_counter(self, key: int, value: bool) -> None:
        if key >= 0:
            self.rows_above[key] = value
        else:
            self.rows_below[-key - 1] = value

    def row_height(self, key: int) -> float:
        p = self.params
        return p.cell_h * (p.counter_h / 100.0 if self.row_is_counter(key) else 1.0)

    def col_width(self, counter: bool) -> float:
        p = self.params
        return p.cell_w * (p.counter_w / 100.0 if counter else 1.0)

    def row_span(self, key: int) -> tuple[float, float]:
        """(bottom, top) of a row in font units, baseline at y = 0."""
        if key >= 0:
            y = sum(self.row_height(k) for k in range(key))
            return y, y + self.row_height(key)
        y = -sum(self.row_height(-(i + 1)) for i in range(-key))
        return y, y + self.row_height(key)

    def ascent(self) -> float:
        return sum(self.row_height(k) for k in range(len(self.rows_above)))

    def descent(self) -> float:
        return sum(self.row_height(-(i + 1)) for i in range(len(self.rows_below)))

    def x_height(self) -> float:
        n = max(0, min(self.xheight_rows, len(self.rows_above)))
        return sum(self.row_height(k) for k in range(n))

    def add_row_top(self) -> None:
        self.rows_above.append(not self.rows_above[-1] if self.rows_above else False)

    def remove_row_top(self) -> None:
        if len(self.rows_above) <= 1:
            return
        key = len(self.rows_above) - 1
        self.rows_above.pop()
        self._drop_row(key)
        self.xheight_rows = min(self.xheight_rows, len(self.rows_above))

    def add_row_bottom(self) -> None:
        self.rows_below.append(not self.rows_below[-1] if self.rows_below else True)

    def remove_row_bottom(self) -> None:
        if not self.rows_below:
            return
        key = -len(self.rows_below)
        self.rows_below.pop()
        self._drop_row(key)

    def _drop_row(self, key: int) -> None:
        def strip(g: Glyph) -> None:
            g.cells = {k: s for k, s in g.cells.items() if k[1] != key}
            g.cuts = {c for c in g.cuts if c[2] != key}
        for g in self.glyphs.values():
            strip(g)
        for w in self.wordmarks:
            for g in w.overrides.values():
                strip(g)

    # ---- glyphs ----------------------------------------------------------
    def add_glyph(self, g: Glyph) -> None:
        if g.char not in self.glyphs:
            self.order.append(g.char)
        self.glyphs[g.char] = g

    def remove_glyph(self, ch: str) -> None:
        self.glyphs.pop(ch, None)
        if ch in self.order:
            self.order.remove(ch)

    def lookup(self, ch: str) -> Glyph | None:
        """Glyph for a character, falling back to the other case (unicase fonts)."""
        g = self.glyphs.get(ch)
        if g is None and ch.lower() != ch:
            g = self.glyphs.get(ch.lower())
        if g is None and ch.upper() != ch:
            g = self.glyphs.get(ch.upper())
        return g

    # ---- io --------------------------------------------------------------
    def clone(self) -> "Font":
        return Font.from_json(copy.deepcopy(self.to_json()))

    def to_json(self) -> dict:
        return {
            "format": "freeglyph", "version": 1,
            "name": self.name,
            "params": self.params.to_json(),
            "rows_above": [1 if r else 0 for r in self.rows_above],
            "rows_below": [1 if r else 0 for r in self.rows_below],
            "xheight_rows": self.xheight_rows,
            "glyphs": [self.glyphs[c].to_json() for c in self.order if c in self.glyphs],
            "wordmarks": [w.to_json() for w in self.wordmarks],
            "test_text": self.test_text,
        }

    @staticmethod
    def from_json(d: dict) -> "Font":
        if d.get("format") not in ("freeglyph", "cellform"):   # "cellform" was the pre-release name
            raise ValueError("Not a FreeGlyph font file")
        f = Font(
            name=d.get("name", "untitled"),
            params=FontParams.from_json(d.get("params", {})),
            rows_above=[bool(r) for r in d.get("rows_above", [0])] or [False],
            rows_below=[bool(r) for r in d.get("rows_below", [])],
            xheight_rows=int(d.get("xheight_rows", 5)),
            test_text=d.get("test_text", "freeglyph"),
        )
        for gd in d.get("glyphs", []):
            f.add_glyph(Glyph.from_json(gd))
        f.wordmarks = [Wordmark.from_json(w) for w in d.get("wordmarks", [])]
        return f

    def dumps(self) -> str:
        return json.dumps(self.to_json(), indent=1, ensure_ascii=False)

    @staticmethod
    def loads(s: str) -> "Font":
        return Font.from_json(json.loads(s))

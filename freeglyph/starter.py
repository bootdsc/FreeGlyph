"""Starter alphabet and style presets.

Each design is drawn on the default 9-row grid (7 rows above the baseline,
2 below), written top row first.  Column flags: S = stroke, C = counter.

    #  full      .  empty
    ◤ ◥ ◣ ◢     triangles (right angle in that corner)
    ╭ ╮ ╰ ╯     rounded corner cells
    ┌ ┐ └ ┘     inner-curve cells
    ▀ ▄ ▌ ▐     half cells
"""
from __future__ import annotations

from .model import Font, FontParams, Glyph, Wordmark
from .presets import PRESETS

CODES = {
    "#": "full",
    "◤": "tri_tl", "◥": "tri_tr", "◣": "tri_bl", "◢": "tri_br",
    "╭": "round_tl", "╮": "round_tr", "╰": "round_bl", "╯": "round_br",
    "┌": "inner_tl", "┐": "inner_tr", "└": "inner_bl", "┘": "inner_br",
    "▀": "half_t", "▄": "half_b", "▌": "half_l", "▐": "half_r",
}
SHAPE_TO_CODE = {v: k for k, v in CODES.items()}

TOP_KEY = 6   # key of the first row in the drawings below

_ = "..."
DESIGNS: dict[str, tuple[str, list[str]]] = {
    "a": ("SCS", [_, _, "###", "..#", "###", "#.#", "###", _, _]),
    "b": ("SCS", ["#..", "#..", "###", "#.#", "#.#", "#.#", "###", _, _]),
    "c": ("SCS", [_, _, "###", "#..", "#..", "#..", "###", _, _]),
    "d": ("SCS", ["..#", "..#", "###", "#.#", "#.#", "#.#", "###", _, _]),
    "e": ("SCS", [_, _, "###", "#.#", "###", "#..", "###", _, _]),
    "f": ("SC", ["##", "#.", "##", "#.", "#.", "#.", "#.", "..", ".."]),
    "g": ("SCS", [_, _, "###", "#.#", "#.#", "#.#", "###", "..#", "###"]),
    "h": ("SCS", ["#..", "#..", "###", "#.#", "#.#", "#.#", "#.#", _, _]),
    "i": ("S", ["#", ".", "#", "#", "#", "#", "#", ".", "."]),
    "j": ("CS", [".#", "..", ".#", ".#", ".#", ".#", ".#", ".#", "##"]),
    "k": ("SCS", ["#..", "#..", "#.#", "#◢◤", "##.", "#◥◣", "#.#", _, _]),
    "l": ("S", ["#", "#", "#", "#", "#", "#", "#", ".", "."]),
    "m": ("SCSCS", [".....", ".....", "#####", "#.#.#", "#.#.#", "#.#.#", "#.#.#", ".....", "....."]),
    "n": ("SCS", [_, _, "###", "#.#", "#.#", "#.#", "#.#", _, _]),
    "o": ("SCS", [_, _, "###", "#.#", "#.#", "#.#", "###", _, _]),
    "p": ("SCS", [_, _, "###", "#.#", "#.#", "#.#", "###", "#..", "#.."]),
    "q": ("SCS", [_, _, "###", "#.#", "#.#", "#.#", "###", "..#", "..#"]),
    "r": ("SC", ["..", "..", "##", "#.", "#.", "#.", "#.", "..", ".."]),
    "s": ("SCS", [_, _, "###", "#..", "###", "..#", "###", _, _]),
    "t": ("SC", ["#.", "#.", "##", "#.", "#.", "#.", "##", "..", ".."]),
    "u": ("SCS", [_, _, "#.#", "#.#", "#.#", "#.#", "###", _, _]),
    "v": ("SCS", [_, _, "#.#", "#.#", "#.#", "#.#", "◥#◤", _, _]),
    "w": ("SCSCS", [".....", ".....", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "◥###◤", ".....", "....."]),
    "x": ("SCS", [_, _, "#.#", "◥#◤", ".#.", "◢#◣", "#.#", _, _]),
    "y": ("SCS", [_, _, "#.#", "#.#", "#.#", "#.#", "###", "..#", "###"]),
    "z": ("SCS", [_, _, "###", ".◢◤", "◢◤.", "#..", "###", _, _]),
    "0": ("SCS", ["###", "#.#", "#.#", "#.#", "#.#", "#.#", "###", _, _]),
    "1": ("CS", ["##", ".#", ".#", ".#", ".#", ".#", ".#", "..", ".."]),
    "2": ("SCS", ["###", "..#", "..#", "###", "#..", "#..", "###", _, _]),
    "3": ("SCS", ["###", "..#", "..#", ".##", "..#", "..#", "###", _, _]),
    "4": ("SCS", ["#.#", "#.#", "#.#", "###", "..#", "..#", "..#", _, _]),
    "5": ("SCS", ["###", "#..", "#..", "###", "..#", "..#", "###", _, _]),
    "6": ("SCS", ["###", "#..", "#..", "###", "#.#", "#.#", "###", _, _]),
    "7": ("SCS", ["###", "..#", "..#", "..#", "..#", "..#", "..#", _, _]),
    "8": ("SCS", ["###", "#.#", "#.#", "###", "#.#", "#.#", "###", _, _]),
    "9": ("SCS", ["###", "#.#", "#.#", "###", "..#", "..#", "###", _, _]),
    ".": ("S", [".", ".", ".", ".", ".", ".", "#", ".", "."]),
    ",": ("S", [".", ".", ".", ".", ".", ".", "#", "▌", "."]),
    ":": ("S", [".", ".", "#", ".", ".", ".", "#", ".", "."]),
    ";": ("S", [".", ".", "#", ".", ".", ".", "#", "▌", "."]),
    "!": ("S", ["#", "#", "#", "#", "#", ".", "#", ".", "."]),
    "?": ("SCS", ["###", "..#", "..#", ".##", ".#.", "...", ".#.", _, _]),
    "-": ("SC", ["..", "..", "..", "..", "##", "..", "..", "..", ".."]),
    "'": ("S", ["#", "#", ".", ".", ".", ".", ".", ".", "."]),
    "/": ("SCS", ["..◢", ".◢◤", ".#.", ".#.", ".#.", "◢◤.", "◤..", _, _]),
    "(": ("SC", ["◢#", "#.", "#.", "#.", "#.", "#.", "◥#", "..", ".."]),
    ")": ("CS", ["#◣", ".#", ".#", ".#", ".#", ".#", "#◤", "..", ".."]),
    "+": ("SSS", [_, _, _, ".#.", "###", ".#.", _, _, _]),
    "=": ("SCS", [_, _, _, "###", "...", "###", _, _, _]),
    "&": ("SCSCS", ["###..", "#.#..", "#.#..", "###.#", "#.#◢◤", "#.##.", "####▄", ".....", "....."]),
    "#": ("SCSCS", ["...", ".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".....", ".....", "....."]),
    "@": ("SCSCS", ["#####", "#...#", "#.###", "#.#.#", "#.###", "#....", "#####", ".....", "....."]),
    "_": ("SCS", [_, _, _, _, _, _, _, "###", _]),
    "*": ("SCS", ["◥#◤", "###", "◢#◣", _, _, _, _, _, _]),
    "\"": ("SCS", ["#.#", "#.#", _, _, _, _, _, _, _]),
}

SPACE_COLS = "C"   # the space is an empty counter column


def build_glyph(ch: str, cols: str, rows: list[str]) -> Glyph:
    flags = [c == "C" for c in cols]
    g = Glyph(ch, flags)
    for i, line in enumerate(rows):
        key = TOP_KEY - i
        for c, code in enumerate(line):
            if c < len(flags) and code in CODES:
                g.cells[(c, key)] = CODES[code]
    return g


def glyph_rows(g: Glyph, font: Font) -> list[str]:
    """Inverse of build_glyph, used for debugging and tests."""
    lines = []
    for key in font.row_keys():
        lines.append("".join(SHAPE_TO_CODE.get(g.cells.get((c, key), ""), ".") for c in range(len(g.cols))))
    return lines


# Tall capitals: a second starter alphabet (used for both cases).  Bars sit high,
# on the second stroke row, which gives the set its poster / deco waistline.
CAPS: dict[str, tuple[str, list[str]]] = {
    "A": ("SCS", ["###", "#.#", "###", "#.#", "#.#", "#.#", "#.#", _, _]),
    "B": ("SCS", ["##◣", "#.#", "###", "#.#", "#.#", "#.#", "###", _, _]),
    "C": ("SCS", ["###", "#..", "#..", "#..", "#..", "#..", "###", _, _]),
    "D": ("SCS", ["##◣", "#.#", "#.#", "#.#", "#.#", "#.#", "##◤", _, _]),
    "E": ("SCS", ["###", "#..", "###", "#..", "#..", "#..", "###", _, _]),
    "F": ("SCS", ["###", "#..", "###", "#..", "#..", "#..", "#..", _, _]),
    "G": ("SCS", ["###", "#..", "#..", "#..", "#▐#", "#.#", "###", _, _]),
    "H": ("SCS", ["#.#", "#.#", "###", "#.#", "#.#", "#.#", "#.#", _, _]),
    "I": ("S", ["#", "#", "#", "#", "#", "#", "#", ".", "."]),
    "J": ("SCS", ["..#", "..#", "..#", "..#", "..#", "#.#", "###", _, _]),
    "K": ("SCS", ["#.#", "#◢◤", "##.", "#◥◣", "#.#", "#.#", "#.#", _, _]),
    "L": ("SCS", ["#..", "#..", "#..", "#..", "#..", "#..", "###", _, _]),
    "M": ("SCSCS", ["#####", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "#.#.#", ".....", "....."]),
    "N": ("SCS", ["###", "#.#", "#.#", "#.#", "#.#", "#.#", "#.#", _, _]),
    "O": ("SCS", ["###", "#.#", "#.#", "#.#", "#.#", "#.#", "###", _, _]),
    "P": ("SCS", ["###", "#.#", "###", "#..", "#..", "#..", "#..", _, _]),
    "Q": ("SCS", ["###", "#.#", "#.#", "#.#", "#.#", "#.#", "###", "..#", _]),
    "R": ("SCS", ["###", "#.#", "###", "#◥◣", "#.#", "#.#", "#.#", _, _]),
    "S": ("SCS", ["###", "#..", "###", "..#", "..#", "..#", "###", _, _]),
    "T": ("CSC", ["###", ".#.", ".#.", ".#.", ".#.", ".#.", ".#.", _, _]),
    "U": ("SCS", ["#.#", "#.#", "#.#", "#.#", "#.#", "#.#", "###", _, _]),
    "V": ("SCS", ["#.#", "#.#", "#.#", "#.#", "#.#", "#.#", "◥#◤", _, _]),
    "W": ("SCSCS", ["#.#.#", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "#.#.#", "◥###◤", ".....", "....."]),
    "X": ("SCS", ["#.#", "#.#", "◥#◤", ".#.", "◢#◣", "#.#", "#.#", _, _]),
    "Y": ("SCS", ["#.#", "#.#", "###", "..#", "..#", "..#", "###", _, _]),
    "Z": ("SCS", ["###", "..#", ".◢◤", "◢◤.", "#..", "#..", "###", _, _]),
}


def make_font(preset: str = "Block", name: str | None = None) -> Font:
    """A new font: the preset's starter alphabet plus its style."""
    spec = PRESETS.get(preset, PRESETS["Block"])
    font = Font(name=name or preset.lower())
    params = FontParams()
    for k, v in spec["params"].items():
        setattr(params, k, float(v))
    font.params = params
    font.add_glyph(Glyph(" ", [True]))
    if spec.get("alphabet") == "caps":
        for ch, (cols, rows) in CAPS.items():
            font.add_glyph(build_glyph(ch, cols, rows))
        for ch, (cols, rows) in DESIGNS.items():
            if not ch.isalpha():
                font.add_glyph(build_glyph(ch, cols, rows))
    else:
        for ch, (cols, rows) in DESIGNS.items():
            font.add_glyph(build_glyph(ch, cols, rows))
    if spec.get("stencil"):
        _add_stencil_cuts(font)
    font.wordmarks = [Wordmark("headline", font.name), Wordmark("sample", "gridform", inverted=True)]
    font.test_text = "make your mark"
    return font


def _add_stencil_cuts(font: Font) -> None:
    """Cut every bowl/arch where a horizontal bar meets the right-hand stem."""
    for g in font.glyphs.values():
        n = len(g.cols)
        for (c, r), s in list(g.cells.items()):
            if s != "full" or c == 0 or not g.cols[c - 1]:
                continue
            # the corner cell to the right of a counter column that also has a bar to its left
            left = g.cells.get((c - 1, r))
            stem = g.cells.get((c, r - 1)) == "full" or g.cells.get((c, r + 1)) == "full"
            if left == "full" and stem and not g.cols[c]:
                g.cuts.add(("v", c, r))

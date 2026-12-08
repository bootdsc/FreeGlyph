# FreeGlyph

**A grid font, logo and wordmark builder.** Draw letters on a grid of cells, then
shape the *whole font* with a handful of sliders — stroke and counter size,
rounding, chamfers, outlines, stripes, shadows, slant. Export real installable
fonts (TTF / OTF), SVG / PNG wordmarks and spec sheets.

![FreeGlyph building a wordmark](docs/freeglyph-demo.gif)

Full demo video: [docs/freeglyph-demo.mp4](docs/freeglyph-demo.mp4)

![FreeGlyph in the Synth theme](docs/screenshot.png)

## Run

Windows, no Python needed: download **`FreeGlyph.exe`** from the
[latest release](https://github.com/bootdsc/FreeGlyph/releases/latest) and run it.

From source on Windows: double-click **`run.bat`**. The first run creates a private Python
environment in `%LOCALAPPDATA%\FreeGlyph\venv` and installs the three
dependencies (about a minute); after that it starts straight away.

Anywhere else (Python 3.10+):

```
pip install -r requirements.txt
python main.py
```

Dependencies: PySide6, shapely, fontTools.

## How it works

* **Cells** — every glyph is a grid. Each cell is empty or one of 17 shapes:
  full block, 4 triangles, 4 rounded corners, 4 inner curves, 4 halves.
* **Stroke and counter tracks** — every column (per glyph) and row (shared by
  the font) is either a *stroke* track ■ or a *counter* track □. Click the
  handles above / left of the grid to switch. The Counter sliders resize all
  counter tracks at once, so one slider makes the whole font lighter, heavier,
  wider or taller.
* **Form** — Round outer / inner fillet every convex / concave corner of the
  merged outline. Chamfer W / H cut convex corners, Chamfer inner cuts concave
  ones. *Corner cells* turns the cell on the outside of every bend into a
  quarter circle or a diagonal. Split gap sets the width of stencil cuts made
  with the Split tool.
* **Effects** — Weight (bolder / lighter after the fact), Cell gap (pixel and
  dot looks), Outline, Inline, horizontal Stripes with gap and reach, and a
  drop Shadow with offset and gap. All of them end up in the exported font.
* **Slant** — shear verticals (italic or backslant) and horizontals.
* **Wordmarks** — words built from the font's glyphs, with their own tracking
  and per-letter kerning. Letters are *linked* to the font glyph (∞): edit one
  and every use updates. **Unlink letter** makes a local copy (◆) for a one-off
  logo tweak.
* **Unicase** — a case you have not drawn falls back to the other one, in the
  app and in the exported font. Press **A–Z** to add editable capitals.

## Styles

**Styles** (Ctrl+T) opens a browser with 58 built-in sets and any styles you
have saved yourself. With a style selected you can

* **Apply style to this font** — sets the sliders and keeps every glyph and
  wordmark you have drawn. Tick only some of *Proportions / Form / Effects /
  Slant & spacing* to take just that part of a style. One Ctrl+Z undoes it.
* **New font from this set** — starts a fresh font from the whole set:
  its alphabet (lowercase, or tall capitals), its stencil cuts and its sliders.
* **Save current style…** — keeps your current slider settings as a style of
  your own (stored in `%LOCALAPPDATA%\FreeGlyph\styles.json`).

| Category | Sets |
| --- | --- |
| Core | Block, Compact, Slab, Ribbon, Tower, Wide, Heavy, Hairline, Terminal |
| Soft | Soft, Bubble, Pill, Line, Loop, Orbit, Marshmallow, Capsule |
| Tech | Chisel, Vector, Octa, Circuit, Armor, Blade, Facet, Notch |
| Speed | Racer, Turbo, Drift, Horizon, Backslant, Ramp, Velocity |
| Deco | Deco, Marquee, Monument, Gatsby, Poster, Cathedral, Bauhaus |
| Pixel | Pixel, Dot Matrix, LED, Mosaic, Bead |
| Outline | Outline, Neon, Inline, Tube, Blueprint |
| Stripe | Scanline, Sunset, Vent |
| Shadow | Shadow, Echo, Lift |
| Stencil | Stencil, Crate, Fusion |

## Export

* **TTF / OTF** — a real font with a–z, 0–9 and punctuation (unicase where a
  case is missing), ready to install.
* **SVG / PNG** — the current wordmark or a single glyph; also copy to the
  clipboard.
* **Spec sheet** — one page with the character set, the parameters and a sample.

## Themes

Light and dark, with four accent colours. Dark + the **Synth** accent switches
the whole app to a synthwave palette with cyan-to-pink lettering.

## Shortcuts

| Key | Action |
| --- | --- |
| B / E / V / X | Paint / Erase / Select / Split |
| 1–9 | Pick a shape |
| Click same shape · right-drag | Erase while painting |
| Ctrl+A, Delete, H, Shift+H | Select all, clear, flip H / V |
| Ctrl+C / Ctrl+V | Copy / paste cells (pastes at the hovered cell) |
| Alt+arrows | Move the selection (or the whole glyph) one cell |
| Right-click a slider | Type an exact value (double-click resets) |
| [ / ] | Previous / next glyph |
| Wheel · Space+drag · Ctrl+0 | Zoom · pan · fit |
| G | Ghost reference letter |
| Ctrl+T | Style browser |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| Ctrl+N / O / S / Shift+S | New / open / save / save as |

Work is autosaved to `%LOCALAPPDATA%\FreeGlyph\autosave.freeglyph` and restored
on the next start. Projects save as `.freeglyph` (JSON).

## Development

```
python tests/test_app.py
```

drives the whole app through a hidden window (54 checks, including building a
font from every set) and exits non-zero if anything fails. It writes only to a
temporary folder.

```
python tools/make_demo_video.py [out.mp4]
```

re-records the demo video from the real app (needs `ffmpeg` on the PATH).

```
pip install pyinstaller
python tools/build_exe.py
```

builds the standalone `dist/FreeGlyph.exe`.

Layout: `freeglyph/model.py` (data), `geometry.py` (cells → outlines),
`presets.py` + `starter.py` (sets and starter alphabets), `export.py`
(fonts, SVG), `ui/` (the Qt interface).

## Licence

MIT — see [LICENSE](LICENSE).

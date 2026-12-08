"""End-to-end check of the whole app, driven through a hidden window.

    python tests/test_app.py

Prints one PASS/FAIL line per check and exits non-zero if anything failed.
Nothing is written outside a temporary folder.
"""
import os, sys, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
S = tempfile.mkdtemp(prefix="freeglyph-test-").replace(chr(92), "/")
os.environ["LOCALAPPDATA"] = S + "/appdata"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QInputDialog
from PySide6.QtCore import Qt, QPointF, QPoint
from PySide6.QtTest import QTest
from freeglyph.ui.main_window import MainWindow
from freeglyph.model import Font
from fontTools.ttLib import TTFont
app = QApplication(sys.argv)
from PySide6.QtCore import QSettings
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, S + '/settings')   # keep the real settings untouched
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Discard)
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL", a[1:]))
w = MainWindow(); w.resize(1600, 960); w.show(); app.processEvents()
st = w.state; cv = w.canvas
FAILED = []
def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILED.append(msg)
st.select_glyph("n"); app.processEvents(); cv.repaint()
g = st.font.glyphs["n"]
# find screen pos of cell (1, 6) (counter col, top x-height row key 4)
from freeglyph.geometry import cell_rect
def cell_pos(ip, c, r):
    insts = st.instances(); gg, x0 = insts[ip][0], insts[ip][1]
    x_0, y_0, x_1, y_1 = cell_rect(st.font, gg, c, r)
    tf = cv._grid_tf(x0)
    pt = tf.map(QPointF((x_0+x_1)/2, (y_0+y_1)/2))
    return QPoint(int(pt.x()), int(pt.y()))
before = dict(g.cells)
p = cell_pos(0, 1, 3)
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, p); app.processEvents()
g = st.font.glyphs["n"]
ok(g.cells.get((1, 3)) == "full", "paint click fills a cell")
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, p)
ok((1, 3) not in st.font.glyphs["n"].cells, "clicking same shape erases")
st.undo(); ok(st.font.glyphs["n"].cells.get((1,3)) == "full", "undo restores")
st.redo(); ok((1,3) not in st.font.glyphs["n"].cells, "redo")
# drag paint
st.shape = "tri_tl"
QTest.mousePress(cv, Qt.LeftButton, Qt.NoModifier, cell_pos(0,1,2))
QTest.mouseMove(cv, cell_pos(0,1,1)); QTest.mouseMove(cv, cell_pos(0,1,0))
QTest.mouseRelease(cv, Qt.LeftButton, Qt.NoModifier, cell_pos(0,1,0))
g = st.font.glyphs["n"]
ok(all(g.cells.get((1,k)) == "tri_tl" for k in (0,1,2)), "drag paints several cells")
st.undo(); ok(all((1,k) not in st.font.glyphs["n"].cells for k in (0,1,2)), "drag is one undo step")
# select + shape apply
w._set_tool("select")
QTest.mousePress(cv, Qt.LeftButton, Qt.NoModifier, cell_pos(0,0,4))
QTest.mouseMove(cv, cell_pos(0,2,4))
QTest.mouseRelease(cv, Qt.LeftButton, Qt.NoModifier, cell_pos(0,2,4))
ok(len(st.selection) == 3, f"box select ({len(st.selection)})")
w._pick_shape("round_tl")
ok(all(st.font.glyphs["n"].cells.get((c,4)) == "round_tl" for c in range(3)), "palette applies to selection")
w._copy_cells(); st.selection.clear(); cv._hover = None
w._clear_selection()
st.selection = {(0,c,4) for c in range(3)}; w._clear_selection()
ok(all((c,4) not in st.font.glyphs["n"].cells for c in range(3)), "delete clears selection")
st.selection = {(0,0,4)}; w._paste_cells()
ok(st.font.glyphs["n"].cells.get((2,4)) == "round_tl", "paste")
w._flip(True)
ok(st.font.glyphs["n"].cells.get((0,4)) == "round_tr", f"flip selection H -> {st.font.glyphs['n'].cells.get((0,4))}")
# split
w._set_tool("split")
gg = st.font.glyphs["n"]
x0, y0, x1, y1 = cell_rect(st.font, gg, 2, 2)
pt = cv._grid_tf(0).map(QPointF(x0 + 3, (y0+y1)/2))
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(pt.x()), int(pt.y())))
ok(("v", 2, 2) in st.font.glyphs["n"].cuts, f"split adds cut {st.font.glyphs['n'].cuts}")
# columns / rows
n0 = len(st.font.glyphs["n"].cols); w._col_add(); w._col_add_left()
ok(len(st.font.glyphs["n"].cols) == n0 + 2, "add columns")
w._col_remove(); w._col_remove()
ok(len(st.font.glyphs["n"].cols) == n0, "remove columns")
ra = len(st.font.rows_above); w._rows("above", 1); w._rows("below", 1)
ok(len(st.font.rows_above) == ra + 1, "add row"); w._rows("above", -1); w._rows("below", -1)
ok(len(st.font.rows_above) == ra, "remove row")
# handles: click column handle toggles counter
cv.repaint(); app.processEvents()
h = [r for r in cv._handles if r[1] == "col"][0]
was = st.font.glyphs["n"].cols[0]
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, h[0].center().toPoint())
ok(st.font.glyphs["n"].cols[0] != was, "column handle toggles counter")
h = [r for r in cv._handles if r[1] == "row"][0]
was = st.font.row_is_counter(h[2])
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, h[0].center().toPoint())
ok(st.font.row_is_counter(h[2]) != was, "row handle toggles counter")
# params
w._param_sliders["round_outer"].setValue(80, emit=True); w._param_sliders["slant_v"].setValue(15, emit=True)
ok(st.font.params.round_outer == 80 and st.font.params.slant_v == 15, "sliders set params")
# slanted hit test
st.select_glyph("o"); cv.repaint(); w._set_tool("paint"); st.shape="full"
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, cell_pos(0,1,2))
ok(st.font.glyphs["o"].cells.get((1,2)) == "full", "hit test works when slanted")
# wordmark
st.select_wordmark(0); wm = st.wordmark()
w._wm_text("hello"); ok(wm.text == "hello", "wordmark text")
cv.repaint(); app.processEvents()
tabs = [r for r in cv._handles if r[1] == "tab"]
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, tabs[2][0].center().toPoint())
ok(st.active == 2, "tab selects letter")
w._toggle_link(); ok(2 in st.wordmark().overrides, "unlink letter")
cv.repaint()
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, cell_pos(2, 0, 5))
ok(st.wordmark().overrides[2].cells != st.font.glyphs["l"].cells, "editing unlinked letter leaves shared glyph")
w._wm_kerning(-30); ok(st.wordmark().kerns.get(2) == -30, "kerning")
w._wm_text("hello!?"); 
# missing glyph placeholder
w._wm_text("hel€"); cv.repaint(); app.processEvents()
miss = [r for r in cv._handles if r[1] == "missing"]
ok(len(miss) == 1, "missing glyph placeholder")
QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, miss[0][0].center().toPoint())
ok("€" in st.font.glyphs, "clicking placeholder creates glyph")
# exports
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (S + "/out_test." + ("otf" if "OTF" in a[1] else "ttf" if "TTF" in a[1] else "png" if ("PNG" in a[1] or "spec" in a[1]) else "svg" if "SVG" in a[1] else "freeglyph"), ""))
w._export_font("ttf"); w._export_font("otf")
t = TTFont(S + "/out_test.ttf"); o = TTFont(S + "/out_test.otf")
ok("glyf" in t and "CFF " in o, "ttf/otf written")
cm = t.getBestCmap(); ok(cm.get(ord("A")) == cm.get(ord("a")) and ord("€") in cm, "unicase cmap + new glyph")
st.select_wordmark(0); w._save_svg(True); ok(open(S+"/out_test.svg").read().startswith("<svg"), "svg")
w._wm_png(); ok(os.path.getsize(S+"/out_test.png") > 1000, "wordmark png")
w._spec_sheet(); ok(os.path.getsize(S+"/out_test.png") > 10000, "spec sheet")
w._save_as(); f2 = Font.loads(open(S+"/out_test.freeglyph", encoding="utf-8").read())
ok(f2.to_json() == st.font.to_json(), "save/load roundtrip"); ok(not st.dirty, "clean after save")
for name in ["Block","Soft","Line","Chisel","Racer","Compact","Stencil"]:
    w._new_from_preset(name)
    app.processEvents()
ok(st.font.name == "stencil", "presets load")
st.select_glyph("n"); st.selection.clear(); c0 = dict(st.font.glyphs["n"].cells); w._nudge(0, -1)
ok(st.font.glyphs["n"].cells == {(c, r + 1): v for (c, r), v in c0.items()}, "nudge whole glyph up")
w._nudge(0, 1); ok(st.font.glyphs["n"].cells == c0, "nudge back")
for _ in range(9): w._nudge(-1, 0)
ok(st.font.glyphs["n"].cells == c0, "nudge stops at the grid edge")
st.selection = {(0, c, k) for c in range(3) for k in st.font.row_keys()}; w._flip(False); w._flip(False)
ok(st.font.glyphs["n"].cells == c0, "flip V twice is identity")
st.selection.clear(); w._flip(True); w._flip(True); ok(st.font.glyphs["n"].cells == c0, "flip H twice is identity")
s0 = w._param_sliders["counter_w"]; v0 = s0.value()
from PySide6.QtGui import QWheelEvent
from PySide6.QtCore import QPointF, QPoint
ev = QWheelEvent(QPointF(20, 20), QPointF(20, 20), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
s0.clearFocus(); app.sendEvent(s0, ev); ok(s0.value() == v0, "wheel over an unfocused slider does not change it")
from freeglyph.presets import PRESETS, GROUPS
from freeglyph.export import build_font
import time
t0 = time.time(); bad = []
for name in PRESETS:
    w._new_from_preset(name); app.processEvents()
    try:
        build_font(st.font, S + "/p.ttf", "ttf"); TTFont(S + "/p.ttf")
    except Exception as ex:
        bad.append((name, repr(ex)))
ok(not bad, f"all {len(PRESETS)} sets build a font in {time.time()-t0:.1f}s {bad}")
w._new_from_preset("Block"); cells = {c: dict(g.cells) for c, g in st.font.glyphs.items()}
w.apply_style(PRESETS["Neon"]["params"], None, "Neon")
ok(st.font.params.outline == 12 and st.font.params.round_outer == 100, "apply style sets sliders")
ok({c: dict(g.cells) for c, g in st.font.glyphs.items()} == cells, "apply style keeps glyphs")
w.apply_style(PRESETS["Racer"]["params"], ["Slant & spacing"], "Racer")
ok(st.font.params.slant_v == 24 and st.font.params.outline == 12, "apply only one group")
st.undo(); ok(st.font.params.slant_v == 0, "style apply is undoable")
w._set_corner(1); ok(st.font.params.corner == 1 and w.corner_btns[1].isChecked(), "corner selector")
w._open_styles(); dlg = w._styles_dlg
for _ in range(400):
    app.processEvents()
    if not dlg._queue: break
ok(len(dlg._cards) == len(PRESETS) and all(not b.icon().isNull() for b in dlg._cards.values()), "style browser renders every card")
dlg._select("Marquee"); dlg._apply(); ok(st.font.params.inline == 14, "browser applies a style")
dlg._new_font(); ok("A" in st.font.glyphs and "a" not in st.font.glyphs and st.font.lookup("a") is st.font.glyphs["A"], "caps set loads capitals")
QInputDialog.getText = staticmethod(lambda *a, **k: ("my style", True))
dlg._save_current(); ok("user:my style" in dlg._cards, "save own style")
from freeglyph.presets import load_user_styles
ok("my style" in load_user_styles(), "own style persisted")
dlg._delete(); ok("my style" not in load_user_styles(), "delete own style")
dlg.close()
w._new_from_preset("Stencil")
w._autosave(); ok(os.path.exists(S+"/appdata/FreeGlyph/autosave.freeglyph"), "autosave")
w._set_dark(True); app.processEvents()
w.close()
import shutil
shutil.rmtree(S, ignore_errors=True)
print(f"{len(FAILED)} failed" if FAILED else "all checks passed")
sys.exit(1 if FAILED else 0)

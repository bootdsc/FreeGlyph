"""Main window: side panels, editor, toolbar, preview."""
from __future__ import annotations

import os
import traceback

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import (QAction, QColor, QFont, QGuiApplication, QIcon, QImage, QKeySequence, QPainter,
                           QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import __version__
from ..export import build_font, family_name, safe_filename, text_svg
from ..geometry import col_edges
from ..model import SHAPE_LABELS, Font, FontParams, Glyph, Wordmark, flip_shape
from ..presets import apply_style as apply_style_params
from ..starter import PRESETS, make_font
from .canvas import EditorCanvas
from .state import State
from .theme import ACCENTS
from .widgets import (Stepper, TickSlider, VBox, button, header, hrow, layout, render_path_pixmap, section,
                      shape_icon, small, text_path)

FILE_FILTER = "FreeGlyph font (*.freeglyph *.cellform);;JSON (*.json)"


def data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "FreeGlyph")
    os.makedirs(d, exist_ok=True)
    return d


AUTOSAVE = lambda: os.path.join(data_dir(), "autosave.freeglyph")  # noqa: E731


# --------------------------------------------------------------------------
# Preview strip
# --------------------------------------------------------------------------
class PreviewStrip(QWidget):
    def __init__(self, state: State, on_pick, parent=None):
        super().__init__(parent)
        self.state = state
        self.on_pick = on_pick
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._spans = []
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Live preview of the test text. Click a letter to edit it.")

    def paintEvent(self, _):
        st = self.state
        f = st.font
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(st.theme.accent))
        text = f.test_text or ""
        path, width = text_path(f, st.cache, text)
        asc, desc = f.ascent(), f.descent()
        W, H = self.width() - 40, self.height() - 30
        if width <= 0 or not text:
            return
        s = min(W / width, H / (asc + desc))
        x0 = 20
        y0 = 15 + (H - (asc + desc) * s) / 2 + asc * s
        p.translate(x0, y0)
        p.scale(s, -s)
        p.fillPath(path, QColor("#141414"))
        p.resetTransform()
        items, _ = layout(f, text)
        self._spans = []
        for g, x, i, ch in items:
            if g is not None:
                from ..geometry import glyph_width
                self._spans.append((x0 + x * s, x0 + (x + glyph_width(f, g)) * s, ch))
        p.setPen(QColor("#141414"))
        fnt = QFont(p.font())
        fnt.setPointSizeF(7.5)
        p.setFont(fnt)
        p.drawText(QRectF(10, self.height() - 16, 400, 14), Qt.AlignLeft, f"{int(s * (asc + desc))} px  ·  TEST")

    def mousePressEvent(self, e):
        x = e.position().x()
        for a, b, ch in self._spans:
            if a - 3 <= x <= b + 3:
                self.on_pick(ch)
                return


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("FreeGlyph", "FreeGlyph")
        font, path = self._initial_font()
        self.state = State(font)
        self.state.path = path
        st = self.state
        # work restored from the autosave that was never saved to a file still counts as unsaved
        st.dirty = path is None and font.to_json() != make_font("Block", "freeglyph").to_json()
        st.theme.dark = self.settings.value("dark", False, type=bool)
        st.theme.accent = self.settings.value("accent", ACCENTS["Volt"])
        st._validate_target()

        self.setWindowTitle("FreeGlyph")
        self.resize(1500, 920)
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

        self._param_sliders: dict[str, TickSlider] = {}
        self._all_sliders: list[TickSlider] = []
        self._building = False

        central = QWidget()
        central.setObjectName("central")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_topbar())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_side())
        body.addWidget(self._build_center(), 1)
        body.addWidget(self._build_right())
        root.addLayout(body, 1)
        self.setCentralWidget(central)

        self._thumb_timer = QTimer(self, singleShot=True, interval=140, timeout=self._refresh_lists)
        self._autosave_timer = QTimer(self, singleShot=True, interval=1200, timeout=self._autosave)

        st.changed.connect(self._on_changed)
        st.dirtyChanged.connect(lambda _: self._update_status())
        self.canvas.createGlyph.connect(self._create_glyph_for)
        self._install_shortcuts()
        self.statusBar().setSizeGripEnabled(False)
        self._apply_theme()
        self._on_changed("all")

    # ------------------------------------------------------------------
    # startup / persistence
    # ------------------------------------------------------------------
    def _initial_font(self):
        path = self.settings.value("last_path", None)
        try:
            if os.path.exists(AUTOSAVE()):
                with open(AUTOSAVE(), encoding="utf-8") as fh:
                    return Font.loads(fh.read()), (path if path and os.path.exists(path) else None)
        except Exception:
            traceback.print_exc()
        return make_font("Block", "freeglyph"), None

    def _autosave(self):
        try:
            tmp = AUTOSAVE() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(self.state.font.dumps())
            os.replace(tmp, AUTOSAVE())
        except Exception:
            traceback.print_exc()

    def closeEvent(self, e):
        self._autosave()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("dark", self.state.theme.dark)
        self.settings.setValue("accent", self.state.theme.accent)
        self.settings.setValue("last_path", self.state.path or "")
        super().closeEvent(e)

    # ------------------------------------------------------------------
    # top bar
    # ------------------------------------------------------------------
    def _build_topbar(self):
        bar = QWidget()
        bar.setObjectName("topbar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        bar.setFixedHeight(38)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 4, 12, 4)
        lay.setSpacing(6)
        brand = QLabel(f"FREEGLYPH  ·  GRID TYPE BUILDER  ·  v{__version__}")
        brand.setStyleSheet("font-weight:600; letter-spacing:1px;")
        lay.addWidget(brand)
        lay.addSpacing(16)
        self.undo_btn = button("↶ Undo", "Undo (Ctrl+Z)", self.state.undo)
        self.redo_btn = button("↷ Redo", "Redo (Ctrl+Y)", self.state.redo)
        lay.addWidget(self.undo_btn)
        lay.addWidget(self.redo_btn)
        lay.addStretch(1)
        self.status_lbl = QLabel("")
        lay.addWidget(self.status_lbl)
        lay.addSpacing(12)
        lay.addWidget(button("Shortcuts", "Keyboard shortcuts and tips", self._show_help))
        lay.addSpacing(12)
        self.accent_btns = []
        for name, col in ACCENTS.items():
            b = QPushButton("")
            b.setFixedSize(20, 20)
            b.setToolTip(f"Accent: {name}")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"background:{col}; border:2px solid #2A2A2A; border-radius:0;")
            b.clicked.connect(lambda _=False, c=col: self._set_accent(c))
            lay.addWidget(b)
            self.accent_btns.append(b)
        lay.addSpacing(8)
        self.light_btn = button("Light", "Light theme", lambda: self._set_dark(False), checkable=True)
        self.dark_btn = button("Dark", "Dark theme", lambda: self._set_dark(True), checkable=True)
        lay.addWidget(self.light_btn)
        lay.addWidget(self.dark_btn)
        return bar

    # ------------------------------------------------------------------
    # left side
    # ------------------------------------------------------------------
    def _build_side(self):
        side = VBox("side", margins=(14, 12, 10, 12), spacing=7)
        side.setFixedWidth(310)
        self.title_lbl = QLabel()
        self.title_lbl.setFixedHeight(64)
        self.title_lbl.setToolTip("The app title, drawn live with your font")
        side.add(self.title_lbl)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("font name")
        self.name_edit.setToolTip("Font family name (used when exporting)")
        self.name_edit.editingFinished.connect(self._rename_font)
        self.styles_btn = button(f"Styles · {len(PRESETS)}", "Browse the built-in sets and your saved styles (Ctrl+T).\n"
                                 "Apply one to this font, or start a new font from a whole set.", self._open_styles)
        self.styles_btn.setStyleSheet("font-weight:600; padding:6px 12px;")
        side.add(hrow(self.styles_btn, self.name_edit, spacing=8))

        side.add(hrow(button("New", "New blank font (Ctrl+N)", self._new_font),
                      button("Open", "Open a .freeglyph file (Ctrl+O)", self._open),
                      button("Save", "Save (Ctrl+S)", self._save),
                      button("Save as", "Save as… (Ctrl+Shift+S)", self._save_as), None))
        side.add(hrow(button("Export TTF", "Export an installable TrueType font", lambda: self._export_font("ttf"), name="accent2"),
                      button("Export OTF", "Export an OpenType (CFF) font", lambda: self._export_font("otf")),
                      button("Spec sheet", "Export a PNG specimen of the whole font", self._spec_sheet), None))

        side.add(hrow(section("01"), header("Wordmarks"), None, spacing=8))
        self.wm_list = QListWidget()
        self.wm_list.setViewMode(QListView.ListMode)
        self.wm_list.setIconSize(QSize(262, 62))
        self.wm_list.setSpacing(3)
        self.wm_list.setSelectionMode(QListWidget.NoSelection)
        self.wm_list.setFixedHeight(170)
        self.wm_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.wm_list.itemClicked.connect(lambda it: self.state.select_wordmark(it.data(Qt.UserRole)))
        side.add(self.wm_list)
        side.add(hrow(QLabel("New wordmark"), None, button("+", "Add a wordmark", self._new_wordmark)))

        side.add(hrow(section("02"), header("Glyphs"), None, spacing=8))
        self.glyph_list = QListWidget()
        self.glyph_list.setViewMode(QListView.IconMode)
        self.glyph_list.setIconSize(QSize(46, 56))
        self.glyph_list.setGridSize(QSize(52, 62))
        self.glyph_list.setResizeMode(QListView.Adjust)
        self.glyph_list.setMovement(QListView.Static)
        self.glyph_list.setSpacing(0)
        self.glyph_list.setSelectionMode(QListWidget.NoSelection)
        self.glyph_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.glyph_list.itemClicked.connect(lambda it: self.state.select_glyph(it.data(Qt.UserRole)))
        side.lay.addWidget(self.glyph_list, 1)
        side.add(hrow(QLabel("New glyph"), None,
                      button("A–Z", "Add separate capitals (copies of the lowercase to edit)", self._add_capitals),
                      button("+", "Add glyphs for one or more characters", self._new_glyph)))
        side.add(small("Unicase: a missing capital uses its lowercase glyph when you type or export."))
        return side

    # ------------------------------------------------------------------
    # centre
    # ------------------------------------------------------------------
    def _build_center(self):
        center = VBox(None, margins=(14, 10, 14, 10), spacing=8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(section("03"))
        head.addWidget(header("Editor"))
        self.target_lbl = small("")
        self.target_lbl.setWordWrap(False)
        head.addWidget(self.target_lbl)
        head.addStretch(1)
        self.ghost_btn = button("Ghost", "Show a reference letter behind the grid (G)", self._toggle_ghost, checkable=True)
        self.grid_btn = button("Grid", "Show the grid and counter tracks", self._toggle_grid, checkable=True)
        self.grid_btn.setChecked(True)
        head.addWidget(self.ghost_btn)
        head.addWidget(self.grid_btn)
        head.addWidget(button("Fit", "Reset zoom and pan (Ctrl+0)", lambda: self.canvas.reset_view()))
        center.lay.addLayout(head)

        frame = QFrame()
        frame.setObjectName("editorFrame")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(2, 2, 2, 2)
        self.canvas = EditorCanvas(self.state)
        fl.addWidget(self.canvas)
        center.lay.addWidget(frame, 1)

        center.add(self._build_toolbar())

        test = QWidget()
        test.setObjectName("toolbar")
        test.setAttribute(Qt.WA_StyledBackground, True)
        tl = QHBoxLayout(test)
        tl.setContentsMargins(10, 6, 10, 6)
        lab = QLabel("Test")
        lab.setStyleSheet("color:#F1F0EA; font-weight:600;")
        tl.addWidget(lab)
        self.test_edit = QLineEdit()
        self.test_edit.setPlaceholderText("type to test the font")
        self.test_edit.textChanged.connect(self._test_text_changed)
        tl.addWidget(self.test_edit, 1)
        tl.addWidget(button("Make wordmark", "Turn the test text into a new wordmark", self._wordmark_from_test, name="accent"))
        center.add(test)
        self.preview = PreviewStrip(self.state, self._pick_from_preview)
        self.preview.setFixedHeight(120)
        center.add(self.preview)
        return center

    def _build_toolbar(self):
        bar = QWidget()
        bar.setObjectName("toolbar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        self.tool_group = QButtonGroup(self)
        self.tool_btns = {}
        for key, label, tip in (("paint", "Paint", "Paint cells with the chosen shape (B). Click a cell that already has the shape to erase; right-drag erases."),
                                ("erase", "Erase", "Erase cells (E)"),
                                ("select", "Select", "Select cells (V). Drag a box; Shift adds. Then pick a shape to apply, Delete to clear."),
                                ("split", "Split", "Cut a gap between two cells (X). Click near an inner edge.")):
            b = button(label, tip, lambda _=False, k=key: self._set_tool(k), checkable=True)
            self.tool_group.addButton(b)
            self.tool_btns[key] = b
            lay.addWidget(b)
        lay.addSpacing(10)
        pal = QWidget()
        grid = QGridLayout(pal)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        self.shape_group = QButtonGroup(self)
        self.shape_btns = {}
        order = [["full", "tri_tl", "tri_tr", "round_tl", "round_tr", "inner_tl", "inner_tr", "half_t", "half_l"],
                 [None, "tri_bl", "tri_br", "round_bl", "round_br", "inner_bl", "inner_br", "half_b", "half_r"]]
        for r, row in enumerate(order):
            for c, shp in enumerate(row):
                if shp is None:
                    continue
                b = QToolButton()
                b.setCheckable(True)
                b.setAutoRaise(True)
                b.setIconSize(QSize(20, 20))
                b.setFixedSize(26, 26)
                b.setToolTip(SHAPE_LABELS[shp] + ("\nWith cells selected, applies to all of them." ))
                b.clicked.connect(lambda _=False, s=shp: self._pick_shape(s))
                self.shape_group.addButton(b)
                self.shape_btns[shp] = b
                grid.addWidget(b, r, c, 2 if shp == "full" else 1, 1)
        lay.addWidget(pal)
        lay.addSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(hrow(button("Flip H", "Flip the selection (or whole glyph) horizontally (H)", lambda: self._flip(True)),
                           button("Flip V", "Flip the selection (or whole glyph) vertically (Shift+H)", lambda: self._flip(False))))
        col.addWidget(hrow(button("Copy", "Copy selected cells (Ctrl+C)", self._copy_cells),
                           button("Paste", "Paste cells at the hovered cell (Ctrl+V)", self._paste_cells),
                           button("Clear", "Clear the selected cells (Delete)", self._clear_selection)))
        lay.addLayout(col)
        lay.addStretch(1)
        return bar

    # ------------------------------------------------------------------
    # right side
    # ------------------------------------------------------------------
    def _slider(self, attr, label, lo, hi, unit, step=1.0, dark=False):
        s = TickSlider(label, lo, hi, getattr(self.state.font.params, attr), unit, step,
                       default=getattr(FontParams(), attr), dark=dark)
        s.pressed.connect(lambda a=attr: self.state.checkpoint("param:" + a))
        s.valueChanged.connect(lambda v, a=attr: self._set_param(a, v))
        s.released.connect(self.state.end_gesture)
        self._param_sliders[attr] = s
        self._all_sliders.append(s)
        return s

    def _build_right(self):
        outer = QWidget()
        outer.setObjectName("right")
        outer.setAttribute(Qt.WA_StyledBackground, True)
        outer.setFixedWidth(330)
        ol = QVBoxLayout(outer)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = VBox(None, margins=(14, 12, 14, 12), spacing=4)
        body.add(hrow(section("04"), header("Font"), None, spacing=8))
        body.add(small("Applies to every glyph and wordmark."))
        body.add(section("Cell"))
        body.add(self._slider("cell_w", "Stroke width", 10, 400, "u"))
        body.add(self._slider("cell_h", "Stroke height", 10, 400, "u"))
        body.add(section("Counter"))
        body.add(self._slider("counter_w", "Width", 5, 800, "%"))
        body.add(self._slider("counter_h", "Height", 5, 800, "%"))
        body.add(section("Form"))
        body.add(self._slider("round_outer", "Round outer", 0, 500, "%"))
        body.add(self._slider("round_inner", "Round inner", 0, 500, "%"))
        body.add(self._slider("chamfer_w", "Chamfer W", 0, 100, "%"))
        body.add(self._slider("chamfer_h", "Chamfer H", 0, 100, "%"))
        body.add(self._slider("chamfer_in", "Chamfer inner", 0, 100, "%"))
        self.corner_btns = []
        for i, (label, tip) in enumerate((("Square", "Corner cells stay square"),
                                          ("Round", "Cells at the outer corner of a bend are drawn as quarter circles"),
                                          ("Cut", "Cells at the outer corner of a bend are cut diagonally"))):
            b = button(label, tip, lambda _=False, v=i: self._set_corner(v), checkable=True)
            self.corner_btns.append(b)
        clab = QLabel("Corner cells")
        body.add(hrow(clab, None, *self.corner_btns))
        body.add(self._slider("split_gap", "Split gap", 0, 120, "u"))
        body.add(section("Effects"))
        body.add(self._slider("weight", "Weight", -40, 80, "u"))
        body.add(self._slider("cell_gap", "Cell gap", 0, 60, "u"))
        body.add(self._slider("outline", "Outline", 0, 60, "u"))
        body.add(self._slider("inline", "Inline", 0, 40, "u"))
        body.add(self._slider("stripes", "Stripes", 0, 16, ""))
        body.add(self._slider("stripe_gap", "Stripe gap", 5, 95, "%"))
        body.add(self._slider("stripe_reach", "Stripe reach", 5, 100, "%"))
        body.add(section("Shadow"))
        body.add(self._slider("shadow_x", "Offset X", -150, 150, "u"))
        body.add(self._slider("shadow_y", "Offset Y", -150, 150, "u"))
        body.add(self._slider("shadow_gap", "Gap", 0, 40, "u"))
        body.add(section("Slant"))
        body.add(self._slider("slant_v", "Verticals", -45, 45, "°"))
        body.add(self._slider("slant_h", "Horizontals", -30, 30, "°"))
        body.add(section("Spacing"))
        body.add(self._slider("tracking", "Tracking", -150, 500, "u"))
        body.add(section("Rows"))
        self.rows_above = Stepper("Above baseline", lambda: self._rows("above", -1), lambda: self._rows("above", 1))
        self.rows_below = Stepper("Below baseline", lambda: self._rows("below", -1), lambda: self._rows("below", 1))
        self.rows_xh = Stepper("x-height rows", lambda: self._rows("xh", -1), lambda: self._rows("xh", 1))
        body.add(self.rows_above, self.rows_below, self.rows_xh)
        body.add(small("Click a row handle (left of the grid) to switch it between stroke ■ and counter □. Rows are shared by all glyphs."))
        body.lay.addStretch(1)
        scroll.setWidget(body)
        ol.addWidget(scroll, 1)
        ol.addWidget(self._build_dark_panel())
        return outer

    def _build_dark_panel(self):
        dark = VBox("dark", margins=(14, 10, 14, 12), spacing=5)
        # wordmark part
        self.wm_box = QWidget()
        wl = QVBoxLayout(self.wm_box)
        wl.setContentsMargins(0, 0, 0, 6)
        wl.setSpacing(4)
        h = header("Wordmark")
        wl.addWidget(h)
        self.wm_name = QLineEdit()
        self.wm_name.setPlaceholderText("name")
        self.wm_name.editingFinished.connect(self._wm_rename)
        self.wm_text = QLineEdit()
        self.wm_text.setPlaceholderText("text")
        self.wm_text.textEdited.connect(self._wm_text)
        wl.addWidget(hrow(QLabel("Name"), self.wm_name, spacing=8))
        wl.addWidget(hrow(QLabel("Text"), self.wm_text, spacing=8))
        self.wm_track = TickSlider("Tracking", -300, 600, 0, "u", dark=True)
        self.wm_track.pressed.connect(lambda: self.state.checkpoint("wm-track"))
        self.wm_track.valueChanged.connect(self._wm_tracking)
        self.wm_track.released.connect(self.state.end_gesture)
        self.wm_kern = TickSlider("Kern before letter", -600, 600, 0, "u", dark=True)
        self.wm_kern.pressed.connect(lambda: self.state.checkpoint("wm-kern"))
        self.wm_kern.valueChanged.connect(self._wm_kerning)
        self.wm_kern.released.connect(self.state.end_gesture)
        self._all_sliders += [self.wm_track, self.wm_kern]
        wl.addWidget(self.wm_track)
        wl.addWidget(self.wm_kern)
        self.unlink_btn = button("Unlink letter", "Give this letter its own local copy, so edits stay in this wordmark", self._toggle_link)
        self.invert_chk = QCheckBox("Inverted")
        self.invert_chk.toggled.connect(self._wm_invert)
        wl.addWidget(hrow(self.unlink_btn, self.invert_chk, None, spacing=8))
        wl.addWidget(hrow(button("Duplicate", "", self._wm_duplicate), button("Delete", "", self._wm_delete, name="accent"),
                          button("Save SVG", "", lambda: self._save_svg(True)),
                          button("PNG", "Save as PNG", self._wm_png), button("Copy", "Copy SVG", lambda: self._copy_svg(True)), None))
        dark.add(self.wm_box)

        # glyph part
        dark.add(header("Glyph"))
        self.glyph_char = QLineEdit()
        self.glyph_char.setMaxLength(1)
        self.glyph_char.setFixedWidth(40)
        self.glyph_char.setToolTip("Change which character this glyph draws")
        self.glyph_char.editingFinished.connect(self._rename_glyph)
        self.glyph_info = small("")
        dark.add(hrow(QLabel("Character"), self.glyph_char, self.glyph_info, None, spacing=8))
        self.cols_step = Stepper("Columns", self._col_remove, self._col_add,
                                 extra=button("+ left", "Add a column on the left", self._col_add_left))
        dark.add(self.cols_step)
        self.glyph_track = TickSlider("Tracking", -300, 500, 0, "u", dark=True)
        self.glyph_track.pressed.connect(lambda: self.state.checkpoint("glyph-track"))
        self.glyph_track.valueChanged.connect(self._glyph_tracking)
        self.glyph_track.released.connect(self.state.end_gesture)
        self._all_sliders.append(self.glyph_track)
        dark.add(self.glyph_track)
        dark.add(hrow(button("Duplicate", "Copy this glyph to another character", self._glyph_duplicate),
                      button("Clear", "Remove every cell", self._glyph_clear),
                      button("Delete", "Delete the glyph", self._glyph_delete, name="accent"), None))
        dark.add(hrow(button("Save SVG", "", lambda: self._save_svg(False)),
                      button("Copy SVG", "", lambda: self._copy_svg(False)), None))
        return dark

    # ------------------------------------------------------------------
    # shortcuts
    # ------------------------------------------------------------------
    def _install_shortcuts(self):
        def sc(keys, fn):
            for k in (keys if isinstance(keys, (list, tuple)) else [keys]):
                s = QShortcut(QKeySequence(k), self)
                s.activated.connect(fn)

        sc("Ctrl+Z", self.state.undo)
        sc(["Ctrl+Y", "Ctrl+Shift+Z"], self.state.redo)
        sc("Ctrl+S", self._save)
        sc("Ctrl+Shift+S", self._save_as)
        sc("Ctrl+O", self._open)
        sc("Ctrl+N", self._new_font)
        sc("Ctrl+0", lambda: self.canvas.reset_view())
        sc("Ctrl+T", self._open_styles)
        sc("B", lambda: self._set_tool("paint"))
        sc("E", lambda: self._set_tool("erase"))
        sc("V", lambda: self._set_tool("select"))
        sc("X", lambda: self._set_tool("split"))
        sc("G", lambda: (self.ghost_btn.toggle(), self._toggle_ghost()))
        sc("H", lambda: self._flip(True))
        sc("Shift+H", lambda: self._flip(False))
        sc(["Delete", "Backspace"], self._clear_selection)
        sc("Escape", self._escape)
        sc("Ctrl+A", self._select_all)
        sc("Ctrl+C", self._copy_cells)
        sc("Ctrl+V", self._paste_cells)
        sc("Alt+Left", lambda: self._nudge(-1, 0))
        sc("Alt+Right", lambda: self._nudge(1, 0))
        sc("Alt+Up", lambda: self._nudge(0, -1))
        sc("Alt+Down", lambda: self._nudge(0, 1))
        sc("]", lambda: self._step_glyph(1))
        sc("[", lambda: self._step_glyph(-1))
        for i, shp in enumerate(["full", "tri_tl", "tri_tr", "tri_bl", "tri_br", "round_tl", "round_tr", "round_bl", "round_br"]):
            sc(str(i + 1), lambda s=shp: self._pick_shape(s))

    def _show_help(self):
        QMessageBox.information(self, "FreeGlyph shortcuts", (
            "TOOLS\n"
            "  B  Paint     E  Erase     V  Select     X  Split\n"
            "  1–9  pick a shape (full, triangles, rounded corners)\n\n"
            "PAINT\n"
            "  Click/drag to paint · click a cell with the same shape to erase · right-drag erases\n\n"
            "SELECT\n"
            "  Drag a box · Shift adds · Ctrl+click removes · Ctrl+A all\n"
            "  Pick a shape to apply it · Delete clears · H / Shift+H flip · Ctrl+C / Ctrl+V\n"
            "  Alt+arrows move the selection (or the whole glyph) one cell\n\n"
            "SLIDERS\n"
            "  Drag · click then wheel / arrows · right-click to type a value · double-click resets\n\n"
            "GRID\n"
            "  Click a column handle (above) or row handle (left) to switch stroke ■ / counter □\n"
            "  Right-click a handle for insert / delete / select\n\n"
            "VIEW\n"
            "  Wheel zoom · Space+drag or middle-drag to pan · Ctrl+0 fit · G ghost letter\n"
            "  [ and ] previous / next glyph\n\n"
            "STYLES\n"
            "  Ctrl+T opens the style browser: apply a style to this font, or start a new font from a set\n\n"
            "FILE\n"
            "  Ctrl+N new · Ctrl+O open · Ctrl+S save · Ctrl+Z / Ctrl+Y undo / redo\n"
            "  Your work is also autosaved and restored on the next start."))

    # ------------------------------------------------------------------
    # change handling
    # ------------------------------------------------------------------
    def _on_changed(self, kind: str):
        st = self.state
        self.canvas.update()
        self.preview.update()
        self.undo_btn.setEnabled(st.can_undo())
        self.redo_btn.setEnabled(st.can_redo())
        if kind in ("glyph", "font", "structure", "all"):
            self._thumb_timer.start()
            self._autosave_timer.start()
        if kind in ("target", "active"):
            self._thumb_timer.start()
        if kind in ("font", "all"):
            self._sync_font_controls()
        if kind in ("all", "structure"):
            self._refresh_lists(force=True)
        self._sync_target_controls()
        self._update_status()

    def _update_status(self):
        st = self.state
        name = os.path.basename(st.path) if st.path else "not saved to a file"
        mark = "● Unsaved changes" if st.dirty else ("● Saved" if st.path else "● No changes")
        self.status_lbl.setText(f"{mark}   ·   {name}")
        self.setWindowTitle(f"FreeGlyph — {st.font.name}{' *' if st.dirty else ''}")

    def _sync_font_controls(self):
        f = self.state.font
        self._building = True
        for attr, s in self._param_sliders.items():
            s.setValue(getattr(f.params, attr))
        self.rows_above.set(len(f.rows_above))
        self.rows_below.set(len(f.rows_below))
        self.rows_xh.set(f.xheight_rows)
        for i, b in enumerate(self.corner_btns):
            b.setChecked(int(round(f.params.corner)) == i)
        if self.name_edit.text() != f.name:
            self.name_edit.setText(f.name)
        if self.test_edit.text() != f.test_text:
            self.test_edit.setText(f.test_text)
        self._building = False
        self._update_title()

    def _sync_target_controls(self):
        st = self.state
        self._building = True
        wm = st.wordmark()
        g = st.glyph()
        self.wm_box.setVisible(wm is not None)
        if wm is not None:
            if self.wm_name.text() != wm.name and not self.wm_name.hasFocus():
                self.wm_name.setText(wm.name)
            if self.wm_text.text() != wm.text and not self.wm_text.hasFocus():
                self.wm_text.setText(wm.text)
            self.wm_track.setValue(wm.tracking)
            self.wm_kern.setValue(wm.kerns.get(st.active, 0.0))
            self.wm_kern.setEnabled(st.active > 0)
            self.unlink_btn.setText("Relink letter" if st.active in wm.overrides else "Unlink letter")
            self.unlink_btn.setEnabled(g is not None)
            self.invert_chk.setChecked(wm.inverted)
            letter = wm.text[st.active] if wm.text and st.active < len(wm.text) else ""
            self.target_lbl.setText(f"WORDMARK  “{wm.name}”  ·  {len(wm.text)} letters  ·  editing “{letter}”"
                                    + ("  (unlinked copy)" if st.active in wm.overrides else
                                       ("  (shared glyph: edits change every use)" if letter.strip() else "")))
        else:
            self.target_lbl.setText(f"GLYPH  “{st.target[1]}”" if g is not None else "")
        has_g = g is not None
        for w in (self.glyph_char, self.cols_step, self.glyph_track):
            w.setEnabled(has_g)
        if g is not None:
            if not self.glyph_char.hasFocus():
                self.glyph_char.setText(g.char)
            self.cols_step.set(len(g.cols))
            self.glyph_track.setValue(g.tracking)
            uses = st.link_count(g.char)
            self.glyph_info.setText(f"U+{ord(g.char):04X}" + (f" · in {uses} wordmark letter{'s' if uses != 1 else ''}" if uses else "")
                                    if len(g.char) == 1 else "")
        self.tool_btns[st.tool].setChecked(True)
        if st.shape in self.shape_btns:
            self.shape_btns[st.shape].setChecked(True)
        self._building = False

    def _update_title(self):
        st = self.state
        f = st.font
        # drawn with your font once it has the letters; until then with the starter alphabet
        if not all((g := f.lookup(ch)) is not None and g.cells for ch in "freeglyph"):
            if not hasattr(self, "_title_font"):
                self._title_font = make_font("Block")
            f = self._title_font
        path, width = text_path(f, st.cache, "freeglyph")
        pm = render_path_pixmap(path, QSize(280, 64), QColor("#141414"), None, f, width, pad=0.04)
        self.title_lbl.setPixmap(pm)

    def _refresh_lists(self, force: bool = False):
        st = self.state
        f = st.font
        fkey = st.cache.font_key(f)
        th = st.theme
        accent = QColor(th.accent)
        ink = QColor("#141414")
        # glyph tiles
        chars = [c for c in f.order if c in f.glyphs]
        current = [self.glyph_list.item(i).data(Qt.UserRole) for i in range(self.glyph_list.count())]
        if force or current != chars:
            self.glyph_list.clear()
            for ch in chars:
                it = QListWidgetItem()
                it.setData(Qt.UserRole, ch)
                it.setToolTip(f"“{ch}”  U+{ord(ch):04X}" if len(ch) == 1 else ch)
                it.setSizeHint(QSize(52, 62))
                self.glyph_list.addItem(it)
        for i in range(self.glyph_list.count()):
            it = self.glyph_list.item(i)
            ch = it.data(Qt.UserRole)
            g = f.glyphs.get(ch)
            if g is None:
                continue
            sel = st.target == ("glyph", ch)
            it.setIcon(QIcon(self._glyph_tile(g, fkey, sel)))
        # wordmark tiles
        if force or self.wm_list.count() != len(f.wordmarks):
            self.wm_list.clear()
            for i, _ in enumerate(f.wordmarks):
                it = QListWidgetItem()
                it.setData(Qt.UserRole, i)
                it.setSizeHint(QSize(266, 68))
                self.wm_list.addItem(it)
        for i in range(self.wm_list.count()):
            it = self.wm_list.item(i)
            wm = f.wordmarks[i]
            it.setToolTip(f"{wm.name}: “{wm.text}”")
            path, width = text_path(f, st.cache, wm.text, wm)
            fg, bg = (accent, ink) if wm.inverted else (ink, QColor("#F1F0EA"))
            pm = render_path_pixmap(path, QSize(262, 62), fg, bg, f, width, pad=0.1)
            sel = st.target == ("wordmark", i)
            if sel:
                p = QPainter(pm)
                pen = p.pen()
                pen.setColor(QColor("#141414"))
                pen.setWidth(4)
                p.setPen(pen)
                p.drawRect(QRectF(1, 1, 260, 60))
                p.end()
            it.setIcon(QIcon(pm))
        self._update_title()

    def _glyph_tile(self, g: Glyph, fkey, selected) -> QPixmap:
        st = self.state
        f = st.font
        from .widgets import outline_path
        from ..geometry import glyph_width
        outline = st.cache.get(f, g, fkey)
        path = outline_path(outline.contours)
        bg = QColor("#141414") if selected else QColor("#F1F0EA")
        fg = QColor(st.theme.accent) if selected else QColor("#141414")
        pm = render_path_pixmap(path, QSize(46, 56), fg, bg, f, glyph_width(f, g), pad=0.14)
        p = QPainter(pm)
        p.setPen(QColor("#8A887F") if not selected else QColor(st.theme.accent))
        fnt = QFont(p.font())
        fnt.setPointSizeF(6.5)
        p.setFont(fnt)
        p.drawText(QRectF(3, 1, 40, 10), Qt.AlignLeft, g.char if g.char != " " else "space")
        p.end()
        return pm

    def _apply_theme(self):
        th = self.state.theme
        QApplication.instance().setStyleSheet(th.stylesheet())
        ink = QColor(th.ink)
        for s in self._all_sliders:
            s.set_colors(QColor(th.panel_ink) if s.dark else ink, QColor(th.accent))
        pal_fg, pal_bg = QColor("#F1F0EA"), QColor("#141414")
        for shp, b in self.shape_btns.items():
            b.setIcon(shape_icon(shp, 20, pal_fg, pal_bg))
            b.setStyleSheet(f"QToolButton {{ background:#141414; border:1px solid #333; }}"
                            f"QToolButton:checked {{ background:{th.accent}; border:2px solid {th.accent}; }}"
                            f"QToolButton:hover {{ border:1px solid {th.accent}; }}")
        self.light_btn.setChecked(not th.dark)
        self.dark_btn.setChecked(th.dark)
        self._refresh_lists(force=True)
        self.canvas.update()
        self.preview.update()

    def _set_dark(self, dark: bool):
        self.state.theme.dark = dark
        self._apply_theme()

    def _set_accent(self, color: str):
        self.state.theme.accent = color
        self._apply_theme()

    # ------------------------------------------------------------------
    # tools
    # ------------------------------------------------------------------
    def _set_tool(self, tool: str):
        self.state.tool = tool
        self.tool_btns[tool].setChecked(True)
        self.canvas.update()

    def _pick_shape(self, shape: str):
        st = self.state
        st.shape = shape
        self.shape_btns[shape].setChecked(True)
        if st.selection:
            st.checkpoint()
            insts = st.instances()
            for ip, c, r in st.selection:
                if 0 <= ip < len(insts) and insts[ip][0] is not None:
                    insts[ip][0].cells[(c, r)] = shape
            st.commit("glyph")
        elif st.tool in ("erase", "split"):
            self._set_tool("paint")
        self.canvas.update()

    def _toggle_ghost(self):
        self.state.ghost = self.ghost_btn.isChecked()
        self.canvas.update()

    def _toggle_grid(self):
        self.state.show_grid = self.grid_btn.isChecked()
        self.canvas.update()

    def _escape(self):
        if self.state.selection:
            self.state.selection.clear()
            self.canvas.update()

    def _selected_by_inst(self):
        out = {}
        for ip, c, r in self.state.selection:
            out.setdefault(ip, set()).add((c, r))
        return out

    def _active_inst(self):
        st = self.state
        insts = st.instances()
        if st.wordmark() is None:
            return (0, insts[0][0]) if insts and insts[0][0] is not None else (None, None)
        for ip, it in enumerate(insts):
            if it[2] == st.active:
                return ip, it[0]
        return None, None

    def _clear_selection(self):
        st = self.state
        if not st.selection:
            return
        st.checkpoint()
        insts = st.instances()
        for ip, c, r in st.selection:
            if 0 <= ip < len(insts) and insts[ip][0] is not None:
                insts[ip][0].cells.pop((c, r), None)
        st.commit("glyph")

    def _select_all(self):
        st = self.state
        ip, g = self._active_inst()
        if g is None:
            return
        self._set_tool("select")
        st.selection = {(ip, c, k) for c in range(len(g.cols)) for k in st.font.row_keys()}
        st.changed.emit("selection")

    def _flip(self, horizontal: bool):
        st = self.state
        keys = st.font.row_keys()
        sel = self._selected_by_inst()
        insts = st.instances()
        if not sel:
            ip, g = self._active_inst()
            if g is None:
                return
            sel = {ip: {(c, k) for c in range(len(g.cols)) for k in keys}}
        st.checkpoint()
        new_sel = set()
        for ip, cells in sel.items():
            g = insts[ip][0] if 0 <= ip < len(insts) else None
            if g is None:
                continue
            cols = [c for c, _ in cells]
            idxs = [keys.index(r) for _, r in cells if r in keys]
            if not cols or not idxs:
                continue
            c0, c1 = min(cols), max(cols)
            i0, i1 = min(idxs), max(idxs)
            old = {(c, r): g.cells.get((c, r)) for c, r in cells if r in keys}
            for (c, r) in cells:
                g.cells.pop((c, r), None)
            for (c, r), shp in old.items():
                if horizontal:
                    nc, nr = c0 + c1 - c, r
                else:
                    nc, nr = c, keys[i0 + i1 - keys.index(r)]
                new_sel.add((ip, nc, nr))
                if shp is not None:
                    g.cells[(nc, nr)] = flip_shape(shp, horizontal)
            if horizontal and len(cells) == len(g.cols) * len(keys):
                # whole glyph: mirror column flags and cuts too
                n = len(g.cols)
                g.cols.reverse()
                g.cuts = {("v", n - c, r) if k == "v" else ("h", n - 1 - c, r) for k, c, r in g.cuts}
            if not horizontal and len(cells) == len(g.cols) * len(keys):
                # whole glyph: flip the cuts too ("h" marks a row's bottom edge)
                last = len(keys) - 1
                cuts = set()
                for k, c, r in g.cuts:
                    if r not in keys:
                        continue
                    j = last - keys.index(r)
                    if k == "v":
                        cuts.add(("v", c, keys[j]))
                    elif j - 1 >= 0:
                        cuts.add(("h", c, keys[j - 1]))
                g.cuts = cuts
        if st.selection:
            st.selection = new_sel
        st.commit("glyph")

    def _nudge(self, dc: int, di: int):
        """Move the selected cells (or the whole glyph) by one cell."""
        st = self.state
        keys = st.font.row_keys()
        sel = self._selected_by_inst()
        insts = st.instances()
        whole = not sel
        if whole:
            ip, g = self._active_inst()
            if g is None:
                return
            sel = {ip: set(g.cells)}
        st.checkpoint("nudge")
        new_sel = set()
        for ip, cells in sel.items():
            g = insts[ip][0] if 0 <= ip < len(insts) else None
            if g is None:
                continue
            moved = {}
            for (c, r) in cells:
                if r not in keys:
                    continue
                nc, ni = c + dc, keys.index(r) + di
                if not (0 <= nc < len(g.cols) and 0 <= ni < len(keys)):
                    moved = None      # would fall off the grid: leave this glyph alone
                    break
                moved[(c, r)] = (nc, keys[ni])
            if moved is None:
                new_sel |= {(ip, c, r) for c, r in cells}
                continue
            shapes = {src: g.cells.pop(src, None) for src in moved}
            for src, dst in moved.items():
                if shapes[src] is not None:
                    g.cells[dst] = shapes[src]
                new_sel.add((ip, *dst))
        if not whole:
            st.selection = new_sel
        st.commit("glyph")

    def _copy_cells(self):
        st = self.state
        sel = self._selected_by_inst()
        if not sel:
            return
        ip = next(iter(sel))
        insts = st.instances()
        g = insts[ip][0]
        if g is None:
            return
        keys = st.font.row_keys()
        cells = sel[ip]
        c0 = min(c for c, _ in cells)
        i0 = min(keys.index(r) for _, r in cells)
        st.clipboard = {(c - c0, keys.index(r) - i0): g.cells[(c, r)] for c, r in cells if (c, r) in g.cells}
        self.statusBar().showMessage(f"Copied {len(st.clipboard)} cells", 2000)

    def _paste_cells(self):
        st = self.state
        if not st.clipboard:
            return
        keys = st.font.row_keys()
        hover = self.canvas._hover
        if hover:
            ip, c0, r0 = hover[0], hover[1], hover[2]
        elif st.selection:
            ip = next(iter(st.selection))[0]
            c0 = min(c for i, c, _ in st.selection if i == ip)
            r0 = keys[min(keys.index(r) for i, _, r in st.selection if i == ip)]
        else:
            ip, _ = self._active_inst()
            c0, r0 = 0, keys[0]
            if ip is None:
                return
        insts = st.instances()
        g = insts[ip][0] if 0 <= ip < len(insts) else None
        if g is None:
            return
        st.checkpoint()
        i0 = keys.index(r0)
        new_sel = set()
        for (dc, di), shp in st.clipboard.items():
            c, i = c0 + dc, i0 + di
            if 0 <= c < len(g.cols) and 0 <= i < len(keys):
                g.cells[(c, keys[i])] = shp
                new_sel.add((ip, c, keys[i]))
        st.selection = new_sel
        st.commit("glyph")

    def _step_glyph(self, d: int):
        st = self.state
        chars = [c for c in st.font.order if c in st.font.glyphs]
        if not chars:
            return
        kind, val = st.target
        i = chars.index(val) if kind == "glyph" and val in chars else -1
        st.select_glyph(chars[(i + d) % len(chars)])

    # ------------------------------------------------------------------
    # font params
    # ------------------------------------------------------------------
    def _set_param(self, attr, v):
        if self._building:
            return
        setattr(self.state.font.params, attr, float(v))
        self.state.commit("font-live")
        self._thumb_timer.start()
        self._autosave_timer.start()

    def _rows(self, which, d):
        st = self.state
        f = st.font
        st.checkpoint()
        if which == "above":
            f.add_row_top() if d > 0 else f.remove_row_top()
        elif which == "below":
            f.add_row_bottom() if d > 0 else f.remove_row_bottom()
        else:
            f.xheight_rows = max(1, min(len(f.rows_above), f.xheight_rows + d))
        st.selection.clear()
        st.commit("font")

    def _rename_font(self):
        st = self.state
        name = self.name_edit.text().strip()
        if name and name != st.font.name:
            st.checkpoint()
            st.font.name = name
            st.commit("structure")

    def _test_text_changed(self, text):
        if self._building:
            return
        self.state.font.test_text = text
        self.preview.update()
        self._autosave_timer.start()

    def _pick_from_preview(self, ch):
        g = self.state.font.lookup(ch)
        if g is not None:
            self.state.select_glyph(g.char)

    # ------------------------------------------------------------------
    # glyph operations
    # ------------------------------------------------------------------
    def _new_glyph(self):
        text, ok = QInputDialog.getText(self, "New glyph", "Character(s) to add — e.g. “ß” or “ABC”:")
        if not ok or not text:
            return
        self._add_chars(text)

    def _add_chars(self, text: str, select=True):
        st = self.state
        f = st.font
        added = [ch for ch in dict.fromkeys(text) if ch not in f.glyphs and ch not in "\r\n\t"]
        if added:
            st.checkpoint()
            for ch in added:
                f.add_glyph(Glyph(ch, [False, True, False]) if ch != " " else Glyph(" ", [True]))
            st.commit("structure")
        if select:
            target = added[0] if added else text[0]
            if target in f.glyphs:
                st.select_glyph(target)

    def _create_glyph_for(self, ch):
        self._add_chars(ch)

    def _add_capitals(self):
        st = self.state
        f = st.font
        caps = [chr(c) for c in range(ord("A"), ord("Z") + 1) if chr(c) not in f.glyphs]
        if not caps:
            return
        st.checkpoint()
        for ch in caps:
            src = f.glyphs.get(ch.lower())
            g = src.clone() if src else Glyph(ch)
            g.char = ch
            f.add_glyph(g)
        st.commit("structure")
        self.statusBar().showMessage("Added capitals A–Z as copies of the lowercase; edit them to taste.", 4000)

    def _rename_glyph(self):
        st = self.state
        g = st.glyph()
        new = self.glyph_char.text()
        if g is None or not new or new == g.char:
            return
        wm = st.wordmark()
        if wm is not None and st.active in wm.overrides:
            self.glyph_char.setText(g.char)
            return
        f = st.font
        if new in f.glyphs:
            QMessageBox.warning(self, "Glyph exists", f"There is already a glyph for “{new}”.")
            self.glyph_char.setText(g.char)
            return
        st.checkpoint()
        old = g.char
        idx = f.order.index(old)
        del f.glyphs[old]
        g.char = new
        f.glyphs[new] = g
        f.order[idx] = new
        if st.target == ("glyph", old):
            st.target = ("glyph", new)
        st.commit("structure")

    def _col_add(self):
        g = self.state.glyph()
        if g is None:
            return
        self.state.checkpoint()
        g.insert_col(len(g.cols), counter=not g.cols[-1] if g.cols else False)
        self.state.commit("glyph")

    def _col_add_left(self):
        g = self.state.glyph()
        if g is None:
            return
        self.state.checkpoint()
        g.insert_col(0, counter=not g.cols[0] if g.cols else False)
        self.state.selection.clear()
        self.state.commit("glyph")

    def _col_remove(self):
        g = self.state.glyph()
        if g is None or len(g.cols) <= 1:
            return
        self.state.checkpoint()
        g.delete_col(len(g.cols) - 1)
        self.state.selection.clear()
        self.state.commit("glyph")

    def _glyph_tracking(self, v):
        g = self.state.glyph()
        if g is None or self._building:
            return
        g.tracking = float(v)
        self.state.commit("glyph")

    def _glyph_duplicate(self):
        st = self.state
        g = st.glyph()
        if g is None:
            return
        ch, ok = QInputDialog.getText(self, "Duplicate glyph", f"Copy “{g.char}” to which character?")
        if not ok or not ch:
            return
        ch = ch[0]
        f = st.font
        if ch in f.glyphs and QMessageBox.question(self, "Replace?", f"Replace the existing “{ch}”?") != QMessageBox.Yes:
            return
        st.checkpoint()
        new = g.clone()
        new.char = ch
        f.add_glyph(new)
        st.commit("structure")
        st.select_glyph(ch)

    def _glyph_clear(self):
        g = self.state.glyph()
        if g is None:
            return
        self.state.checkpoint()
        g.cells.clear()
        g.cuts.clear()
        self.state.selection.clear()
        self.state.commit("glyph")

    def _glyph_delete(self):
        st = self.state
        g = st.glyph()
        if g is None:
            return
        wm = st.wordmark()
        st.checkpoint()
        if wm is not None and st.active in wm.overrides:
            del wm.overrides[st.active]
        else:
            st.font.remove_glyph(g.char)
            if st.target[0] == "glyph":
                st._validate_target()
        st.selection.clear()
        st.commit("structure")

    # ------------------------------------------------------------------
    # wordmarks
    # ------------------------------------------------------------------
    def _new_wordmark(self):
        st = self.state
        text, ok = QInputDialog.getText(self, "New wordmark", "Wordmark text:", text=st.font.test_text.split(" ")[0] or "mark")
        if not ok or not text:
            return
        st.checkpoint()
        st.font.wordmarks.append(Wordmark(text.lower()[:24], text))
        st.commit("structure")
        st.select_wordmark(len(st.font.wordmarks) - 1)

    def _wordmark_from_test(self):
        st = self.state
        text = st.font.test_text.strip()
        if not text:
            return
        st.checkpoint()
        st.font.wordmarks.append(Wordmark(text[:24], text))
        st.commit("structure")
        st.select_wordmark(len(st.font.wordmarks) - 1)

    def _wm_rename(self):
        wm = self.state.wordmark()
        if wm is None or self.wm_name.text() == wm.name:
            return
        self.state.checkpoint()
        wm.name = self.wm_name.text()
        self.state.commit("structure")

    def _wm_text(self, text):
        st = self.state
        wm = st.wordmark()
        if wm is None:
            return
        st.checkpoint("wm-text")
        wm.set_text(text)
        st.active = max(0, min(st.active, len(text) - 1))
        st.selection.clear()
        st.commit("glyph")

    def _wm_tracking(self, v):
        wm = self.state.wordmark()
        if wm is None or self._building:
            return
        wm.tracking = float(v)
        self.state.commit("glyph")

    def _wm_kerning(self, v):
        st = self.state
        wm = st.wordmark()
        if wm is None or self._building or st.active <= 0:
            return
        if v:
            wm.kerns[st.active] = float(v)
        else:
            wm.kerns.pop(st.active, None)
        st.commit("glyph")

    def _wm_invert(self, on):
        wm = self.state.wordmark()
        if wm is None or self._building or wm.inverted == on:
            return
        self.state.checkpoint()
        wm.inverted = on
        self.state.commit("glyph")

    def _toggle_link(self):
        st = self.state
        wm = st.wordmark()
        if wm is None:
            return
        i = st.active
        st.checkpoint()
        if i in wm.overrides:
            del wm.overrides[i]
        else:
            g = st.font.lookup(wm.text[i]) if i < len(wm.text) else None
            if g is None:
                return
            wm.overrides[i] = g.clone()
        st.selection.clear()
        st.commit("glyph")

    def _wm_duplicate(self):
        st = self.state
        wm = st.wordmark()
        if wm is None:
            return
        st.checkpoint()
        dup = wm.clone()
        dup.name = wm.name + " copy"
        st.font.wordmarks.append(dup)
        st.commit("structure")
        st.select_wordmark(len(st.font.wordmarks) - 1)

    def _wm_delete(self):
        st = self.state
        wm = st.wordmark()
        if wm is None:
            return
        st.checkpoint()
        st.font.wordmarks.remove(wm)
        st.target = ("glyph", "")
        st._validate_target()
        st.commit("structure")
        st.changed.emit("target")

    # ------------------------------------------------------------------
    # svg / png
    # ------------------------------------------------------------------
    def _svg_for(self, wordmark: bool) -> tuple[str, str] | None:
        st = self.state
        if wordmark:
            wm = st.wordmark()
            if wm is None:
                return None
            fg, bg = ("#F2EE2E", "#141414") if wm.inverted else ("#141414", None)
            return text_svg(st.font, wm.text, wm, color=fg, background=bg), safe_filename(wm.name)
        g = st.glyph()
        if g is None:
            return None
        from ..export import glyph_name
        return text_svg(st.font, g.char, None), f"{safe_filename(st.font.name)}_{glyph_name(g.char)}"

    def _save_svg(self, wordmark: bool):
        res = self._svg_for(wordmark)
        if res is None:
            return
        svg, name = res
        path, _ = QFileDialog.getSaveFileName(self, "Save SVG", os.path.join(self._last_dir(), name + ".svg"), "SVG (*.svg)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(svg)
            self._remember_dir(path)
            self.statusBar().showMessage(f"Saved {path}", 4000)
        except OSError as ex:
            QMessageBox.critical(self, "Could not save", str(ex))

    def _copy_svg(self, wordmark: bool):
        res = self._svg_for(wordmark)
        if res is None:
            return
        QGuiApplication.clipboard().setText(res[0])
        self.statusBar().showMessage("SVG copied to the clipboard", 2500)

    def _wm_png(self):
        st = self.state
        wm = st.wordmark()
        if wm is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", os.path.join(self._last_dir(), safe_filename(wm.name) + ".png"), "PNG (*.png)")
        if not path:
            return
        qpath, width = text_path(st.font, st.cache, wm.text, wm)
        fg, bg = (QColor(st.theme.accent), QColor("#141414")) if wm.inverted else (QColor("#141414"), QColor(st.theme.accent))
        h = 600
        w = int(h * max(1.0, width / (st.font.ascent() + st.font.descent())) * 1.1) + 200
        pm = render_path_pixmap(qpath, QSize(w, h), fg, bg, st.font, width, pad=0.1, dpr=2.0)
        if pm.save(path):
            self._remember_dir(path)
            self.statusBar().showMessage(f"Saved {path}", 4000)
        else:
            QMessageBox.critical(self, "Could not save", f"Could not write {path}")

    def _spec_sheet(self):
        st = self.state
        f = st.font
        path, _ = QFileDialog.getSaveFileName(self, "Save spec sheet", os.path.join(self._last_dir(), safe_filename(f.name) + "_spec.png"), "PNG (*.png)")
        if not path:
            return
        W = 2400
        accent = QColor(st.theme.accent)
        ink = QColor("#141414")
        chars = [c for c in f.order if c in f.glyphs and c != " "]
        cols = 12
        tile = (W - 80) // cols - 10
        rows = (len(chars) + cols - 1) // cols
        H = 520 + rows * (tile + 10) + 120 + 260 * max(1, len(f.wordmarks)) + 120
        img = QImage(W, H, QImage.Format_ARGB32)
        img.fill(accent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        # title
        qpath, width = text_path(f, st.cache, f.name or "freeglyph")
        p.drawPixmap(40, 40, render_path_pixmap(qpath, QSize(W - 80, 300), ink, None, f, width, pad=0.02, dpr=1))
        p.setPen(ink)
        fnt = QFont("Bahnschrift", 16)
        p.setFont(fnt)
        prm = f.params
        p.drawText(QRectF(40, 360, W - 80, 120), Qt.AlignLeft | Qt.TextWordWrap,
                   f"{family_name(f)}  ·  {len(chars)} glyphs  ·  {len(f.rows_above)}+{len(f.rows_below)} rows  ·  "
                   f"stroke {prm.cell_w:g}×{prm.cell_h:g}u  ·  counter {prm.counter_w:g}%×{prm.counter_h:g}%  ·  "
                   f"round {prm.round_outer:g}/{prm.round_inner:g}%  ·  chamfer {prm.chamfer_w:g}/{prm.chamfer_h:g}%  ·  "
                   f"slant {prm.slant_v:g}°  ·  made with FreeGlyph")
        y = 460
        fkey = st.cache.font_key(f)
        from ..geometry import glyph_width
        from .widgets import outline_path
        for i, ch in enumerate(chars):
            g = f.glyphs[ch]
            x = 40 + (i % cols) * (tile + 10)
            yy = y + (i // cols) * (tile + 10)
            pm = render_path_pixmap(outline_path(st.cache.get(f, g, fkey).contours), QSize(tile - 10, tile),
                                    ink, QColor("#F1F0EA"), f, glyph_width(f, g), pad=0.15, dpr=1)
            p.drawPixmap(x, yy, pm)
            p.setFont(QFont("Bahnschrift", 10))
            p.setPen(QColor("#8A887F"))
            p.drawText(QRectF(x + 6, yy + 4, 120, 20), Qt.AlignLeft, ch)
        y += rows * (tile + 10) + 40
        qpath, width = text_path(f, st.cache, f.test_text or "the quick brown fox")
        p.drawPixmap(40, y, render_path_pixmap(qpath, QSize(W - 80, 120), ink, None, f, width, pad=0.04, dpr=1))
        y += 160
        for wm in f.wordmarks:
            qpath, width = text_path(f, st.cache, wm.text, wm)
            fg, bg = (accent, ink) if wm.inverted else (ink, QColor("#F1F0EA"))
            p.drawPixmap(40, y, render_path_pixmap(qpath, QSize(W - 80, 240), fg, bg, f, width, pad=0.12, dpr=1))
            y += 260
        p.end()
        if img.save(path):
            self._remember_dir(path)
            self.statusBar().showMessage(f"Saved spec sheet {path}", 5000)
        else:
            QMessageBox.critical(self, "Could not save", f"Could not write {path}")

    # ------------------------------------------------------------------
    # files
    # ------------------------------------------------------------------
    def _last_dir(self) -> str:
        d = self.settings.value("last_dir", "")
        return d if d and os.path.isdir(d) else os.path.expanduser("~")

    def _remember_dir(self, path: str):
        self.settings.setValue("last_dir", os.path.dirname(path))

    def _confirm_discard(self) -> bool:
        """Before replacing the open font: offer to save it if it has unsaved changes."""
        st = self.state
        if not st.dirty or not any(g.cells for g in st.font.glyphs.values()):
            return True
        ans = QMessageBox.question(
            self, "Unsaved changes",
            f"“{st.font.name}” has changes that are not saved to a file.\nSave it before replacing it?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if ans == QMessageBox.Cancel:
            return False
        if ans == QMessageBox.Save:
            self._save()
            return not st.dirty
        return True

    def _new_font(self):
        if not self._confirm_discard():
            return
        self._load_font(make_font("Block", "untitled"), None)
        # a blank font: keep rows, remove drawings
        f = self.state.font
        for g in f.glyphs.values():
            g.cells.clear()
        f.wordmarks = [Wordmark("headline", "untitled")]
        self.state.changed.emit("all")

    def _open_styles(self):
        from .styles import StylesDialog
        dlg = getattr(self, "_styles_dlg", None)
        if dlg is None:
            dlg = self._styles_dlg = StylesDialog(self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def apply_style(self, params: dict, groups: list[str] | None = None, label: str = ""):
        """Set the sliders to a style, keeping every glyph and wordmark."""
        st = self.state
        st.checkpoint()
        apply_style_params(st.font.params, params, groups)
        st.commit("font")
        if label:
            self.statusBar().showMessage(f"Applied style “{label}” — Ctrl+Z to undo", 4000)

    def new_from_set(self, preset: str, name: str | None = None, params: dict | None = None):
        """Start a new font from a built-in set (optionally restyled with saved params)."""
        if not self._confirm_discard():
            return
        font = make_font(preset, (name or preset).lower())
        if params:
            apply_style_params(font.params, params)
        self._load_font(font, None)

    def _new_from_preset(self, preset: str):
        self.new_from_set(preset)

    def _set_corner(self, value: int):
        st = self.state
        if int(round(st.font.params.corner)) == value:
            self._sync_font_controls()
            return
        st.checkpoint()
        st.font.params.corner = float(value)
        st.commit("font")

    def _load_font(self, font: Font, path: str | None):
        st = self.state
        st.set_font(font, path)
        st.mark_dirty(False)
        self.canvas.reset_view()
        self._autosave_timer.start()

    def _open(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open font", self._last_dir(), FILE_FILTER + ";;All files (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                font = Font.loads(fh.read())
        except Exception as ex:
            QMessageBox.critical(self, "Could not open", f"{os.path.basename(path)} is not a FreeGlyph font.\n\n{ex}")
            return
        self._remember_dir(path)
        self._load_font(font, path)
        self.state.mark_dirty(False)
        self.settings.setValue("last_path", path)

    def _save(self):
        if not self.state.path:
            self._save_as()
            return
        self._write(self.state.path)

    def _save_as(self):
        f = self.state.font
        path, _ = QFileDialog.getSaveFileName(self, "Save font", os.path.join(self._last_dir(), safe_filename(f.name) + ".freeglyph"), FILE_FILTER)
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".freeglyph"
        self._write(path)

    def _write(self, path: str):
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(self.state.font.dumps())
            os.replace(tmp, path)
        except OSError as ex:
            QMessageBox.critical(self, "Could not save", str(ex))
            return
        self.state.path = path
        self._remember_dir(path)
        self.settings.setValue("last_path", path)
        self.state.mark_dirty(False)
        self._update_status()
        self.statusBar().showMessage(f"Saved {path}", 3000)

    def _export_font(self, fmt: str):
        st = self.state
        f = st.font
        if not any(g.cells for g in f.glyphs.values()):
            QMessageBox.information(self, "Nothing to export", "Draw at least one glyph first.")
            return
        default = os.path.join(self._last_dir(), safe_filename(family_name(f)) + "." + fmt)
        path, _ = QFileDialog.getSaveFileName(self, f"Export {fmt.upper()}", default,
                                              "TrueType font (*.ttf)" if fmt == "ttf" else "OpenType font (*.otf)")
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            build_font(f, path, fmt)
        except Exception as ex:
            QApplication.restoreOverrideCursor()
            traceback.print_exc()
            QMessageBox.critical(self, "Export failed", f"{type(ex).__name__}: {ex}")
            return
        QApplication.restoreOverrideCursor()
        self._remember_dir(path)
        QMessageBox.information(self, "Font exported",
                                f"Saved {os.path.basename(path)}\n\nFamily: {family_name(f)}\n"
                                f"Double-click the file and choose Install to use it in any app.\n"
                                f"Capitals that are not drawn map to the lowercase glyphs.")

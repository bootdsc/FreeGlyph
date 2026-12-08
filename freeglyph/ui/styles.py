"""The style browser: every built-in set and your saved styles, as live samples."""
from __future__ import annotations

import json

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QGridLayout, QHBoxLayout, QInputDialog,
                               QLabel, QMessageBox, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from ..geometry import OutlineCache
from ..model import FontParams
from ..presets import (CATEGORIES, GROUPS, PRESETS, apply_style, full_params, load_user_styles,
                       save_user_styles)
from ..starter import make_font
from .widgets import button, render_path_pixmap, small, text_path

THUMB = QSize(228, 78)
COLS = 4
_pixmaps: dict[str, object] = {}


def _describe(params: dict) -> str:
    """Short human summary of what makes a style different from the defaults."""
    d = FontParams().to_json()
    f = full_params(params)
    bits = []
    if f["corner"] == 1:
        bits.append("round corner cells")
    if f["corner"] == 2:
        bits.append("cut corner cells")
    if f["round_outer"] or f["round_inner"]:
        bits.append("rounded")
    if f["chamfer_w"] or f["chamfer_h"] or f["chamfer_in"]:
        bits.append("chamfered")
    if f["slant_v"] or f["slant_h"]:
        bits.append("slanted")
    if f["cell_gap"]:
        bits.append("cell gaps")
    if f["outline"]:
        bits.append("outline")
    if f["inline"]:
        bits.append("inline")
    if f["stripes"]:
        bits.append("stripes")
    if f["shadow_x"] or f["shadow_y"]:
        bits.append("shadow")
    if f["weight"]:
        bits.append("weight %+g" % f["weight"])
    bits.append(f"stroke {f['cell_w']:g}×{f['cell_h']:g}, counter {f['counter_w']:g}×{f['counter_h']:g}%")
    return " · ".join(bits)


class StylesDialog(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("FreeGlyph styles")
        self.resize(1040, 760)
        self.user = load_user_styles()
        self.selected: str | None = None
        self.category = "All"
        self._queue: list[str] = []
        self._cards: dict[str, QToolButton] = {}
        self._timer = QTimer(self, interval=0, timeout=self._render_next)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)
        head = QLabel(f"Styles  ·  {len(PRESETS)} built-in sets")
        head.setObjectName("h2")
        root.addWidget(head)
        root.addWidget(small("A style is a group of slider settings. Apply one to the font you are working on "
                             "(your glyphs are kept), or start a new font from the whole set."))

        cats = QHBoxLayout()
        cats.setSpacing(3)
        self.cat_group = QButtonGroup(self)
        for name in ["All"] + CATEGORIES + ["Mine"]:
            b = button(name, "", lambda _=False, n=name: self._set_category(n), checkable=True)
            self.cat_group.addButton(b)
            b.setChecked(name == "All")
            cats.addWidget(b)
        cats.addStretch(1)
        root.addLayout(cats)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        self.scroll.setWidget(self.grid_host)
        root.addWidget(self.scroll, 1)
        self.card_group = QButtonGroup(self)

        self.info = QLabel("Pick a style.")
        self.info.setWordWrap(True)
        root.addWidget(self.info)

        scope = QHBoxLayout()
        scope.setSpacing(12)
        scope.addWidget(QLabel("Apply:"))
        self.scope_checks: dict[str, QCheckBox] = {}
        for g in GROUPS:
            cb = QCheckBox(g.replace("&", "&&"))
            cb.setChecked(True)
            cb.setToolTip("Sliders in this group: " + ", ".join(k.replace("_", " ") for k in GROUPS[g]))
            self.scope_checks[g] = cb
            scope.addWidget(cb)
        scope.addStretch(1)
        root.addLayout(scope)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.apply_btn = button("Apply style to this font", "Set the sliders to this style. Your glyphs and wordmarks are kept. "
                                "Double-clicking a style does the same.", self._apply, name="accent")
        self.new_btn = button("New font from this set", "Start a new font: this style plus its starter alphabet", self._new_font)
        self.save_btn = button("Save current style…", "Save the current slider settings as your own style", self._save_current)
        self.del_btn = button("Delete", "Delete this saved style", self._delete)
        for b in (self.apply_btn, self.new_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.save_btn)
        row.addWidget(self.del_btn)
        row.addWidget(button("Close", "", self.close))
        root.addLayout(row)
        self._rebuild()

    # ------------------------------------------------------------------
    def _all(self) -> list[tuple[str, str]]:
        """[(key, category)]; user styles are keyed 'user:<name>'."""
        out = [(n, spec["category"]) for n, spec in PRESETS.items()]
        out += [("user:" + n, "Mine") for n in self.user]
        return out

    def _params(self, key: str) -> dict:
        if key.startswith("user:"):
            return self.user.get(key[5:], {})
        return PRESETS[key]["params"]

    def _label(self, key: str) -> str:
        if key.startswith("user:"):
            return key[5:]
        spec = PRESETS[key]
        tags = ("  ·  CAPS" if spec["alphabet"] == "caps" else "") + ("  ·  ✂" if spec["stencil"] else "")
        return key + tags

    def _set_category(self, name: str):
        self.category = name
        self._rebuild()

    def _rebuild(self):
        th = self.main.state.theme
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                self.card_group.removeButton(w)
                w.deleteLater()
        self._cards.clear()
        keys = [k for k, cat in self._all() if self.category in ("All", cat)]
        style = (f"QToolButton {{ background:#F1F0EA; color:#141414; border:2px solid transparent; padding:4px; font-weight:600; }}"
                 f"QToolButton:hover {{ border:2px solid #141414; }}"
                 f"QToolButton:checked {{ background:{th.accent}; border:2px solid #141414; }}")
        for i, key in enumerate(keys):
            b = QToolButton()
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(THUMB)
            b.setFixedSize(THUMB.width() + 16, THUMB.height() + 34)
            b.setText(self._label(key))
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(style)
            b.setToolTip(_describe(self._params(key)))
            b.clicked.connect(lambda _=False, k=key: self._select(k))
            b.installEventFilter(self)
            b.setProperty("style_key", key)
            self.card_group.addButton(b)
            self.grid.addWidget(b, i // COLS, i % COLS)
            self._cards[key] = b
            if key in _pixmaps:
                b.setIcon(QIcon(_pixmaps[key]))
        self.grid.setRowStretch(len(keys) // COLS + 1, 1)
        self.grid.setColumnStretch(COLS, 1)
        if not keys:
            self.grid.addWidget(QLabel("No saved styles yet. Set the sliders how you like, then “Save current style…”."), 0, 0)
        self._queue = [k for k in keys if k not in _pixmaps]
        if self._queue:
            self._timer.start()
        if self.selected in self._cards:
            self._cards[self.selected].setChecked(True)
        else:
            self.selected = None
        self._update_buttons()

    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.MouseButtonDblClick and obj.property("style_key"):
            self._select(obj.property("style_key"))
            self._apply()
            return True
        return super().eventFilter(obj, ev)

    def _render_next(self):
        if not self._queue:
            self._timer.stop()
            return
        key = self._queue.pop(0)
        try:
            if key.startswith("user:"):
                font = make_font("Block")
                apply_style(font.params, self._params(key))
                text = key[5:]
            else:
                font = make_font(key)
                text = key
            text = "".join(ch for ch in text.lower() if font.lookup(ch) is not None and ch != " ")[:7] or "abc"
            path, width = text_path(font, OutlineCache(), text)
            pm = render_path_pixmap(path, THUMB, QColor("#141414"), None, font, width, pad=0.1)
            _pixmaps[key] = pm
            if key in self._cards:
                self._cards[key].setIcon(QIcon(pm))
        except Exception:        # a broken saved style must not take the browser down
            import traceback
            traceback.print_exc()

    def _select(self, key: str):
        self.selected = key
        if key in self._cards:
            self._cards[key].setChecked(True)
        extra = ""
        if not key.startswith("user:"):
            spec = PRESETS[key]
            if spec["alphabet"] == "caps":
                extra += "  Its starter alphabet is tall capitals: use “New font from this set” to get them."
            if spec["stencil"]:
                extra += "  The set comes with stencil cuts in its glyphs (new font only)."
        self.info.setText(f"<b>{self._label(key)}</b> — {_describe(self._params(key))}.{extra}")
        self._update_buttons()

    def _update_buttons(self):
        has = self.selected is not None
        self.apply_btn.setEnabled(has)
        self.new_btn.setEnabled(has)
        self.del_btn.setEnabled(has and self.selected.startswith("user:"))

    def _groups(self) -> list[str]:
        return [g for g, cb in self.scope_checks.items() if cb.isChecked()]

    def _apply(self):
        if self.selected is None:
            return
        groups = self._groups()
        if not groups:
            self.info.setText("Tick at least one group to apply.")
            return
        self.main.apply_style(self._params(self.selected), groups, self._label(self.selected))

    def _new_font(self):
        if self.selected is None:
            return
        key = self.selected
        if key.startswith("user:"):
            self.main.new_from_set("Block", key[5:], self._params(key))
        else:
            self.main.new_from_set(key)

    def _save_current(self):
        name, ok = QInputDialog.getText(self, "Save style", "Name for the current slider settings:",
                                        text=self.main.state.font.name)
        name = (name or "").strip()
        if not ok or not name:
            return
        if name in self.user and QMessageBox.question(self, "Replace?", f"Replace your saved style “{name}”?") != QMessageBox.Yes:
            return
        self.user[name] = dict(self.main.state.font.params.to_json())
        save_user_styles(self.user)
        _pixmaps.pop("user:" + name, None)
        self.selected = "user:" + name
        for b in self.cat_group.buttons():
            if b.text() == "Mine":
                b.setChecked(True)
        self._set_category("Mine")
        self._select(self.selected)

    def _delete(self):
        if not self.selected or not self.selected.startswith("user:"):
            return
        self.user.pop(self.selected[5:], None)
        save_user_styles(self.user)
        _pixmaps.pop(self.selected, None)
        self.selected = None
        self.info.setText("Deleted.")
        self._rebuild()

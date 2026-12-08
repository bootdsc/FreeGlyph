"""Application state shared by every panel, with undo/redo."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, Signal

from ..geometry import OutlineCache
from ..model import Font, Glyph, Wordmark
from .theme import Theme
from .widgets import layout

UNDO_LIMIT = 200


class State(QObject):
    # kinds: "glyph" (cells of the current target), "font" (params/rows), "structure"
    # (glyph list / wordmark list / names), "target", "view" (tool, shape, ghost, theme)
    changed = Signal(str)
    dirtyChanged = Signal(bool)

    def __init__(self, font: Font):
        super().__init__()
        self.font = font
        self.cache = OutlineCache()
        self.theme = Theme()
        self.target: tuple[str, object] = ("glyph", font.order[1] if len(font.order) > 1 else (font.order[0] if font.order else ""))
        self.tool = "paint"
        self.shape = "full"
        self.ghost = False
        self.show_grid = True
        self.selection: set[tuple[int, int, int]] = set()
        self.active = 0                      # selected letter in a wordmark
        self.clipboard: dict[tuple[int, int], str] | None = None
        self.path: str | None = None
        self.dirty = False
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._last_tag: str | None = None
        self._last_time = 0.0

    # ---- undo ------------------------------------------------------------
    def _snapshot(self) -> str:
        import json
        return json.dumps({"font": self.font.to_json(), "target": list(self.target), "active": self.active})

    def _restore(self, snap: str) -> None:
        import json
        d = json.loads(snap)
        self.font = Font.from_json(d["font"])
        kind, val = d["target"]
        self.target = (kind, val)
        self.active = d.get("active", 0)
        self.selection.clear()
        self._validate_target()

    def checkpoint(self, tag: str | None = None) -> None:
        """Record the current state before a change.  Repeated changes with the
        same tag in quick succession (a slider drag) collapse into one step."""
        now = time.monotonic()
        if tag is not None and tag == self._last_tag and now - self._last_time < 1.2:
            self._last_time = now
            return
        self._last_tag, self._last_time = tag, now
        self._undo.append(self._snapshot())
        if len(self._undo) > UNDO_LIMIT:
            self._undo.pop(0)
        self._redo.clear()

    def end_gesture(self) -> None:
        self._last_tag = None

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        self._last_tag = None
        self.mark_dirty()
        self.changed.emit("all")

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        self._last_tag = None
        self.mark_dirty()
        self.changed.emit("all")

    def reset_history(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self._last_tag = None

    # ---- change notification ---------------------------------------------
    def mark_dirty(self, value: bool = True) -> None:
        if self.dirty != value:
            self.dirty = value
            self.dirtyChanged.emit(value)

    def commit(self, kind: str) -> None:
        self.mark_dirty()
        self.changed.emit(kind)

    # ---- targets ---------------------------------------------------------
    def set_font(self, font: Font, path: str | None = None) -> None:
        self.font = font
        self.path = path
        self.target = ("glyph", "")
        self._validate_target()
        self.selection.clear()
        self.reset_history()
        self.changed.emit("all")

    def _validate_target(self) -> None:
        kind, val = self.target
        if kind == "wordmark":
            if not isinstance(val, int) or not 0 <= val < len(self.font.wordmarks):
                kind, val = "glyph", ""
            else:
                n = len(self.font.wordmarks[val].text)
                self.active = max(0, min(self.active, n - 1))
        if kind == "glyph" and val not in self.font.glyphs:
            drawn = [c for c in self.font.order if c != " "]
            val = drawn[0] if drawn else (self.font.order[0] if self.font.order else "")
        self.target = (kind, val)

    def select_glyph(self, ch: str) -> None:
        self.target = ("glyph", ch)
        self.selection.clear()
        self.active = 0
        self._validate_target()
        self.changed.emit("target")

    def select_wordmark(self, idx: int) -> None:
        self.target = ("wordmark", idx)
        self.selection.clear()
        self.active = 0
        self._validate_target()
        self.changed.emit("target")

    def wordmark(self) -> Wordmark | None:
        kind, val = self.target
        if kind == "wordmark" and isinstance(val, int) and 0 <= val < len(self.font.wordmarks):
            return self.font.wordmarks[val]
        return None

    def glyph(self) -> Glyph | None:
        """The glyph the side panel edits: the target glyph, or the active wordmark letter."""
        kind, val = self.target
        if kind == "glyph":
            return self.font.glyphs.get(val)
        wm = self.wordmark()
        if wm is None or not wm.text:
            return None
        i = max(0, min(self.active, len(wm.text) - 1))
        return wm.overrides.get(i) or self.font.lookup(wm.text[i])

    def instances(self):
        """[(glyph | None, x, index, char, is_override)] laid out on the canvas."""
        kind, val = self.target
        if kind == "glyph":
            g = self.font.glyphs.get(val)
            return [(g, 0.0, 0, val, False)] if g is not None else []
        wm = self.wordmark()
        if wm is None:
            return []
        items, _ = layout(self.font, wm.text, wm)
        return [(g, x, i, ch, i in wm.overrides) for g, x, i, ch in items]

    def link_count(self, ch: str) -> int:
        """How many places use the shared glyph for `ch` (glyph list + all wordmarks)."""
        g = self.font.lookup(ch)
        if g is None:
            return 0
        n = 0
        for wm in self.font.wordmarks:
            for i, c in enumerate(wm.text):
                if i not in wm.overrides and self.font.lookup(c) is g:
                    n += 1
        return n

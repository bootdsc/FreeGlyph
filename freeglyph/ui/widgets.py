"""Reusable widgets and render helpers."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..geometry import OutlineCache, advance, shape_polygon
from ..model import Font, Glyph, Wordmark


# --------------------------------------------------------------------------
# Rendering helpers
# --------------------------------------------------------------------------
def outline_path(contours, dx: float = 0.0) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for c in contours:
        poly = QPolygonF([QPointF(x + dx, y) for x, y in c])
        path.addPolygon(poly)
        path.closeSubpath()
    return path


def layout(font: Font, text: str, wordmark: Wordmark | None = None):
    """[(glyph or None, x, index, char)], total_width"""
    x = 0.0
    items = []
    for i, ch in enumerate(text):
        if wordmark is not None and i > 0:
            x += wordmark.tracking + wordmark.kerns.get(i, 0.0)
        g = wordmark.overrides.get(i) if wordmark is not None else None
        if g is None:
            g = font.lookup(ch)
        items.append((g, x, i, ch))
        if g is None:
            x += font.col_width(True) + font.params.tracking
        else:
            x += advance(font, g)
    if items and items[-1][0] is not None:
        x -= font.params.tracking + items[-1][0].tracking   # no trailing space
    return items, max(x, 1.0)


def text_path(font: Font, cache: OutlineCache, text: str, wordmark: Wordmark | None = None):
    fkey = cache.font_key(font)
    items, width = layout(font, text, wordmark)
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for g, x, _, _ in items:
        if g is not None:
            path.addPath(outline_path(cache.get(font, g, fkey).contours, x))
    return path, width


def render_path_pixmap(path: QPainterPath, size: QSize, color: QColor, bg: QColor | None,
                       font: Font, width: float, pad: float = 0.12, dpr: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size.width() * dpr), int(size.height() * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(bg if bg is not None else Qt.transparent)
    asc, desc = font.ascent(), font.descent()
    br = path.boundingRect()
    left = min(0.0, br.left()) if not br.isNull() else 0.0
    right = max(width, br.right()) if not br.isNull() else width
    top = max(asc, br.bottom()) if not br.isNull() else asc
    bottom = min(-desc, br.top()) if not br.isNull() else -desc
    w, h = right - left, top - bottom
    if w <= 0 or h <= 0:
        return pm
    W, H = size.width(), size.height()
    s = min(W * (1 - 2 * pad) / w, H * (1 - 2 * pad) / h)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(W / 2 - (left + w / 2) * s, H / 2 + (bottom + h / 2) * s)
    p.scale(s, -s)
    p.fillPath(path, color)
    p.end()
    return pm


def shape_icon(shape: str, size: int, fg: QColor, bg: QColor) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(bg)
    poly = shape_polygon(shape, (0, 0, 1, 1))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    m = 3
    p.translate(m, size - m)
    p.scale(size - 2 * m, -(size - 2 * m))
    p.setPen(QPen(QColor(fg.red(), fg.green(), fg.blue(), 90), 0))
    p.drawRect(QRectF(0, 0, 1, 1))
    if poly is not None:
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in poly.exterior.coords]))
        p.fillPath(path, fg)
    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------
# Tick slider
# --------------------------------------------------------------------------
class TickSlider(QWidget):
    """A labelled slider drawn as a row of ticks with a square knob."""

    valueChanged = Signal(float)
    pressed = Signal()
    released = Signal()

    def __init__(self, label: str, lo: float, hi: float, value: float, unit: str = "%",
                 step: float = 1.0, default: float | None = None, dark: bool = False, parent=None):
        super().__init__(parent)
        self.label, self.lo, self.hi, self.unit, self.step = label, lo, hi, unit, step
        self.default = value if default is None else default
        self._value = value
        self.dark = dark
        self.accent = QColor("#F2EE2E")
        self.ink = QColor("#141414")
        self._drag = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip(f"{label}: drag, or click then use the wheel / arrow keys.\n"
                        "Right-click to type a value. Double-click to reset.")

    def set_colors(self, ink: QColor, accent: QColor):
        self.ink, self.accent = ink, accent
        self.update()

    def value(self) -> float:
        return self._value

    def setValue(self, v: float, emit: bool = False):
        v = max(self.lo, min(self.hi, round(v / self.step) * self.step))
        if v != self._value:
            self._value = v
            self.update()
            if emit:
                self.valueChanged.emit(v)

    def _track(self) -> QRectF:
        return QRectF(4, 20, self.width() - 8, 14)

    def _from_x(self, x: float) -> float:
        t = self._track()
        f = (x - t.left()) / max(1.0, t.width())
        return self.lo + max(0.0, min(1.0, f)) * (self.hi - self.lo)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ink = self.ink
        f = p.font()
        f.setPointSizeF(9.5)
        p.setFont(f)
        p.setPen(ink)
        p.drawText(QRectF(4, 0, self.width() - 8, 18), Qt.AlignLeft | Qt.AlignVCenter, self.label)
        txt = f"{self._value:g}{(' ' + self.unit) if self.unit else ''}"
        p.drawText(QRectF(4, 0, self.width() - 8, 18), Qt.AlignRight | Qt.AlignVCenter, txt)
        t = self._track()
        frac = (self._value - self.lo) / (self.hi - self.lo) if self.hi > self.lo else 0
        kx = t.left() + frac * t.width()
        n = int(t.width() / 4)
        for i in range(n + 1):
            x = t.left() + i * t.width() / n
            full = x <= kx
            p.setPen(QPen(ink if full else QColor(ink.red(), ink.green(), ink.blue(), 110), 1.4 if full else 1.0))
            h = t.height() if full else t.height() * 0.6
            p.drawLine(QPointF(x, t.center().y() - h / 2), QPointF(x, t.center().y() + h / 2))
        knob = QRectF(kx - 8, t.top() - 2, 16, t.height() + 4)
        p.setPen(QPen(ink, 2))
        p.setBrush(self.accent)
        p.drawRect(knob)
        if self.hasFocus():
            p.setPen(QPen(self.accent, 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(1, 1, self.width() - 2, self.height() - 2))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = True
            self.pressed.emit()
            self.setValue(self._from_x(e.position().x()), emit=True)

    def mouseMoveEvent(self, e):
        if self._drag:
            self.setValue(self._from_x(e.position().x()), emit=True)

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self.released.emit()

    def mouseDoubleClickEvent(self, e):
        self.pressed.emit()
        self.setValue(self.default, emit=True)
        self.released.emit()

    def contextMenuEvent(self, e):
        from PySide6.QtWidgets import QInputDialog
        decimals = 0 if float(self.step).is_integer() else 2
        v, ok = QInputDialog.getDouble(self, self.label, f"{self.label} ({self.lo:g} to {self.hi:g}{' ' + self.unit if self.unit else ''}):",
                                       self._value, self.lo, self.hi, decimals)
        if ok:
            self.pressed.emit()
            self.setValue(v, emit=True)
            self.released.emit()

    def wheelEvent(self, e):
        if not self.hasFocus():
            e.ignore()      # let the panel scroll; the wheel only edits a slider you clicked
            return
        d = 1 if e.angleDelta().y() > 0 else -1
        self.pressed.emit()
        self.setValue(self._value + d * self.step, emit=True)
        self.released.emit()

    def keyPressEvent(self, e):
        big = 10 if e.modifiers() & Qt.ShiftModifier else 1
        if e.key() in (Qt.Key_Left, Qt.Key_Down):
            self.pressed.emit()
            self.setValue(self._value - self.step * big, emit=True)
        elif e.key() in (Qt.Key_Right, Qt.Key_Up):
            self.pressed.emit()
            self.setValue(self._value + self.step * big, emit=True)
        else:
            super().keyPressEvent(e)


# --------------------------------------------------------------------------
# Small layout helpers
# --------------------------------------------------------------------------
def section(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("section")
    lab.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lab


def header(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("h2")
    return lab


def small(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("small")
    lab.setWordWrap(True)
    return lab


def button(text: str, tip: str = "", slot=None, name: str | None = None, checkable=False) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if name:
        b.setObjectName(name)
    if checkable:
        b.setCheckable(True)
    if slot is not None:
        b.clicked.connect(slot)
    return b


def hrow(*widgets, spacing=4, stretch_end=False) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        else:
            lay.addWidget(x)
    if stretch_end:
        lay.addStretch(1)
    return w


class Stepper(QWidget):
    """'Label  N  [-] [+]' row."""

    def __init__(self, label: str, on_minus, on_plus, extra: QPushButton | None = None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.label = QLabel(label)
        self.value = QLabel("")
        lay.addWidget(self.label)
        lay.addWidget(self.value)
        lay.addStretch(1)
        self.minus = button("−", "Remove", on_minus)
        self.plus = button("+", "Add", on_plus)
        for b in (self.minus, self.plus):
            b.setFixedWidth(26)
            lay.addWidget(b)
        if extra is not None:
            lay.addWidget(extra)

    def set(self, v):
        self.value.setText(str(v))


class VBox(QWidget):
    def __init__(self, name: str | None = None, margins=(12, 12, 12, 12), spacing=6):
        super().__init__()
        if name:
            self.setObjectName(name)
            self.setAttribute(Qt.WA_StyledBackground, True)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*margins)
        self.lay.setSpacing(spacing)

    def add(self, *ws):
        for w in ws:
            self.lay.addWidget(w)
        return self

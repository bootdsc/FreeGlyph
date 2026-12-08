"""Records the FreeGlyph demo video by driving the real app through a hidden window.

    python tools/make_demo_video.py [output.mp4]

Needs ffmpeg on PATH.  Every frame is a grab of the actual UI: the script types
the wordmark, paints each glyph cell by cell, drags the sliders and browses
the styles, exactly as a person would.  Nothing outside a temp folder is touched.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="freeglyph-video-").replace("\\", "/")
os.environ["LOCALAPPDATA"] = TMP + "/appdata"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))

from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,  # noqa: E402
                           QPolygonF, QRadialGradient)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from freeglyph.geometry import OutlineCache, cell_rect  # noqa: E402
from freeglyph.model import Wordmark  # noqa: E402
from freeglyph.presets import PRESETS, apply_style  # noqa: E402
from freeglyph.starter import CODES, DESIGNS, TOP_KEY, make_font  # noqa: E402
from freeglyph.ui.main_window import MainWindow  # noqa: E402
from freeglyph.ui.widgets import text_path  # noqa: E402

W, H, FPS = 1920, 1080, 30
TEXT = "cyberdeck cafe"
FRAMES = TMP + "/frames"
os.makedirs(FRAMES)

NIGHT, DUSK = QColor("#0B0221"), QColor("#2A0845")
PINK, CYAN, GOLD = QColor("#FF2BD6"), QColor("#2DE2E6"), QColor("#FFD319")


def ease(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))


# --------------------------------------------------------------------------
# Synthwave title cards
# --------------------------------------------------------------------------
def backdrop(p: QPainter, t: float) -> None:
    g = QLinearGradient(0, 0, 0, H)
    g.setColorAt(0, NIGHT)
    g.setColorAt(0.62, DUSK)
    g.setColorAt(0.63, QColor("#12032E"))
    g.setColorAt(1, NIGHT)
    p.fillRect(0, 0, W, H, g)
    horizon = 690
    # sun
    sun = QRadialGradient(W / 2, horizon - 40, 300)
    sun.setColorAt(0, GOLD)
    sun.setColorAt(0.55, QColor("#FF6C11"))
    sun.setColorAt(1, PINK)
    path = QPainterPath()
    path.addEllipse(QPointF(W / 2, horizon - 30), 250, 250)
    clip = QPainterPath()
    clip.addRect(0, 0, W, horizon)
    for i in range(7):       # the classic sliced sun
        y = horizon - 26 - i * 38
        cut = QPainterPath()
        cut.addRect(0, y, W, 6 + (6 - i) * 3)
        path = path.subtracted(cut)
    p.fillPath(path.intersected(clip), sun)
    # floor grid
    p.setPen(QPen(QColor(255, 43, 214, 150), 2))
    for i in range(-14, 15):
        p.drawLine(QPointF(W / 2 + i * 26, horizon), QPointF(W / 2 + i * 420, H))
    k = (t * 0.9) % 1.0
    for j in range(12):
        f = (j + k) / 12
        y = horizon + (H - horizon) * f * f
        p.drawLine(QPointF(0, y), QPointF(W, y))
    p.setPen(QPen(CYAN, 3))
    p.drawLine(0, horizon, W, horizon)


def glow_text(p: QPainter, font, text: str, box: QRectF, wordmark=None) -> None:
    path, width = text_path(font, OutlineCache(), text, wordmark)
    br = path.boundingRect()
    if br.isEmpty():
        return
    s = min(box.width() / br.width(), box.height() / br.height())
    p.save()
    p.translate(box.center().x() - (br.left() + br.width() / 2) * s, box.center().y() + (br.top() + br.height() / 2) * s)
    p.scale(s, -s)
    edge = QPen(NIGHT, 20 / s)
    edge.setJoinStyle(Qt.RoundJoin)
    for wdt, a in ((46, 26), (28, 40)):
        pen = QPen(QColor(255, 43, 214, a), wdt / s)
        pen.setJoinStyle(Qt.RoundJoin)
        p.strokePath(path, pen)
    p.strokePath(path, edge)
    g = QLinearGradient(0, br.bottom(), 0, br.top())
    g.setColorAt(0, CYAN)
    g.setColorAt(0.5, QColor("#F6F0FF"))
    g.setColorAt(1, PINK)
    p.fillPath(path, g)
    p.restore()


def card(t: float, font, lines, sub: str, wordmark=None) -> QImage:
    img = QImage(W, H, QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    backdrop(p, t)
    zoom = 1.0 + 0.05 * t
    p.translate(W / 2, H / 2)
    p.scale(zoom, zoom)
    p.translate(-W / 2, -H / 2)
    for i, line in enumerate(lines):
        glow_text(p, font, line, QRectF(170, 90, W - 340, 270), wordmark)
    p.setPen(QColor("#F6F0FF"))
    f = QFont("Bahnschrift", 26)
    f.setLetterSpacing(QFont.AbsoluteSpacing, 6)
    p.setFont(f)
    p.drawText(QRectF(0, H - 150, W, 60), Qt.AlignCenter, sub)
    p.end()
    return img


# --------------------------------------------------------------------------
# Recorder
# --------------------------------------------------------------------------
class Recorder:
    def __init__(self, app, win):
        self.app, self.win = app, win
        self.n = 0
        self.cursor = QPointF(W * 0.6, H * 0.55)
        self.view = QRectF(0, 0, W, H)
        self.overlay = None          # a dialog drawn on top of the window

    def save(self, img: QImage) -> None:
        img.save(f"{FRAMES}/f_{self.n:05d}.jpg", "JPG", 93)
        self.n += 1

    def overlay_pos(self) -> QPoint:
        d = self.overlay
        return QPoint((W - d.width()) // 2, (H - d.height()) // 2)

    def frame(self, count: int = 1) -> None:
        for _ in range(count):
            self.app.processEvents()
            img = self.win.grab().toImage().convertToFormat(QImage.Format_RGB32)
            if img.width() != W or img.height() != H:
                img = img.scaled(W, H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            if self.overlay is not None and self.overlay.isVisible():
                pos = self.overlay_pos()
                p.fillRect(0, 0, W, H, QColor(0, 0, 0, 150))
                p.fillRect(pos.x() - 3, pos.y() - 3, self.overlay.width() + 6, self.overlay.height() + 6, PINK)
                p.drawImage(pos, self.overlay.grab().toImage())
            c = self.cursor
            arrow = QPolygonF([c, c + QPointF(0, 26), c + QPointF(7, 20), c + QPointF(12, 31),
                               c + QPointF(16, 29), c + QPointF(11, 18), c + QPointF(19, 18)])
            p.setPen(QPen(QColor("#141414"), 2))
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(arrow)
            p.end()
            if self.view != QRectF(0, 0, W, H):
                img = img.copy(self.view.toRect()).scaled(W, H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self.save(img)

    def go(self, frames: int, cursor: QPointF | None = None, view: QRectF | None = None, step=None) -> None:
        """Animate the cursor and/or camera over `frames`, calling step(t) each frame."""
        c0, v0 = QPointF(self.cursor), QRectF(self.view)
        for i in range(1, frames + 1):
            t = ease(i / frames)
            if cursor is not None:
                self.cursor = c0 + (cursor - c0) * t
            if view is not None:
                self.view = QRectF(v0.x() + (view.x() - v0.x()) * t, v0.y() + (view.y() - v0.y()) * t,
                                   v0.width() + (view.width() - v0.width()) * t,
                                   v0.height() + (view.height() - v0.height()) * t)
            if step is not None:
                step(i / frames)
            self.frame()


def camera(cx: float, cy: float, width: float) -> QRectF:
    """A 16:9 view of the window centred near (cx, cy), kept inside the frame."""
    width = min(W, width)
    h = width * H / W
    x = max(0.0, min(W - width, cx - width / 2))
    y = max(0.0, min(H - h, cy - h / 2))
    return QRectF(x, y, width, h)


FULL = QRectF(0, 0, W, H)


def main() -> int:
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "freeglyph-demo.mp4"))
    app = QApplication(sys.argv)
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, TMP + "/settings")
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Discard)
    QMessageBox.information = staticmethod(lambda *a, **k: None)
    app.setFont(QFont("Bahnschrift", 9))
    win = MainWindow()
    st = win.state
    st.theme.dark = True
    st.theme.accent = "#FF2BD6"
    win._apply_theme()
    win.resize(W, H)
    win.show()
    rec = Recorder(app, win)

    def at(widget, fx=0.5, fy=0.5) -> QPointF:
        return QPointF(widget.mapTo(win, QPoint(int(widget.width() * fx), int(widget.height() * fy))))

    # ---- 1. title card ---------------------------------------------------
    title_font = make_font("Velocity")
    for i in range(72):
        rec.save(card(i / 72, title_font, ["freeglyph"], "GRID FONT  ·  LOGO  ·  WORDMARK BUILDER"))

    # ---- 2. an empty font, and a wordmark to fill ------------------------
    font = make_font("Block", "cyberdeck")
    for g in font.glyphs.values():
        g.cells.clear()
    font.wordmarks = [Wordmark("cyberdeck cafe", "")]
    font.test_text = ""
    win._load_font(font, None)
    st.select_wordmark(0)
    rec.frame(18)
    rec.go(16, cursor=at(win.wm_text, 0.3))
    for i in range(1, len(TEXT) + 1):
        win.wm_text.setText(TEXT[:i])
        win._wm_text(TEXT[:i])
        win.test_edit.setText(TEXT[:i])
        rec.frame(3)
    rec.frame(12)

    # ---- 3. paint every letter, cell by cell -----------------------------
    cv = win.canvas

    def cell_point(ip, c, r) -> QPointF:
        insts = st.instances()
        g, x0 = insts[ip][0], insts[ip][1]
        x_0, y_0, x_1, y_1 = cell_rect(st.font, g, c, r)
        pt = cv._grid_tf(x0).map(QPointF((x_0 + x_1) / 2, (y_0 + y_1) / 2))
        return pt

    def letter_view(ip, width) -> QRectF:
        insts = st.instances()
        g, x0 = insts[ip][0], insts[ip][1]
        pt = cv._grid_tf(x0).map(QPointF(150, st.font.x_height() / 2))
        wpt = cv.mapTo(win, pt.toPoint())
        return camera(wpt.x(), wpt.y(), width)

    canvas_view = camera(at(cv).x(), at(cv).y() + 40, 1400)
    seen = []
    for ch in TEXT:
        if ch != " " and ch not in seen:
            seen.append(ch)
    for n, ch in enumerate(seen):
        ip = TEXT.index(ch)
        cols, rows = DESIGNS[ch]
        cells = [(c, TOP_KEY - i, CODES[code]) for i, line in enumerate(rows) for c, code in enumerate(line) if code in CODES]
        close = n == 0 or ch == "k"
        cv.repaint()
        first = cv.mapTo(win, cell_point(ip, cells[0][0], cells[0][1]).toPoint())
        rec.go(22 if close else 8, cursor=QPointF(first), view=letter_view(ip, 760) if close else canvas_view)
        per = 3 if n == 0 else (2 if close else 1)
        for c, r, shape in cells:
            if st.shape != shape:
                win._pick_shape(shape)
            pt = cell_point(ip, c, r)
            rec.cursor = QPointF(cv.mapTo(win, pt.toPoint()))
            QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, pt.toPoint())
            rec.frame(per)
        if close:
            rec.go(18, view=canvas_view)
    win._pick_shape("full")
    rec.go(26, view=FULL)

    # ---- 4. shape the whole font with the sliders ------------------------
    scroll = win._param_sliders["cell_w"].parent().parent().parent()   # the right panel's scroll area

    def slide(attr: str, target: float, frames: int = 30) -> None:
        s = win._param_sliders[attr]
        scroll.ensureWidgetVisible(s, 0, 120)
        app.processEvents()
        v0 = s.value()

        def knob(v):
            f = (v - s.lo) / (s.hi - s.lo)
            return at(s, 0.02 + 0.96 * f, 0.72)
        rec.go(10, cursor=knob(v0))
        s.pressed.emit()

        def step(t):
            v = v0 + (target - v0) * ease(t)
            s.setValue(v, emit=True)
            rec.cursor = knob(s.value())
        rec.go(frames, step=step)
        s.setValue(target, emit=True)
        s.released.emit()
        rec.frame(4)

    side_view = camera(1920, 470, 1500)
    rec.go(20, view=side_view)
    slide("counter_w", 105)
    slide("counter_h", 75)
    slide("chamfer_w", 70)
    slide("slant_v", 20, 36)
    slide("stripes", 6, 30)
    slide("stripe_reach", 55, 26)
    slide("tracking", 30, 20)
    rec.go(24, view=FULL)
    rec.frame(20)
    mine = dict(st.font.params.to_json())

    # ---- 5. the style browser --------------------------------------------
    rec.go(14, cursor=at(win.styles_btn))
    win._open_styles()
    dlg = win._styles_dlg
    dlg.resize(1040, 760)
    rec.overlay = dlg
    for _ in range(40):                 # samples pop in as they render
        rec.frame()
    while dlg._queue:
        app.processEvents()
    for key in ("Soft", "Neon", "Marquee", "Dot Matrix", "Racer", "Sunset"):
        card_btn = dlg._cards[key]
        dlg.scroll.ensureWidgetVisible(card_btn, 0, 90)
        app.processEvents()
        pos = card_btn.mapTo(dlg, QPoint(card_btn.width() // 2, card_btn.height() // 2)) + rec.overlay_pos()
        rec.go(10, cursor=QPointF(pos))
        dlg._select(key)
        rec.frame(5)
        dlg._apply()
        rec.overlay = None             # peek at the font behind the browser
        rec.frame(24)
        rec.overlay = dlg
        rec.frame(4)
    dlg.close()
    rec.overlay = None
    win.apply_style(mine, None, "cyberdeck")
    rec.frame(14)

    # ---- 6. admire, then the outro ---------------------------------------
    rec.go(36, cursor=at(win.preview, 0.9, 0.5), view=camera(at(cv).x(), at(cv).y(), 1250))
    rec.frame(34)
    wm = st.font.wordmarks[0]
    final = st.font.clone()
    for i in range(110):
        img = card(i / 110, final, ["cyberdeck cafe"], "MADE WITH FREEGLYPH")
        rec.save(img)
    win.close()

    os.makedirs(os.path.dirname(out), exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", f"{FRAMES}/f_%05d.jpg",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "slow", "-movflags", "+faststart", "-an", out]
    code = subprocess.call(cmd)
    print(f"{rec.n} frames, {rec.n / FPS:.1f}s -> {out}" if code == 0 else "ffmpeg failed")
    if "--keep" not in sys.argv:
        shutil.rmtree(TMP, ignore_errors=True)
    else:
        print("frames kept in", TMP)
    return code


if __name__ == "__main__":
    sys.exit(main())

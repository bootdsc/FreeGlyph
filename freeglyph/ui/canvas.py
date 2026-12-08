"""The grid editor canvas: edits one glyph, or every letter of a wordmark in place."""
from __future__ import annotations

import bisect

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QTransform)
from PySide6.QtWidgets import QMenu, QWidget

from ..geometry import cell_rect, col_edges, glyph_width, shape_polygon, slant_matrix
from .state import State
from .widgets import outline_path

ML, MR, MT, MB = 64, 36, 92, 36      # margins around the drawing, in pixels


def _qc(hex_or_color, alpha: int | None = None) -> QColor:
    c = QColor(hex_or_color)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


class EditorCanvas(QWidget):
    createGlyph = Signal(str)
    status = Signal(str)

    def __init__(self, state: State, parent=None):
        super().__init__(parent)
        self.state = state
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(420, 320)
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._hover = None            # (inst_pos, col, row, lx, ly)
        self._gesture = None          # dict describing the current drag
        self._handles = []            # [(QRectF, kind, payload)]
        self._view = (1.0, 0.0, 0.0)  # s, ox, oy
        self._space = False

    # ------------------------------------------------------------------
    # geometry helpers
    # ------------------------------------------------------------------
    def _bounds(self, insts):
        f = self.state.font
        tv, th = slant_matrix(f)
        asc, desc = f.ascent(), -f.descent()
        xs, ys = [], []
        for g, x0, *_ in insts:
            w = glyph_width(f, g) if g is not None else f.col_width(True)
            for lx, ly in ((0, desc), (w, desc), (0, asc), (w, asc)):
                xs.append(x0 + lx + ly * tv)
                ys.append(ly + lx * th)
        if not xs:
            return 0, desc, 100, asc
        return min(xs), min(ys), max(xs), max(ys)

    def _compute_view(self, insts):
        x0, y0, x1, y1 = self._bounds(insts)
        bw, bh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        W, H = self.width() - ML - MR, self.height() - MT - MB
        s = min(W / bw, H / bh)
        cap = 1.2 if len(insts) <= 1 else 2.0
        s = max(0.02, min(s, cap)) * self.zoom
        ox = ML + (W - bw * s) / 2 - x0 * s + self.pan.x()
        oy = MT + (H - bh * s) / 2 + y1 * s + self.pan.y()
        self._view = (s, ox, oy)
        return s, ox, oy

    def _grid_tf(self, x0: float) -> QTransform:
        s, ox, oy = self._view
        tv, th = slant_matrix(self.state.font)
        return QTransform(s, -s * th, s * tv, -s, ox + s * x0, oy)

    def _outline_tf(self, x0: float) -> QTransform:
        s, ox, oy = self._view
        return QTransform(s, 0, 0, -s, ox + s * x0, oy)

    def _to_local(self, pos: QPointF, x0: float):
        s, ox, oy = self._view
        tv, th = slant_matrix(self.state.font)
        xw, yw = (pos.x() - ox) / s, (oy - pos.y()) / s
        u = xw - x0
        det = 1 - tv * th
        if abs(det) < 1e-6:
            det = 1e-6
        x = (u - yw * tv) / det
        y = yw - x * th
        return x, y

    def _row_at(self, y: float):
        f = self.state.font
        for k in f.row_keys():
            b, t = f.row_span(k)
            if b <= y < t:
                return k
        return None

    def _hit(self, pos: QPointF, prefer: int | None = None):
        """-> (inst_pos, col, row, lx, ly) or None"""
        f = self.state.font
        insts = self.state.instances()
        order = list(range(len(insts)))
        if prefer is not None and 0 <= prefer < len(insts):
            order.remove(prefer)
            order.insert(0, prefer)
        for ip in order:
            g, x0 = insts[ip][0], insts[ip][1]
            if g is None:
                continue
            lx, ly = self._to_local(pos, x0)
            xs = col_edges(f, g)
            if not (0 <= lx < xs[-1]):
                continue
            row = self._row_at(ly)
            if row is None:
                continue
            col = bisect.bisect_right(xs, lx) - 1
            col = max(0, min(col, len(g.cols) - 1))
            return ip, col, row, lx, ly
        return None

    # ------------------------------------------------------------------
    # painting
    # ------------------------------------------------------------------
    def paintEvent(self, _):
        st = self.state
        f = st.font
        th_ = st.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), _qc(th_.canvas))
        insts = st.instances()
        self._handles = []
        if not insts:
            p.setPen(_qc(th_.muted))
            msg = "No glyph selected. Add one with “New glyph”." if st.target[0] == "glyph" else \
                  "This wordmark is empty. Type its text in the Wordmark panel."
            p.drawText(self.rect(), Qt.AlignCenter, msg)
            return
        s, ox, oy = self._compute_view(insts)
        fkey = st.cache.font_key(f)
        ink = _qc(th_.ink)
        accent = _qc(th_.accent)
        grid = _qc(th_.grid)
        strong = _qc(th_.grid_strong)
        tint = _qc(th_.counter_tint)
        wm = st.wordmark()
        sel_by_inst: dict[int, set] = {}
        for ip, c, r in st.selection:
            sel_by_inst.setdefault(ip, set()).add((c, r))

        hover_ip = self._hover[0] if self._hover else None
        for ip, (g, x0, idx, ch, is_override) in enumerate(insts):
            active = wm is None or idx == st.active
            if g is None:
                self._paint_missing(p, x0, ch, idx, active)
                continue
            xs = col_edges(f, g)
            gtf = self._grid_tf(x0)
            asc, desc = f.ascent(), -f.descent()

            # counter tracks + grid
            if st.show_grid:
                p.setTransform(gtf)
                for c in range(len(g.cols)):
                    for k in f.row_keys():
                        if g.cols[c] or f.row_is_counter(k):
                            b, t = f.row_span(k)
                            p.fillRect(QRectF(xs[c], b, xs[c + 1] - xs[c], t - b), tint)
                p.resetTransform()
                pen = QPen(grid, 1)
                pen.setCosmetic(True)
                p.setPen(pen)
                for x in xs:
                    p.drawLine(gtf.map(QPointF(x, desc)), gtf.map(QPointF(x, asc)))
                ys = sorted({f.row_span(k)[0] for k in f.row_keys()} | {asc})
                for y in ys:
                    p.drawLine(gtf.map(QPointF(0, y)), gtf.map(QPointF(xs[-1], y)))
                # baseline + x-height
                pen = QPen(strong, 1.6)
                p.setPen(pen)
                p.drawLine(gtf.map(QPointF(0, 0)), gtf.map(QPointF(xs[-1], 0)))
                pen = QPen(strong, 1.2, Qt.DashLine)
                p.setPen(pen)
                xh = f.x_height()
                p.drawLine(gtf.map(QPointF(0, xh)), gtf.map(QPointF(xs[-1], xh)))

            # ghost reference letter
            if st.ghost and active:
                self._paint_ghost(p, ch, g, gtf)

            # the outline
            outline = st.cache.get(f, g, fkey)
            p.setTransform(self._outline_tf(x0))
            if th_.synth:                 # cyan-to-pink ink, like the lettering it is made for
                grad = QLinearGradient(0, f.ascent(), 0, -f.descent())
                grad.setColorAt(0.0, QColor("#2DE2E6"))
                grad.setColorAt(0.55, QColor("#F6F0FF"))
                grad.setColorAt(1.0, QColor("#FF2BD6"))
                p.setOpacity(1.0 if active or wm is None else 0.82)
                p.fillPath(outline_path(outline.contours), grad)
                p.setOpacity(1.0)
            else:
                col = ink if active or wm is None else _qc(th_.ink, 205)
                p.fillPath(outline_path(outline.contours), col)
            p.resetTransform()

            # selection
            sel = sel_by_inst.get(ip)
            if sel:
                p.setTransform(gtf)
                for c, r in sel:
                    if 0 <= c < len(g.cols):
                        x_0, y_0, x_1, y_1 = cell_rect(f, g, c, r, xs)
                        p.fillRect(QRectF(x_0, y_0, x_1 - x_0, y_1 - y_0), _qc(th_.accent, 170))
                p.resetTransform()

            # cuts
            pen = QPen(accent, 3)
            p.setPen(pen)
            for kind, c, r in g.cuts:
                if r not in f.row_keys():
                    continue
                b, t = f.row_span(r)
                if kind == "v" and 0 < c < len(g.cols):
                    p.drawLine(gtf.map(QPointF(xs[c], b)), gtf.map(QPointF(xs[c], t)))
                elif kind == "h" and 0 <= c < len(g.cols):
                    p.drawLine(gtf.map(QPointF(xs[c], b)), gtf.map(QPointF(xs[c + 1], b)))

            # hover
            if self._hover and hover_ip == ip and not self._space:
                self._paint_hover(p, g, xs, gtf)

            # column handles
            top = gtf.map(QPointF(0, asc)).y()
            for c in range(len(g.cols)):
                cx = gtf.map(QPointF((xs[c] + xs[c + 1]) / 2, asc)).x()
                rect = QRectF(cx - 5, top - 22, 10, 10)
                self._draw_handle(p, rect, filled=not g.cols[c], ink=ink, accent=accent,
                                  selected=any(cc == c for cc, _ in (sel or ())))
                self._handles.append((rect, "col", (ip, c)))

            # letter tabs in wordmarks
            if wm is not None:
                left = gtf.map(QPointF(0, asc))
                right = gtf.map(QPointF(xs[-1], asc))
                tab = QRectF(left.x(), top - 50, max(18.0, right.x() - left.x()), 20)
                self._paint_tab(p, tab, ch, active, is_override)
                self._handles.append((tab, "tab", idx))

        # row handles (font wide) to the left of the first drawable instance
        first = next(((g, x0) for g, x0, *_ in insts if g is not None), None)
        if first is not None:
            gtf = self._grid_tf(first[1])
            for k in f.row_keys():
                b, t = f.row_span(k)
                pt = gtf.map(QPointF(0, (b + t) / 2))
                rect = QRectF(pt.x() - 30, pt.y() - 5, 10, 10)
                sel_rows = {r for (_, _, r) in st.selection}
                self._draw_handle(p, rect, filled=not f.row_is_counter(k), ink=ink, accent=accent,
                                  selected=k in sel_rows)
                self._handles.append((rect, "row", k))
            # labels for baseline / x-height
            p.setPen(_qc(th_.muted))
            fnt = QFont(p.font())
            fnt.setPointSizeF(7.5)
            p.setFont(fnt)
            bpt = gtf.map(QPointF(0, 0))
            p.drawText(QRectF(bpt.x() - 60, bpt.y() - 6, 26, 12), Qt.AlignRight | Qt.AlignVCenter, "base")
            xpt = gtf.map(QPointF(0, f.x_height()))
            p.drawText(QRectF(xpt.x() - 60, xpt.y() - 6, 26, 12), Qt.AlignRight | Qt.AlignVCenter, "x")

        # info line
        p.resetTransform()
        p.setPen(_qc(th_.muted))
        fnt = QFont(p.font())
        fnt.setPointSizeF(8)
        p.setFont(fnt)
        g = st.glyph()
        info = []
        if g is not None:
            info.append(f"{len(g.cols)} cols × {len(f.row_keys())} rows")
            info.append(f"width {glyph_width(f, g):.0f}u")
        info.append(f"zoom {int(self.zoom * 100)}%")
        tool = {"paint": "Paint", "erase": "Erase", "select": "Select", "split": "Split"}[st.tool]
        info.append(f"tool {tool}")
        p.drawText(QRectF(10, self.height() - 22, self.width() - 20, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   "   ·   ".join(info))

    def _draw_handle(self, p, rect, filled, ink, accent, selected):
        p.setPen(QPen(ink, 1.5))
        p.setBrush(ink if filled else Qt.NoBrush)
        if selected:
            p.setBrush(accent)
        p.drawRect(rect)
        p.setBrush(Qt.NoBrush)

    def _paint_tab(self, p, rect, ch, active, is_override):
        th_ = self.state.theme
        p.setPen(Qt.NoPen)
        p.setBrush(_qc(th_.accent) if active else _qc(th_.ink, 40))
        p.drawRect(rect)
        p.setPen(_qc("#141414") if active else _qc(th_.ink))
        fnt = QFont(p.font())
        fnt.setPointSizeF(9)
        fnt.setBold(True)
        p.setFont(fnt)
        label = ch if ch != " " else "␣"
        p.drawText(rect.adjusted(5, 0, -5, 0), Qt.AlignLeft | Qt.AlignVCenter, label)
        if is_override:
            p.drawText(rect.adjusted(5, 0, -5, 0), Qt.AlignRight | Qt.AlignVCenter, "◆")
        elif ch != " " and self.state.link_count(ch) > 1:
            p.drawText(rect.adjusted(5, 0, -5, 0), Qt.AlignRight | Qt.AlignVCenter, "∞")
        p.setBrush(Qt.NoBrush)

    def _paint_missing(self, p, x0, ch, idx, active):
        f = self.state.font
        gtf = self._grid_tf(x0)
        w = f.col_width(True)
        th_ = self.state.theme
        if ch == " ":
            return
        poly = QPolygonF([gtf.map(QPointF(0, 0)), gtf.map(QPointF(w, 0)),
                          gtf.map(QPointF(w, f.x_height())), gtf.map(QPointF(0, f.x_height()))])
        p.setPen(QPen(_qc(th_.accent if active else th_.muted), 1.5, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(poly)
        r = poly.boundingRect()
        p.setPen(_qc(th_.muted))
        p.drawText(r, Qt.AlignCenter, f"+{ch}")
        self._handles.append((r, "missing", ch))

    def _paint_ghost(self, p, ch, g, gtf):
        f = self.state.font
        if not ch.strip():
            return
        qf = QFont("Segoe UI", 200)
        qf.setBold(True)
        path = QPainterPath()
        path.addText(0, 0, qf, ch)
        br = path.boundingRect()           # y down
        if br.isEmpty():
            return
        fm = QFontMetricsF(qf)
        xh_ref = fm.xHeight()
        top_ref = -br.top()                # height above baseline
        bot_ref = br.bottom()              # depth below baseline
        top = f.ascent() if top_ref > xh_ref * 1.15 else f.x_height()
        bottom = -f.descent() if bot_ref > xh_ref * 0.15 else 0.0
        w = glyph_width(f, g)
        sx = w / br.width()
        sy = (top - bottom) / (br.height())
        tf = QTransform()
        # map path (y down) into glyph space (y up)
        tf.translate(0, top)
        tf.scale(sx, -sy)
        tf.translate(-br.left(), -br.top())
        p.setTransform(tf * gtf)
        p.fillPath(path, _qc(self.state.theme.accent, 95))
        p.resetTransform()

    def _paint_hover(self, p, g, xs, gtf):
        st = self.state
        f = st.font
        _, c, r, lx, ly = self._hover
        th_ = st.theme
        if st.tool == "split":
            edge = self._nearest_edge(g, xs, c, r, lx, ly)
            if edge:
                kind, ec, er = edge
                b, t = f.row_span(er)
                pen = QPen(_qc(th_.accent), 4, Qt.DotLine)
                p.setPen(pen)
                if kind == "v":
                    p.drawLine(gtf.map(QPointF(xs[ec], b)), gtf.map(QPointF(xs[ec], t)))
                else:
                    p.drawLine(gtf.map(QPointF(xs[ec], b)), gtf.map(QPointF(xs[ec + 1], b)))
            return
        rect = cell_rect(f, g, c, r, xs)
        p.setTransform(gtf)
        if st.tool == "paint" and not self._gesture:
            poly = shape_polygon(st.shape, rect)
            if poly is not None:
                path = QPainterPath()
                path.addPolygon(QPolygonF([QPointF(x, y) for x, y in poly.exterior.coords]))
                p.fillPath(path, _qc(th_.accent, 140))
        p.resetTransform()
        pen = QPen(_qc(th_.ink), 1.5, Qt.DashLine)
        p.setPen(pen)
        x0, y0, x1, y1 = rect
        p.drawPolygon(QPolygonF([gtf.map(QPointF(x0, y0)), gtf.map(QPointF(x1, y0)),
                                 gtf.map(QPointF(x1, y1)), gtf.map(QPointF(x0, y1))]))

    # ------------------------------------------------------------------
    # editing
    # ------------------------------------------------------------------
    def _nearest_edge(self, g, xs, c, r, lx, ly):
        f = self.state.font
        b, t = f.row_span(r)
        keys = f.row_keys()
        cands = []
        if c > 0:
            cands.append((abs(lx - xs[c]), ("v", c, r)))
        if c + 1 < len(g.cols):
            cands.append((abs(lx - xs[c + 1]), ("v", c + 1, r)))
        if (r - 1) in keys:
            cands.append((abs(ly - b), ("h", c, r)))
        if (r + 1) in keys:
            cands.append((abs(ly - t), ("h", c, r + 1)))
        if not cands:
            return None
        return min(cands, key=lambda x: x[0])[1]

    def _inst_glyph(self, ip):
        insts = self.state.instances()
        if 0 <= ip < len(insts):
            return insts[ip][0]
        return None

    def _apply_cell(self, ip, c, r, shape):
        g = self._inst_glyph(ip)
        if g is None:
            return False
        key = (c, r)
        if shape is None:
            if key in g.cells:
                del g.cells[key]
                return True
            return False
        if g.cells.get(key) != shape:
            g.cells[key] = shape
            return True
        return False

    def _set_active_from_inst(self, ip):
        st = self.state
        if st.wordmark() is None:
            return
        insts = st.instances()
        if 0 <= ip < len(insts) and insts[ip][2] != st.active:
            st.active = insts[ip][2]
            st.changed.emit("active")

    def mousePressEvent(self, e):
        st = self.state
        pos = e.position()
        self.setFocus()
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self._space):
            self._gesture = {"kind": "pan", "start": pos, "pan": QPointF(self.pan)}
            self.setCursor(Qt.ClosedHandCursor)
            return
        for rect, kind, payload in reversed(self._handles):
            if rect.adjusted(-4, -4, 4, 4).contains(pos):
                self._handle_click(kind, payload, e)
                return
        wm = st.wordmark()
        prefer = None
        if wm is not None:
            insts = st.instances()
            prefer = next((i for i, it in enumerate(insts) if it[2] == st.active), None)
        hit = self._hit(pos, prefer)
        if hit is None:
            if st.tool == "select" and not (e.modifiers() & Qt.ShiftModifier):
                st.selection.clear()
                self.update()
                st.changed.emit("selection")
            return
        ip, c, r, lx, ly = hit
        self._set_active_from_inst(ip)
        g = self._inst_glyph(ip)
        if st.tool == "split" and e.button() == Qt.LeftButton:
            edge = self._nearest_edge(g, col_edges(st.font, g), c, r, lx, ly)
            if edge:
                st.checkpoint()
                if edge in g.cuts:
                    g.cuts.discard(edge)
                else:
                    g.cuts.add(edge)
                st.commit("glyph")
            return
        if st.tool == "select" and e.button() == Qt.LeftButton:
            additive = bool(e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier))
            base = set(st.selection) if additive else set()
            if additive and (ip, c, r) in st.selection and e.modifiers() & Qt.ControlModifier:
                base.discard((ip, c, r))
                st.selection = base
                self._gesture = None
                st.changed.emit("selection")
                self.update()
                return
            self._gesture = {"kind": "select", "ip": ip, "anchor": (c, r), "base": base}
            self._update_selection(ip, c, r)
            return
        # paint / erase
        if e.button() == Qt.RightButton or st.tool == "erase":
            mode = None
        elif e.button() == Qt.LeftButton:
            mode = None if g.cells.get((c, r)) == st.shape else st.shape
        else:
            return
        st.checkpoint()
        self._gesture = {"kind": "paint", "ip": ip, "mode": mode}
        if self._apply_cell(ip, c, r, mode):
            st.commit("glyph")

    def _update_selection(self, ip, c, r):
        st = self.state
        gest = self._gesture
        ac, ar = gest["anchor"]
        f = st.font
        keys = f.row_keys()
        i0, i1 = sorted((keys.index(ar), keys.index(r)))
        c0, c1 = sorted((ac, c))
        sel = set(gest["base"])
        for cc in range(c0, c1 + 1):
            for kk in keys[i0:i1 + 1]:
                sel.add((ip, cc, kk))
        st.selection = sel
        st.changed.emit("selection")
        self.update()

    def _handle_click(self, kind, payload, e):
        st = self.state
        f = st.font
        if kind == "tab":
            st.active = payload
            st.selection.clear()
            st.changed.emit("active")
            self.update()
            return
        if kind == "missing":
            self.createGlyph.emit(payload)
            return
        if kind == "col":
            ip, c = payload
            g = self._inst_glyph(ip)
            if g is None:
                return
            self._set_active_from_inst(ip)
            if e.button() == Qt.RightButton:
                m = QMenu(self)
                acts = {
                    m.addAction("Toggle stroke / counter"): "toggle",
                    m.addAction("Insert column left"): "left",
                    m.addAction("Insert column right"): "right",
                    m.addAction("Delete column"): "delete",
                    m.addAction("Select column"): "select",
                }
                a = m.exec(e.globalPosition().toPoint())
                act = acts.get(a)
            else:
                act = "toggle"
            if act is None:
                return
            if act == "select":
                st.selection = {(ip, c, k) for k in f.row_keys()}
                st.changed.emit("selection")
                self.update()
                return
            st.checkpoint()
            if act == "toggle":
                g.cols[c] = not g.cols[c]
            elif act == "left":
                g.insert_col(c, counter=not g.cols[c])
            elif act == "right":
                g.insert_col(c + 1, counter=not g.cols[c])
            elif act == "delete":
                g.delete_col(c)
            st.selection.clear()
            st.commit("glyph")
            return
        if kind == "row":
            k = payload
            if e.button() == Qt.RightButton:
                m = QMenu(self)
                acts = {
                    m.addAction("Toggle stroke / counter (all glyphs)"): "toggle",
                    m.addAction("x-height ends at this row"): "xh",
                    m.addAction("Select row"): "select",
                }
                a = m.exec(e.globalPosition().toPoint())
                act = acts.get(a)
            else:
                act = "toggle"
            if act is None:
                return
            if act == "select":
                insts = st.instances()
                ip = next((i for i, it in enumerate(insts) if it[0] is not None and
                           (st.wordmark() is None or it[2] == st.active)), 0)
                g = self._inst_glyph(ip)
                if g is not None:
                    st.selection = {(ip, c, k) for c in range(len(g.cols))}
                    st.changed.emit("selection")
                    self.update()
                return
            st.checkpoint()
            if act == "toggle":
                f.set_row_counter(k, not f.row_is_counter(k))
            elif act == "xh" and k >= 0:
                f.xheight_rows = k + 1
            st.commit("font")

    def mouseMoveEvent(self, e):
        st = self.state
        pos = e.position()
        gest = self._gesture
        if gest and gest["kind"] == "pan":
            d = pos - gest["start"]
            self.pan = gest["pan"] + d
            self.update()
            return
        prefer = gest["ip"] if gest and "ip" in gest else None
        hit = self._hit(pos, prefer)
        self._hover = hit
        if hit and gest and gest.get("ip") == hit[0]:
            ip, c, r = hit[0], hit[1], hit[2]
            if gest["kind"] == "paint":
                if self._apply_cell(ip, c, r, gest["mode"]):
                    st.commit("glyph")
            elif gest["kind"] == "select":
                self._update_selection(ip, c, r)
        cursor = Qt.OpenHandCursor if self._space else Qt.ArrowCursor
        for rect, _, _ in self._handles:
            if rect.adjusted(-4, -4, 4, 4).contains(pos):
                cursor = Qt.PointingHandCursor
                break
        else:
            if hit and not self._space:
                cursor = Qt.CrossCursor
        if not (gest and gest["kind"] == "pan"):
            self.setCursor(cursor)
        self.update()

    def mouseReleaseEvent(self, e):
        if self._gesture and self._gesture["kind"] == "pan":
            self.setCursor(Qt.OpenHandCursor if self._space else Qt.ArrowCursor)
        self._gesture = None
        self.state.end_gesture()
        self.update()

    def leaveEvent(self, _):
        self._hover = None
        self.update()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if d:
            factor = 1.15 if d > 0 else 1 / 1.15
            new = max(0.2, min(8.0, self.zoom * factor))
            # zoom about the cursor
            pos = e.position()
            s, ox, oy = self._view
            wx, wy = (pos.x() - ox) / s, (oy - pos.y()) / s
            self.zoom = new
            self._compute_view(self.state.instances())
            s2, ox2, oy2 = self._view
            self.pan += QPointF(pos.x() - (ox2 + wx * s2), pos.y() - (oy2 - wy * s2))
            self.update()

    def reset_view(self):
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.setCursor(Qt.ArrowCursor)
            return
        super().keyReleaseEvent(e)

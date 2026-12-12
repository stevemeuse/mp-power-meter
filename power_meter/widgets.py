"""Custom painted widgets, drawn on the dark canvas: bar meters and the strip chart."""

from __future__ import annotations

import math
import time
from collections import deque

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from .style import (DIM_TEXT, FORWARD_COLOR, PANEL_BORDER, REFLECTED_COLOR, RING_COLOR,
                    SPACE_COLOR, TEXT_COLOR, TICK_TEXT, TRACK_COLOR, paint_panel, swr_color)


def nice_ticks(full: float, n: int = 5) -> list[float]:
    step = full / n
    mag = 10 ** math.floor(math.log10(step))
    for m in (1, 2, 2.5, 5, 10):
        if step <= m * mag:
            step = m * mag
            break
    ticks, v = [], 0.0
    while v <= full + 1e-9:
        ticks.append(v)
        v += step
    return ticks


def fmt_w(v: float) -> str:
    if v >= 100:
        return f"{v:.0f}"
    if v >= 10:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _small(base: QFont) -> QFont:
    f = QFont(base)
    f.setPointSizeF(max(base.pointSizeF() * 0.85, 6))
    return f


class BarMeter(QWidget):
    """A horizontal bar on a translucent panel: grey upper-case label, ticks,
    optional peak marker. ``swr`` uses a log scale from 1 to ``full`` and
    colours the bar green / yellow / red."""

    def __init__(self, label: str, unit: str, full: float = 100.0, color: QColor = FORWARD_COLOR,
                 swr: bool = False, parent=None):
        super().__init__(parent)
        self.label = label.upper()
        self.unit = unit
        self.full = full
        self.color = color
        self.swr = swr
        self.value = 0.0
        self.peak: float | None = None
        self.dim = False
        self.offline = True
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(380, fm.height() + QFontMetrics(_small(self.font())).height() + 22)

    def minimumSizeHint(self) -> QSize:
        return QSize(220, self.sizeHint().height())

    def set_value(self, value: float, peak: float | None = None, dim: bool = False) -> None:
        self.value, self.peak, self.dim, self.offline = value, peak, dim, False
        self.update()

    def set_offline(self) -> None:
        self.offline = True
        self.value, self.peak = (1.0 if self.swr else 0.0), None
        self.update()

    def set_full(self, full: float) -> None:
        if full != self.full:
            self.full = full
            self.update()

    def _frac(self, v: float) -> float:
        if self.swr:
            v = max(1.0, min(v, self.full))
            return math.log(v) / math.log(self.full)
        return max(0.0, min(v / self.full, 1.0)) if self.full > 0 else 0.0

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_panel(p, outer)

        fm = QFontMetrics(self.font())
        small = _small(self.font())
        sfm = QFontMetrics(small)
        label_w = fm.horizontalAdvance("REFLECTED") + 22
        x0, x1 = outer.left() + label_w, outer.right() - 14
        bar_h = fm.height() - 2
        bar_top = outer.top() + 8

        p.setFont(self.font())
        p.setPen(DIM_TEXT)
        p.drawText(QRectF(outer.left() + 10, bar_top, label_w, bar_h),
                   Qt.AlignmentFlag.AlignVCenter, self.label)

        track = QRectF(x0, bar_top, x1 - x0, bar_h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TRACK_COLOR)
        p.drawRoundedRect(track, 4, 4)
        w = track.width() * self._frac(self.value)
        if w > 0.5 and not self.offline:
            c = QColor(swr_color(self.value) if self.swr else self.color)
            if self.dim:
                c.setAlpha(110)
            grad = QLinearGradient(track.topLeft(), track.bottomLeft())
            grad.setColorAt(0, c.lighter(120))
            grad.setColorAt(1, c)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(x0, bar_top, max(w, 8), bar_h), 4, 4)
        if self.peak and not self.offline:
            px = x0 + track.width() * self._frac(self.peak)
            p.setPen(QPen(TEXT_COLOR, 2))
            p.drawLine(QPointF(px, bar_top - 3), QPointF(px, bar_top + bar_h + 3))

        p.setFont(small)
        ticks = [1, 1.5, 2, 3] if self.swr else nice_ticks(self.full)
        ty = bar_top + bar_h + 4
        for t in ticks:
            tx = x0 + track.width() * self._frac(t)
            p.setPen(QPen(RING_COLOR, 1))
            p.drawLine(QPointF(tx, ty), QPointF(tx, ty + 3))
            last = t == ticks[-1]
            text = f"{t:g}" if self.swr else fmt_w(t) + (f" {self.unit}" if last else "")
            tw = sfm.horizontalAdvance(text)
            p.setPen(TICK_TEXT)
            p.drawText(QPointF(min(max(tx - tw / 2, x0), x1 - tw), ty + 3 + sfm.ascent()), text)
        p.end()


class StripChart(QWidget):
    """Forward and reflected power over the last ``seconds`` seconds, on a
    dark panel with dashed grid lines like rotor's distance rings."""

    def __init__(self, seconds: int = 60, parent=None):
        super().__init__(parent)
        self.seconds = seconds
        self.points: deque[tuple[float, float, float]] = deque()   # (monotonic, fwd, ref)
        self.full = 100.0
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def add(self, fwd: float, ref: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.points.append((now, fwd, ref))
        while self.points and now - self.points[0][0] > self.seconds + 2:
            self.points.popleft()

    def clear(self) -> None:
        self.points.clear()
        self.update()

    def peak(self) -> float:
        return max((f for _, f, _ in self.points), default=0.0)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_panel(p, outer, SPACE_COLOR, QPen(PANEL_BORDER, 1))
        small = _small(self.font())
        p.setFont(small)
        fm = QFontMetrics(small)
        left = outer.left() + fm.horizontalAdvance("0000 W") + 16
        r = QRectF(left, outer.top() + fm.height() + 12, outer.right() - left - 14,
                   outer.height() - 2 * fm.height() - 24)
        if r.width() < 10 or r.height() < 10:
            return

        # legend, top-left like rotor's panel titles
        x = outer.left() + 12
        for name, color in (("FORWARD", FORWARD_COLOR), ("REFLECTED", REFLECTED_COLOR)):
            p.setPen(QPen(color, 3))
            y = outer.top() + 8 + fm.height() / 2
            p.drawLine(QPointF(x, y), QPointF(x + 14, y))
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(x + 20, outer.top() + 8 + fm.ascent()), name)
            x += 20 + fm.horizontalAdvance(name) + 18

        dash = QPen(RING_COLOR, 1, Qt.PenStyle.DashLine)
        for t in nice_ticks(self.full, 4):
            y = r.bottom() - r.height() * t / self.full
            p.setPen(dash if t else QPen(RING_COLOR, 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(TICK_TEXT)
            text = fmt_w(t) + " W"
            p.drawText(QPointF(left - 8 - fm.horizontalAdvance(text), y + fm.ascent() / 2 - 1), text)
        step = 10 if self.seconds <= 120 else 60
        for s in range(0, self.seconds + 1, step):
            xx = r.right() - r.width() * s / self.seconds
            if s:
                p.setPen(dash)
                p.drawLine(QPointF(xx, r.top()), QPointF(xx, r.bottom()))
            p.setPen(TICK_TEXT)
            text = "now" if s == 0 else f"−{s}s" if step == 10 else f"−{s // 60}m"
            tw = fm.horizontalAdvance(text)
            p.drawText(QPointF(min(xx - tw / 2, r.right() - tw), r.bottom() + 6 + fm.ascent()), text)

        if not self.points:
            p.end()
            return
        now = time.monotonic()

        def series(idx: int) -> list[QPointF]:
            pts = []
            for t, *vals in self.points:
                age = now - t
                if age > self.seconds:
                    continue
                pts.append(QPointF(r.right() - r.width() * age / self.seconds,
                                   r.bottom() - r.height() * min(vals[idx] / self.full, 1.0)))
            return pts

        p.setClipRect(r.adjusted(-1, -3, 1, 1))
        fwd = series(0)
        if len(fwd) > 1:
            area = QPainterPath(QPointF(fwd[0].x(), r.bottom()))
            for pt in fwd:
                area.lineTo(pt)
            area.lineTo(QPointF(fwd[-1].x(), r.bottom()))
            area.closeSubpath()
            grad = QLinearGradient(QPointF(0, r.top()), QPointF(0, r.bottom()))
            top = QColor(FORWARD_COLOR)
            top.setAlpha(90)
            bottom = QColor(FORWARD_COLOR)
            bottom.setAlpha(10)
            grad.setColorAt(0, top)
            grad.setColorAt(1, bottom)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for pts, color, width in ((series(1), REFLECTED_COLOR, 1.6), (fwd, FORWARD_COLOR, 2.2)):
            if len(pts) > 1:
                path = QPainterPath(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                p.setPen(QPen(color, width))
                p.drawPath(path)
        p.end()

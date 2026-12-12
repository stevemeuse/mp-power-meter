"""Custom painted widgets: horizontal bar meters and the power strip chart."""

from __future__ import annotations

import math
import time
from collections import deque

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

GREEN = QColor("#2e9d4f")
AMBER = QColor("#d9961a")
RED = QColor("#d64541")
BLUE = QColor("#3b7dd8")


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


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


class BarMeter(QWidget):
    """A horizontal bar with ticks, an optional peak marker and colour zones.

    ``log_swr`` maps SWR 1..max onto the bar with more room near 1:1.
    """

    def __init__(self, label: str, unit: str, full: float = 100.0, color: QColor = GREEN,
                 swr: bool = False, parent=None):
        super().__init__(parent)
        self.label = label
        self.unit = unit
        self.full = full
        self.color = color
        self.swr = swr
        self.value = 0.0
        self.peak: float | None = None
        self.dim = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(self.sizeHint().height())

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(360, fm.height() * 2 + 18)

    def set_value(self, value: float, peak: float | None = None, dim: bool = False) -> None:
        self.value, self.peak, self.dim = value, peak, dim
        self.update()

    def set_full(self, full: float) -> None:
        if full != self.full:
            self.full = full
            self.update()

    def _frac(self, v: float) -> float:
        if self.swr:
            # 1.0 -> 0, 1.5 -> ~0.37, 2 -> ~0.63, 3 -> 1.0
            v = max(1.0, min(v, self.full))
            return math.log(v) / math.log(self.full)
        return max(0.0, min(v / self.full, 1.0)) if self.full > 0 else 0.0

    def _bar_color(self) -> QColor:
        if not self.swr:
            return self.color
        if self.value < 1.5:
            return GREEN
        if self.value < 2.0:
            return AMBER
        return RED

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        fg = pal.color(QPalette.ColorRole.WindowText)
        muted = pal.color(QPalette.ColorRole.PlaceholderText)
        trough = _mix(pal.color(QPalette.ColorRole.Window), fg, 0.12)
        fm = self.fontMetrics()
        label_w = fm.horizontalAdvance("Reflected ") + 4
        x0, x1 = label_w, self.width() - 6
        bar_top, bar_h = 4, fm.height() + 2
        p.setPen(fg)
        p.drawText(QRectF(0, bar_top, label_w, bar_h), Qt.AlignmentFlag.AlignVCenter, self.label)

        track = QRectF(x0, bar_top, x1 - x0, bar_h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(trough)
        p.drawRoundedRect(track, 3, 3)
        w = track.width() * self._frac(self.value)
        if w > 0.5:
            c = self._bar_color()
            if self.dim:
                c = _mix(c, trough, 0.5)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x0, bar_top, w, bar_h), 3, 3)
        if self.peak is not None and self.peak > 0:
            px = x0 + track.width() * self._frac(self.peak)
            p.setPen(QPen(fg, 2))
            p.drawLine(QPointF(px, bar_top - 2), QPointF(px, bar_top + bar_h + 2))

        # ticks
        small = QFont(self.font())
        small.setPointSizeF(max(self.font().pointSizeF() * 0.8, 6))
        p.setFont(small)
        sfm = p.fontMetrics()
        ticks = [1, 1.5, 2, 3] if self.swr else nice_ticks(self.full)
        ty = bar_top + bar_h + 3
        for t in ticks:
            tx = x0 + track.width() * self._frac(t)
            p.setPen(muted)
            p.drawLine(QPointF(tx, ty), QPointF(tx, ty + 3))
            text = (f"{t:g}" if self.swr else fmt_w(t)) + ("" if t != ticks[-1] or self.swr else f" {self.unit}")
            tw = sfm.horizontalAdvance(text)
            p.drawText(QPointF(min(max(tx - tw / 2, x0), x1 - tw), ty + 3 + sfm.ascent()), text)
        p.end()


class StripChart(QWidget):
    """Forward (and reflected) power over the last ``seconds`` seconds."""

    def __init__(self, seconds: int = 60, parent=None):
        super().__init__(parent)
        self.seconds = seconds
        self.points: deque[tuple[float, float, float]] = deque()   # (monotonic, fwd, ref)
        self.full = 100.0
        self.setMinimumHeight(140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def add(self, fwd: float, ref: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.points.append((now, fwd, ref))
        while self.points and now - self.points[0][0] > self.seconds + 2:
            self.points.popleft()
        self.update()

    def clear(self) -> None:
        self.points.clear()
        self.update()

    def peak(self) -> float:
        return max((f for _, f, _ in self.points), default=0.0)

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        fg = pal.color(QPalette.ColorRole.WindowText)
        muted = pal.color(QPalette.ColorRole.PlaceholderText)
        grid = _mix(pal.color(QPalette.ColorRole.Window), fg, 0.12)
        p.fillRect(self.rect(), pal.color(QPalette.ColorRole.Base))
        fm = p.fontMetrics()
        left = fm.horizontalAdvance("0000 W") + 8
        r = QRectF(left, 8, self.width() - left - 8, self.height() - fm.height() - 16)
        if r.width() < 10 or r.height() < 10:
            return

        p.setPen(QPen(grid, 1))
        for t in nice_ticks(self.full, 4):
            y = r.bottom() - r.height() * t / self.full
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(muted)
            text = fmt_w(t) + " W"
            p.drawText(QPointF(left - 6 - fm.horizontalAdvance(text), y + fm.ascent() / 2 - 1), text)
            p.setPen(QPen(grid, 1))
        step = 10 if self.seconds <= 120 else 60
        for s in range(0, self.seconds + 1, step):
            x = r.right() - r.width() * s / self.seconds
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(muted)
            text = "now" if s == 0 else f"-{s}s" if step == 10 else f"-{s // 60}m"
            tw = fm.horizontalAdvance(text)
            p.drawText(QPointF(min(x - tw / 2, r.right() - tw), r.bottom() + 4 + fm.ascent()), text)
            p.setPen(QPen(grid, 1))

        if not self.points:
            p.end()
            return
        now = time.monotonic()

        def path(idx: int) -> QPainterPath:
            pp = QPainterPath()
            first = True
            for t, *vals in self.points:
                age = now - t
                if age > self.seconds:
                    continue
                x = r.right() - r.width() * age / self.seconds
                y = r.bottom() - r.height() * min(vals[idx] / self.full, 1.0)
                if first:
                    pp.moveTo(x, y)
                    first = False
                else:
                    pp.lineTo(x, y)
            return pp

        p.setClipRect(r.adjusted(-1, -2, 1, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(RED, 1.5))
        p.drawPath(path(1))
        p.setPen(QPen(GREEN, 2))
        p.drawPath(path(0))
        p.end()

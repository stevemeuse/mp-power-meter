"""The MP Rotor Control look: a dark canvas with translucent rounded panels,
small grey upper-case labels and big bold values (orange for the main
reading, cyan for the second), pill buttons with a cyan border when active."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QAbstractButton, QWidget

# Same values as rotor_control/basemap.py and controlpanel.py
BG_COLOR = QColor("#10161c")
SPACE_COLOR = QColor("#1a232c")
TEXT_COLOR = QColor("#e8eef2")
DIM_TEXT = QColor(200, 210, 220)
OFFLINE = QColor(150, 150, 150)
FORWARD_COLOR = QColor("#ff9f1c")       # rotor's ROTOR_COLOR
REFLECTED_COLOR = QColor("#3ad6ff")     # rotor's TARGET_COLOR
GOOD_COLOR = QColor("#3ddc84")          # rotor's AUTO_COLOR
WARN_COLOR = QColor("#ffd60a")          # rotor's LONG_PATH_COLOR
BAD_COLOR = QColor("#ff5d5d")           # rotor's ERROR_COLOR
REC_COLOR = QColor("#e63946")           # rotor's STATION_COLOR
RING_COLOR = QColor(255, 255, 255, 70)
TICK_TEXT = QColor(255, 255, 255, 150)
PANEL_BG = QColor(16, 22, 28, 200)
PANEL_HOVER = QColor(48, 62, 76, 230)
PANEL_DOWN = QColor(255, 159, 28, 150)
PANEL_BORDER = QColor(255, 255, 255, 60)
TRACK_COLOR = QColor(255, 255, 255, 22)

CANVAS_STYLE = f"background: {BG_COLOR.name()};"


def swr_color(swr: float) -> QColor:
    if swr < 1.5:
        return GOOD_COLOR
    if swr < 2.0:
        return WARN_COLOR
    return BAD_COLOR


def big_font(base: QFont, scale: float = 1.45) -> QFont:
    f = QFont(base)
    f.setPointSizeF(f.pointSizeF() * scale)
    f.setBold(True)
    return f


def paint_panel(p: QPainter, r: QRectF, bg: QColor = PANEL_BG, border: QPen | None = None) -> None:
    p.setPen(border if border is not None else QPen(PANEL_BORDER, 1))
    p.setBrush(bg)
    p.drawRoundedRect(r, 6, 6)


class ReadoutBox(QWidget):
    """A preset-style box: small grey label on the left, big bold value on the right."""

    def __init__(self, label: str, sample: str = "8888.8 W", parent=None):
        super().__init__(parent)
        self.label = label.upper()
        self.value = "—"
        self.color = TEXT_COLOR
        self.sample = sample

    def _fonts(self):
        return QFont(self.font()), big_font(self.font())

    def sizeHint(self) -> QSize:
        small, big = self._fonts()
        w = QFontMetrics(small).horizontalAdvance(self.label) + 14 + \
            QFontMetrics(big).horizontalAdvance(self.sample) + 24
        return QSize(w, QFontMetrics(big).height() + 10)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set(self, value: str, color: QColor | None = None) -> None:
        color = color or TEXT_COLOR
        if value != self.value or color != self.color:
            self.value, self.color = value, color
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_panel(p, r)
        small, big = self._fonts()
        p.setFont(small)
        p.setPen(DIM_TEXT)
        p.drawText(r.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   self.label)
        p.setFont(big)
        p.setPen(self.color)
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   self.value)
        p.end()


class PillButton(QAbstractButton):
    """Rotor's PanelButton: one centred bold label. Checkable ones get a cyan
    border while checked; ``fill`` makes the checked state a solid colour
    instead (like rotor's green A button)."""

    def __init__(self, label: str, tooltip: str = "", checkable: bool = False,
                 fill: QColor | None = None, parent=None):
        super().__init__(parent)
        self.setText(label)
        self.setToolTip(tooltip)
        self.setCheckable(checkable)
        self.fill = fill
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

    def _font(self) -> QFont:
        f = QFont(self.font())
        f.setBold(True)
        return f

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font())
        h = QFontMetrics(big_font(self.font())).height() + 10
        return QSize(max(fm.horizontalAdvance(self.text()) + 28, 64), h)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        text = TEXT_COLOR
        if self.isChecked() and self.fill is not None:
            bg = self.fill.lighter(115) if self.underMouse() and not self.isDown() else self.fill
            border = QPen(self.fill.darker(140), 2)
            text = QColor("white")
        else:
            if self.isDown():
                bg = PANEL_DOWN
            elif self.underMouse():
                bg = PANEL_HOVER
            else:
                bg = PANEL_BG
            active = self.isChecked()
            border = QPen(REFLECTED_COLOR, 2) if active else QPen(PANEL_BORDER, 1)
            if active:
                text = REFLECTED_COLOR
        if not self.isEnabled():
            text = OFFLINE
        paint_panel(p, r, bg, border)
        p.setFont(self._font())
        p.setPen(text)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class Hud(QWidget):
    """The big read-out, like rotor's ROTOR / TARGET corner: rows of a small
    grey label over a big bold coloured value, on a translucent panel."""

    clicked = pyqtSignal()

    def __init__(self, rows: list[tuple[str, str, float]], parent=None):
        """rows: (key, label, font scale)."""
        super().__init__(parent)
        self.rows = [[key, label.upper(), scale, "—", OFFLINE] for key, label, scale in rows]
        self.samples = {}

    def set(self, key: str, value: str, color: QColor, label: str | None = None) -> None:
        for row in self.rows:
            if row[0] == key:
                changed = (row[3], row[4]) != (value, color) or (label and label.upper() != row[1])
                row[3], row[4] = value, color
                if label:
                    row[1] = label.upper()
                if changed:
                    self.update()

    def sample(self, key: str, text: str) -> None:
        """Size the row for this widest value."""
        self.samples[key] = text
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        small = QFontMetrics(self.font())
        w, h = 0, 10
        for key, label, scale, *_ in self.rows:
            fm = QFontMetrics(big_font(self.font(), scale))
            w = max(w, fm.horizontalAdvance(self.samples.get(key, "8888.8 W")),
                    small.horizontalAdvance(label))
            h += small.height() + fm.height() + 2
        return QSize(w + 24, h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_panel(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), QColor(16, 22, 28, 170),
                    QPen(Qt.PenStyle.NoPen))
        small = QFont(self.font())
        fm_s = QFontMetrics(small)
        y = 6
        for _key, label, scale, value, color in self.rows:
            big = big_font(self.font(), scale)
            fm_b = QFontMetrics(big)
            p.setFont(small)
            p.setPen(DIM_TEXT)
            p.drawText(12, y + fm_s.ascent(), label)
            y += fm_s.height()
            p.setFont(big)
            p.setPen(color)
            p.drawText(12, y + fm_b.ascent(), value)
            y += fm_b.height() + 2
        p.end()

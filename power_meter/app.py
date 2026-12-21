"""MP Power Meter main window, in the MP Rotor Control style."""

from __future__ import annotations

import csv
import math
import os
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QByteArray, QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QPalette
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QGridLayout, QHBoxLayout,
                             QLabel, QMainWindow, QMenu, QMessageBox, QVBoxLayout, QWidget)

from . import DEFAULT_TCP_PORT, __author__, __url__, __version__, session
from .helpmenu import show_about, show_user_guide
from .protocol import SWR_ALARMS, Reading
from .settings import Settings, auto_scale
from .setup_dialog import SetupDialog
from .stats import CSV_HEADER, Measurement, Tracker, csv_row
from .style import (BAD_COLOR, BG_COLOR, DIM_TEXT, FORWARD_COLOR, GOOD_COLOR, OFFLINE, REC_COLOR,
                    REFLECTED_COLOR, TEXT_COLOR, WARN_COLOR, Hud, PillButton, ReadoutBox,
                    swr_color)
from .theme import THEMES, ThemeManager
from .updates import Updates
from .widgets import BarMeter, StripChart
from .worker import MeterWorker

APP_NAME = "MP Power Meter"
ROOT = Path(__file__).resolve().parent.parent
MODES = (("live", "Live", "Big read-out: live forward power (Ctrl+1)"),
         ("peak", "Peak", "Big read-out: peak forward power over the peak window (Ctrl+2)"),
         ("average", "Avg", "Big read-out: average forward power while transmitting (Ctrl+3)"))
# The connection dot shown in the Small layout (which has no status bar).
LINK_COLORS = {"ok": GOOD_COLOR,             # readings arriving
               "nodata": WARN_COLOR,         # connected, but the meter isn't answering
               "offline": BAD_COLOR,         # not connected to the daemon / serial port
               "connecting": OFFLINE}
LAYOUTS = (("full", "&Full", "Ctrl+Shift+1"),
           ("meter", "&Meter only", "Ctrl+Shift+2"),
           ("small", "&Small", "Ctrl+Shift+3"))
# Status-bar text colours: the bright ones, as the status bar is dark like the window.
OK_COLOR = GOOD_COLOR.name()
ERR_COLOR = BAD_COLOR.name()


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, theme: ThemeManager | None = None):
        super().__init__()
        self.settings = settings
        self.theme = theme
        self.updates = Updates(self, lambda: self.settings, APP_NAME, __version__, __url__)
        self.tracker = Tracker(settings.peak_seconds, settings.average_seconds)
        self.worker: MeterWorker | None = None
        self.last: Measurement | None = None
        self.log_file = None
        self.log_writer = None
        self.log_rows = 0
        self._resume_path: str | None = None
        self._msg_error = False
        self._link = "connecting"
        self._rx_times: list[float] = []
        self.last_alarm: str | None = None      # field 3 of the latest reading

        self._build_ui()
        self._build_menus()
        self._apply_settings()
        self._show_offline()

        QTimer(self, interval=500, timeout=self._check_stale).start()
        QTimer(self, interval=100, timeout=self.chart.update).start()

    # ---- UI ----------------------------------------------------------------
    def _build_ui(self) -> None:
        canvas = QWidget()
        pal = canvas.palette()
        pal.setColor(QPalette.ColorRole.Window, BG_COLOR)
        pal.setColor(QPalette.ColorRole.WindowText, TEXT_COLOR)
        canvas.setPalette(pal)
        canvas.setAutoFillBackground(True)

        # top row: display mode, clear, record ... meter title
        self.mode_buttons: dict[str, PillButton] = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        self.top_row = QWidget()
        row = QHBoxLayout(self.top_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for key, text, tip in MODES:
            b = PillButton(text, tip, checkable=True)
            b.clicked.connect(lambda _=False, k=key: self.set_display(k))
            group.addButton(b)
            row.addWidget(b)
            self.mode_buttons[key] = b
        row.addSpacing(10)
        clear = PillButton("Clear", "Clear the chart, peak and average (Ctrl+L)")
        clear.clicked.connect(self.clear)
        row.addWidget(clear)
        self.rec_button = PillButton("● Rec", "Record readings to a CSV file (Ctrl+R)",
                                     checkable=True, fill=REC_COLOR)
        self.rec_button.clicked.connect(lambda on: self.act_log.setChecked(on))
        row.addWidget(self.rec_button)
        row.addSpacing(10)
        self.alarm_button = PillButton("Alarm off", "")
        self.alarm_button.clicked.connect(self.toggle_alarm)
        row.addWidget(self.alarm_button)
        self._alarm_busy = False               # greyed out by _show_offline() until data comes
        row.addStretch(1)
        self.mode_box = ReadoutBox("Pk/Avg/Tune", sample="Tune Up")
        self.mode_box.setToolTip(
            "The meter's Peak/Average/Tune Up button: w = Average, W = Peak, T = Tune Up")
        row.addWidget(self.mode_box)
        self.title_box = ReadoutBox("LP-100A", sample="WWWWWW")
        self.title_box.setToolTip("Callsign set in the meter")
        row.addWidget(self.title_box)

        # HUD, bars, small read-outs
        self.hud = Hud([("fwd", "Forward", 3.0), ("ref", "Reflected", 1.9), ("swr", "SWR", 1.9)])
        self.hud.sample("fwd", "8888.8 W")
        self.hud.sample("ref", "888.88 W")

        self.bar_fwd = BarMeter("Forward", "W", color=FORWARD_COLOR)
        self.bar_ref = BarMeter("Reflected", "W", full=10.0, color=REFLECTED_COLOR)
        self.bar_swr = BarMeter("SWR", "", full=3.0, swr=True)
        self.bars = QWidget()
        bars = QVBoxLayout(self.bars)
        bars.setContentsMargins(0, 0, 0, 0)
        bars.setSpacing(6)
        for b in (self.bar_fwd, self.bar_ref, self.bar_swr):
            bars.addWidget(b)
        bars.addStretch(1)

        self.r_peak = ReadoutBox("Peak")
        self.r_avg = ReadoutBox("Avg")
        self.r_dbm = ReadoutBox("Power", sample="88.8 dBm")
        self.r_rl = ReadoutBox("RL", sample="88.8 dB")
        self.r_z = ReadoutBox("|Z|", sample="888.8 Ω")
        self.r_phase = ReadoutBox("Phase", sample="−88.8°")
        self.r_r = ReadoutBox("R", sample="888.8 Ω")
        self.r_r.setToolTip("Resistance: |Z| × cos(phase)")
        self.r_x = ReadoutBox("X", sample="−888.8 Ω")
        self.r_x.setToolTip("Reactance: |Z| × sin(phase); + inductive, − capacitive")
        self.boxes = QWidget()
        boxes = QGridLayout(self.boxes)
        boxes.setContentsMargins(0, 0, 0, 0)
        boxes.setSpacing(4)
        for i, w in enumerate((self.r_peak, self.r_avg, self.r_dbm, self.r_rl, self.r_z, self.r_phase,
                               self.r_r, self.r_x)):
            boxes.addWidget(w, i // 2, i % 2)
        boxes.setRowStretch(4, 1)

        mid = QHBoxLayout()
        mid.setSpacing(10)
        hud_col = QVBoxLayout()
        hud_col.addWidget(self.hud)
        hud_col.addStretch(1)
        mid.addLayout(hud_col)
        mid.addWidget(self.bars, 1)
        mid.addWidget(self.boxes)

        self.chart = StripChart(self.settings.chart_seconds)

        self.outer = outer = QVBoxLayout(canvas)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(10)
        outer.addWidget(self.top_row)
        outer.addLayout(mid)
        outer.addWidget(self.chart, 1)
        canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        canvas.customContextMenuRequested.connect(self._context_menu)
        self.setCentralWidget(canvas)

        sb = self.statusBar()
        sb.setStyleSheet(f"QStatusBar {{ background: {BG_COLOR.name()}; }}"
                         f"QStatusBar, QStatusBar QLabel {{ color: {DIM_TEXT.name()}; }}"
                         "QStatusBar::item { border: none; }")
        self.st_msg = QLabel()
        self.st_log = QLabel()
        self.st_tx = QLabel()
        self.st_rate = QLabel()
        self.conn_label = QLabel()
        sb.addWidget(self.st_msg, 1)
        for w in (self.st_log, self.st_tx, self.st_rate, self.conn_label):
            sb.addPermanentWidget(w)
        self.resize(1000, 660)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&Main")
        a = m.addAction("&Setup…", self.open_setup)
        a.setShortcut(QKeySequence("Ctrl+,"))
        self.act_connect = m.addAction("Re&connect", self.start)
        self.act_connect.setShortcut(QKeySequence("Ctrl+Shift+R"))
        m.addSeparator()
        self.act_log = QAction("&Record to CSV…", self, checkable=True)
        self.act_log.setShortcut(QKeySequence("Ctrl+R"))
        self.act_log.toggled.connect(self.toggle_logging)
        m.addAction(self.act_log)
        self.act_tx_only = QAction("Record only while transmitting", self, checkable=True)
        self.act_tx_only.setChecked(self.settings.log_tx_only)
        self.act_tx_only.toggled.connect(lambda on: setattr(self.settings, "log_tx_only", on))
        m.addAction(self.act_tx_only)
        m.addSeparator()
        a = m.addAction("&Quit", self.close)
        a.setShortcut(QKeySequence.StandardKey.Quit)

        v = mb.addMenu("&View")
        lg = QActionGroup(self)
        self.layout_actions = {}
        for key, label, sc in LAYOUTS:
            a = QAction(label, self, checkable=True)
            a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _=False, k=key: self.set_layout(k))
            lg.addAction(a)
            v.addAction(a)
            self.layout_actions[key] = a
        v.addSeparator()
        g = QActionGroup(self)
        self.display_actions = {}
        for (key, _text, _tip), (label, sc) in zip(MODES, (("&Live forward power", "Ctrl+1"),
                                                           ("&Peak hold", "Ctrl+2"),
                                                           ("&Average", "Ctrl+3"))):
            a = QAction(label, self, checkable=True)
            a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _=False, k=key: self.set_display(k))
            g.addAction(a)
            v.addAction(a)
            self.display_actions[key] = a
        v.addSeparator()
        a = v.addAction("&Clear chart, peak and average", self.clear)
        a.setShortcut(QKeySequence("Ctrl+L"))
        self.act_top = QAction("Always on &top", self, checkable=True)
        self.act_top.toggled.connect(self.set_on_top)
        v.addAction(self.act_top)
        v.addSeparator()
        t = v.addMenu("T&heme")
        tg = QActionGroup(self)
        self.theme_actions = {}
        for key, label in THEMES:
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            tg.addAction(a)
            t.addAction(a)
            self.theme_actions[key] = a

        h = mb.addMenu("&Help")
        a = h.addAction("&User guide", self.show_help)
        a.setShortcut(QKeySequence.StandardKey.HelpContents)
        h.addSeparator()
        h.addAction("Check for &updates…", self.updates.check_now)
        h.addAction(f"&About {APP_NAME}", self.about)

    # ---- layouts --------------------------------------------------------------
    def set_layout(self, key: str) -> None:
        """Full: everything. Meter only: buttons, read-out and bars. Small: just
        the forward / reflected / SWR values side by side."""
        if key not in dict((k, 1) for k, *_ in LAYOUTS):
            key = "full"
        old = getattr(self, "_layout", None)
        if old is not None and old != key:
            self._remember_size(old)
        self._layout = self.settings.layout = key
        full, small = key == "full", key == "small"
        self.top_row.setVisible(not small)
        self.bars.setVisible(not small)
        self.boxes.setVisible(full)
        self.chart.setVisible(full)
        self.statusBar().setVisible(not small)
        self.hud.set_horizontal(small, scale=2.2)
        self.hud.set_show_dot(small)
        if not self._rx_times:
            self._show_offline()      # dashes or greyed values, to suit the layout
        m = 6 if small else 8
        self.outer.setContentsMargins(m, m, m, m)
        self.layout_actions[key].setChecked(True)
        self.setMaximumHeight(16777215)
        self.setMinimumSize(0, 0)
        # Let the layouts settle before sizing the window to them.
        QTimer.singleShot(0, lambda: self._size_for_layout(key))

    def _size_for_layout(self, key: str) -> None:
        """Size the window for this layout. Only the size changes: the window
        stays where it is. Full can be maximized; the compact layouts can't."""
        if key != self._layout:
            return
        q = QSettings("mp-power-meter", "mp-power-meter")
        if key == "full" and q.value("maximized/full", False, type=bool):
            self.showMaximized()
            return
        if self.isMaximized():
            self.showNormal()
        self.centralWidget().layout().activate()
        hint = self.minimumSizeHint()
        if key == "full":
            default = QSize(1000, 660)
        else:
            # Only the width is free; the height is whatever the contents need.
            self.setFixedHeight(hint.height())
            self.setMaximumWidth(16777215)
            self.setMinimumWidth(hint.width())
            default = QSize(max(hint.width(), 820 if key == "meter" else 0), hint.height())
        size = QSettings("mp-power-meter", "mp-power-meter").value(f"size/{key}", default)
        if not isinstance(size, QSize):
            size = default
        self.resize(max(size.width(), hint.width()),
                    hint.height() if key != "full" else max(size.height(), hint.height()))

    def _remember_size(self, key: str) -> None:
        q = QSettings("mp-power-meter", "mp-power-meter")
        maximized = self.isMaximized()
        q.setValue(f"maximized/{key}", maximized)
        q.setValue(f"size/{key}", self.normalGeometry().size() if maximized else self.size())

    def restore_session(self) -> None:
        """Call before show(): window position and size, recent chart data.
        Recording is resumed by resume_recording() once the window is up."""
        s = self.settings
        if s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(s.window_geometry.encode("ascii")))
        n = session.load_history(self.chart, self.tracker)
        if n:
            full = self.settings.full_scale_w or auto_scale(self.chart.peak())
            self.chart.full = full
            self.bar_fwd.set_full(full)
            self.bar_ref.set_full(max(full / 10, 1))

    def resume_recording(self) -> None:
        s = self.settings
        if s.recording and s.log_file:
            self._resume_path = s.log_file
            try:
                self.act_log.setChecked(True)
            finally:
                self._resume_path = None

    def _save_session(self) -> None:
        s = self.settings
        self._remember_size(self._layout)
        s.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        s.recording = self.log_file is not None
        session.save_history(self.chart, self.tracker)
        s.save()

    def _context_menu(self, pos) -> None:
        menu = QMenu(self)
        for key, *_ in LAYOUTS:
            menu.addAction(self.layout_actions[key])
        menu.addSeparator()
        for key, *_ in MODES:
            menu.addAction(self.display_actions[key])
        menu.addSeparator()
        menu.addAction(self.act_top)
        menu.addAction("Setup…", self.open_setup)
        menu.exec(self.centralWidget().mapToGlobal(pos))

    def _apply_settings(self) -> None:
        s = self.settings
        self.tracker.peak_seconds = s.peak_seconds
        self.tracker.average_seconds = s.average_seconds
        self.chart.seconds = s.chart_seconds
        self.r_peak.setToolTip(f"Highest forward power in the last {s.peak_seconds:g} s (Main ▸ Setup)")
        self.r_avg.setToolTip(f"Average forward power while transmitting, last {s.average_seconds:g} s "
                              "(Main ▸ Setup)")
        self.set_display(s.display)
        self.act_top.setChecked(s.always_on_top)
        self.set_theme(s.theme)
        self.setWindowTitle(f"{APP_NAME} — {s.describe()}")
        if getattr(self, "_layout", None) != s.layout:
            self.set_layout(s.layout)

    # ---- connection ---------------------------------------------------------
    def start(self) -> None:
        self.stop()
        self.tracker.reset()
        self._set_conn(None, f"Connecting to {self.settings.describe()} …")
        self._set_link("connecting", f"Connecting to {self.settings.describe()} …")
        w = MeterWorker(self.settings, self)
        w.reading.connect(self.on_reading)
        w.connected.connect(self._on_connected)
        w.disconnected.connect(self._on_disconnected)
        w.no_data.connect(self._on_no_data)
        w.port_busy.connect(self.on_port_busy)
        w.alarm_done.connect(self._on_alarm_done)
        self.worker = w
        w.start()

    def stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
        self._alarm_busy = False

    # ---- SWR alarm ------------------------------------------------------------
    def toggle_alarm(self) -> None:
        """Alarm on: step it round to Off. Alarm off: step it back to the set
        point it had before (1.5 if we never saw one). The worker presses 'A'."""
        if self.worker is None or self._alarm_busy or self.last_alarm is None:
            return
        turning_off = self.last_alarm != "0"
        target = "0" if turning_off else self.settings.swr_alarm_restore
        self._alarm_busy = True
        self._set_alarm_button(self.last_alarm)
        self.message("Turning the SWR alarm off …" if turning_off else
                     f"Turning the SWR alarm on at {SWR_ALARMS.get(target, target)} …")
        self.worker.set_alarm(target)

    def _on_alarm_done(self, ok: bool, text: str) -> None:
        self._alarm_busy = False
        self.message(text, error=not ok, timeout=5 if ok else 0)
        self._set_alarm_button(self.last_alarm)

    def _set_alarm_button(self, setting: str | None) -> None:
        """setting: the meter's field 3, or None with no live data. Soft red
        while the alarm is off; a click toggles it."""
        b = self.alarm_button
        b.set_highlight(BAD_COLOR if setting == "0" else None)
        self.hud.set_warning("Red dot: the meter's SWR alarm is off" if setting == "0" else "")
        restore = SWR_ALARMS.get(self.settings.swr_alarm_restore, self.settings.swr_alarm_restore)
        if self._alarm_busy:
            b.setEnabled(False)
            b.setToolTip("Setting the SWR alarm …")
        elif setting is None:
            b.setEnabled(False)
            b.setToolTip("Turn the meter's SWR alarm off (no data from the meter)")
        elif setting == "0":
            b.setEnabled(True)
            b.setToolTip("The meter's SWR alarm is off: nothing will warn you of a high SWR.\n"
                         f"Click to turn it back on at {restore}")
        else:
            b.setEnabled(True)
            b.setToolTip(f"Turn the meter's SWR alarm off (set at {SWR_ALARMS.get(setting, setting)})")

    def _set_conn(self, ok: bool | None, text: str) -> None:
        if ok is None:
            self.conn_label.setText(f"  {text}")
            self.conn_label.setStyleSheet("")
        elif ok:
            self.conn_label.setText(f"  ● {text}")
            self.conn_label.setStyleSheet(f"color: {OK_COLOR};")
            if self._msg_error:
                self.message("")
        else:
            self.conn_label.setText("  ○ Not connected")
            self.conn_label.setStyleSheet(f"color: {ERR_COLOR};")
            self.message(text, error=True)

    def message(self, text: str, error: bool = False, timeout: float = 0) -> None:
        """Left side of the status bar. Errors stay until the connection comes
        back; notices can fade after ``timeout`` seconds."""
        self.st_msg.setText(text)
        self._msg_error = error
        if timeout:
            QTimer.singleShot(int(timeout * 1000),
                              lambda: self.st_msg.text() == text and self.message(""))

    def _set_link(self, state: str, tooltip: str) -> None:
        """Connection state for the Small layout's dot and the read-out's tooltip."""
        self._link = state
        self.hud.set_status(LINK_COLORS[state], tooltip)

    def _on_connected(self, _description: str) -> None:
        self._set_conn(True, f"Connected: {self.settings.describe()}")
        # Grey until the first reading turns it green.
        self._set_link("connecting", f"Connected to {self.settings.describe()}, waiting for the meter …")

    def _on_no_data(self) -> None:
        self.message("No data from the meter — is it switched on?", error=True)
        self._set_link("nodata", f"Connected to {self.settings.describe()}, but no data from the "
                                 "meter — is it switched on?")

    def _on_disconnected(self, why: str) -> None:
        self._set_conn(False, why)
        self._set_link("offline", f"Not connected: {why}")
        self._show_offline()

    def on_port_busy(self, device: str, who: str) -> None:
        self._set_conn(False, f"{device} is in use by {who}")
        self._set_link("offline", f"Not connected: {device} is in use by {who}")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Serial port in use")
        box.setText(f"{device} is already open in {who}.")
        box.setInformativeText("If that's mp-power-meterd, the meter is available through it. "
                               "Connect to the daemon on this computer instead?")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.settings.connection = "network"
            self.settings.net_host = "localhost"
            if not self.settings.net_port:
                self.settings.net_port = DEFAULT_TCP_PORT
            self.settings.save()
            self.setWindowTitle(f"{APP_NAME} — {self.settings.describe()}")
            self.start()

    # ---- readings -----------------------------------------------------------
    def on_reading(self, r: Reading) -> None:
        m = self.tracker.update(r)
        self.last = m
        now = time.monotonic()
        self._rx_times.append(now)
        self._rx_times = [t for t in self._rx_times if now - t <= 2.0]

        self.chart.add(m.forward_w, m.reflected_w, now)
        full = self.settings.full_scale_w or auto_scale(max(self.chart.peak(), m.peak_w))
        self.chart.full = full
        self.bar_fwd.set_full(full)
        self.bar_ref.set_full(max(full / 10, 1))

        zs = m.z_screen                 # transmitting with the meter on its Z screen: no power figures
        on = m.forward_w > 0 or m.transmitting
        big = {"live": m.forward_w, "peak": m.peak_w, "average": m.average_w}[self.settings.display]
        self.hud.set_dim(False)
        if self._link != "ok":
            self._set_link("ok", f"Connected: {self.settings.describe()}")
        # On the Z screen the meter sends no power figures: say so, in yellow.
        self.hud.set("fwd", "N/A" if zs else fmt_watts(big), WARN_COLOR if zs else FORWARD_COLOR,
                     label=self._fwd_label(zs))
        self.hud.set("ref", "N/A" if zs else fmt_watts(m.reflected_w),
                     WARN_COLOR if zs else REFLECTED_COLOR if on else OFFLINE)
        self.hud.set("swr", f"{m.swr:.2f}" if on else "—", swr_color(m.swr) if on else OFFLINE)
        self.bar_fwd.set_value(m.forward_w, peak=m.peak_w, dim=m.holding)
        self.bar_ref.set_value(m.reflected_w, dim=m.holding)
        self.bar_swr.set_value(m.swr if on else 1.0, dim=m.holding)

        self.r_peak.set(fmt_watts(m.peak_w), FORWARD_COLOR if m.peak_w > 0 else None)
        self.r_avg.set(fmt_watts(m.average_w), FORWARD_COLOR if m.average_w > 0 else None)
        self.r_dbm.set(f"{r.dbm:.1f} dBm" if on and m.power_known else "—")
        rl = None if m.swr <= 1 else -20 * math.log10((m.swr - 1) / (m.swr + 1))
        self.r_rl.set(f"{rl:.1f} dB" if on and rl is not None else "—")
        live = m.transmitting
        self.r_z.set(f"{r.z_ohms:.1f} Ω" if live else "—")
        self.r_phase.set(f"{r.phase_deg:.1f}°".replace("-", "−") if live else "—")
        self.r_r.set(f"{r.r_ohms:.1f} Ω" if live else "—")
        self.r_x.set(f"{r.x_ohms:+.1f} Ω".replace("-", "−") if live else "—")
        self.title_box.set(r.callsign or "—")
        self.mode_box.set(r.mode_name)
        self.hud.set_mode_letter(r.mode_letter)
        self.last_alarm = r.field3
        if r.field3 != "0" and not self._alarm_busy:
            # What turning it back on goes to. Not while stepping: the set
            # points passed on the way round to Off aren't the user's choice.
            self.settings.swr_alarm_restore = r.field3
        self._set_alarm_button(r.field3)
        self.mode_box.setToolTip(f"{r.mode_label}, set with the meter's Peak/Average/Tune Up button")

        if m.transmitting:
            self.st_tx.setText("  TX · meter on Z screen, no power reading" if zs else "  TX")
            self.st_tx.setStyleSheet(f"color: {ERR_COLOR}; font-weight: bold;")
        else:
            self.st_tx.setText("")
        self.st_rate.setText(f"  {len(self._rx_times) / 2:.0f}/s")

        if self.log_writer is not None and (on or not self.settings.log_tx_only):
            self.log_writer.writerow(csv_row(m))
            self.log_file.flush()
            self.log_rows += 1
            self.st_log.setText(f"  ● REC {self.log_rows}")

    def _show_offline(self) -> None:
        """No live data. Small keeps the last values, greyed out; the other
        layouts (which have the status bar) show grey dashes."""
        if getattr(self, "_layout", "full") == "small":
            self.hud.set_dim(True)
        else:
            self.hud.set_dim(False)
            for key in ("fwd", "ref", "swr"):
                self.hud.set(key, "—", OFFLINE)
            self.hud.set("fwd", "—", OFFLINE, label=self._fwd_label())
        for b in (self.bar_fwd, self.bar_ref, self.bar_swr):
            b.set_offline()
        for w in (self.r_peak, self.r_avg, self.r_dbm, self.r_rl, self.r_z, self.r_phase, self.r_r, self.r_x,
                  self.mode_box):
            w.set("—", OFFLINE)
        self.last_alarm = None
        self._set_alarm_button(None)
        self.st_tx.setText("")
        self.st_rate.setText("")

    def _check_stale(self) -> None:
        if self._rx_times and time.monotonic() - self._rx_times[-1] > 2.0:
            self._rx_times.clear()
            self._show_offline()
            if self._link == "ok":
                self._set_link("nodata", "No data from the meter for over 2 seconds")

    # ---- actions ------------------------------------------------------------
    def set_display(self, key: str) -> None:
        self.settings.display = key
        self.mode_buttons[key].setChecked(True)
        self.display_actions[key].setChecked(True)
        value, color = self.hud.rows[0][3], self.hud.rows[0][4]
        zs = self.last is not None and self.last.z_screen and bool(self._rx_times)   # live data
        label = self._fwd_label(zs)
        if zs:
            value, color = "N/A", WARN_COLOR
        elif self.last is not None and color != OFFLINE:
            m = self.last
            value = fmt_watts({"live": m.forward_w, "peak": m.peak_w, "average": m.average_w}[key])
        self.hud.set("fwd", value, color, label=label)

    def _fwd_label(self, z_screen: bool = False) -> str:
        """Heading over the big forward figure: what it shows, or why it's blank."""
        if z_screen:
            return "Forward · Z screen"
        return {"live": "Forward",
                "peak": f"Forward · peak {self.settings.peak_seconds:g} s",
                "average": f"Forward · average {self.settings.average_seconds:g} s"}[self.settings.display]

    def clear(self) -> None:
        self.tracker.reset()
        self.chart.clear()

    def set_on_top(self, on: bool) -> None:
        self.settings.always_on_top = on
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.show()

    def set_theme(self, key: str) -> None:
        """Light, dark or follow the desktop, for the menus, dialogs and title bar."""
        if key not in self.theme_actions:
            key = "system"
        self.settings.theme = key
        self.theme_actions[key].setChecked(True)
        if self.theme is not None and self.theme.mode != key:
            self.theme.set_mode(key)

    def _file_dialog_options(self) -> QFileDialog.Option:
        """The desktop's own file dialog doesn't follow our theme: use Qt's
        when the window doesn't look like the desktop."""
        if self.theme is not None and not self.theme.follows_desktop():
            return QFileDialog.Option.DontUseNativeDialog
        return QFileDialog.Option(0)

    def open_setup(self) -> None:
        d = SetupDialog(self.settings, self)
        if d.exec():
            key = lambda s: (s.connection, s.serial_device, s.baud_rate, s.net_host, s.net_port)  # noqa: E731
            old = key(self.settings)
            self.settings = d.result_settings()
            self.settings.save()
            self._apply_settings()
            if key(self.settings) != old:
                self.start()

    def toggle_logging(self, on: bool) -> None:
        self.rec_button.setChecked(on)
        if not on:
            if self.log_file:
                self.log_file.close()
            self.log_file = self.log_writer = None
            self.st_log.setText("")
            return
        if self.log_file:
            return
        resuming = self._resume_path is not None
        if resuming:
            path = self._resume_path
        else:
            start = self.settings.log_file or os.path.join(os.path.expanduser("~"), "power-log.csv")
            path, _ = QFileDialog.getSaveFileName(self, "Record readings to", start, "CSV files (*.csv)",
                                                  options=QFileDialog.Option.DontConfirmOverwrite
                                                  | self._file_dialog_options())
        f = None
        if path:
            try:
                f = open(path, "a", newline="")
            except OSError as e:
                if resuming:
                    self.message(f"Could not resume recording to {path}: {e.strerror or e}")
                    self.settings.recording = False
                else:
                    QMessageBox.warning(self, "Cannot record", str(e))
        if f is None:
            self.act_log.setChecked(False)
            return
        if resuming:
            self.message(f"Recording resumed: appending to {path}", timeout=10)
        self.settings.log_file = path
        self.log_file, self.log_writer, self.log_rows = f, csv.writer(f), 0
        if f.tell() == 0:
            self.log_writer.writerow(CSV_HEADER)
        self.st_log.setText("  ● REC 0")
        self.st_log.setStyleSheet(f"color: {ERR_COLOR};")
        self.st_log.setToolTip(f"Appending to {path}")

    def show_help(self) -> None:
        show_user_guide(self, ROOT / "docs" / "USER_GUIDE.md", f"{APP_NAME} — User Guide")

    def about(self) -> None:
        show_about(self, APP_NAME, __version__,
                   "Forward and reflected power, SWR and logging for the TelePost LP-100A "
                   "wattmeter, directly on its serial port or through mp-power-meterd.",
                   __author__, __url__)

    def closeEvent(self, ev) -> None:
        self.stop()
        self._save_session()
        if self.log_file:
            self.log_file.close()
            self.log_file = self.log_writer = None
        super().closeEvent(ev)


def fmt_watts(w: float) -> str:
    if w >= 1000:
        return f"{w:.0f} W"
    if w >= 100:
        return f"{w:.1f} W"
    return f"{w:.2f} W" if 0 < w < 10 else f"{w:.1f} W"


def set_identity(app: QApplication) -> None:
    """Names for QSettings, the desktop file and the window icon. No display name: Qt
    adds it to the end of every window title that doesn't already end with it, which
    doubled "{APP_NAME} — <context>" (see MP-STYLE, Naming)."""
    app.setOrganizationName("mp-power-meter")
    app.setApplicationName("mp-power-meter")
    app.setDesktopFileName("mp-power-meter")


def main(argv: list[str] | None = None) -> int:
    app = QApplication(sys.argv if argv is None else argv)
    set_identity(app)
    icon = QIcon.fromTheme("mp-power-meter")
    if icon.isNull():                    # running from the source tree, not installed
        icon = QIcon(str(ROOT / "data" / "mp-power-meter.svg"))
    app.setWindowIcon(icon)
    settings = Settings.load()
    theme = ThemeManager(app)
    theme.set_mode(settings.theme)
    w = MainWindow(settings, theme)
    w.restore_session()
    w.show()
    w.start()
    w.resume_recording()
    w.updates.start()
    return app.exec()

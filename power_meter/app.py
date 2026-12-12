"""MP Power Meter main window."""

from __future__ import annotations

import csv
import math
import os
import sys
import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QActionGroup, QFont, QIcon, QKeySequence
from PyQt6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QMainWindow, QMessageBox, QSizePolicy, QVBoxLayout, QWidget)

from . import DEFAULT_TCP_PORT, __version__
from .protocol import Reading
from .settings import Settings, auto_scale
from .setup_dialog import SetupDialog
from .stats import CSV_HEADER, Measurement, Tracker, csv_row
from .widgets import BLUE, RED, BarMeter, StripChart
from .worker import MeterWorker

APP_NAME = "MP Power Meter"
DISPLAY_LABELS = {"live": "Forward", "peak": "Peak", "average": "Average"}


class Readout(QWidget):
    """A small caption over a value."""

    def __init__(self, caption: str, parent=None):
        super().__init__(parent)
        self.caption = QLabel(caption)
        self.caption.setStyleSheet("color: palette(placeholder-text);")
        self.value = QLabel("—")
        f = QFont(self.value.font())
        f.setPointSizeF(f.pointSizeF() * 1.35)
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.value.setFont(f)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.caption)
        lay.addWidget(self.value)

    def set(self, text: str) -> None:
        self.value.setText(text)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.tracker = Tracker(settings.peak_seconds, settings.average_seconds)
        self.worker: MeterWorker | None = None
        self.last: Measurement | None = None
        self.log_file = None
        self.log_writer = None
        self.log_rows = 0
        self._rx_times: list[float] = []

        self.setWindowTitle(APP_NAME)
        self._build_ui()
        self._build_menus()
        self._apply_settings()

        self.stale_timer = QTimer(self, interval=500, timeout=self._check_stale)
        self.stale_timer.start()
        self.chart_timer = QTimer(self, interval=250, timeout=self.chart.update)
        self.chart_timer.start()

    # ---- UI ----------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(8)

        top = QHBoxLayout()
        big = QVBoxLayout()
        big.setSpacing(0)
        self.big_caption = QLabel("Forward")
        self.big_caption.setStyleSheet("color: palette(placeholder-text);")
        self.big_value = QLabel("—")
        bf = QFont(self.big_value.font())
        bf.setPointSizeF(bf.pointSizeF() * 3.6)
        bf.setBold(True)
        self.big_value.setFont(bf)
        self.big_value.setMinimumWidth(self.big_value.fontMetrics().horizontalAdvance("0000.0 W") + 8)
        big.addWidget(self.big_caption)
        big.addWidget(self.big_value)
        top.addLayout(big)
        top.addStretch(1)

        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        self.r_ref = Readout("Reflected")
        self.r_swr = Readout("SWR")
        self.r_dbm = Readout("Power")
        self.r_rl = Readout("Return loss")
        self.r_peak = Readout("Peak")
        self.r_avg = Readout("Average")
        self.r_z = Readout("|Z|")
        self.r_phase = Readout("Phase")
        for i, w in enumerate((self.r_ref, self.r_swr, self.r_peak, self.r_avg,
                               self.r_dbm, self.r_rl, self.r_z, self.r_phase)):
            grid.addWidget(w, i // 4, i % 4)
        top.addLayout(grid)
        outer.addLayout(top)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        outer.addWidget(line)

        self.bar_fwd = BarMeter("Forward", "W")
        self.bar_ref = BarMeter("Reflected", "W", color=RED)
        self.bar_swr = BarMeter("SWR", "", full=3.0, swr=True)
        for b in (self.bar_fwd, self.bar_ref, self.bar_swr):
            outer.addWidget(b)

        self.chart = StripChart(self.settings.chart_seconds)
        outer.addWidget(self.chart, 1)
        self.setCentralWidget(central)

        sb = self.statusBar()
        self.st_state = QLabel()
        self.st_tx = QLabel()
        self.st_rate = QLabel()
        self.st_log = QLabel()
        sb.addWidget(self.st_state, 1)
        sb.addPermanentWidget(self.st_log)
        sb.addPermanentWidget(self.st_tx)
        sb.addPermanentWidget(self.st_rate)
        self.resize(760, 560)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&Meter")
        a = m.addAction("&Setup…", self.open_setup)
        a.setShortcut(QKeySequence("Ctrl+,"))
        a = m.addAction("&Reconnect", self.reconnect)
        a.setShortcut(QKeySequence("Ctrl+Shift+R"))
        m.addSeparator()
        self.act_log = QAction("Record to &CSV…", self, checkable=True)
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
        g = QActionGroup(self)
        self.display_actions = {}
        for key, text, sc in (("live", "&Live forward power", "Ctrl+1"),
                              ("peak", "&Peak hold", "Ctrl+2"),
                              ("average", "&Average", "Ctrl+3")):
            a = QAction(f"Big readout: {text}", self, checkable=True)
            a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _=False, k=key: self.set_display(k))
            g.addAction(a)
            v.addAction(a)
            self.display_actions[key] = a
        v.addSeparator()
        a = v.addAction("&Clear chart and peak", self.clear)
        a.setShortcut(QKeySequence("Ctrl+L"))
        self.act_top = QAction("Always on &top", self, checkable=True)
        self.act_top.toggled.connect(self.set_on_top)
        v.addAction(self.act_top)

        h = mb.addMenu("&Help")
        h.addAction("&About", self.about)

    def _apply_settings(self) -> None:
        s = self.settings
        self.tracker.peak_seconds = s.peak_seconds
        self.tracker.average_seconds = s.average_seconds
        self.chart.seconds = s.chart_seconds
        self.display_actions[s.display].setChecked(True)
        self.set_display(s.display)
        self.act_top.setChecked(s.always_on_top)

    # ---- connection ---------------------------------------------------------
    def start(self) -> None:
        self.stop()
        self.tracker.reset()
        self.st_state.setText(f"Connecting to {self.settings.describe()}…")
        w = MeterWorker(self.settings, self)
        w.reading.connect(self.on_reading)
        w.connected.connect(lambda d: self.st_state.setText(f"Connected: {d}"))
        w.disconnected.connect(lambda why: self.st_state.setText(f"Not connected: {why}"))
        w.no_data.connect(lambda: self.st_state.setText(
            f"Connected to {self.settings.describe()}, but no data from the meter (is it on?)"))
        w.port_busy.connect(self.on_port_busy)
        self.worker = w
        w.start()

    def stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker = None

    def reconnect(self) -> None:
        self.start()

    def on_port_busy(self, device: str, who: str) -> None:
        self.st_state.setText(f"{device} is in use by {who}")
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
            self.start()

    # ---- readings -----------------------------------------------------------
    def on_reading(self, r: Reading) -> None:
        m = self.tracker.update(r)
        self.last = m
        now = time.monotonic()
        self._rx_times.append(now)
        self._rx_times = [t for t in self._rx_times if now - t <= 2.0]

        self.chart.add(r.forward_w, m.reflected_w, now)
        full = self.settings.full_scale_w or auto_scale(max(self.chart.peak(), m.peak_w))
        self.chart.full = full
        self.bar_fwd.set_full(full)
        self.bar_ref.set_full(max(full / 10, 1))

        big = {"live": r.forward_w, "peak": m.peak_w, "average": m.average_w}[self.settings.display]
        self.big_value.setText(f"{big:.1f} W" if big < 1000 else f"{big:.0f} W")
        self.bar_fwd.set_value(r.forward_w, peak=m.peak_w, dim=m.holding)
        self.bar_ref.set_value(m.reflected_w, dim=m.holding)
        self.bar_swr.set_value(m.swr if r.forward_w > 0 else 1.0, dim=m.holding)

        on = r.forward_w > 0
        self.r_ref.set(f"{m.reflected_w:.2f} W")
        self.r_swr.set(f"{m.swr:.2f}" if on else "—")
        self.r_peak.set(f"{m.peak_w:.1f} W")
        self.r_avg.set(f"{m.average_w:.1f} W")
        self.r_dbm.set(f"{r.dbm:.1f} dBm" if on else "—")
        rl = None if m.swr <= 1 else -20 * math.log10((m.swr - 1) / (m.swr + 1))
        self.r_rl.set(f"{rl:.1f} dB" if on and rl is not None else "—")
        live = m.transmitting
        self.r_z.set(f"{r.z_ohms:.1f} Ω" if live else "—")
        self.r_phase.set(f"{r.phase_deg:.1f}°" if live else "—")

        if m.transmitting:
            self.st_tx.setText(" TX ")
            self.st_tx.setStyleSheet(f"background: {RED.name()}; color: white; border-radius: 3px;")
        elif m.holding:
            self.st_tx.setText(" HOLD ")
            self.st_tx.setStyleSheet(f"background: {BLUE.name()}; color: white; border-radius: 3px;")
        else:
            self.st_tx.setText("")
            self.st_tx.setStyleSheet("")
        self.st_rate.setText(f"{len(self._rx_times) / 2:.0f}/s")

        if self.log_writer is not None and (on or not self.settings.log_tx_only):
            self.log_writer.writerow(csv_row(m))
            self.log_file.flush()
            self.log_rows += 1
            self.st_log.setText(f"● REC {self.log_rows}")

    def _check_stale(self) -> None:
        now = time.monotonic()
        if self._rx_times and now - self._rx_times[-1] > 2.0:
            self._rx_times.clear()
            self.st_rate.setText("0/s")
            self.big_value.setText("—")
            self.st_tx.setText("")
            self.st_tx.setStyleSheet("")

    # ---- actions ------------------------------------------------------------
    def set_display(self, key: str) -> None:
        self.settings.display = key
        self.big_caption.setText(DISPLAY_LABELS[key] + (
            f" ({self.settings.peak_seconds:g} s)" if key == "peak" else
            f" ({self.settings.average_seconds:g} s)" if key == "average" else ""))

    def clear(self) -> None:
        self.tracker.reset()
        self.chart.clear()

    def set_on_top(self, on: bool) -> None:
        self.settings.always_on_top = on
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.show()

    def open_setup(self) -> None:
        d = SetupDialog(self.settings, self)
        if d.exec():
            old = (self.settings.connection, self.settings.serial_device, self.settings.baud_rate,
                   self.settings.net_host, self.settings.net_port)
            self.settings = d.result_settings()
            self.settings.save()
            self._apply_settings()
            new = (self.settings.connection, self.settings.serial_device, self.settings.baud_rate,
                   self.settings.net_host, self.settings.net_port)
            if new != old:
                self.start()

    def toggle_logging(self, on: bool) -> None:
        if not on:
            if self.log_file:
                self.log_file.close()
            self.log_file = self.log_writer = None
            self.st_log.setText("")
            return
        start = self.settings.log_file or os.path.join(os.path.expanduser("~"), "power-log.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Record readings to", start, "CSV files (*.csv)",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            self.act_log.setChecked(False)
            return
        try:
            f = open(path, "a", newline="")
        except OSError as e:
            QMessageBox.warning(self, "Cannot record", str(e))
            self.act_log.setChecked(False)
            return
        self.settings.log_file = path
        self.log_file, self.log_writer, self.log_rows = f, csv.writer(f), 0
        if f.tell() == 0:
            self.log_writer.writerow(CSV_HEADER)
        self.st_log.setText("● REC 0")
        self.st_log.setToolTip(f"Appending to {path}")

    def about(self) -> None:
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<b>{APP_NAME}</b> {__version__}<p>Forward and reflected power, SWR and "
                          "logging for the TelePost LP-100A wattmeter, directly on its serial "
                          "port or through mp-power-meterd.</p>")

    def closeEvent(self, ev) -> None:
        self.stop()
        if self.log_file:
            self.log_file.close()
        self.settings.save()
        super().closeEvent(ev)


def main(argv: list[str] | None = None) -> int:
    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("mp-power-meter")
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("mp-power-meter")
    app.setWindowIcon(QIcon.fromTheme("mp-power-meter"))
    settings = Settings.load()
    w = MainWindow(settings)
    w.show()
    w.start()
    return app.exec()

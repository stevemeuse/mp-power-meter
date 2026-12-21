"""Setup dialog: connection, measurement windows and display scale."""

from __future__ import annotations

from dataclasses import replace

from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLineEdit,
                             QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget)

from .serialports import list_serial_ports
from .settings import BAUD_RATES, FULL_SCALES, Settings
from .theme import THEMES


class SetupDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Setup")
        self._s = replace(settings)

        conn = QGroupBox("Connect to the meter")
        self.rb_net = QRadioButton("Through mp-power-meterd (network)")
        self.rb_ser = QRadioButton("Directly on a serial port")
        group = QButtonGroup(self)
        group.addButton(self.rb_net)
        group.addButton(self.rb_ser)

        self.host = QLineEdit(self._s.net_host)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(self._s.net_port)
        net_row = QWidget()
        nl = QHBoxLayout(net_row)
        nl.setContentsMargins(24, 0, 0, 0)
        nl.addWidget(self.host, 3)
        nl.addWidget(self.port, 1)

        self.device = QComboBox()
        self.device.setEditable(True)
        self.baud = QComboBox()
        for b in BAUD_RATES:
            self.baud.addItem(str(b), b)
        self.baud.setCurrentIndex(max(self.baud.findData(self._s.baud_rate), 0))
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._fill_ports)
        ser_row = QWidget()
        sl = QHBoxLayout(ser_row)
        sl.setContentsMargins(24, 0, 0, 0)
        sl.addWidget(self.device, 4)
        sl.addWidget(self.baud, 1)
        sl.addWidget(refresh)
        self._fill_ports()

        cl = QVBoxLayout(conn)
        cl.addWidget(self.rb_net)
        cl.addWidget(net_row)
        cl.addWidget(self.rb_ser)
        cl.addWidget(ser_row)
        (self.rb_ser if self._s.connection == "serial" else self.rb_net).setChecked(True)
        self.rb_net.toggled.connect(lambda on: (net_row.setEnabled(on), ser_row.setEnabled(not on)))
        net_row.setEnabled(self.rb_net.isChecked())
        ser_row.setEnabled(self.rb_ser.isChecked())

        meas = QGroupBox("Measurement and display")
        self.peak = QDoubleSpinBox()
        self.peak.setRange(0.2, 60)
        self.peak.setSuffix(" s")
        self.peak.setValue(self._s.peak_seconds)
        self.avg = QDoubleSpinBox()
        self.avg.setRange(0.5, 600)
        self.avg.setSuffix(" s")
        self.avg.setValue(self._s.average_seconds)
        self.scale = QComboBox()
        for w in FULL_SCALES:
            self.scale.addItem("Automatic" if w == 0 else f"{w} W", w)
        self.scale.setCurrentIndex(max(self.scale.findData(self._s.full_scale_w), 0))
        self.chart = QComboBox()
        for sec, text in ((30, "30 seconds"), (60, "1 minute"), (120, "2 minutes"),
                          (300, "5 minutes"), (600, "10 minutes")):
            self.chart.addItem(text, sec)
        self.chart.setCurrentIndex(max(self.chart.findData(self._s.chart_seconds), 0))
        fl = QFormLayout(meas)
        fl.addRow("Peak hold window", self.peak)
        fl.addRow("Average window", self.avg)
        fl.addRow("Power full scale", self.scale)
        fl.addRow("Chart length", self.chart)
        self.theme = QComboBox()
        for key, label in THEMES:
            self.theme.addItem(label.replace("&", ""), key)
        self.theme.setCurrentIndex(max(self.theme.findData(self._s.theme), 0))
        self.theme.setToolTip("Menus, dialogs and title bar. System follows the desktop's setting.")
        fl.addRow("Theme", self.theme)
        self.check_updates = QCheckBox("Check GitHub for a newer version once a day")
        self.check_updates.setChecked(self._s.check_updates)
        fl.addRow(self.check_updates)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(conn)
        lay.addWidget(meas)
        lay.addWidget(bb)

    def _fill_ports(self) -> None:
        current = self.device.currentText() or self._s.serial_device
        self.device.clear()
        for p in list_serial_ports():
            self.device.addItem(p.label, p.device)
        i = self.device.findData(current)
        if i >= 0:
            self.device.setCurrentIndex(i)
        else:
            self.device.setEditText(current)

    def result_settings(self) -> Settings:
        s = self._s
        s.connection = "serial" if self.rb_ser.isChecked() else "network"
        s.net_host = self.host.text().strip() or "localhost"
        s.net_port = self.port.value()
        i = self.device.currentIndex()
        text = self.device.currentText().strip()
        s.serial_device = (self.device.itemData(i) if i >= 0 and self.device.itemText(i) == text
                           else text.split()[0] if text else "")
        s.baud_rate = self.baud.currentData()
        s.peak_seconds = self.peak.value()
        s.average_seconds = self.avg.value()
        s.full_scale_w = self.scale.currentData()
        s.chart_seconds = self.chart.currentData()
        s.theme = self.theme.currentData()
        s.check_updates = self.check_updates.isChecked()
        return s

"""Persistent GUI settings (QSettings, in ~/.config/mp-power-meter/)."""

from __future__ import annotations

from dataclasses import dataclass

from . import DEFAULT_BAUD, DEFAULT_TCP_PORT
from .settings_base import SettingsBase

BAUD_RATES = [9600, 19200, 38400, 57600, 115200]
FULL_SCALES = [0, 5, 10, 25, 50, 100, 200, 500, 1000, 1500, 2000, 3000, 5000]   # 0 = auto
AUTO_SCALES = [s for s in FULL_SCALES if s]


@dataclass
class Settings(SettingsBase):
    APP = "mp-power-meter"

    connection: str = "network"          # "network" (mp-power-meterd) | "serial" (direct)
    serial_device: str = ""
    baud_rate: int = DEFAULT_BAUD
    net_host: str = "localhost"
    net_port: int = DEFAULT_TCP_PORT
    display: str = "live"                # big readout: "live" | "peak" | "average"
    layout: str = "full"                 # window layout: "full" | "meter" | "small"
    peak_seconds: float = 2.0
    average_seconds: float = 5.0
    full_scale_w: int = 0                # 0 = auto
    chart_seconds: int = 60
    log_file: str = ""
    log_tx_only: bool = True
    recording: bool = False              # was recording at quit: resume at start-up
    always_on_top: bool = False
    theme: str = "system"                # menus, dialogs, title bar: "system" | "light" | "dark"
    check_updates: bool = True           # look for a newer release on GitHub once a day
    swr_alarm_restore: str = "1"         # field 3 the Alarm off button turns the alarm back on to
    window_geometry: str = ""            # base64 QMainWindow.saveGeometry(), as in rotor
    skipped_version: str = ""            # a release the user chose to skip ("" = none)
    last_update_check: int = 0           # when the last automatic update check ran (Unix time)

    def describe(self) -> str:
        if self.connection == "serial":
            return f"serial {self.serial_device or '(no device)'}"
        return f"mp-power-meterd at {self.net_host}:{self.net_port}"


def auto_scale(watts: float) -> int:
    for s in AUTO_SCALES:
        if watts <= s * 0.95:
            return s
    return AUTO_SCALES[-1]

"""Background thread that reads the meter and hands readings to the GUI."""

from __future__ import annotations

import threading

from PyQt6.QtCore import QThread, pyqtSignal

from .protocol import Reading
from .settings import Settings
from .sources import MeterError, MeterSource, NetworkMeter, PortBusyError, SerialMeter

RETRY_SECONDS = 2.0


def source_for(s: Settings) -> MeterSource:
    if s.connection == "serial":
        return SerialMeter(s.serial_device, s.baud_rate)
    return NetworkMeter(s.net_host, s.net_port)


class MeterWorker(QThread):
    reading = pyqtSignal(object)          # Reading
    connected = pyqtSignal(str)           # description
    disconnected = pyqtSignal(str)        # reason
    no_data = pyqtSignal()
    port_busy = pyqtSignal(str, str)      # device, who

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()
        self.wait(3000)

    def run(self) -> None:
        reported = None
        while not self._halt.is_set():
            src = source_for(self.settings)
            if self.settings.connection == "serial" and not self.settings.serial_device:
                self.disconnected.emit("no serial device chosen (Setup)")
                return
            try:
                src.open()
            except PortBusyError as e:
                who = ", ".join(f"{n} (pid {p})" for p, n in e.users) or "another program"
                self.port_busy.emit(e.device, who)
                return
            except MeterError as e:
                if str(e) != reported:
                    self.disconnected.emit(str(e))
                    reported = str(e)
                self._halt.wait(RETRY_SECONDS)
                continue
            reported = None
            self.connected.emit(src.description)
            silent = False
            try:
                while not self._halt.is_set():
                    r: Reading | None = src.read(timeout=1.0)
                    if r is None:
                        if not silent:
                            self.no_data.emit()
                            silent = True
                        continue
                    silent = False
                    self.reading.emit(r)
            except MeterError as e:
                self.disconnected.emit(str(e))
                reported = str(e)
            finally:
                src.close()
            self._halt.wait(RETRY_SECONDS)

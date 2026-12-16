"""Background thread that reads the meter and hands readings to the GUI."""

from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QThread, pyqtSignal

from .protocol import ALARM_STEP, AlarmOff, Reading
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
    alarm_off_done = pyqtSignal(bool, str)  # ok, message

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._halt = threading.Event()
        self._alarm_request = threading.Event()
        self._alarm: AlarmOff | None = None

    def alarm_off(self) -> None:
        """Turn the meter's SWR alarm off. Answers with alarm_off_done."""
        self._alarm_request.set()

    def _alarm_step(self, src: MeterSource, r: Reading | None) -> None:
        """Run the alarm-off job, if any, against the latest reading (None: none came)."""
        if self._alarm_request.is_set():
            self._alarm_request.clear()
            self._alarm = AlarmOff()
        job = self._alarm
        if job is None:
            return
        now = time.monotonic()
        if r is None:
            if job.timed_out(now):
                self._alarm = None
                self.alarm_off_done.emit(False, "SWR alarm: no reply from the meter")
            return
        what = job.step(r.field3, now)
        if what == "press":
            src.send(ALARM_STEP)
        elif what == "done":
            self._alarm = None
            self.alarm_off_done.emit(True, "SWR alarm off")
        elif what == "failed":
            self._alarm = None
            self.alarm_off_done.emit(False, f"Couldn't turn the SWR alarm off (it's at {r.swr_alarm})")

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
                    self._alarm_step(src, r)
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
                if self._alarm is not None:
                    self._alarm = None
                    self.alarm_off_done.emit(False, "SWR alarm: lost the connection")
            finally:
                src.close()
            self._halt.wait(RETRY_SECONDS)

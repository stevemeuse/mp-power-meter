"""Background thread that reads the meter and hands readings to the GUI."""

from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QThread, pyqtSignal

from .protocol import ALARM_STEP, SWR_ALARMS, AlarmSet, Reading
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
    alarm_done = pyqtSignal(bool, str)  # ok, message

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._halt = threading.Event()
        self._alarm_lock = threading.Lock()
        self._alarm_target: str | None = None     # a request from the GUI, not yet started
        self._alarm: AlarmSet | None = None

    def set_alarm(self, target: str) -> None:
        """Step the meter's SWR alarm to ``target`` (field 3; "0" = Off).
        Answers with alarm_done."""
        with self._alarm_lock:
            self._alarm_target = target

    def _alarm_step(self, src: MeterSource, r: Reading | None) -> None:
        """Run the alarm job, if any, against the latest reading (None: none came)."""
        with self._alarm_lock:
            target, self._alarm_target = self._alarm_target, None
        if target is not None:
            self._alarm = AlarmSet(target)
        job = self._alarm
        if job is None:
            return
        want = SWR_ALARMS.get(job.target, job.target)
        now = time.monotonic()
        if r is None:
            if job.timed_out(now):
                self._alarm = None
                self.alarm_done.emit(False, "SWR alarm: no reply from the meter")
            return
        what = job.step(r.field3, now)
        if what == "press":
            src.send(ALARM_STEP)
        elif what == "done":
            self._alarm = None
            self.alarm_done.emit(True, "SWR alarm off" if job.target == "0" else f"SWR alarm on at {want}")
        elif what == "failed":
            self._alarm = None
            self.alarm_done.emit(False, f"Couldn't set the SWR alarm to {want} (it's at {r.swr_alarm})")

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
                    else:
                        silent = False
                        self.reading.emit(r)
                    # After the reading, so the GUI has the result before alarm_done.
                    self._alarm_step(src, r)
            except MeterError as e:
                self.disconnected.emit(str(e))
                reported = str(e)
                if self._alarm is not None:
                    self._alarm = None
                    self.alarm_done.emit(False, "SWR alarm: lost the connection")
            finally:
                src.close()
            self._halt.wait(RETRY_SECONDS)

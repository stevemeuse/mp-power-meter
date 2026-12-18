"""Client-side connections to the meter: directly over serial, or through the daemon.

Both kinds return parsed :class:`~power_meter.protocol.Reading` objects from
``read()``, so the CLI and GUI don't care which one they have.
"""

from __future__ import annotations

import os
import socket
import time

from . import DEFAULT_BAUD, DEFAULT_TCP_PORT
from .protocol import POLL, RECORD_LEN, Framer, ParseError, Reading, parse


class MeterError(Exception):
    pass


class PortBusyError(MeterError):
    """The serial port is already open in another program (usually the daemon)."""

    def __init__(self, device: str, users: list[tuple[int, str]] | None = None):
        self.device = device
        self.users = users or []
        who = ", ".join(f"{name} (pid {pid})" for pid, name in self.users)
        msg = f"{device} is in use" + (f" by {who}" if who else " by another program")
        super().__init__(msg)


def port_users(device: str) -> list[tuple[int, str]]:
    """Processes (visible to us) that have ``device`` open, as (pid, name). Linux only: it
    reads /proc, so elsewhere (Windows, macOS) it finds none."""
    if not os.path.isdir("/proc"):
        return []
    try:
        target = os.path.realpath(device)
    except OSError:
        return []
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        fd_dir = f"/proc/{pid}/fd"
        try:
            for fd in os.listdir(fd_dir):
                try:
                    if os.readlink(f"{fd_dir}/{fd}") == target:
                        with open(f"/proc/{pid}/comm") as f:
                            found.append((int(pid), f.read().strip()))
                        break
                except OSError:
                    continue
        except OSError:
            continue
    return found


class MeterSource:
    description = ""

    def open(self) -> None:
        raise NotImplementedError

    def read(self, timeout: float = 1.0) -> Reading | None:
        """Return the next reading, or None if none arrived within ``timeout``."""
        raise NotImplementedError

    def send(self, data: bytes) -> None:
        """Send a command to the meter (such as ALARM_STEP)."""
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()


class SerialMeter(MeterSource):
    """Talks to the LP-100A directly, polling it with 'P'."""

    def __init__(self, device: str, baud: int = DEFAULT_BAUD, poll_interval: float = 0.1):
        self.device = device
        self.baud = baud
        self.poll_interval = poll_interval
        self.description = device
        self._ser = None
        self._last_poll = 0.0

    def open(self) -> None:
        import serial

        users = port_users(self.device)
        if users:
            raise PortBusyError(self.device, users)
        try:
            self._ser = serial.Serial(self.device, self.baud, bytesize=8, parity="N", stopbits=1,
                                      timeout=0.2, exclusive=True)
        except serial.SerialException as e:
            text = str(e).lower()
            if "lock" in text or "busy" in text or getattr(e, "errno", None) == 16:
                raise PortBusyError(self.device, port_users(self.device)) from e
            raise MeterError(f"cannot open {self.device}: {e}") from e
        self._ser.reset_input_buffer()

    def read(self, timeout: float = 1.0) -> Reading | None:
        if self._ser is None:
            raise MeterError("not open")
        wait = self._last_poll + self.poll_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        deadline = time.monotonic() + timeout
        framer = Framer()
        try:
            self._ser.reset_input_buffer()
            self._ser.write(POLL)
            self._last_poll = time.monotonic()
            while time.monotonic() < deadline:
                chunk = self._ser.read(RECORD_LEN)
                for rec in framer.feed(chunk):
                    try:
                        return parse(rec)
                    except ParseError:
                        continue
        except OSError as e:  # serial.SerialException is an OSError too
            raise MeterError(f"{self.device}: {e}") from e
        return None

    def send(self, data: bytes) -> None:
        if self._ser is None:
            raise MeterError("not open")
        try:
            self._ser.write(data)
        except OSError as e:
            raise MeterError(f"{self.device}: {e}") from e
        # Give the meter a poll interval to act on it before the next poll.
        self._last_poll = time.monotonic()

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None


class NetworkMeter(MeterSource):
    """Reads the record stream that mp-power-meterd sends to every client.

    If nothing arrives for a while it sends a 'P' itself, so it also works with
    a plain serial-to-TCP bridge (ser2net and the like) that does no polling.
    """

    def __init__(self, host: str, port: int = DEFAULT_TCP_PORT, poll_if_silent: float = 0.5):
        self.host = host
        self.port = port
        self.poll_if_silent = poll_if_silent
        self.description = f"{host}:{port}"
        self._sock: socket.socket | None = None
        self._framer = Framer()
        self._pending: list[bytes] = []
        self._last_rx = 0.0

    def open(self) -> None:
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=5)
        except OSError as e:
            raise MeterError(f"cannot connect to {self.host}:{self.port}: {e}") from e
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._last_rx = time.monotonic()
        self._pending.clear()
        self._framer.flush()

    def read(self, timeout: float = 1.0) -> Reading | None:
        if self._sock is None:
            raise MeterError("not connected")
        deadline = time.monotonic() + timeout
        while True:
            while self._pending:
                rec = self._pending.pop(0)
                try:
                    return parse(rec)
                except ParseError:
                    continue
            now = time.monotonic()
            if now >= deadline:
                return None
            if now - self._last_rx > self.poll_if_silent:
                self._send(POLL)
                self._last_rx = now
            self._sock.settimeout(min(deadline - now, 0.1))
            try:
                data = self._sock.recv(4096)
            except socket.timeout:
                continue
            except OSError as e:
                raise MeterError(f"{self.description}: {e}") from e
            if not data:
                raise MeterError(f"{self.description}: connection closed by the daemon")
            self._last_rx = time.monotonic()
            self._pending.extend(self._framer.feed(data))

    def send(self, data: bytes) -> None:
        """The daemon passes it to the meter between polls."""
        if self._sock is None:
            raise MeterError("not connected")
        self._send(data)

    def _send(self, data: bytes) -> None:
        try:
            self._sock.sendall(data)
        except OSError as e:
            raise MeterError(f"{self.description}: {e}") from e

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None


def parse_host(text: str) -> tuple[str, int]:
    """'host', 'host:port' or '[v6addr]:port' -> (host, port)."""
    text = text.strip()
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        return host, int(rest.lstrip(":")) if rest.strip(":") else DEFAULT_TCP_PORT
    if text.count(":") == 1:
        host, port = text.split(":")
        return host, int(port)
    return text, DEFAULT_TCP_PORT

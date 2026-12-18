"""A pretend LP-100A on a pseudo-terminal, for tests and for trying the
software without the real meter:

    python3 -m tests.fake_meter            # prints the device path to use
"""

from __future__ import annotations

import errno
import math
import os
import select
import threading
import time
import unittest


def record(fwd: float, z: float = 61.1, phase: float = 2.9, swr: float = 1.23,
           callsign: str = "N0CALL", f3: str = "1", f5: str = "2", f6: str = "1") -> bytes:
    dbm = 10 * math.log10(fwd * 1000) if fwd > 0 else 0.5
    rec = f";{fwd:07.2f},{z:05.1f},{phase:05.1f},{f3},{callsign:<6.6},{f5},{f6},{dbm:04.1f},{swr:.2f}"
    return rec.encode("ascii")


class FakeMeter(threading.Thread):
    def __init__(self, power=lambda t: 0.0, answer: bool = True):
        super().__init__(daemon=True)
        try:
            import tty   # POSIX only (it needs termios)
        except ImportError:
            raise unittest.SkipTest("no pseudo-terminals here (Windows)") from None
        self.master, slave = os.openpty()
        tty.setraw(slave)
        self.path = os.ttyname(slave)
        # Keep the device end closed until a client opens it, so the fake
        # meter doesn't itself show up as a process using the port.
        tty.setraw(self.master)
        os.close(slave)
        self.power = power
        self.answer = answer
        self.received = bytearray()
        self.polls = 0
        self.alarm = "1"          # field 3, the SWR alarm set point; 'A' steps it 0..5 and round
        self._halt = threading.Event()
        self._t0 = time.monotonic()

    def run(self) -> None:
        while not self._halt.is_set():
            r, _, _ = select.select([self.master], [], [], 0.05)
            if not r:
                continue
            try:
                data = os.read(self.master, 1024)
            except OSError as e:
                if e.errno == errno.EIO:       # nobody has the device end open
                    self._halt.wait(0.05)
                    continue
                return
            self.received += data
            for b in data:
                if b == ord("P"):
                    self.polls += 1
                    if self.answer:
                        fwd = self.power(time.monotonic() - self._t0)
                        swr = 1.23 if fwd > 0 else 1.00
                        os.write(self.master, record(fwd, swr=swr, f3=self.alarm))
                elif b == ord("A"):
                    self.alarm = str((int(self.alarm) + 1) % 6)

    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=1)
        try:
            os.close(self.master)
        except OSError:
            pass


if __name__ == "__main__":
    m = FakeMeter(power=lambda t: max(0.0, 50 + 45 * math.sin(t / 3)) if int(t) % 20 < 14 else 0.0)
    m.start()
    print(f"fake LP-100A on {m.path}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        m.stop()

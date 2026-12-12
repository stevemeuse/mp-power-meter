"""End-to-end: daemon on a fake meter (pty), clients over TCP and serial."""

import asyncio
import socket
import threading
import time
import unittest

from power_meter.daemon import Daemon
from power_meter.protocol import RECORD_LEN, Framer, parse
from power_meter.sources import NetworkMeter, PortBusyError, SerialMeter
from tests.fake_meter import FakeMeter


class DaemonHarness:
    def __init__(self, device: str, interval: float = 0.02):
        self.daemon = Daemon(device, 115200, "127.0.0.1", 0, interval)
        self.ready = threading.Event()
        self.thread = threading.Thread(target=lambda: asyncio.run(self.daemon.run(self.ready)),
                                       daemon=True)

    def __enter__(self):
        self.thread.start()
        assert self.ready.wait(5), "daemon did not start"
        return self.daemon

    def __exit__(self, *exc):
        self.daemon.request_stop()
        self.thread.join(timeout=5)


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class DaemonTests(unittest.TestCase):
    def setUp(self):
        self.meter = FakeMeter(power=lambda t: 25.0)
        self.meter.start()

    def tearDown(self):
        self.meter.stop()

    def test_two_clients_get_same_stream(self):
        with DaemonHarness(self.meter.path) as d:
            a = NetworkMeter("127.0.0.1", d.bound_port)
            b = NetworkMeter("127.0.0.1", d.bound_port)
            with a, b:
                ra, rb = a.read(2), b.read(2)
                self.assertIsNotNone(ra)
                self.assertIsNotNone(rb)
                self.assertAlmostEqual(ra.forward_w, 25.0)
                self.assertAlmostEqual(rb.swr, 1.23)
                # Readings keep coming at the poll rate.
                for _ in range(10):
                    self.assertIsNotNone(a.read(1))

    def test_raw_passthrough_bytes(self):
        with DaemonHarness(self.meter.path) as d:
            with socket.create_connection(("127.0.0.1", d.bound_port), timeout=2) as s:
                f = Framer()
                recs = []
                while len(recs) < 3:
                    recs += f.feed(s.recv(4096))
                for r in recs:
                    self.assertEqual(len(r), RECORD_LEN)
                    self.assertTrue(r.startswith(b";"))
                    parse(r)

    def test_client_polls_are_absorbed_and_commands_forwarded(self):
        with DaemonHarness(self.meter.path, interval=0.05) as d:
            with socket.create_connection(("127.0.0.1", d.bound_port), timeout=2) as s:
                self.assertTrue(wait_for(lambda: self.meter.polls >= 2))
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                s.sendall(b"PPPP")
                time.sleep(0.1)      # separate TCP segments
                s.sendall(b"X1")
                self.assertTrue(wait_for(lambda: b"X1" in self.meter.received))
                time.sleep(0.2)
                # Only the daemon's own polls reached the meter: the client's
                # PPPP was absorbed, so the meter never saw more P's than the
                # daemon sent.
                self.assertLessEqual(bytes(self.meter.received).count(b"P"), d.poller.polls)

    def test_direct_serial_sees_port_busy(self):
        with DaemonHarness(self.meter.path):
            self.assertTrue(wait_for(lambda: self.meter.polls >= 1))
            with self.assertRaises(PortBusyError):
                SerialMeter(self.meter.path).open()

    def test_clients_see_daemon_stop(self):
        from power_meter.sources import MeterError
        h = DaemonHarness(self.meter.path)
        d = h.__enter__()
        c = NetworkMeter("127.0.0.1", d.bound_port)
        c.open()
        try:
            self.assertIsNotNone(c.read(2))
            h.__exit__(None, None, None)
            self.assertFalse(h.thread.is_alive(), "daemon did not shut down with a client connected")
            with self.assertRaises(MeterError):
                for _ in range(30):
                    c.read(0.1)
        finally:
            c.close()

    def test_daemon_waits_for_missing_port(self):
        with DaemonHarness("/dev/does-not-exist") as d:
            with NetworkMeter("127.0.0.1", d.bound_port, poll_if_silent=0.1) as c:
                self.assertIsNone(c.read(0.3))


class SilentMeterTests(unittest.TestCase):
    def test_meter_not_answering(self):
        meter = FakeMeter(answer=False)
        meter.start()
        try:
            with SerialMeter(meter.path, poll_interval=0) as m:
                self.assertIsNone(m.read(0.3))
        finally:
            meter.stop()


class DirectSerialTests(unittest.TestCase):
    def test_direct_read(self):
        meter = FakeMeter(power=lambda t: 100.0)
        meter.start()
        try:
            with SerialMeter(meter.path, poll_interval=0) as m:
                r = m.read(1)
                self.assertIsNotNone(r)
                self.assertAlmostEqual(r.forward_w, 100.0)
                self.assertAlmostEqual(r.dbm, 50.0)
        finally:
            meter.stop()


if __name__ == "__main__":
    unittest.main()

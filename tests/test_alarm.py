"""Turning the SWR alarm off and back on: the AlarmSet steps, then end to end on a fake meter."""

import time
import unittest

from power_meter.protocol import AlarmSet
from power_meter.sources import NetworkMeter, SerialMeter
from tests.fake_meter import FakeMeter
from tests.qt_helper import QApplication, reset_settings, settle
from tests.test_daemon import DaemonHarness


class AlarmSetSteps(unittest.TestCase):
    def test_already_off(self):
        self.assertEqual(AlarmSet().step("0", 0.0), "done")

    def test_waits_for_each_press_to_show(self):
        a = AlarmSet()
        self.assertEqual(a.step("4", 0.0), "press")
        self.assertEqual(a.step("4", 0.1), "wait")      # record sent before the press landed
        self.assertEqual(a.step("5", 0.2), "press")
        self.assertEqual(a.step("0", 0.3), "done")
        self.assertEqual(a.presses, 2)

    def test_meter_ignores_presses(self):
        a = AlarmSet()
        self.assertEqual(a.step("2", 0.0), "press")
        self.assertEqual(a.step("2", 1.0), "wait")
        self.assertEqual(a.step("2", 2.0), "failed")

    def test_never_reaches_off(self):
        a = AlarmSet()
        steps = [a.step(str(1 + i % 5), float(i)) for i in range(AlarmSet.MAX_PRESSES + 1)]
        self.assertEqual(steps[-1], "failed")

    def test_back_on_to_a_set_point(self):
        a = AlarmSet("2")
        self.assertEqual(a.step("0", 0.0), "press")
        self.assertEqual(a.step("1", 0.1), "press")
        self.assertEqual(a.step("2", 0.2), "done")

    def test_timed_out(self):
        a = AlarmSet()
        a.step("3", 0.0)
        self.assertFalse(a.timed_out(1.0))
        self.assertTrue(a.timed_out(2.0))


def run_off(src, target="0", timeout=5.0):
    """Drive AlarmSet the way the worker does; returns (result, presses)."""
    job = AlarmSet(target)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r = src.read(1.0)
        if r is None:
            continue
        what = job.step(r.field3, time.monotonic())
        if what == "press":
            src.send(b"A")
        elif what != "wait":
            return what, job.presses
    return "timeout", job.presses


class AlarmSetOnFakeMeter(unittest.TestCase):
    def setUp(self):
        self.meter = FakeMeter()
        self.meter.alarm = "3"
        self.meter.start()

    def tearDown(self):
        self.meter.stop()

    def test_serial(self):
        with SerialMeter(self.meter.path, 115200) as src:
            self.assertEqual(run_off(src), ("done", 3))     # 3 -> 4 -> 5 -> 0
            self.assertEqual(self.meter.alarm, "0")
            self.assertEqual(run_off(src, "3"), ("done", 3))  # 0 -> 1 -> 2 -> 3
        self.assertEqual(self.meter.alarm, "3")

    def test_through_daemon(self):
        with DaemonHarness(self.meter.path) as d:
            with NetworkMeter("127.0.0.1", d.bound_port) as src:
                self.assertEqual(run_off(src), ("done", 3))
        self.assertEqual(self.meter.alarm, "0")


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class AlarmButton(unittest.TestCase):
    def setUp(self):
        from power_meter.app import MainWindow
        from power_meter.settings import Settings
        reset_settings()
        self.meter = FakeMeter()
        self.meter.alarm = "2"
        self.meter.start()
        s = Settings()
        s.connection, s.serial_device, s.baud_rate = "serial", self.meter.path, 115200
        self.w = MainWindow(s)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.meter.stop()

    def wait(self, cond, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end and not cond():
            settle()
            time.sleep(0.01)
        return cond()

    def test_button(self):
        b = self.w.alarm_button
        self.assertFalse(b.isEnabled())                       # no data yet
        self.w.start()
        self.assertTrue(self.wait(b.isEnabled))
        self.assertIsNone(b.highlight)                       # alarm on: plain button
        for layout in ("full", "meter"):
            self.w.set_layout(layout)
            settle()
            self.assertTrue(b.isVisible(), layout)
        self.w.set_layout("small")
        settle()
        self.assertFalse(b.isVisible())
        self.w.set_layout("full")
        b.click()
        self.assertTrue(self.wait(lambda: self.meter.alarm == "0" and self.w.last_alarm == "0"))
        self.assertTrue(self.wait(lambda: self.w.st_msg.text() == "SWR alarm off"))
        self.assertIsNotNone(b.highlight)                    # alarm off: tinted red, still clickable
        self.assertTrue(b.isEnabled())
        self.assertEqual(self.w.settings.swr_alarm_restore, "2")   # not 3, 4 or 5 passed on the way
        b.click()                                            # back on, at the set point it had
        self.assertTrue(self.wait(lambda: self.meter.alarm == "2" and self.w.last_alarm == "2"))
        self.assertTrue(self.wait(lambda: self.w.st_msg.text() == "SWR alarm on at 2.0"))
        self.assertIsNone(b.highlight)
        self.meter.alarm = "0"                               # turned off at the meter
        self.assertTrue(self.wait(lambda: b.highlight is not None and b.isEnabled()))

if __name__ == "__main__":
    unittest.main()

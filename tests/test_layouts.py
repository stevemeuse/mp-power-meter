"""The window's Full / Meter only / Small layouts (offscreen, throwaway settings)."""

import unittest

from tests.qt_helper import QApplication, reset_settings, settle


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class LayoutTests(unittest.TestCase):
    def setUp(self):
        from power_meter.app import MainWindow
        from power_meter.settings import Settings
        reset_settings()
        self.settings = Settings()
        self.settings.net_port = 1          # nothing there; no connection needed
        self.w = MainWindow(self.settings)
        self.w.show()
        self.settle()

    def tearDown(self):
        self.w.close()

    def settle(self):
        settle()

    def shown(self):
        w = self.w
        return {"buttons": w.top_row.isVisible(), "bars": w.bars.isVisible(),
                "boxes": w.boxes.isVisible(), "chart": w.chart.isVisible(),
                "status": w.statusBar().isVisible(), "hud": w.hud.isVisible()}

    def test_full(self):
        self.w.set_layout("full")
        self.settle()
        self.assertTrue(all(self.shown().values()))

    def test_meter_only(self):
        self.w.set_layout("meter")
        self.settle()
        self.assertEqual(self.shown(), {"buttons": True, "bars": True, "boxes": False,
                                        "chart": False, "status": True, "hud": True})
        self.assertFalse(self.w.hud.horizontal)

    def test_small(self):
        self.w.set_layout("small")
        self.settle()
        self.assertEqual(self.shown(), {"buttons": False, "bars": False, "boxes": False,
                                        "chart": False, "status": False, "hud": True})
        self.assertTrue(self.w.hud.horizontal)
        self.assertLess(self.w.height(), 150)

    def test_layout_saved_and_sizes_remembered(self):
        from power_meter.settings import Settings
        self.w.resize(1100, 700)
        self.settle()
        size = (self.w.width(), self.w.height())   # Windows' wider fonts can make it a bit wider
        self.w.set_layout("small")
        self.settle()
        self.w.set_layout("full")
        self.settle()
        self.assertEqual((self.w.width(), self.w.height()), size)
        self.w.set_layout("meter")
        self.settle()
        self.w.close()
        self.assertEqual(Settings.load().layout, "meter")

    def reading(self, fwd=47.3, alarm="1"):
        from power_meter.protocol import parse
        from tests.fake_meter import record
        self.w.on_reading(parse(record(fwd, f3=alarm)))

    def test_small_red_dot_while_swr_alarm_off(self):
        self.w.set_layout("small")
        self.settle()
        hud = self.w.hud
        self.reading(alarm="2")
        self.assertFalse(hud.warning)
        self.reading(alarm="0")
        self.assertTrue(hud.warning)
        self.assertIn("SWR alarm is off", hud.toolTip())
        self.w._on_disconnected("connection refused")          # unknown now: no alarm dot
        self.assertFalse(hud.warning)
        self.reading(alarm="0")
        self.assertTrue(hud.warning)
        self.reading(alarm="1")                                # turned back on
        self.assertFalse(hud.warning)
        self.assertNotIn("SWR alarm", hud.toolTip())

    def test_small_offline_greys_last_values_and_shows_red_dot(self):
        from power_meter.style import BAD_COLOR, GOOD_COLOR, WARN_COLOR
        self.w.set_layout("small")
        self.settle()
        self.assertTrue(self.w.hud.show_dot)
        self.reading()
        self.assertFalse(self.w.hud.dim)
        self.assertEqual(self.w.hud.dot_color, GOOD_COLOR)
        self.w._on_no_data()
        self.assertEqual(self.w.hud.dot_color, WARN_COLOR)
        self.w._on_disconnected("connection refused")
        self.assertTrue(self.w.hud.dim)
        self.assertEqual(self.w.hud.dot_color, BAD_COLOR)
        self.assertIn("connection refused", self.w.hud.toolTip())
        self.assertEqual(self.w.hud.rows[0][3], "47.3 W")     # last value kept
        self.reading(50.0)                                     # back again
        self.assertFalse(self.w.hud.dim)
        self.assertEqual(self.w.hud.dot_color, GOOD_COLOR)

    def test_full_offline_shows_dashes_and_no_dot(self):
        self.w.set_layout("full")
        self.settle()
        self.assertFalse(self.w.hud.show_dot)
        self.reading()
        self.w._on_disconnected("connection refused")
        self.assertFalse(self.w.hud.dim)
        self.assertEqual(self.w.hud.rows[0][3], "—")

    def test_unknown_layout_falls_back_to_full(self):
        self.w.set_layout("bogus")
        self.settle()
        self.assertEqual(self.settings.layout, "full")


if __name__ == "__main__":
    unittest.main()

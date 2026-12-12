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
        self.w.set_layout("small")
        self.settle()
        self.w.set_layout("full")
        self.settle()
        self.assertEqual((self.w.width(), self.w.height()), (1100, 700))
        self.w.set_layout("meter")
        self.settle()
        self.w.close()
        self.assertEqual(Settings.load().layout, "meter")

    def test_unknown_layout_falls_back_to_full(self):
        self.w.set_layout("bogus")
        self.settle()
        self.assertEqual(self.settings.layout, "full")


if __name__ == "__main__":
    unittest.main()

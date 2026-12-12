"""State kept across restarts: window geometry, recording, recent chart data."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from tests.qt_helper import QApplication, reset_settings, settle


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class HistoryFileTests(unittest.TestCase):
    """session.save_history / load_history on their own."""

    def setUp(self):
        from power_meter.stats import Tracker
        from power_meter.widgets import StripChart
        self.Tracker, self.StripChart = Tracker, StripChart
        self.path = Path(tempfile.mkdtemp()) / "history.json"

    def test_round_trip_keeps_recent_points(self):
        from power_meter import session
        chart, tr = self.StripChart(seconds=60), self.Tracker(2, 5)
        now = time.monotonic()
        for age, w in ((50, 10.0), (20, 20.0), (1, 30.0)):
            chart.add(w, w / 100, now - age)
            tr._hist.append((now - age, w, True))
        session.save_history(chart, tr, self.path)

        chart2, tr2 = self.StripChart(seconds=60), self.Tracker(2, 5)
        self.assertEqual(session.load_history(chart2, tr2, self.path), 3)
        self.assertEqual([round(f) for _, f, _ in chart2.points], [10, 20, 30])
        ages = [time.monotonic() - t for t, _, _ in chart2.points]
        for got, want in zip(ages, (50, 20, 1)):
            self.assertAlmostEqual(got, want, delta=0.5)
        # Tracker keeps only its own (5 s) window.
        self.assertEqual([w for _, w, _ in tr2._hist], [30.0])

    def test_old_points_dropped(self):
        from power_meter import session
        old = time.time() - 3600
        self.path.write_text(json.dumps({"version": 1, "chart": [[old, 50, 1]],
                                         "tracker": [[old, 50, True]]}))
        chart, tr = self.StripChart(seconds=60), self.Tracker()
        self.assertEqual(session.load_history(chart, tr, self.path), 0)
        self.assertFalse(chart.points)
        self.assertFalse(tr._hist)

    def test_bad_files_ignored(self):
        from power_meter import session
        for text in ("not json", "[]", '{"version": 99}', '{"version": 1, "chart": [["x", 1, 2]]}'):
            self.path.write_text(text)
            chart, tr = self.StripChart(), self.Tracker()
            self.assertEqual(session.load_history(chart, tr, self.path), 0, text)
            self.assertFalse(chart.points)
        self.path.unlink()
        self.assertEqual(session.load_history(self.StripChart(), self.Tracker(), self.path), 0)


@unittest.skipIf(QApplication is None, "PyQt6 not installed")
class WindowSessionTests(unittest.TestCase):
    """Quit and start again, the way main() does."""

    def setUp(self):
        reset_settings()
        self.tmp = Path(tempfile.mkdtemp())

    def launch(self):
        from power_meter.app import MainWindow
        from power_meter.settings import Settings
        s = Settings.load()
        s.net_port = 1                       # nothing there; no connection needed
        w = MainWindow(s)
        w.restore_session()
        w.show()
        w.resume_recording()
        settle()
        return w

    def test_window_geometry_restored(self):
        w = self.launch()
        w.resize(1111, 707)
        settle()
        w.close()
        from power_meter.settings import Settings
        self.assertTrue(Settings.load().window_geometry)
        w2 = self.launch()
        self.assertEqual((w2.width(), w2.height()), (1111, 707))
        w2.close()

    def test_recording_resumes(self):
        path = self.tmp / "log.csv"
        w = self.launch()
        w._resume_path = str(path)           # stands in for the file dialog
        w.act_log.setChecked(True)
        w._resume_path = None
        self.assertIsNotNone(w.log_file)
        w.close()

        w2 = self.launch()
        self.assertIsNotNone(w2.log_file, "recording should resume")
        self.assertTrue(w2.rec_button.isChecked())
        self.assertTrue(w2.act_log.isChecked())
        self.assertIn("Recording resumed", w2.st_msg.text())
        self.assertEqual(w2.log_file.name, str(path))
        w2.act_log.setChecked(False)         # stop recording, then quit
        w2.close()

        w3 = self.launch()
        self.assertIsNone(w3.log_file, "recording was off at quit")
        self.assertFalse(w3.rec_button.isChecked())
        w3.close()
        # One header, no duplicates from resuming.
        self.assertEqual(path.read_text().count("forward_w"), 1)

    def test_recording_resume_failure_is_reported(self):
        from power_meter.settings import Settings
        s = Settings.load()
        s.recording, s.log_file = True, str(self.tmp / "missing-dir" / "log.csv")
        s.save()
        w = self.launch()
        self.assertIsNone(w.log_file)
        self.assertFalse(w.rec_button.isChecked())
        self.assertIn("Could not resume recording", w.st_msg.text())
        w.close()
        self.assertFalse(Settings.load().recording)

    def test_chart_restored(self):
        w = self.launch()
        now = time.monotonic()
        for i in range(10):
            w.chart.add(30.0 + i, 0.5, now - 10 + i)    # peak 39 W
        w.close()
        w2 = self.launch()
        self.assertEqual(len(w2.chart.points), 10)
        self.assertEqual(w2.chart.full, 50)          # auto scale from the restored 39 W peak
        w2.close()


if __name__ == "__main__":
    unittest.main()

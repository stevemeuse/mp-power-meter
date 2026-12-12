import unittest

from power_meter.protocol import parse
from power_meter.stats import Tracker, csv_row, CSV_HEADER

# A key-down / unkey sequence captured from the real meter (2026-12-11).
SEQ = [
    b";0000.00,044.5,066.0,1,N1JFU ,2,1,-0.3,1.00",
    b";0015.60,061.2,003.0,1,N1JFU ,1,1,41.9,1.23",
    b";0015.83,061.2,003.0,1,N1JFU ,1,1,41.9,1.23",
    b";0016.05,059.9,005.5,1,N1JFU ,1,1,42.0,1.00",   # carrier dropping
    b";0016.21,046.8,073.0,1,N1JFU ,1,1,42.1,1.00",
    b";0016.21,046.7,074.5,1,N1JFU ,1,1,42.1,1.00",   # meter holding
    b";0016.21,046.8,074.6,1,N1JFU ,1,1,42.1,1.00",
    b";0000.00,046.9,074.8,1,N1JFU ,2,1,-2.3,1.00",   # hold released
]


class TrackerTests(unittest.TestCase):
    def run_seq(self, tr, step=0.2):
        return [tr.update(parse(rec), now=i * step) for i, rec in enumerate(SEQ)]

    def test_swr_held_through_peak_hold(self):
        ms = self.run_seq(Tracker())
        self.assertAlmostEqual(ms[2].swr, 1.23)
        self.assertFalse(ms[2].holding)
        self.assertTrue(ms[5].holding)
        self.assertAlmostEqual(ms[5].swr, 1.23)
        self.assertGreater(ms[5].reflected_w, 0)
        self.assertFalse(ms[7].holding)
        self.assertEqual(ms[7].swr, 1.0)
        self.assertEqual(ms[7].reflected_w, 0)

    def test_peak_and_average(self):
        ms = self.run_seq(Tracker(peak_seconds=10, average_seconds=10))
        self.assertAlmostEqual(ms[-1].peak_w, 16.21)
        on = [15.60, 15.83]          # held readings are left out
        self.assertAlmostEqual(ms[-1].average_w, sum(on) / len(on))

    def test_peak_window_expires(self):
        tr = Tracker(peak_seconds=0.5, average_seconds=0.5)
        ms = self.run_seq(tr, step=0.3)
        self.assertEqual(ms[-1].peak_w, 16.21)      # still within 0.5 s
        m = tr.update(parse(SEQ[0]), now=10)
        self.assertEqual(m.peak_w, 0.0)
        self.assertEqual(m.average_w, 0.0)

    def test_csv_row(self):
        m = Tracker().update(parse(SEQ[1]), now=0)
        row = csv_row(m)
        self.assertEqual(len(row), len(CSV_HEADER))
        self.assertEqual(row[1], "15.60")
        self.assertEqual(row[3], "1.23")


if __name__ == "__main__":
    unittest.main()

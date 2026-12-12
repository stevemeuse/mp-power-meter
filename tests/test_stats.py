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


# Key-down with the meter on its Z / R / PH / X screen (captured 2026-12-11):
# forward power and dBm read idle, but |Z|, phase and SWR are live.
Z_SCREEN = [
    b";0000.00,046.6,074.5,1,N1JFU ,2,1,00.4,1.00",
    b";0000.00,061.4,002.9,1,N1JFU ,2,1,00.4,1.23",
    b";0000.00,061.4,002.9,1,N1JFU ,2,1,00.4,1.23",
    b";0000.00,046.8,074.5,1,N1JFU ,2,1,00.4,1.00",
]


class ZScreenTests(unittest.TestCase):
    def test_transmitting_on_z_screen(self):
        tr = Tracker()
        ms = [tr.update(parse(rec), now=i * 0.1) for i, rec in enumerate(Z_SCREEN)]
        self.assertEqual([m.z_screen for m in ms], [False, True, True, False])
        self.assertEqual([m.transmitting for m in ms], [False, True, True, False])
        self.assertAlmostEqual(ms[1].swr, 1.23)
        self.assertFalse(ms[1].holding)
        self.assertEqual(ms[1].average_w, 0.0)      # no power figure to average

    def test_frozen_power_on_z_screen(self):
        # On the Z screen the meter freezes power and dBm at their last value
        # from the power screen (here 8.44 W). Idle, key-down, unkey:
        idle = b";0008.44,046.7,074.5,1,N1JFU ,2,1,39.2,1.00"
        tx = b";0008.44,061.4,002.9,1,N1JFU ,2,1,39.2,1.23"
        tr = Tracker()
        seq = [idle] * 5 + [tx] * 5 + [idle] * 40
        ms = [tr.update(parse(rec), now=i * 0.1) for i, rec in enumerate(seq)]
        self.assertTrue(all(m.power_stale for m in ms))
        self.assertFalse(any(m.forward_w for m in ms))
        self.assertEqual([m.transmitting for m in ms], [False] * 5 + [True] * 5 + [False] * 40)
        self.assertEqual([m.z_screen for m in ms], [False] * 5 + [True] * 5 + [False] * 40)
        self.assertFalse(any(m.holding for m in ms))
        self.assertAlmostEqual(ms[7].swr, 1.23)
        self.assertEqual(ms[-1].swr, 1.0)

    def test_back_to_power_screen(self):
        tr = Tracker()
        stale = b";0008.44,046.7,074.5,1,N1JFU ,2,1,39.2,1.00"
        idle = b";0000.00,046.7,074.5,1,N1JFU ,2,1,00.4,1.00"
        tx = b";0012.50,061.4,002.9,1,N1JFU ,2,1,41.0,1.23"
        ms = [tr.update(parse(rec), now=i * 0.1) for i, rec in enumerate([stale, idle, tx])]
        self.assertTrue(ms[0].power_stale)
        self.assertFalse(ms[1].power_stale)
        self.assertTrue(ms[2].transmitting and ms[2].power_known)
        self.assertAlmostEqual(ms[2].forward_w, 12.5)

    def test_dummy_load(self):
        # SWR 1.00 into a dummy load: still a carrier (phase near 0), not a hold.
        tr = Tracker()
        recs = [b";0000.00,046.7,074.5,1,N1JFU ,2,1,00.4,1.00"] + \
               [b";0050.00,050.0,000.4,1,N1JFU ,1,1,47.0,1.00"] * 60
        ms = [tr.update(parse(rec), now=i * 0.1) for i, rec in enumerate(recs)]
        self.assertTrue(all(m.transmitting and not m.holding for m in ms[1:]))
        self.assertAlmostEqual(ms[-1].forward_w, 50.0)

    def test_power_screen_not_z_screen(self):
        ms = TrackerTests().run_seq(Tracker())
        self.assertFalse(any(m.z_screen for m in ms))


class TrackerTests(unittest.TestCase):
    def run_seq(self, tr, step=0.2):
        return [tr.update(parse(rec), now=i * step) for i, rec in enumerate(SEQ)]

    def test_zero_as_soon_as_carrier_drops(self):
        ms = self.run_seq(Tracker())
        self.assertTrue(ms[2].transmitting)
        self.assertAlmostEqual(ms[2].forward_w, 15.83)
        self.assertAlmostEqual(ms[2].swr, 1.23)
        self.assertGreater(ms[2].reflected_w, 0)
        for m in ms[4:7]:                 # the meter is still sending 16.21 W
            self.assertTrue(m.holding)
            self.assertFalse(m.transmitting)
            self.assertEqual((m.forward_w, m.reflected_w, m.swr), (0.0, 0.0, 1.0))
        self.assertFalse(ms[7].holding)
        self.assertEqual(ms[7].forward_w, 0.0)

    def test_peak_and_average(self):
        ms = self.run_seq(Tracker(peak_seconds=10, average_seconds=10))
        self.assertAlmostEqual(ms[-1].peak_w, 16.21)
        # Held readings are left out. The one as the carrier drops (phase 5.5°,
        # still a real load) counts as live.
        on = [15.60, 15.83, 16.05]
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

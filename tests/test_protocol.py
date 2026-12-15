import math
import unittest

from power_meter.protocol import RECORD_LEN, Framer, ParseError, parse

# Captured from the real meter on 2026-12-11.
IDLE = b";0000.00,044.6,066.2,1,N1JFU ,2,1,-0.3,1.00"
TX_10W = b";0010.07,061.1,002.9,1,N1JFU ,2,1,40.0,1.23"
TX_16W = b";0016.21,046.8,073.0,1,N1JFU ,1,1,42.1,1.00"


# Captured 2026-12-11 while cycling the meter's Peak/Average/Tune Up button (field 6).
MODE_W_LOWER = b";0000.00,046.8,074.7,1,N1JFU ,2,0,-7.8,1.00"
MODE_W_UPPER = b";0000.00,046.7,074.6,1,N1JFU ,2,1,00.4,1.00"
MODE_T = b";0000.00,046.8,074.7,1,N1JFU ,2,2,00.4,1.00"


class ModeTests(unittest.TestCase):
    def test_modes(self):
        for rec, code, letter, name, label in ((MODE_W_LOWER, "0", "w", "Average", "Average (w)"),
                                               (MODE_W_UPPER, "1", "W", "Peak", "Peak (W)"),
                                               (MODE_T, "2", "T", "Tune Up", "Tune Up (T)")):
            r = parse(rec)
            self.assertEqual(len(rec), RECORD_LEN)
            self.assertEqual((r.mode, r.mode_letter, r.mode_name, r.mode_label),
                             (code, letter, name, label))
            self.assertEqual(r.as_dict()["peak_avg_tune"], name)

    def test_unknown_mode(self):
        r = parse(MODE_T.replace(b",2,2,", b",2,7,"))
        self.assertEqual((r.mode_letter, r.mode_name, r.mode_label), ("?", "Mode 7", "Mode 7"))


class ParseTests(unittest.TestCase):
    def test_record_length(self):
        for rec in (IDLE, TX_10W, TX_16W):
            self.assertEqual(len(rec), RECORD_LEN)

    def test_idle(self):
        r = parse(IDLE)
        self.assertEqual(r.forward_w, 0.0)
        self.assertEqual(r.swr, 1.0)
        self.assertEqual(r.dbm, -0.3)
        self.assertEqual(r.callsign, "N1JFU")
        self.assertEqual((r.field3, r.field5, r.field6), ("1", "2", "1"))
        self.assertEqual((r.swr_alarm, r.power_range), ("1.5", "Low"))

    def test_alarm_and_range(self):
        self.assertEqual(parse(TX_16W).power_range, "Mid")
        r = parse(IDLE.replace(b",1,N1JFU ,2,", b",0,N1JFU ,0,"))
        self.assertEqual((r.swr_alarm, r.power_range), ("Off", "High"))
        r = parse(IDLE.replace(b",1,N1JFU ,2,", b",5,N1JFU ,7,"))
        self.assertEqual((r.swr_alarm, r.power_range), ("User", "? (7)"))
        self.assertEqual(r.as_dict()["swr_alarm"], "User")
        self.assertEqual(r.reflected_w, 0.0)
        self.assertIsNone(r.return_loss_db)

    def test_transmitting(self):
        r = parse(TX_10W)
        self.assertAlmostEqual(r.forward_w, 10.07)
        self.assertAlmostEqual(r.z_ohms, 61.1)
        self.assertAlmostEqual(r.phase_deg, 2.9)
        self.assertAlmostEqual(r.swr, 1.23)
        gamma = 0.23 / 2.23
        self.assertAlmostEqual(r.reflected_w, 10.07 * gamma ** 2)
        self.assertAlmostEqual(r.return_loss_db, -20 * math.log10(gamma))
        # R and X from |Z| and phase
        self.assertAlmostEqual(r.r_ohms, 61.1 * math.cos(math.radians(2.9)))
        self.assertAlmostEqual(r.x_ohms, 61.1 * math.sin(math.radians(2.9)))
        self.assertAlmostEqual(math.hypot(r.r_ohms, r.x_ohms), r.z_ohms)
        # dBm agrees with the watts field
        self.assertAlmostEqual(10 * math.log10(r.forward_w * 1000), r.dbm, delta=0.05)

    def test_str_and_no_semicolon(self):
        self.assertEqual(parse(TX_10W.decode()[1:]).forward_w, 10.07)

    def test_bad(self):
        for bad in (b"", b";1,2,3", b";abc,061.1,002.9,1,N1JFU ,2,1,40.0,1.23", b"\xff\xfe"):
            with self.assertRaises(ParseError):
                parse(bad)


class FramerTests(unittest.TestCase):
    def test_back_to_back(self):
        f = Framer()
        self.assertEqual(f.feed(IDLE + TX_10W + TX_16W), [IDLE, TX_10W, TX_16W])

    def test_split_across_reads(self):
        f = Framer()
        stream = IDLE + TX_10W
        out = []
        for i in range(0, len(stream), 7):
            out += f.feed(stream[i:i + 7])
        self.assertEqual(out, [IDLE, TX_10W])

    def test_garbage_before_and_short_record(self):
        f = Framer()
        out = f.feed(b"xx" + IDLE[:20] + TX_10W)
        self.assertEqual(out, [IDLE[:20], TX_10W])
        with self.assertRaises(ParseError):
            parse(out[0])

    def test_partial_then_flush(self):
        f = Framer()
        self.assertEqual(f.feed(IDLE[:30]), [])
        self.assertEqual(f.flush(), IDLE[:30])
        self.assertEqual(f.feed(TX_10W), [TX_10W])


if __name__ == "__main__":
    unittest.main()

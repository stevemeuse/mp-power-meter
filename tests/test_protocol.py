import math
import unittest

from power_meter.protocol import RECORD_LEN, Framer, ParseError, parse

# Captured from the real meter on 2026-12-11.
IDLE = b";0000.00,044.6,066.2,1,N1JFU ,2,1,-0.3,1.00"
TX_10W = b";0010.07,061.1,002.9,1,N1JFU ,2,1,40.0,1.23"
TX_16W = b";0016.21,046.8,073.0,1,N1JFU ,1,1,42.1,1.00"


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

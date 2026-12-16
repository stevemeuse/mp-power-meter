"""The LP-100A serial protocol, as observed on real hardware (firmware in use 2026-12).

The host sends the single byte ``P``; the meter answers with a fixed-length
43-byte record and **no line terminator**, for example::

    ;0016.21,061.2,002.9,1,N1JFU ,1,1,42.1,1.23

Fields after the leading ``;`` (comma separated):

    0  forward power, W      (the meter's displayed value; it holds the peak
                              for ~1.5 s after the carrier drops)
    1  |Z|, ohms             (meaningless with no RF)
    2  phase, degrees        (meaningless with no RF)
    3  SWR alarm set point: 0 = Off, 1 = 1.5, 2 = 2.0, 3 = 2.5, 4 = 3.0,
       5 = User; see SWR_ALARMS. (The meter's 'A' command steps through them.)
    4  callsign, space padded to 6
    5  power range: 0 = High, 1 = Mid, 2 = Low; see POWER_RANGES. The meter
       picks it itself (2 at idle and low power, 1 above ~15 W here). The
       ranges' ceilings in watts are set on the meter and aren't reported.
    6  the meter's Peak/Average/Tune Up button: 0 = "w" (Average), 1 = "W"
       (Peak), 2 = "T" (Tune Up), the letter the meter shows; see METER_MODES.
       (The meter's other button, power <-> Z/R/PH/X screen, is not reported.)
    7  power, dBm
    8  SWR                   (drops to 1.00 as soon as RF stops, even while
                              field 0 is still holding)

Fields 3 and 5 are named from the TelePost manual (LP-100A Operations
Manual, pp. 20-21) and AetherSDR's capture from a real LP-100A.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

POLL = b"P"
ALARM_STEP = b"A"           # steps the SWR alarm set point (field 3); no reply
START = b";"
RECORD_LEN = 43
NUM_FIELDS = 9

# Field 6 -> (letter the meter shows, name). Identified on real hardware
# 2026-12-11 by pressing the meter's Peak/Average/Tune Up button.
METER_MODES = {
    "0": ("w", "Average"),
    "1": ("W", "Peak"),
    "2": ("T", "Tune Up"),
}

# Field 3 -> SWR alarm set point.
SWR_ALARMS = {"0": "Off", "1": "1.5", "2": "2.0", "3": "2.5", "4": "3.0", "5": "User"}

# Field 5 -> power range.
POWER_RANGES = {"0": "High", "1": "Mid", "2": "Low"}


def mode_label(code: str) -> str:
    """'Peak (W)' for a known mode code, 'Mode 7' for an unknown one."""
    if code in METER_MODES:
        letter, name = METER_MODES[code]
        return f"{name} ({letter})"
    return f"Mode {code}" if code else "—"


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Reading:
    forward_w: float
    z_ohms: float
    phase_deg: float
    dbm: float
    swr: float
    callsign: str
    field3: str
    field5: str
    field6: str
    raw: bytes = field(repr=False, compare=False, default=b"")

    @property
    def mode(self) -> str:
        """The meter's mode code (field 6): "0", "1" or "2"."""
        return self.field6

    @property
    def mode_name(self) -> str:
        """The meter's mode as a word, e.g. "Peak" (or "Mode 7" if unknown)."""
        return METER_MODES[self.field6][1] if self.field6 in METER_MODES else mode_label(self.field6)

    @property
    def mode_letter(self) -> str:
        """The letter the meter shows for its mode: "w", "W" or "T" ("?" if unknown)."""
        return METER_MODES[self.field6][0] if self.field6 in METER_MODES else "?"

    @property
    def mode_label(self) -> str:
        """The mode with the meter's own letter, e.g. "Peak (W)"."""
        return mode_label(self.field6)

    @property
    def swr_alarm(self) -> str:
        """The SWR alarm set point (field 3), e.g. "1.5" or "Off" ("? (7)" if unknown)."""
        return SWR_ALARMS.get(self.field3, f"? ({self.field3})")

    @property
    def power_range(self) -> str:
        """The meter's power range (field 5): "High", "Mid" or "Low" ("? (7)" if unknown)."""
        return POWER_RANGES.get(self.field5, f"? ({self.field5})")

    @property
    def r_ohms(self) -> float:
        """Resistance, |Z| cos(phase)."""
        return self.z_ohms * math.cos(math.radians(self.phase_deg))

    @property
    def x_ohms(self) -> float:
        """Reactance, |Z| sin(phase): + inductive, - capacitive."""
        return self.z_ohms * math.sin(math.radians(self.phase_deg))

    @property
    def gamma(self) -> float:
        """Magnitude of the reflection coefficient, from SWR."""
        if self.swr <= 1.0:
            return 0.0
        return (self.swr - 1.0) / (self.swr + 1.0)

    @property
    def reflected_w(self) -> float:
        return self.forward_w * self.gamma ** 2

    @property
    def return_loss_db(self) -> float | None:
        """Return loss in dB, or None for a perfect match (infinite)."""
        g = self.gamma
        return None if g <= 0.0 else -20.0 * math.log10(g)

    def as_dict(self) -> dict:
        return {
            "forward_w": self.forward_w,
            "reflected_w": round(self.reflected_w, 3),
            "swr": self.swr,
            "dbm": self.dbm,
            "z_ohms": self.z_ohms,
            "phase_deg": self.phase_deg,
            "return_loss_db": None if self.return_loss_db is None else round(self.return_loss_db, 2),
            "callsign": self.callsign,
            "peak_avg_tune": self.mode_name,
            "swr_alarm": self.swr_alarm,
            "power_range": self.power_range,
            "field3": self.field3,
            "field5": self.field5,
            "field6": self.field6,
        }


def parse(record: bytes | str) -> Reading:
    """Parse one record (with or without the leading ';')."""
    raw = record.encode("ascii", "replace") if isinstance(record, str) else bytes(record)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as e:
        raise ParseError(f"non-ASCII reply: {raw!r}") from e
    text = text.strip("\r\n")
    if text.startswith(";"):
        text = text[1:]
    parts = text.split(",")
    if len(parts) < NUM_FIELDS:
        raise ParseError(f"expected {NUM_FIELDS} fields, got {len(parts)}: {raw!r}")
    try:
        return Reading(
            forward_w=float(parts[0]),
            z_ohms=float(parts[1]),
            phase_deg=float(parts[2]),
            field3=parts[3].strip(),
            callsign=parts[4].strip(),
            field5=parts[5].strip(),
            field6=parts[6].strip(),
            dbm=float(parts[7]),
            swr=float(parts[8]),
            raw=raw,
        )
    except ValueError as e:
        raise ParseError(f"bad number in reply {raw!r}: {e}") from e


class Framer:
    """Split a byte stream into records.

    Records start with ';' and carry no terminator, so a record ends where the
    next ';' begins, or once RECORD_LEN bytes have arrived. Stray bytes before
    the first ';' are dropped.
    """

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        self._buf += data
        out: list[bytes] = []
        while True:
            start = self._buf.find(START)
            if start < 0:
                self._buf.clear()
                break
            if start:
                del self._buf[:start]
            nxt = self._buf.find(START, 1)
            if 0 < nxt < RECORD_LEN:
                # A short record followed by a new one: emit what we have.
                out.append(bytes(self._buf[:nxt]))
                del self._buf[:nxt]
                continue
            if len(self._buf) >= RECORD_LEN:
                out.append(bytes(self._buf[:RECORD_LEN]))
                del self._buf[:RECORD_LEN]
                continue
            break
        return out

    def flush(self) -> bytes:
        """Return and clear any partial record (e.g. after a read timeout)."""
        rest = bytes(self._buf)
        self._buf.clear()
        return rest


class AlarmSet:
    """Sets the SWR alarm by pressing ``A`` until field 3 reads ``target``
    (``"0"`` turns it off).

    The meter has no "set the alarm" command, only ``A``, which steps the set
    point and sends no reply. So each press waits for field 3 to change before
    the next. Feed it every reading's field 3 through :meth:`step`.
    """

    MAX_PRESSES = 2 * len(SWR_ALARMS)    # a full lap and then some
    SETTLE = 1.5                         # seconds for a press to show in the records

    def __init__(self, target: str = "0") -> None:
        self.target = target
        self.presses = 0
        self._sent_at: float | None = None
        self._from = ""

    def step(self, field3: str, now: float) -> str:
        """'press' (send ALARM_STEP now), 'wait', 'done', or 'failed'."""
        if field3 == self.target:
            return "done"
        if self._sent_at is not None:
            if field3 == self._from:
                return "wait" if now - self._sent_at < self.SETTLE else "failed"
            self._sent_at = None             # the last press showed up
        if self.presses >= self.MAX_PRESSES:
            return "failed"
        self.presses += 1
        self._from = field3
        self._sent_at = now
        return "press"

    def timed_out(self, now: float) -> bool:
        """True once a press has gone unanswered for SETTLE seconds (no readings at all)."""
        return self._sent_at is not None and now - self._sent_at >= self.SETTLE

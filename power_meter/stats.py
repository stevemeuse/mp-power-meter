"""Client-side measurement helpers shared by the CLI and the GUI."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from .protocol import Reading


@dataclass(frozen=True)
class Measurement:
    """A reading plus the values the client derives from the stream."""
    reading: Reading
    time: float                 # time.time() when received
    swr: float                  # SWR, held through the meter's peak-hold
    reflected_w: float
    holding: bool               # the meter is holding its peak; no live carrier
    peak_w: float               # highest forward power in the peak window
    average_w: float            # mean live forward power over the average window

    @property
    def forward_w(self) -> float:
        return self.reading.forward_w

    @property
    def transmitting(self) -> bool:
        return self.reading.forward_w > 0 and not self.holding


class Tracker:
    """Turns raw readings into Measurements.

    * SWR hold: after the carrier drops, the LP-100A keeps showing the last
      forward power for ~1.5 s but reports SWR 1.00 immediately. While forward
      power is still showing and SWR reads 1.00, we report the last SWR seen
      with a live carrier instead and flag the measurement as holding.
    * Peak: highest forward power seen in the last ``peak_seconds``.
    * Average: mean of the live-carrier readings in the last
      ``average_seconds`` (key-up gaps and the meter's held values are left
      out, so they don't drag the average around).
    """

    def __init__(self, peak_seconds: float = 2.0, average_seconds: float = 5.0):
        self.peak_seconds = peak_seconds
        self.average_seconds = average_seconds
        self._hist: deque[tuple[float, float, bool]] = deque()   # (monotonic, forward_w, live)
        self._live_swr = 1.0

    def reset(self) -> None:
        self._hist.clear()
        self._live_swr = 1.0

    def update(self, r: Reading, now: float | None = None) -> Measurement:
        mono = time.monotonic() if now is None else now
        # SWR 1.00 with forward power showing, after a real (>1) SWR in this
        # transmission, means the carrier has gone and the meter is holding.
        # (The held power can still creep up a little as the meter settles, so
        # an unchanged forward reading isn't a reliable sign.)
        holding = r.forward_w > 0 and r.swr <= 1.0 and self._live_swr > 1.0
        if r.forward_w <= 0:
            self._live_swr = 1.0
        elif not holding:
            self._live_swr = r.swr
        swr = self._live_swr if r.forward_w > 0 else r.swr
        gamma = (swr - 1) / (swr + 1) if swr > 1 else 0.0

        self._hist.append((mono, r.forward_w, r.forward_w > 0 and not holding))
        keep = max(self.peak_seconds, self.average_seconds)
        while self._hist and mono - self._hist[0][0] > keep:
            self._hist.popleft()
        peak = max((w for t, w, _ in self._hist if mono - t <= self.peak_seconds), default=0.0)
        on = [w for t, w, live in self._hist if live and mono - t <= self.average_seconds]
        avg = sum(on) / len(on) if on else 0.0

        return Measurement(reading=r, time=time.time(), swr=swr,
                           reflected_w=r.forward_w * gamma ** 2, holding=holding,
                           peak_w=peak, average_w=avg)


CSV_HEADER = ["time", "forward_w", "reflected_w", "swr", "dbm", "z_ohms", "phase_deg",
              "peak_w", "average_w", "holding", "field3", "field5", "field6"]


def csv_row(m: Measurement) -> list[str]:
    r = m.reading
    from datetime import datetime, timezone
    ts = datetime.fromtimestamp(m.time, timezone.utc).astimezone().isoformat(timespec="milliseconds")
    return [ts, f"{r.forward_w:.2f}", f"{m.reflected_w:.3f}", f"{m.swr:.2f}", f"{r.dbm:.1f}",
            f"{r.z_ohms:.1f}", f"{r.phase_deg:.1f}", f"{m.peak_w:.2f}", f"{m.average_w:.2f}",
            "1" if m.holding else "0", r.field3, r.field5, r.field6]

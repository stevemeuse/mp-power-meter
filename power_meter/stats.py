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
    forward_w: float            # forward power, W; 0 when the meter's figure is stale
    swr: float
    reflected_w: float
    transmitting: bool          # a carrier is present
    holding: bool               # the meter is repeating its last power after unkey (shown as 0 W)
    z_screen: bool              # transmitting, but the meter's power figure is stale
    power_stale: bool           # the meter's power / dBm figure is frozen (Z screen)
    peak_w: float               # highest forward power in the peak window
    average_w: float            # mean live forward power over the average window

    @property
    def power_known(self) -> bool:
        """False when the meter's power and dBm fields can't be trusted (Z screen)."""
        return not (self.z_screen or self.power_stale)


# The meter's own hold after unkeying lasts ~1.8 s; anything longer is not a hold.
HOLD_MAX_S = 3.0
# With RF present but SWR reading 1.00, the load is ~50 ohms resistive, so the
# phase is near 0. With no RF the meter's |Z| and phase float around ~47 ohms
# and ~70-75 degrees.
CARRIER_PHASE_DEG = 20.0


def carrier(r: Reading) -> bool:
    """Is RF present? SWR drops to 1.00 the moment the carrier stops, and a
    perfect 1.00 match while transmitting shows a phase near 0."""
    return r.swr > 1.0 or abs(r.phase_deg) < CARRIER_PHASE_DEG


class Tracker:
    """Turns raw readings into Measurements.

    * Carrier: see ``carrier()``. The power field is not used for this, because
      the meter doesn't keep it current (below).
    * Meter hold: after the carrier drops, the LP-100A keeps sending the last
      forward power for ~1.8 s but reports SWR 1.00 at once. We report 0 W as
      soon as the carrier drops, and flag those readings as holding. (The held
      value still counts towards the peak: it is the meter's own peak.)
    * Stale power: on its Z / R / PH / X screen the meter freezes the power and
      dBm fields at whatever they last read on the power screen (0.00 or not),
      while SWR, |Z| and phase stay live. A non-zero power figure still showing,
      unchanged, after the hold window is taken as frozen; while readings carry
      that same figure, power is treated as unknown (0 W) and a carrier means
      "transmitting on the Z screen". So is a carrier with power 0.00.
    * Peak: highest forward power seen in the last ``peak_seconds``.
    * Average: mean of the live-carrier readings in the last
      ``average_seconds`` (key-up gaps and the meter's held values are left
      out, so they don't drag the average around).
    """

    def __init__(self, peak_seconds: float = 2.0, average_seconds: float = 5.0):
        self.peak_seconds = peak_seconds
        self.average_seconds = average_seconds
        self.reset()

    def reset(self) -> None:
        self._hist: deque[tuple[float, float, bool]] = deque()   # (monotonic, forward_w, live)
        self._last_carrier: float | None = None    # monotonic time of the last carrier reading
        self._stale: tuple[float, float] | None = None   # frozen (forward_w, dbm)

    def update(self, r: Reading, now: float | None = None) -> Measurement:
        mono = time.monotonic() if now is None else now
        rf = carrier(r)
        fig = (r.forward_w, r.dbm)

        # Is the meter's power figure stale?
        if r.forward_w <= 0:
            self._stale = None
        elif self._stale is not None and fig != self._stale:
            self._stale = None              # the figure moved: it's live again
        if (self._stale is None and r.forward_w > 0 and not rf
                and (self._last_carrier is None or mono - self._last_carrier > HOLD_MAX_S)):
            self._stale = fig               # still showing long after any carrier
        stale = self._stale is not None
        z_screen = rf and (stale or r.forward_w <= 0)
        holding = r.forward_w > 0 and not rf and not stale   # within HOLD_MAX_S, or it'd be stale
        fwd = 0.0 if stale or z_screen or holding else r.forward_w
        if rf:
            self._last_carrier = mono
        swr = r.swr
        gamma = (swr - 1) / (swr + 1) if swr > 1 else 0.0

        # The held value goes into the peak (it's the meter's peak), not the average.
        self._hist.append((mono, r.forward_w if holding else fwd, fwd > 0 and rf))
        keep = max(self.peak_seconds, self.average_seconds)
        while self._hist and mono - self._hist[0][0] > keep:
            self._hist.popleft()
        peak = max((w for t, w, _ in self._hist if mono - t <= self.peak_seconds), default=0.0)
        on = [w for t, w, live in self._hist if live and mono - t <= self.average_seconds]
        avg = sum(on) / len(on) if on else 0.0

        return Measurement(reading=r, time=time.time(), forward_w=fwd, swr=swr,
                           reflected_w=fwd * gamma ** 2, transmitting=rf, holding=holding,
                           z_screen=z_screen, power_stale=stale, peak_w=peak, average_w=avg)


CSV_HEADER = ["time", "forward_w", "reflected_w", "swr", "dbm", "z_ohms", "phase_deg",
              "peak_w", "average_w", "holding", "field3", "field5", "field6", "peak_avg_tune",
              "power_range", "swr_alarm"]


def csv_row(m: Measurement) -> list[str]:
    r = m.reading
    from datetime import datetime, timezone
    ts = datetime.fromtimestamp(m.time, timezone.utc).astimezone().isoformat(timespec="milliseconds")
    return [ts, f"{m.forward_w:.2f}", f"{m.reflected_w:.3f}", f"{m.swr:.2f}",
            f"{r.dbm:.1f}" if m.power_known else "",
            f"{r.z_ohms:.1f}", f"{r.phase_deg:.1f}", f"{m.peak_w:.2f}", f"{m.average_w:.2f}",
            "1" if m.holding else "0", r.field3, r.field5, r.field6, r.mode_name,
            r.power_range, r.swr_alarm]

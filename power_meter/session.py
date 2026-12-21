"""Recent readings kept across restarts (like MP Rotor Control's heard squares).

The strip chart and the peak/average history are written to history.json
(history-NAME.json under ``--profile NAME``) beside the settings when the
window closes. On the next start, only points still inside their time window
come back, so a quick restart picks up where it left off and an old file is
simply ignored.

Times are stored as wall-clock seconds, because the monotonic clock the
widgets use restarts with the program.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .settings import Settings

VERSION = 1


def history_path() -> Path:
    return Settings.data_file("history.json")              # history-NAME.json under --profile


def save_history(chart, tracker, path: Path | None = None) -> None:
    path = path or history_path()
    now_m, now_w = time.monotonic(), time.time()
    wall = lambda t: round(now_w - (now_m - t), 3)  # noqa: E731
    data = {
        "version": VERSION,
        "chart": [[wall(t), f, r] for t, f, r in chart.points],
        "tracker": [[wall(t), w, live] for t, w, live in tracker._hist],
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def load_history(chart, tracker, path: Path | None = None) -> int:
    """Restore what is still recent enough. Returns the number of chart points restored."""
    path = path or history_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return 0
    now_m, now_w = time.monotonic(), time.time()
    restored = 0
    keep = max(tracker.peak_seconds, tracker.average_seconds)
    try:
        for wall, f, r in data.get("chart", []):
            age = now_w - float(wall)
            if 0 <= age <= chart.seconds:
                chart.points.append((now_m - age, float(f), float(r)))
                restored += 1
        for wall, w, live in data.get("tracker", []):
            age = now_w - float(wall)
            if 0 <= age <= keep:
                tracker._hist.append((now_m - age, float(w), bool(live)))
    except (TypeError, ValueError):
        chart.points.clear()
        tracker._hist.clear()
        return 0
    return restored

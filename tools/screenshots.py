#!/usr/bin/env python3
"""Make the README screenshots (images/) in the Dark theme, offscreen: nothing opens on
the desktop. The window reads the test suite's fake LP-100A through a private
mp-power-meterd on port 45340, so a real meter and daemon are left alone.

    python3 tools/screenshots.py [OUTDIR]       # default: images/  (also: make screenshots)

Takes about a minute: the chart needs that long to fill.
"""

import functools
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mp-shots-")   # not the real settings
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEventLoop, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import tests.fake_meter as fake_meter  # noqa: E402
from power_meter.app import APP_NAME, MainWindow  # noqa: E402
from power_meter.settings import Settings  # noqa: E402
from power_meter.theme import ThemeManager  # noqa: E402

PORT = 45340
CARRIER_FROM = 30.0          # seconds after start: key up, with a two-second break after 9 s


def power(t: float) -> float:
    w = t - CARRIER_FROM
    return 8.36 if (0 <= w < 9 or w >= 11) else 0.0


def run(seconds: float) -> None:
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "images"
    out.mkdir(parents=True, exist_ok=True)
    fake_meter.record = functools.partial(fake_meter.record, callsign="N1JFU")
    meter = fake_meter.FakeMeter(power=power)
    meter.start()
    daemon = subprocess.Popen([sys.executable, "-m", "power_meter", "--daemon", "-d", meter.path,
                               "-l", "127.0.0.1", "-p", str(PORT)], cwd=ROOT, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.0)
        app = QApplication(sys.argv)
        app.setApplicationDisplayName(APP_NAME)
        theme = ThemeManager(app)
        theme.set_mode("dark")
        s = Settings(theme="dark", net_host="localhost", net_port=PORT, chart_seconds=60)
        w = MainWindow(s, theme)
        w.show()
        w.resize(1000, 660)
        w.start()
        run(CARRIER_FROM + 26)
        layouts = (("full", "main-window.png"), ("meter", "meter-only.png"), ("small", "small.png"))
        for layout, name in layouts:
            w.set_layout(layout)
            if layout == "full":
                w.resize(1000, 660)
            run(0.8)
            w.grab().save(str(out / name))
            print(f"{out / name}  {w.width()}x{w.height()}")
        w.stop()
    finally:
        daemon.terminate()
        daemon.wait(3)
        meter.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

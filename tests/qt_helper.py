"""Shared set-up for the GUI tests: offscreen Qt and a throwaway settings folder.

Qt fixes the settings location the first time it is used, so this is done
once for the whole test run, before anything imports QSettings.
"""

import atexit
import os
import shutil
import tempfile

CONFIG_DIR = tempfile.mkdtemp(prefix="mp-power-meter-test-")
os.environ["XDG_CONFIG_HOME"] = CONFIG_DIR       # keep the user's real settings out of it
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
atexit.register(shutil.rmtree, CONFIG_DIR, True)

try:
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
except ImportError:          # PyQt6 is only needed for the GUI
    QApplication = None
    app = None


def settle(rounds: int = 5) -> None:
    for _ in range(rounds):
        app.processEvents()


def reset_settings() -> None:
    """Forget everything a previous test saved."""
    q = QSettings("mp-power-meter", "mp-power-meter")
    q.clear()
    q.sync()
    from power_meter.session import history_path
    try:
        history_path().unlink()
    except OSError:
        pass

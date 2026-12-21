"""--profile: a second copy with its own settings, chart history and window title."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests import qt_helper  # noqa: F401  (offscreen Qt, throwaway settings folder)
from power_meter import session, settings_base
from power_meter.app import MainWindow
from power_meter.settings import Settings

ROOT = Path(__file__).resolve().parent.parent


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(settings_base.set_profile, "")

    def test_profile_settings_history_and_title(self):
        Settings(net_host="main-shack").save()
        plain = session.history_path()
        settings_base.set_profile("hf2")
        # a .conf file, a registry key or a .plist, by platform
        self.assertIn("mp-power-meter-hf2", Settings.qsettings().fileName())
        self.assertEqual(session.history_path(), plain.with_name("history-hf2.json"))
        s = Settings.load()
        self.assertEqual(s.net_host, "localhost")              # its own, from the defaults
        w = MainWindow(s)
        self.addCleanup(w.close)
        self.assertTrue(w.windowTitle().endswith("[hf2]"), w.windowTitle())
        settings_base.set_profile("")
        self.assertEqual(Settings.load().net_host, "main-shack")

    def test_bad_name_is_refused(self):
        r = subprocess.run([sys.executable, "-m", "power_meter", "--profile", "../x"], cwd=ROOT,
                           capture_output=True, text=True, timeout=30,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("--profile", r.stderr)


if __name__ == "__main__":
    unittest.main()

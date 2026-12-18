"""The application's names: no display name, so window titles aren't doubled."""

import unittest

from tests.qt_helper import reset_settings  # noqa: F401  (sets up offscreen Qt first)
from PyQt6.QtWidgets import QApplication

from power_meter import app as app_mod

APP = QApplication.instance() or QApplication([])


class IdentityTests(unittest.TestCase):
    def test_no_display_name_to_double_the_title(self):
        """Qt appends the display name to window titles: "{APP_NAME} — context" would end
        up "{APP_NAME} — context — {APP_NAME}" (seen on X11 and Windows)."""
        saved = (APP.organizationName(), APP.applicationName(), APP.desktopFileName())
        self.addCleanup(lambda: (APP.setOrganizationName(saved[0]), APP.setApplicationName(saved[1]),
                                 APP.setDesktopFileName(saved[2])))
        app_mod.set_identity(APP)
        self.assertEqual(APP.applicationName(), "mp-power-meter")
        self.assertEqual(APP.desktopFileName(), "mp-power-meter")
        self.assertEqual(APP.applicationDisplayName(), "mp-power-meter")      # Qt's default: not set

    def test_title_names_the_app_once(self):
        """The title used to be only the connection, with Qt's display name supplying
        "— MP Power Meter"; it is now set in full, as MP-STYLE asks."""
        from power_meter.app import MainWindow
        from power_meter.settings import Settings
        reset_settings()
        w = MainWindow(Settings())
        self.addCleanup(w.close)
        self.assertTrue(w.windowTitle().startswith("MP Power Meter — "), w.windowTitle())
        self.assertEqual(w.windowTitle().count("MP Power Meter"), 1)


if __name__ == "__main__":
    unittest.main()

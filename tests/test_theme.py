import unittest

from tests import qt_helper

if qt_helper.app is not None:
    from power_meter.theme import scheme_from_settings


@unittest.skipIf(qt_helper.app is None, "PyQt6 not installed")
class DesktopScheme(unittest.TestCase):
    def test_portal_appearance_wins(self):
        self.assertEqual(scheme_from_settings(1, "prefer-light", "Adwaita"), "dark")
        self.assertEqual(scheme_from_settings(2, "prefer-dark", "Mint-Y-Dark"), "light")

    def test_gnome_color_scheme(self):
        self.assertEqual(scheme_from_settings(0, "prefer-dark", "Adwaita"), "dark")
        self.assertEqual(scheme_from_settings(None, "prefer-light", None), "light")

    def test_gtk_theme_name(self):
        self.assertEqual(scheme_from_settings(0, "default", "Mint-Y-Dark-Aqua"), "dark")
        self.assertEqual(scheme_from_settings(0, "default", "Mint-Y-Aqua"), "light")

    def test_unknown(self):
        self.assertIsNone(scheme_from_settings(None, None, None))


@unittest.skipIf(qt_helper.app is None, "PyQt6 not installed")
class ThemeSwitch(unittest.TestCase):
    def setUp(self):
        qt_helper.reset_settings()
        from power_meter.app import MainWindow
        from power_meter.settings import Settings
        from power_meter.theme import ThemeManager, is_dark
        self.is_dark = is_dark
        self.theme = ThemeManager(qt_helper.app)
        self.theme.set_mode("light")
        self.w = MainWindow(Settings(), self.theme)

    def tearDown(self):
        self.theme.set_mode("light")
        self.w.close()
        self.w.deleteLater()
        qt_helper.settle()

    def test_dark_and_light(self):
        self.w.set_theme("dark")
        self.assertTrue(self.is_dark(qt_helper.app.palette()))
        self.assertEqual(self.w.settings.theme, "dark")
        self.assertTrue(self.w.theme_actions["dark"].isChecked())
        self.w.set_theme("light")
        self.assertFalse(self.is_dark(qt_helper.app.palette()))

    def test_bad_value_means_system(self):
        self.w.set_theme("purple")
        self.assertEqual(self.w.settings.theme, "system")
        self.assertEqual(self.theme.mode, "system")


if __name__ == "__main__":
    unittest.main()

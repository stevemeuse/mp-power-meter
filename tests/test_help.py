"""Help menu: the user guide is there, opens on F1, and covers what the menus offer."""

import unittest

from tests.qt_helper import reset_settings  # noqa: F401  (sets up offscreen Qt first)
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QTextBrowser

from power_meter.app import ROOT, MainWindow
from power_meter.settings import Settings

GUIDE = ROOT / "docs" / "USER_GUIDE.md"


class HelpTests(unittest.TestCase):
    longMessage = False

    def setUp(self):
        reset_settings()
        self.w = MainWindow(Settings())

    def tearDown(self):
        self.w.close()

    def test_f1_opens_the_guide(self):
        help_menu = self.w.menuBar().actions()[-1].menu()
        guide = help_menu.actions()[0]
        self.assertEqual(guide.shortcut(), QKeySequence(QKeySequence.StandardKey.HelpContents))
        guide.trigger()
        text = self.w._mp_user_guide.findChild(QTextBrowser).toPlainText()
        self.assertIn("MP Power Meter: User Guide", text)

    def test_guide_mentions_every_menu_item(self):
        text = GUIDE.read_text(encoding="utf-8").replace("&", "")
        for menu in self.w.menuBar().actions()[:-1]:
            for a in menu.menu().actions():
                name = a.text().replace("&", "").rstrip("…")
                if name:
                    with self.subTest(item=name):
                        self.assertIn(name.lower(), text.lower(), f"the user guide doesn't mention {name!r}")


if __name__ == "__main__":
    unittest.main()

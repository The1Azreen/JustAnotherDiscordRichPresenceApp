"""Tests for the tray menu. Run with: python -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import tray  # noqa: E402


@unittest.skipUnless(tray.supported(), "pystray isn't installed")
class RecentMenuTests(unittest.TestCase):
    def setUp(self):
        self.posted = []
        self.tray = tray.Tray("missing.ico", post=lambda func, *args: self.posted.append((func, args)),
                              on_show=None, on_clear=None, on_quit=None, on_recent="apply")

    def test_items_apply_their_own_status_and_tick_the_current_one(self):
        self.tray.set_recent([(("Okami", "PS2"), "Okami · PS2"), (("Hades", "PC"), "Hades · PC")],
                             current=("Hades", "PC"))
        okami, hades = self.tray._recent_items()
        self.assertEqual((okami.text, hades.text), ("Okami · PS2", "Hades · PC"))
        self.assertEqual((okami.checked, hades.checked), (False, True))
        okami(None)  # what pystray does when it's clicked
        hades(None)
        self.assertEqual(self.posted, [("apply", (("Okami", "PS2"),)), ("apply", (("Hades", "PC"),))])

    def test_no_recent_games_hides_the_submenu(self):
        self.assertEqual(self.tray._recent_items(), [])
        menu = tray.pystray.Menu(self.tray._recent_items)
        self.assertFalse(tray.pystray.MenuItem("Recent games", menu).visible)

    def test_labels_are_shortened_and_ampersands_kept(self):
        self.assertEqual(tray.menu_label("Ratchet & Clank"), "Ratchet && Clank")
        long_name = tray.menu_label("A" * 60)
        self.assertEqual(len(long_name), tray.MENU_LABEL_MAX)
        self.assertTrue(long_name.endswith("…"))


if __name__ == "__main__":
    unittest.main()

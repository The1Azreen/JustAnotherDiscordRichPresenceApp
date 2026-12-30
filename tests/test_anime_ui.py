"""Tests for the Games / Anime switch on the Presence tab. Run with: python -m unittest discover tests"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

import main  # noqa: E402
from app import theme  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC, HADES  # noqa: E402


class NoAnimeTests(AppTestCase):

    def test_anime_button_is_hidden_without_anime_sheets(self):
        self.assertEqual(self.app.media_buttons[main.MEDIA_ANIME].winfo_manager(), "")
        self.assertEqual(tuple(self.app.console_combo['values']), ("PS2",))
        self.assertEqual(self.app.console_label.cget("text"), "CONSOLE")


class AnimeTests(AppTestCase):

    def prepare(self):
        with pd.ExcelWriter("games_database.xlsx") as writer:
            pd.DataFrame([{"Game Title": "Okami", "Details": "Playing Okami"}]).to_excel(
                writer, sheet_name="PS2", index=False)
            pd.DataFrame([{"Game Title": "Cowboy Bebop", "Details": "Watching Cowboy Bebop",
                           "Activity": "Watching"}]).to_excel(writer, sheet_name="Anime 1990s", index=False)
            pd.DataFrame([{"Game Title": "Frieren", "Details": "Watching Frieren",
                           "Activity": "Watching"}]).to_excel(writer, sheet_name="Anime 2020s", index=False)

    def test_games_mode_lists_only_consoles(self):
        app = self.app
        self.assertNotEqual(app.media_buttons[main.MEDIA_ANIME].winfo_manager(), "")
        self.assertEqual(tuple(app.console_combo['values']), ("PS2",))
        self.assertEqual(app.game_label.cget("text"), "GAME")

    def test_anime_mode_lists_decades_and_watches(self):
        app = self.app
        app.on_media_selected(main.MEDIA_ANIME)
        self.assertEqual(tuple(app.console_combo['values']), ("Anime 1990s", "Anime 2020s"))
        self.assertEqual(app.console_label.cget("text"), "DECADE")
        self.assertEqual(app.game_label.cget("text"), "TITLE")
        self.assertEqual(theme.BRAND, "anime")
        self.assertEqual(app.game_combo.get(), "Cowboy Bebop")
        self.assertEqual(app.activity_var.get(), "Watching")
        self.assertEqual(app.details_entry.get(), "Watching Cowboy Bebop")

        app.on_media_selected(main.MEDIA_GAMES)
        self.assertEqual(tuple(app.console_combo['values']), ("PS2",))
        self.assertEqual(app.activity_var.get(), "Playing")
        self.assertEqual(theme.BRAND, "sony")

    def test_anime_never_pauses_for_idle(self):
        self.assertFalse(main.played_on_pc("Anime 1990s"))
        self.assertTrue(main.played_on_pc("PC"))

    def test_restoring_an_anime_status_switches_to_anime(self):
        app = self.app
        app.set_form_state({'console': "Anime 2020s", 'game': "Frieren"})
        self.assertEqual(app.media, main.MEDIA_ANIME)
        self.assertEqual(app.console_combo.get(), "Anime 2020s")
        self.assertIn("Frieren", app.game_titles)

    def test_detected_pc_game_goes_back_to_games(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.on_media_selected(main.MEDIA_ANIME)
        app.on_running_games([HADES])
        self.assertEqual(app.media, main.MEDIA_GAMES)
        self.assertEqual(app.console_combo.get(), "PC")
        self.assertEqual(app.console_label.cget("text"), "CONSOLE")


if __name__ == "__main__":
    unittest.main()

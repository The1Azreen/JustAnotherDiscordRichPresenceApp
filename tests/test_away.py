"""Tests for the away (AFK) status. Run with: python -m unittest discover tests"""
import os
import sys
import tkinter as tk
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

import main  # noqa: E402
from app import away  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.idle = 0
        self.watch = away.AwayWatch(10, lambda: self.idle)

    def test_away_after_the_minutes_then_back_on_input(self):
        self.idle = 599
        self.assertIsNone(self.watch.check(True, now=10_000))
        self.idle = 600
        self.assertEqual(self.watch.check(True, now=10_000), 'away')
        self.assertEqual(self.watch.since, 9_400)  # when input stopped, not when it was noticed
        self.idle = 900
        self.assertIsNone(self.watch.check(True))  # still away: nothing to do
        self.idle = 2
        self.assertEqual(self.watch.check(True), 'back')
        self.assertFalse(self.watch.away)

    def test_only_an_eligible_status_goes_away(self):
        self.idle = 5000
        self.assertIsNone(self.watch.check(False))
        self.assertFalse(self.watch.away)

    def test_minutes_problems(self):
        self.assertIsNone(away.minutes_problem("10"))
        for bad in ("", "0", "abc", "1.5", "-3", str(away.MAX_MINUTES + 1)):
            self.assertIsNotNone(away.minutes_problem(bad), bad)

    def test_away_status_keeps_the_game(self):
        sent = {'name': "Okami", 'details': "Painting", 'state': "Chapter 3", 'state_url': "https://x",
                'party_size': [1, 4], 'large_image': "okami"}
        kwargs = away.away_kwargs(sent, "brb")
        self.assertEqual(kwargs, {'name': "Okami", 'details': "Painting", 'state': "brb", 'state_url': None,
                                  'party_size': None, 'large_image': "okami"})
        self.assertEqual(sent['state'], "Chapter 3")  # the real status is untouched
        self.assertEqual(away.away_kwargs(sent, "")['state'], away.DEFAULT_TEXT)


class AwayUITests(AppTestCase):
    def prepare(self):
        with pd.ExcelWriter("games_database.xlsx") as writer:
            pd.DataFrame([{"Game Title": "Hades"}]).to_excel(writer, sheet_name="PC", index=False)
            pd.DataFrame([{"Game Title": "Okami"}]).to_excel(writer, sheet_name="PS2", index=False)
            pd.DataFrame([{"Game Title": "Cowboy Bebop"}]).to_excel(writer, sheet_name="Anime 1990s", index=False)

    def setUp(self):
        super().setUp()
        self.idle = 0
        self.app.away_watch.idle_seconds = lambda: self.idle
        self.app.rpc = FakeRPC(accept=True)
        self.app.away_var.set(True)

    def set_status(self, console, game):
        app = self.app
        app.select_console(console)
        app.game_combo.set(game)
        app.details_entry.delete(0, tk.END)
        app.details_entry.insert(0, "Playing hard")
        self.assertTrue(app.update_presence())

    def test_away_then_back(self):
        app = self.app
        self.set_status("PC", "Hades")
        app.check_away()
        self.assertEqual(app.rpc.updates, 1)  # not idle yet
        self.idle = app.away_minutes * 60
        app.check_away()
        self.assertEqual(app.rpc.sent[-1]['state'], away.DEFAULT_TEXT)
        self.assertEqual(app.rpc.sent[-1]['details'], "Playing hard")
        self.assertIn("Away", app.status_summary())
        app.check_away()
        self.assertEqual(app.rpc.updates, 2)  # sent once
        self.idle = 1
        app.check_away()
        self.assertEqual(app.rpc.updates, 3)
        self.assertIsNone(app.rpc.sent[-1]['state'])  # your real status again
        self.assertEqual(app.rpc.sent[-1]['start_timestamp'], app.rpc.sent[0]['start_timestamp'])
        self.assertFalse(app.away_watch.away)

    def test_clear_mode(self):
        app = self.app
        app.away_mode_var.set(away.MODE_CLEAR)
        self.set_status("PC", "Hades")
        self.idle = 10_000
        app.check_away()
        self.assertEqual((app.rpc.updates, app.rpc.clears), (1, 1))
        self.assertTrue(app.last_status['active'])  # still restored when you're back
        self.idle = 0
        app.check_away()
        self.assertEqual(app.rpc.updates, 2)

    def test_console_games_and_anime_never_go_away(self):
        app = self.app
        self.idle = 10_000
        for console, game in (("PS2", "Okami"), ("Anime 1990s", "Cowboy Bebop")):
            self.set_status(console, game)
            app.check_away()
            self.assertFalse(app.away_watch.away, console)
            self.assertEqual(app.rpc.clears, 0)

    def test_off_or_cleared_does_nothing(self):
        app = self.app
        self.set_status("PC", "Hades")
        app.clear_presence(quiet=True)
        self.idle = 10_000
        app.check_away()
        self.assertEqual((app.rpc.updates, app.rpc.clears), (1, 1))
        self.set_status("PC", "Hades")
        app.away_var.set(False)
        app.check_away()
        self.assertEqual(app.rpc.updates, 2)

    def test_turning_it_off_while_away_brings_your_status_back(self):
        app = self.app
        self.set_status("PC", "Hades")
        self.idle = 10_000
        app.check_away()
        app.away_var.set(False)
        self.assertEqual(app.rpc.updates, 3)
        self.assertEqual(app.rpc.sent[-1]['details'], "Playing hard")
        self.assertIsNone(app.rpc.sent[-1]['state'])

    def test_settings_are_checked_and_saved(self):
        app = self.app
        app.away_minutes_entry.delete(0, tk.END)
        app.away_minutes_entry.insert(0, "0")
        app.save_away_minutes()
        self.assertEqual(app.away_minutes, away.DEFAULT_MINUTES)
        self.assertTrue(app.away_minutes_problem.winfo_manager())
        app.away_minutes_entry.delete(0, tk.END)
        app.away_minutes_entry.insert(0, "3")
        app.save_away_minutes()
        app.away_text_entry.delete(0, tk.END)
        app.away_text_entry.insert(0, "Making tea")
        app.save_away_text()
        app.away_mode_var.set(away.MODE_CLEAR)
        self.assertEqual((app.away_watch.minutes, app.away_text, app.away_mode), (3, "Making tea", away.MODE_CLEAR))
        with open("config.ini", encoding="utf-8") as f:
            saved = f.read()
        for line in ("[Away]", "ENABLED = True", "MINUTES = 3", "TEXT = Making tea", "MODE = Clear the status"):
            self.assertIn(line, saved)
        reloaded = main.DiscordRPCApp.__new__(main.DiscordRPCApp)
        reloaded.hotkey_bindings = {}
        main.DiscordRPCApp.load_config(reloaded)
        self.assertEqual((reloaded.away_enabled, reloaded.away_minutes, reloaded.away_text, reloaded.away_mode),
                         (True, 3, "Making tea", away.MODE_CLEAR))

    def test_reconnecting_while_away_sends_the_real_status(self):
        app = self.app
        self.set_status("PC", "Hades")
        self.idle = 10_000
        app.check_away()
        app.set_connected(False)
        self.assertFalse(app.away_watch.away)
        app.set_connected(True)
        app.resend_last_status()
        self.assertIsNone(app.rpc.sent[-1]['state'])
        app.check_away()  # still idle: away again
        self.assertEqual(app.rpc.sent[-1]['state'], away.DEFAULT_TEXT)


if __name__ == "__main__":
    unittest.main()

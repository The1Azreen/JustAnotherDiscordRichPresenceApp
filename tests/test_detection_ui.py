"""Tests for how a detected PC game changes the form. Run with: python -m unittest discover tests

Builds the real (hidden) window with a stand-in Discord connection.
"""
import os
import sys
import tempfile
import tkinter as tk
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

import main  # noqa: E402

HADES = {"name": "Hades", "console": "PC", "id": None, "icon": None, "custom": False}


class FakeRPC:
    """A connected Discord that accepts, or with accept=False refuses, every status."""
    user = None
    name_accepted = None
    client_id = "1"

    def __init__(self, accept=False):
        self.accept = accept
        self.updates = 0
        self.last_error = None if accept else "Discord rejected the status"

    def is_connected(self):
        return True

    def update_presence(self, **kwargs):
        self.updates += 1
        return self.accept

    def clear_presence(self):
        return True

    def disconnect(self):
        pass


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)  # no config.ini here: no auto-connect, default settings
        # The default database file, so the console box has a real console in it
        pd.DataFrame([{"Game Title": "Okami"}]).to_excel("games_database.xlsx", sheet_name="PS2", index=False)
        patches = [mock.patch.dict(os.environ, {"JADRPA_DATA_DIR": self.tmp.name}),
                   mock.patch.object(main.autostart, "refresh"),  # leave the real Run key alone
                   mock.patch.object(main.messagebox, "showerror"),
                   # Scans are fed in by hand; don't download Discord's game list
                   mock.patch.object(main.DiscordRPCApp, "start_game_detection")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.root.withdraw()
        self.app = main.DiscordRPCApp(self.root)
        self.app.rpc = FakeRPC()
        self.app.set_connected(True)
        self.app.detect_games_var.set(True)

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass  # a test already closed the app
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def test_refused_detected_game_leaves_the_form_alone_and_is_not_retried(self):
        app = self.app
        app.game_combo.set("My own status")
        app.details_entry.insert(0, "Half-typed details")
        app.start_time = 12345

        app.on_running_games([HADES])
        self.assertEqual(app.rpc.updates, 1)
        self.assertEqual(app.game_combo.get(), "My own status")
        self.assertEqual(app.details_entry.get(), "Half-typed details")
        self.assertEqual(app.start_time, 12345)

        app.on_running_games([HADES])  # next scan, game still running: no second attempt
        self.assertEqual(app.rpc.updates, 1)
        self.assertEqual(app.details_entry.get(), "Half-typed details")

        app.on_running_games([])  # game closed
        self.assertIsNone(app.detected)
        self.assertEqual(app.details_entry.get(), "Half-typed details")

        app.on_running_games([HADES])  # started again: one new attempt
        self.assertEqual(app.rpc.updates, 2)

    def test_closed_detected_game_puts_the_console_and_game_list_back(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        self.assertEqual((app.console_combo.get(), app.game_titles), ("PS2", ["Okami"]))
        app.game_combo.set("Okami")

        app.on_running_games([HADES])
        self.assertEqual((app.console_combo.get(), app.game_combo.get()), ("PC", "Hades"))

        app.on_running_games([])  # no status was set before the game, so it's cleared
        self.assertIsNone(app.detected)
        self.assertEqual((app.console_combo.get(), app.game_titles), ("PS2", ["Okami"]))
        self.assertEqual(app.game_combo.get(), "Okami")

    def test_save_as_game_adds_the_form_to_the_database(self):
        app = self.app
        self.assertEqual(app.save_game_button.cget("text"), "Add to database")
        app.game_combo.set("Ico")
        app.details_entry.insert(0, "Holding hands")
        app.activity_var.set("Watching")
        app.save_as_game()
        self.assertEqual(app.game_titles, ["Okami", "Ico"])
        game = app.db.get_game_data("Ico", "PS2")
        self.assertEqual((game["Details"], game["Activity"]), ("Holding hands", "Watching"))
        app.refresh_controls()
        self.assertEqual(app.save_game_button.cget("text"), "Save to database")

        app.details_entry.delete(0, tk.END)
        app.details_entry.insert(0, "Alone")
        with mock.patch.object(main.messagebox, "askyesno", return_value=True) as ask:
            app.save_as_game()
        ask.assert_called_once()
        self.assertEqual(app.db.get_game_data("Ico", "PS2")["Details"], "Alone")

    def test_quit_from_the_tray_closes_cleanly(self):
        app = self.app
        app.post(app.on_closing)  # what the tray's Quit does
        app.poll_ui_queue()  # raised TclError: it rescheduled itself on the destroyed window
        self.assertTrue(app.closing)


if __name__ == "__main__":
    unittest.main()

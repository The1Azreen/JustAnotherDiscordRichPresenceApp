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

import main  # noqa: E402

HADES = {"name": "Hades", "console": "PC", "id": None, "icon": None, "custom": False}


class FakeRPC:
    """Connected, but Discord refuses every status."""
    user = None
    name_accepted = None
    last_error = "Discord rejected the status"
    client_id = "1"

    def __init__(self):
        self.updates = 0

    def is_connected(self):
        return True

    def update_presence(self, **kwargs):
        self.updates += 1
        return False


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)  # no config.ini here: no auto-connect, default settings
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
        self.root.destroy()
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


if __name__ == "__main__":
    unittest.main()

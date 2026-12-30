"""Tests for playtime on the status. Run with: python -m unittest discover tests"""
import os
import sys
import tkinter as tk
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

from app import playtime, session_log  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402
from test_year_review import add_session  # noqa: E402


class LabelTests(unittest.TestCase):
    def test_labels(self):
        self.assertIsNone(playtime.label(3599))
        self.assertIsNone(playtime.label(None))
        self.assertEqual(playtime.label(3600), "1h played")
        self.assertEqual(playtime.label(42.9 * 3600), "42h played")
        self.assertEqual(playtime.label(1204 * 3600, verb="watched"), "1,204h watched")

    def test_placing(self):
        status = {'state': "Chapter 3", 'large_text': None, 'small_text': "PS2", 'small_image': "ps2"}
        self.assertEqual(playtime.decorate(status, "42h played", "State line")['state'], "Chapter 3 · 42h played")
        self.assertEqual(playtime.decorate(status, "42h played", "Large image hover")['large_text'], "42h played")
        self.assertEqual(playtime.decorate(status, "42h played", "Small image hover")['small_text'],
                         "PS2 · 42h played")
        self.assertEqual(status['state'], "Chapter 3")  # the status itself is left as it was
        no_badge = dict(status, small_image=None)
        self.assertEqual(playtime.decorate(no_badge, "1h played", "Small image hover")['large_text'], "1h played")
        self.assertIs(playtime.decorate(status, None, "State line"), status)

    def test_long_text_is_shortened_to_fit(self):
        state = playtime.decorate({'state': "x" * 128}, "42h played", "State line")['state']
        self.assertEqual(len(state), playtime.MAX_TEXT)
        self.assertTrue(state.endswith("… · 42h played"))


class PlaytimeUITests(AppTestCase):
    def prepare(self):
        pd.DataFrame([{"Game Title": "Okami", "State": "Chapter 3"}, {"Game Title": "Rez"}]).to_excel(
            "games_database.xlsx", sheet_name="PS2", index=False)
        conn = session_log.connect()
        add_session(conn, "Okami", "PS2", datetime.now() - timedelta(days=3), 150)
        conn.close()

    def setUp(self):
        super().setUp()
        self.app.rpc = FakeRPC(accept=True)

    def pick(self, game):
        self.app.select_console("PS2")
        self.app.game_combo.set(game)
        self.app.on_game_selected(None)

    def test_off_by_default(self):
        self.pick("Okami")
        self.assertTrue(self.app.update_presence())
        self.assertEqual(self.app.rpc.sent[-1]['state'], "Chapter 3")

    def test_sent_and_previewed_but_not_saved(self):
        app = self.app
        app.show_playtime_var.set(True)
        self.pick("Okami")
        self.assertTrue(app.update_presence())
        self.assertEqual(app.rpc.sent[-1]['state'], "Chapter 3 · 2h played")
        self.assertEqual(app.last_status['kwargs']['state'], "Chapter 3")  # the form's text is kept
        self.assertEqual(app.preview_state.cget("text"), "Chapter 3 · 2h played")
        self.pick("Rez")  # under an hour: nothing added
        self.assertTrue(app.update_presence())
        self.assertIsNone(app.rpc.sent[-1]['state'])

    def test_moving_it_or_turning_it_off_resends(self):
        app = self.app
        app.show_playtime_var.set(True)
        self.pick("Okami")
        self.assertTrue(app.update_presence())
        app.playtime_place_var.set("Large image hover")
        self.assertEqual(app.rpc.sent[-1]['state'], "Chapter 3")
        self.assertTrue(app.rpc.sent[-1]['large_text'].endswith("2h played"))
        app.show_playtime_var.set(False)
        self.assertFalse((app.rpc.sent[-1]['large_text'] or "").endswith("played"))

    def test_heartbeat_sends_only_when_the_hours_change(self):
        app = self.app
        app.show_playtime_var.set(True)
        self.pick("Okami")
        self.assertTrue(app.update_presence())
        updates = app.rpc.updates
        app.refresh_playtime()
        self.assertEqual(app.rpc.updates, updates)  # still 2h
        conn = session_log.connect()
        add_session(conn, "Okami", "PS2", datetime.now() - timedelta(days=2), 60)
        conn.close()
        app.refresh_playtime()
        self.assertEqual(app.rpc.updates, updates + 1)
        self.assertEqual(app.rpc.sent[-1]['state'], "Chapter 3 · 3h played")
        self.assertEqual(app.rpc.sent[-1]['start_timestamp'], app.start_time)  # the timer carries on


if __name__ == "__main__":
    unittest.main()

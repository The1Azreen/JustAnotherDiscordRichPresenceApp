"""Tests for keeping to Discord's rate limit. Run with: python -m unittest discover tests"""
import os
import sys
import tkinter as tk
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import ratelimit  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class RateLimitTests(unittest.TestCase):
    def test_five_every_twenty_seconds(self):
        clock = Clock()
        limit = ratelimit.RateLimit(clock=clock)
        for _ in range(5):
            self.assertEqual(limit.wait(), 0)
            limit.record()
            clock.now += 1
        self.assertEqual(limit.wait(), 15)  # the first went out 5 seconds ago
        clock.now += 15
        self.assertEqual(limit.wait(), 0)
        limit.record()
        self.assertEqual(limit.wait(), 1)  # the second one, sent at 1001, frees up at 1021


class GuardTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.app.presence_limit = ratelimit.RateLimit(clock=self.clock)
        self.app.rpc = FakeRPC(accept=True)

    def send(self, n):
        return self.app.send_presence(details=f"Update {n}")

    def test_past_the_limit_only_the_newest_waits(self):
        app = self.app
        with mock.patch.object(app.root, "after", return_value="job") as after:
            for n in range(1, 8):
                self.assertTrue(self.send(n))
        self.assertEqual(app.rpc.updates, 5)
        after.assert_called_once()  # one send scheduled, not one per update
        self.assertEqual(after.call_args[0][0], 20_050)
        self.assertEqual(app.presence_pending, ('update', {'details': "Update 7"}))

        self.clock.now += 20
        app.flush_presence()
        self.assertEqual([s['details'] for s in app.rpc.sent], [f"Update {n}" for n in range(1, 6)] + ["Update 7"])
        self.assertIsNone(app.presence_pending)

    def test_a_clear_replaces_a_waiting_update(self):
        app = self.app
        with mock.patch.object(app.root, "after", return_value="job"):
            for n in range(6):
                self.send(n)
            self.assertTrue(app.send_clear())
        self.clock.now += 20
        app.flush_presence()
        self.assertEqual((app.rpc.updates, app.rpc.clears), (5, 1))

    def test_flush_waits_again_if_the_limit_is_still_full(self):
        app = self.app
        with mock.patch.object(app.root, "after", return_value="job") as after:
            for n in range(6):
                self.send(n)
            self.clock.now += 5  # too early
            app.flush_presence()
        self.assertEqual(app.rpc.updates, 5)
        self.assertEqual(after.call_count, 2)
        self.assertIsNotNone(app.presence_pending)

    def test_disconnecting_drops_a_waiting_status(self):
        app = self.app
        with mock.patch.object(app.root, "after", return_value="job"), \
                mock.patch.object(app.root, "after_cancel") as cancel:
            for n in range(6):
                self.send(n)
            app.set_connected(False)
        cancel.assert_called_once_with("job")
        self.assertIsNone(app.presence_pending)
        self.clock.now += 20
        app.flush_presence()
        self.assertEqual(app.rpc.updates, 5)

    def test_a_refused_waiting_status_is_logged(self):
        app = self.app
        with mock.patch.object(app.root, "after", return_value="job"):
            for n in range(6):
                self.send(n)
        app.rpc.accept = False
        app.rpc.last_error = "bad link"
        self.clock.now += 20
        with mock.patch.object(app, "log_message") as log:
            app.flush_presence()
        self.assertIn("bad link", log.call_args[0][0])

    def test_burst_from_the_app_ends_on_the_latest_status(self):
        """E.g. several statuses applied in a row: Discord ends up with the last one."""
        app = self.app
        app.game_combo.set("Okami")
        with mock.patch.object(app.root, "after", return_value="job"):
            for n in range(7):
                app.details_entry.delete(0, tk.END)
                app.details_entry.insert(0, f"Chapter {n}")
                self.assertTrue(app.update_presence())
        self.clock.now += 20
        app.flush_presence()
        self.assertEqual(app.rpc.sent[-1]['details'], "Chapter 6")
        self.assertEqual(app.last_status['kwargs']['details'], "Chapter 6")


if __name__ == "__main__":
    unittest.main()

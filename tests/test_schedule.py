"""Tests for scheduled statuses. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import tkinter as tk
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

from app import schedule  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402

MONDAY = datetime(2026, 12, 21)  # a Monday


def entry(time, days="Every day", action="Working"):
    return {'time': time, 'days': days, 'action': action}


class TimeTests(unittest.TestCase):
    def test_times(self):
        self.assertEqual(schedule.parse_time("9"), (9, 0))
        self.assertEqual(schedule.parse_time(" 21.30 "), (21, 30))
        self.assertEqual(schedule.format_time("9:05"), "09:05")
        for bad in ("", "24:00", "9:60", "9:5", "nine", "-1"):
            self.assertIsNotNone(schedule.time_problem(bad), bad)

    def test_days(self):
        self.assertTrue(schedule.runs_on("Weekdays", 4))
        self.assertFalse(schedule.runs_on("Weekdays", 5))
        self.assertTrue(schedule.runs_on("Weekends", 6))
        self.assertTrue(schedule.runs_on("Tuesdays", 1))
        self.assertFalse(schedule.runs_on("Tuesdays", 2))

    def test_last_run_skips_days_it_doesnt_run(self):
        now = MONDAY.replace(hour=8)
        self.assertEqual(schedule.last_run(entry("09:00", "Weekdays"), now), MONDAY - timedelta(days=3, hours=-9))
        self.assertEqual(schedule.last_run(entry("07:30", "Mondays"), now), MONDAY.replace(hour=7, minute=30))

    def test_due_between_checks_latest_wins(self):
        entries = [entry("09:00", action="Working"), entry("12:00", action="Lunch")]
        at = MONDAY.replace
        self.assertIsNone(schedule.due(entries, at(hour=8, minute=59), at(hour=8, minute=59, second=30)))
        self.assertEqual(schedule.due(entries, at(hour=8, minute=59), at(hour=9))['action'], "Working")
        self.assertIsNone(schedule.due(entries, at(hour=9), at(hour=9, minute=1)))  # only once
        # Asleep from 8:00 to 13:00: the latest one is what the schedule says now
        self.assertEqual(schedule.due(entries, at(hour=8), at(hour=13))['action'], "Lunch")

    def test_saved_and_sorted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "schedule.json")
            schedule.save([entry("21:00"), entry("9:00", "Weekdays"), entry("25:00"),
                           {'time': "10:00", 'days': "Someday", 'action': "x"}, entry("8:00", action=" ")], path)
            self.assertEqual(schedule.load(path), [entry("09:00", "Weekdays"), entry("21:00")])
            with open(path, "w") as f:
                f.write("[")
            self.assertEqual(schedule.load(path), [])


class ScheduleUITests(AppTestCase):
    def prepare(self):
        with pd.ExcelWriter("games_database.xlsx") as writer:
            pd.DataFrame([{"Game Title": "Hades"}, {"Game Title": "Excel"}]).to_excel(writer, sheet_name="PC", index=False)

    def setUp(self):
        super().setUp()
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.select_console("PC")
        app.game_combo.set("Excel")
        app.details_entry.insert(0, "Spreadsheets")
        app.favourite_combo.set("Working")
        app.save_favourite()
        app.schedule_var.set(True)

    def add(self, time, days="Every day", action="Working"):
        app = self.app
        app.schedule_time_entry.delete(0, tk.END)
        app.schedule_time_entry.insert(0, time)
        app.schedule_days_var.set(days)
        app.schedule_action_var.set(action)
        app.add_schedule_entry()

    def test_add_checks_and_saves(self):
        app = self.app
        self.assertEqual(tuple(app.schedule_action_combo['values']), ("Working", schedule.CLEAR))
        self.add("25:00")
        self.assertTrue(app.schedule_problem.winfo_manager())
        self.add("9", "Weekdays")
        self.add("23:00", action=schedule.CLEAR)
        self.add("9:00", "Weekdays")
        self.assertIn("already", app.schedule_problem.cget("text"))
        self.assertEqual(schedule.load(), [entry("09:00", "Weekdays"), entry("23:00", action=schedule.CLEAR)])
        app.remove_schedule_entry(app.schedule_entries[0])
        self.assertEqual(schedule.load(), [entry("23:00", action=schedule.CLEAR)])

    def test_due_entry_sets_the_favourite_then_clears(self):
        app = self.app
        app.game_combo.set("Hades")
        app.details_entry.delete(0, tk.END)
        self.assertTrue(app.update_presence())
        app.schedule_entries = [entry("09:00"), entry("17:00", action=schedule.CLEAR)]
        app.schedule_checked = MONDAY.replace(hour=8, minute=59, second=50)
        app.check_schedule(MONDAY.replace(hour=9, second=5))
        self.assertEqual(app.rpc.sent[-1]['name'], "Excel")
        self.assertEqual(app.rpc.sent[-1]['details'], "Spreadsheets")
        app.check_schedule(MONDAY.replace(hour=9, minute=1))
        self.assertEqual(app.rpc.updates, 2)  # once
        app.check_schedule(MONDAY.replace(hour=17))
        self.assertEqual(app.rpc.clears, 1)
        self.assertFalse(app.last_status['active'])

    def test_off_does_nothing(self):
        app = self.app
        app.schedule_var.set(False)
        app.schedule_entries = [entry("09:00")]
        app.schedule_checked = MONDAY.replace(hour=8)
        app.check_schedule(MONDAY.replace(hour=10))
        self.assertEqual(app.rpc.updates, 0)

    def test_waits_until_connected(self):
        app = self.app
        app.set_connected(False)
        app.schedule_entries = [entry("09:00")]
        app.schedule_checked = MONDAY.replace(hour=8)
        app.check_schedule(MONDAY.replace(hour=9))
        self.assertEqual(app.rpc.updates, 0)
        self.assertIs(app.schedule_pending, app.schedule_entries[0])
        app.set_connected(True)
        app.run_pending_schedule()
        self.assertEqual(app.rpc.sent[-1]['name'], "Excel")
        self.assertIsNone(app.schedule_pending)

    def test_waits_for_a_detected_game_to_close(self):
        app = self.app
        hades = {"name": "Hades", "console": "PC", "id": None, "icon": None, "custom": False}
        app.on_running_games([hades])
        self.assertEqual(app.rpc.sent[-1]['name'], "Hades")
        app.schedule_entries = [entry("09:00")]
        app.schedule_checked = MONDAY.replace(hour=8)
        app.check_schedule(MONDAY.replace(hour=9))
        self.assertEqual(app.rpc.sent[-1]['name'], "Hades")  # still playing
        app.on_running_games([])
        self.assertEqual(app.rpc.sent[-1]['name'], "Excel")
        self.assertIsNone(app.detected)

    def test_missing_favourite_is_marked_and_skipped(self):
        app = self.app
        app.schedule_entries = [entry("09:00", action="Gone")]
        app.refresh_schedule()
        labels = [w.cget("text") for row in app.schedule_list.winfo_children() for w in row.winfo_children()
                  if isinstance(w, tk.Label)]
        self.assertIn("Every day 09:00: Gone  (no such favourite)", labels)
        app.schedule_checked = MONDAY.replace(hour=8)
        app.check_schedule(MONDAY.replace(hour=9))
        self.assertEqual(app.rpc.updates, 0)


if __name__ == "__main__":
    unittest.main()

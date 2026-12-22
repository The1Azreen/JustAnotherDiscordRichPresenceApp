"""Tests for how a detected PC game changes the form. Run with: python -m unittest discover tests

Builds the real (hidden) window with a stand-in Discord connection.
"""
import os
import sys
import tempfile
import time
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
        self.sent = []  # update_presence arguments, latest last
        self.clears = 0
        self.last_error = None if accept else "Discord rejected the status"

    def is_connected(self):
        return True

    def update_presence(self, **kwargs):
        self.updates += 1
        self.sent.append(kwargs)
        return self.accept

    def clear_presence(self):
        self.clears += 1
        return True

    def disconnect(self):
        pass


class AppTestCase(unittest.TestCase):
    """Builds the real (hidden) window, with a PS2 database and a stand-in Discord."""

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
        self.prepare()
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.root.withdraw()
        self.app = main.DiscordRPCApp(self.root)
        self.app.rpc = FakeRPC()
        self.app.set_connected(True)
        self.app.detect_games_var.set(True)

    def prepare(self):
        """Runs in the temporary folder, with its patches active, just before the app is built."""

    def run_background_work(self, timeout=10):
        """Wait for work handed back to the Tk thread (e.g. a database load) and run it."""
        deadline = time.time() + timeout
        while self.app.ui_queue.empty():
            self.assertLess(time.time(), deadline, "background work never finished")
            time.sleep(0.02)
        self.app.poll_ui_queue()

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass  # a test already closed the app
        os.chdir(self.cwd)
        self.tmp.cleanup()


class DetectionTests(AppTestCase):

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

    def test_emulator_game_selects_its_console_and_database_row(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.detect_games_var.set(False)
        app.detect_emulators_var.set(True)  # detection stays on with only emulators
        app.game_combo.set("My own status")

        app.on_running_games([{"name": "Okami", "console": "PS2", "custom": True, "emulator": "PCSX2"}])
        self.assertEqual((app.console_combo.get(), app.game_combo.get()), ("PS2", "Okami"))
        self.assertIn("Detected Okami in PCSX2", app.log_text.get("1.0", "end"))

        app.on_running_games([])
        self.assertIsNone(app.detected)
        self.assertEqual(app.game_combo.get(), "My own status")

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



class CountdownTests(AppTestCase):
    """What happens when a countdown reaches 0."""

    def apply_countdown(self, action):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.game_combo.set("Okami")
        for entry, text in ((app.details_entry, "Painting"), (app.countdown_entry, "90")):
            entry.delete(0, tk.END)
            entry.insert(0, text)
        app.countdown_action_var.set(action)
        self.assertTrue(app.update_presence())
        self.assertIsNotNone(app.rpc.sent[-1]["end_timestamp"])
        app.end_time = int(time.time()) - 1  # pretend the 90 minutes are up

    def test_keep_leaves_the_status(self):
        self.apply_countdown(main.COUNTDOWN_KEEP)
        self.app.check_countdown_finished()
        self.assertEqual((self.app.rpc.updates, self.app.rpc.clears), (1, 0))

    def test_clear_clears_once(self):
        app = self.app
        self.apply_countdown(main.COUNTDOWN_CLEAR)
        app.check_countdown_finished()
        app.check_countdown_finished()
        self.assertEqual(app.rpc.clears, 1)
        self.assertIsNone(app.applied)
        self.assertFalse(app.last_status["active"])

    def test_elapsed_resends_with_the_elapsed_timer(self):
        app = self.app
        self.apply_countdown(main.COUNTDOWN_ELAPSED)
        started = app.start_time
        app.check_countdown_finished()
        app.check_countdown_finished()
        self.assertEqual(app.rpc.updates, 2)
        sent = app.rpc.sent[-1]
        self.assertEqual((sent["start_timestamp"], sent.get("end_timestamp")), (started, None))
        self.assertEqual(app.countdown_entry.get(), "")
        self.assertEqual(app.presence_fields(), app.applied)  # nothing pending
        self.assertIsNone(app.last_status["countdown"])

    def test_elapsed_sends_the_status_not_unsent_edits(self):
        app = self.app
        self.apply_countdown(main.COUNTDOWN_ELAPSED)
        app.details_entry.delete(0, tk.END)
        app.details_entry.insert(0, "Not sent yet")
        app.check_countdown_finished()
        self.assertEqual(app.rpc.sent[-1]["details"], "Painting")
        self.assertEqual(app.details_entry.get(), "Not sent yet")
        self.assertEqual(app.countdown_entry.get(), "")
        self.assertIsNone(app.applied)  # the edit is still pending

    def test_countdown_that_ended_while_disconnected(self):
        for action, sends in ((main.COUNTDOWN_CLEAR, False), (main.COUNTDOWN_ELAPSED, True)):
            with self.subTest(action=action):
                app = self.app
                self.apply_countdown(action)
                app.last_status["end_time"] = app.end_time
                app.set_connected(False)
                app.end_time = app.start_time = None  # as after a restart
                app.rpc = FakeRPC(accept=True)
                app.set_connected(True)
                app.resend_last_status()
                if sends:
                    self.assertIsNone(app.rpc.sent[-1].get("end_timestamp"))
                    self.assertIsNotNone(app.rpc.sent[-1]["start_timestamp"])
                else:
                    self.assertEqual(app.rpc.updates, 0)
                    self.assertFalse(app.last_status["active"])

    def test_kept_countdown_doesnt_start_over_when_sent_again(self):
        """After a restart or reconnect: the status comes back as it was, its countdown still over."""
        app = self.app
        self.apply_countdown(main.COUNTDOWN_KEEP)
        ended = app.last_status["end_time"] = app.end_time
        app.set_connected(False)
        app.end_time = app.start_time = None  # as after a restart
        app.rpc = FakeRPC(accept=True)
        app.set_connected(True)
        with mock.patch.object(app, "log_message") as log:
            app.resend_last_status()
            app.resend_last_status()  # e.g. a second reconnect: said once
        self.assertEqual([s["end_timestamp"] for s in app.rpc.sent], [ended, ended])
        self.assertEqual(sum("ended while disconnected" in c.args[0] for c in log.call_args_list), 1)
        self.assertTrue(app.last_status["active"])
        app.check_countdown_finished()  # no second "Countdown finished"
        self.assertEqual(app.rpc.updates, 2)

    def test_kept_countdown_after_coming_back_from_away(self):
        app = self.app
        self.apply_countdown(main.COUNTDOWN_KEEP)
        app.check_countdown_finished()  # it ended while you were at the PC
        ended = app.end_time
        app.last_status["session"][1] = "PC"  # console games never go away
        app.away_var.set(True)
        idle = [10_000]
        app.away_watch.idle_seconds = lambda: idle[0]
        app.check_away()
        self.assertTrue(app.away_watch.away)
        idle[0] = 0
        app.check_away()  # back: the status is sent again
        self.assertEqual(app.rpc.sent[-1]["end_timestamp"], ended)
        self.assertEqual(app.rpc.sent[-1]["details"], "Painting")



class RecentGamesTests(AppTestCase):
    def set_status(self, game, details):
        app = self.app
        app.game_combo.set(game)
        app.on_game_selected(None)
        app.details_entry.delete(0, tk.END)
        app.details_entry.insert(0, details)
        self.assertTrue(app.update_presence())

    def test_applied_statuses_become_recent_games_and_can_be_set_again(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        self.set_status("Okami", "Painting")
        self.set_status("Ico", "Holding hands")
        self.assertEqual([key for key, _ in app.tray.recent], [("Ico", "PS2"), ("Okami", "PS2")])
        self.assertEqual(app.tray.current, ("Ico", "PS2"))
        # Saved for next time
        self.assertEqual([f["game"] for f in main.app_state.load_recent_statuses()], ["Ico", "Okami"])

        with mock.patch.object(app.tray, "notify") as notify:
            app.apply_recent_status(("Okami", "PS2"))
        self.assertEqual((app.rpc.sent[-1]["name"], app.rpc.sent[-1]["details"]), ("Okami", "Painting"))
        self.assertEqual(app.game_combo.get(), "Okami")
        self.assertEqual(app.tray.current, ("Okami", "PS2"))
        self.assertIn("Status set: Okami · PS2", notify.call_args[0][0])

        app.clear_presence(quiet=True)
        self.assertIsNone(app.tray.current)

    def test_detected_games_are_not_recent_games(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.on_running_games([HADES])
        self.assertEqual(app.tray.recent, ())

    def test_choosing_a_recent_game_while_disconnected_fills_the_form(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        self.set_status("Okami", "Painting")
        app.game_combo.set("Something else")
        app.set_connected(False)
        app.apply_recent_status(("Okami", "PS2"))
        self.assertEqual(app.game_combo.get(), "Okami")
        self.assertEqual(app.rpc.updates, 1)  # nothing sent


class FormTests(AppTestCase):
    def test_retyping_the_games_name_keeps_your_edits(self):
        app = self.app
        app.game_combo.set("Okami")
        app.on_game_selected(None)
        app.details_entry.delete(0, tk.END)
        app.details_entry.insert(0, "My own details")
        app.game_combo.set("Okam")  # deleted a letter...
        app.on_game_selected(None)
        app.game_combo.set("Okami")  # ...and typed it back
        app.on_game_selected(None)
        self.assertEqual(app.details_entry.get(), "My own details")
        self.assertIsNotNone(app.loaded_game)  # reset buttons still work

    def test_choosing_another_game_still_loads_its_details(self):
        app = self.app
        pd.DataFrame([{"Game Title": "Okami", "Details": "Painting"}, {"Game Title": "Ico", "Details": "Castle"}]
                     ).to_excel("games_database.xlsx", sheet_name="PS2", index=False)
        app.db.reload_database()
        app.set_game_titles(app.db.get_all_game_titles_by_console("PS2"))
        for game, details in (("Okami", "Painting"), ("Ico", "Castle"), ("Okami", "Painting")):
            app.game_combo.set(game)
            app.on_game_selected(None)
            self.assertEqual(app.details_entry.get(), details)

    def test_log_keeps_the_newest_lines(self):
        app = self.app
        for n in range(main.LOG_MAX_LINES + 150):
            app.log_message(f"message {n}")
        text = app.log_text.get("1.0", "end-1c").splitlines()
        self.assertEqual(len(text), main.LOG_MAX_LINES)
        self.assertTrue(text[-1].endswith(f"message {main.LOG_MAX_LINES + 149}"))


class PreviewDownloadTests(AppTestCase):
    def test_typing_a_link_downloads_it_once_typing_pauses(self):
        app = self.app
        url = "https://upload.wikimedia.org/wikipedia/en/cover.png"
        with mock.patch.object(main.threading, "Thread") as thread:
            for i in range(1, len(url) + 1):
                app.large_image_entry.delete(0, tk.END)
                app.large_image_entry.insert(0, url[:i])
            self.assertEqual(thread.call_count, 0)  # still typing
            time.sleep(main.PREVIEW_FETCH_DELAY_MS / 1000 + 0.2)
            self.root.update()
        fetches = [c.kwargs["args"] for c in thread.call_args_list]
        self.assertEqual(fetches, [("large", url)])


class BackgroundDatabaseTests(AppTestCase):
    def test_reload_runs_in_the_background(self):
        app = self.app
        pd.DataFrame([{"Game Title": "Okami"}, {"Game Title": "Ico"}]).to_excel(
            "games_database.xlsx", sheet_name="PS2", index=False)
        with mock.patch.object(main.messagebox, "showinfo"):
            app.reload_database()
            self.assertEqual(app.game_titles, ["Okami"])  # the window carries on meanwhile
            self.assertIn("Loading", app.game_hint.cget("text"))
            app.reload_database()  # a second click while loading is ignored
            self.run_background_work()
        self.assertEqual(app.game_titles, ["Okami", "Ico"])
        self.assertIn("2 games", app.game_hint.cget("text"))
        self.assertFalse(app.db_loading)

    def test_failed_reload_keeps_the_games(self):
        app = self.app
        with open("games_database.xlsx", "w") as f:
            f.write("not a spreadsheet")
        app.reload_database()
        self.run_background_work()
        self.assertEqual(app.game_titles, ["Okami"])
        main.messagebox.showerror.assert_called_once()


class StartupSheetTests(AppTestCase):
    """A Google Sheet from config.ini loads after the window is up."""

    def prepare(self):
        with open("config.ini", "w", encoding="utf-8") as f:
            f.write("[GoogleSheets]\nUSE_GOOGLE_SHEETS = True\nSHEET_URL = https://docs.google.com/x\n")
        pd.DataFrame([{"Game Title": "Okami"}]).to_excel("sheet.xlsx", sheet_name="PS2", index=False)
        with pd.ExcelWriter("sheet.xlsx") as writer:
            pd.DataFrame([{"Game Title": "Okami"}]).to_excel(writer, sheet_name="PS2", index=False)
            pd.DataFrame([{"Game Title": "Zelda", "Details": "Hyrule"}]).to_excel(writer, sheet_name="Wii", index=False)
        # Last time the status was for a Wii game: that console should be picked once the sheet is in
        main.app_state.save_last_status({"active": False, "kwargs": {}, "form": {"console": "Wii", "game": "Zelda"}})
        real = main.GameDatabase
        self.sheet_loads = 0

        def fake_database(**settings):
            if settings.get("use_google_sheets") and settings.get("load", True):
                self.sheet_loads += 1
                time.sleep(0.2)  # a slow download
                return real(db_path="sheet.xlsx")  # stands in for the downloaded sheet
            return real(**settings)
        patch = mock.patch.object(main, "GameDatabase", side_effect=fake_database)
        patch.start()
        self.addCleanup(patch.stop)

    def test_window_opens_first_and_the_sheet_follows(self):
        app = self.app
        self.assertEqual(list(app.console_combo["values"] or ()), [])  # not loaded yet
        self.assertIn("Loading", app.game_hint.cget("text"))
        self.run_background_work()
        self.assertEqual(self.sheet_loads, 1)
        self.assertEqual(app.db.get_consoles(), ["PS2", "Wii"])
        self.assertEqual((app.console_combo.get(), app.game_titles), ("Wii", ["Zelda"]))
        self.assertEqual(app.loaded_game["Details"], "Hyrule")  # reset buttons know the row


class ExportTests(AppTestCase):
    def test_export_writes_the_files_and_asks_before_replacing(self):
        app = self.app
        out = os.path.join(self.tmp.name, "exports")
        os.mkdir(out)
        app.select_stats_period("All time")
        self.assertIn("in total", app.export_hint.cget("text"))
        with mock.patch.object(main.filedialog, "askdirectory", return_value=out),                 mock.patch.object(main.messagebox, "askyesno", return_value=False) as ask,                 mock.patch.object(main, "open_folder") as open_folder:
            app.export_stats()
            self.assertEqual(sorted(os.listdir(out)), sorted(
                os.path.basename(p) for p in main.stats.export_paths(out, "All time")))
            open_folder.assert_not_called()  # answered No to "Open the folder?"
            ask.reset_mock()
            app.export_stats()  # same files again: asks to replace, and No leaves them
            self.assertIn("Replace", ask.call_args[0][0])


if __name__ == "__main__":
    unittest.main()

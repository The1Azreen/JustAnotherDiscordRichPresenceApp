"""Tests for anime episode tracking. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

import main  # noqa: E402
from app import episodes  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402


class LogicTests(unittest.TestCase):
    def test_format_and_recognise(self):
        self.assertEqual(episodes.format_state(7, 26), "Episode 7 of 26")
        self.assertEqual(episodes.format_state(7), "Episode 7")
        self.assertEqual(episodes.format_state(None, 26), "")
        self.assertTrue(episodes.is_auto_state("Episode 7 of 26"))
        self.assertFalse(episodes.is_auto_state("Rewatching with friends"))

    def test_counts_and_next(self):
        self.assertEqual([episodes.parse_count(t) for t in ["7", " 12 ", "", "0", "-1", "x"]],
                         [7, 12, None, None, None, None])
        self.assertEqual(episodes.next_episode(None), 1)
        self.assertEqual(episodes.next_episode(25, 26), 26)
        self.assertIsNone(episodes.next_episode(26, 26))
        self.assertEqual(episodes.next_episode(30), 31)  # no total: no end

    def test_progress_is_saved_and_forgotten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "anime_progress.json")
            episodes.Progress(path).set("Anime 1990s", "Cowboy Bebop", 7, 26)
            self.assertEqual(episodes.Progress(path).get("Anime 1990s", "Cowboy Bebop"), (7, 26))
            self.assertIsNone(episodes.Progress(path).get("Anime 2020s", "Cowboy Bebop"))
            episodes.Progress(path).set("Anime 1990s", "Cowboy Bebop", None, None)
            self.assertIsNone(episodes.Progress(path).get("Anime 1990s", "Cowboy Bebop"))

    def test_unreadable_progress_starts_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "anime_progress.json")
            with open(path, "w") as f:
                f.write("not json")
            self.assertIsNone(episodes.Progress(path).get("Anime 1990s", "Cowboy Bebop"))


class EpisodeUITests(AppTestCase):
    def prepare(self):
        with pd.ExcelWriter("games_database.xlsx") as writer:
            pd.DataFrame([{"Game Title": "Okami", "Details": "Playing Okami"}]).to_excel(
                writer, sheet_name="PS2", index=False)
            pd.DataFrame([{"Game Title": "Cowboy Bebop", "Details": "Watching Cowboy Bebop",
                           "Activity": "Watching", "Episodes": 26},
                          {"Game Title": "Trigun", "Details": "Watching Trigun",
                           "Activity": "Watching"}]).to_excel(writer, sheet_name="Anime 1990s", index=False)

    def pick(self, title):
        self.app.game_combo.set(title)
        self.app.on_game_selected(None)

    def test_row_shows_for_anime_only_with_the_total_from_the_database(self):
        app = self.app
        self.assertEqual(app.episode_row.winfo_manager(), "")
        app.on_media_selected(main.MEDIA_ANIME)
        self.assertEqual(app.game_combo.get(), "Cowboy Bebop")
        self.assertNotEqual(app.episode_row.winfo_manager(), "")
        self.assertEqual((app.episode_var.get(), app.episodes_total_var.get()), ("", "26"))
        self.assertEqual(app.state_entry.get(), "")  # no episode yet: the row's state stays

    def test_episode_writes_the_state_line_and_is_kept_per_title(self):
        app = self.app
        app.on_media_selected(main.MEDIA_ANIME)
        app.step_episode(1)
        app.step_episode(1)
        self.assertEqual(app.state_entry.get(), "Episode 2 of 26")
        app.step_episode(-1)
        self.assertEqual(app.state_entry.get(), "Episode 1 of 26")

        self.pick("Trigun")
        self.assertEqual((app.episode_var.get(), app.episodes_total_var.get()), ("", ""))
        app.episode_var.set("5")
        self.assertEqual(app.state_entry.get(), "Episode 5")

        self.pick("Cowboy Bebop")
        self.assertEqual(app.episode_var.get(), "1")
        self.assertEqual(app.state_entry.get(), "Episode 1 of 26")
        self.assertEqual(main.episodes.Progress().get("Anime 1990s", "Trigun"), (5, None))  # on disk

    def test_clearing_the_episode_clears_only_its_own_state_line(self):
        app = self.app
        app.on_media_selected(main.MEDIA_ANIME)
        app.episode_var.set("3")
        app.episode_var.set("")
        self.assertEqual(app.state_entry.get(), "")
        app.state_entry.insert(0, "Rewatching")
        app.episodes_total_var.set("")  # touching the boxes leaves your own text
        self.assertEqual(app.state_entry.get(), "Rewatching")

    def test_plus_stops_at_the_last_episode(self):
        app = self.app
        app.on_media_selected(main.MEDIA_ANIME)
        app.episode_var.set("26")
        app.step_episode(1)
        self.assertEqual(app.episode_var.get(), "26")

    def test_next_episode_sends_and_restarts_the_timer(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.on_media_selected(main.MEDIA_ANIME)
        app.episode_var.set("7")
        self.assertTrue(app.update_presence(quiet=True))
        app.start_time -= 600  # ten minutes into episode 7
        self.assertEqual(app.tray.next_episode_label, "Next episode (episode 8 of 26)")

        app.send_next_episode()
        self.assertEqual(app.rpc.sent[-1]["state"], "Episode 8 of 26")
        self.assertGreater(app.start_time, time.time() - 5)  # restarted, not ten minutes in
        self.assertEqual(app.last_status["form"]["episode"], "8")

        before = app.start_time - 100
        app.start_time = before
        app.details_entry.insert("end", "!")  # another edit to the same episode keeps it
        app.update_presence(quiet=True)
        self.assertEqual(app.start_time, before)

    def test_next_episode_after_the_last_sends_nothing(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.on_media_selected(main.MEDIA_ANIME)
        app.episode_var.set("26")
        app.update_presence(quiet=True)
        self.assertIsNone(app.tray.next_episode_label)
        app.send_next_episode()
        self.assertEqual(app.rpc.updates, 1)

    def test_restoring_an_older_status_takes_the_saved_place(self):
        app = self.app
        app.on_media_selected(main.MEDIA_ANIME)
        form = app.form_state()
        app.episode_var.set("9")  # watched on since that status was saved
        app.set_form_state(dict(form, episode="2"))
        self.assertEqual(app.episode_var.get(), "9")
        self.assertEqual(app.state_entry.get(), "Episode 9 of 26")

    def test_add_to_database_keeps_the_total(self):
        app = self.app
        app.on_media_selected(main.MEDIA_ANIME)
        self.pick("Trigun")
        app.episodes_total_var.set("26")
        self.assertEqual(app.database_values()["Episodes"], "26")


if __name__ == "__main__":
    unittest.main()

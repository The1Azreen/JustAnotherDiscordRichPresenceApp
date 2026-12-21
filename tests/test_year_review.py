"""Tests for streaks and the year in review. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
from app import pipeline, session_log, stats  # noqa: E402
from test_detection_ui import AppTestCase  # noqa: E402

D = date


def add_session(conn, game, console, start, minutes):
    """Log a session the way the app does: start, then signs of life, then stop."""
    ts = int(start.timestamp())
    end = ts + minutes * 60
    rows = [(ts, "start", game, console, None, "run")]
    rows += [(t, "alive", None, None, None, "run") for t in range(ts + 60, end, 60)]
    rows.append((end, "stop", None, None, "switch", "run"))
    conn.executemany("INSERT INTO events (ts, kind, game, console, reason, run_id) VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.commit()


class StreakTests(unittest.TestCase):
    def test_runs_and_streaks(self):
        days = {D(2026, 3, 1), D(2026, 3, 2), D(2026, 3, 3), D(2026, 3, 10), D(2026, 3, 11)}
        self.assertEqual(stats.runs(days), [(D(2026, 3, 1), D(2026, 3, 3)), (D(2026, 3, 10), D(2026, 3, 11))])
        streak = stats.streaks(days, today=D(2026, 3, 11))
        self.assertEqual((streak['current'], streak['current_start']), (2, D(2026, 3, 10)))
        self.assertEqual((streak['longest'], streak['longest_start'], streak['longest_end']),
                         (3, D(2026, 3, 1), D(2026, 3, 3)))

    def test_yesterday_keeps_it_going_but_two_days_off_ends_it(self):
        days = {D(2026, 3, 9), D(2026, 3, 10)}
        self.assertEqual(stats.streaks(days, today=D(2026, 3, 11))['current'], 2)
        self.assertEqual(stats.streaks(days, today=D(2026, 3, 12))['current'], 0)
        self.assertEqual(stats.streaks(set(), today=D(2026, 3, 12))['longest'], 0)

    def test_a_tie_goes_to_the_latest(self):
        days = {D(2026, 1, 1), D(2026, 1, 2), D(2026, 5, 1), D(2026, 5, 2)}
        self.assertEqual(stats.streaks(days, today=D(2026, 6, 1))['longest_start'], D(2026, 5, 1))

    def test_a_minute_of_play_is_needed(self):
        daily = [(D(2026, 3, 1), "A", None, 30), (D(2026, 3, 1), "B", None, 30), (D(2026, 3, 2), "A", None, 59)]
        self.assertEqual(stats.played_days(daily), {D(2026, 3, 1)})


class YearReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = os.path.join(tmp.name, "sessions.db")
        conn = session_log.connect(self.db)
        add_session(conn, "Okami", "PS2", datetime(2025, 12, 30, 20), 60)  # last year: not new in 2026
        add_session(conn, "Okami", "PS2", datetime(2026, 3, 7, 10), 120)   # a Saturday
        add_session(conn, "Okami", "PS2", datetime(2026, 3, 8, 10), 30)
        add_session(conn, "Hades", "PC", datetime(2026, 3, 9, 13), 200)
        add_session(conn, "Hades", "PC", datetime(2026, 7, 4, 21), 45)
        add_session(conn, "Cowboy Bebop", "Anime 1990s", datetime(2026, 7, 5, 21), 50)
        conn.close()
        pipeline.run(self.db, now=time.time())

    def test_the_year(self):
        review = stats.year_review(2026, self.db, today=D(2026, 12, 31))
        self.assertEqual(review['total'], (120 + 30 + 200 + 45 + 50) * 60)
        self.assertEqual((review['sessions'], review['days_played'], review['days_in_year']), (5, 5, 365))
        self.assertEqual([g for g, _c, _s in review['top_games']], ["Hades", "Okami"])  # no anime
        self.assertEqual((review['games_count'], review['new_games']), (2, ["Hades"]))
        self.assertEqual(review['top_console'], ("PC", 245 * 60))
        self.assertEqual(review['busiest_month'], ("March", 350 * 60))
        self.assertEqual(review['weekday'][0], "Monday")  # Hades' 200 minutes on 9 March
        self.assertEqual(review['biggest_day'], (D(2026, 3, 9), 200 * 60))
        self.assertEqual((review['longest_session']['game'], review['longest_session']['seconds']), ("Hades", 12000))
        self.assertEqual(review['streak']['longest'], 3)
        self.assertEqual(review['anime'], {'total': 3000, 'titles': 1, 'top': [("Cowboy Bebop", 3000)]})
        self.assertEqual(review['months'][2], 350 * 60)
        text = stats.review_text(review)
        for bit in ("My 2026 in games", "1. Hades", "2 games, 1 new", "most on PC", "March",
                    "Longest streak 3 days", "of Hades", "Cowboy Bebop"):
            self.assertIn(bit, text)

    def test_this_year_counts_the_days_so_far_and_empty_years(self):
        self.assertEqual(stats.year_review(2026, self.db, today=D(2026, 1, 10))['days_in_year'], 10)
        empty = stats.year_review(2024, self.db, today=D(2026, 1, 10))
        self.assertEqual((empty['total'], empty['busiest_month'], empty['longest_session']), (0, None, None))
        self.assertIn("nothing played", stats.review_text(empty))
        self.assertEqual(stats.review_years(self.db, today=D(2027, 2, 1)), [2027, 2026, 2025])

    def test_no_history_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "sessions.db")
            self.assertEqual(stats.streak_summary(db)['longest'], 0)
            self.assertEqual(stats.year_review(2026, db)['total'], 0)


class ReviewUITests(AppTestCase):
    def prepare(self):
        conn = session_log.connect()
        today = datetime.now().replace(hour=0, minute=5, second=0, microsecond=0)
        for back in (2, 1, 0):
            add_session(conn, "Okami", "PS2", today - timedelta(days=back), 30)
        conn.close()

    def test_streaks_on_the_stats_tab(self):
        app = self.app
        app.show_tab("Stats")
        app.refresh_stats()
        value, note = app.streak_values["Current streak"]
        self.assertEqual(value.cget("text"), "3 days")
        self.assertTrue(note.cget("text").startswith("Since"))
        self.assertEqual(app.streak_values["Longest streak"][0].cget("text"), "3 days")

    def test_review_window_and_copy(self):
        app = self.app
        app.show_year_review()
        self.root.update_idletasks()
        texts = [w.cget("text") for w in app.review_body.winfo_children() if isinstance(w, tk.Label)]
        self.assertIn("1h 30m played", texts)
        with mock.patch.object(self.root, "clipboard_clear"), \
                mock.patch.object(self.root, "clipboard_append") as copy:  # leave the real clipboard alone
            app.copy_year_review()
        self.assertIn("Okami", copy.call_args[0][0])
        app.show_year_review()  # brought back, not opened twice
        self.assertEqual(sum(isinstance(w, tk.Toplevel) for w in self.root.winfo_children()), 1)
        app.review_year_var.set(str(date.today().year - 5))
        self.assertIn("Nothing logged", app.review_body.winfo_children()[0].cget("text"))


if __name__ == "__main__":
    unittest.main()

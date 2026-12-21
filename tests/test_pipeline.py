"""Tests for the session pipeline. Run with: python -m unittest discover tests"""
import csv
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import pipeline  # noqa: E402
from app import session_log  # noqa: E402
from app import stats  # noqa: E402

T0 = int(datetime(2026, 10, 1, 20, 0).timestamp())  # 8pm local


def ev(offset, kind, game="Hades", reason=None, run="r1", console="PC"):
    return (T0 + offset, kind, game, console, reason, run)


def beats(start, end, game="Hades", run="r1"):
    return [ev(t, "heartbeat", game, run=run) for t in range(start, end + 1, 60)]


class BuildSessionsTest(unittest.TestCase):
    def test_start_stop(self):
        events = [ev(0, "start"), *beats(60, 3540), ev(3600, "stop", reason="clear")]
        [s] = pipeline.build_sessions(events, now=T0 + 9999)
        self.assertEqual((s["seconds"], s["end_reason"]), (3600, "clear"))

    def test_switch_closes_previous(self):
        events = [ev(0, "start"), *beats(60, 600), ev(600, "stop", reason="switch"),
                  ev(600, "start", "Celeste"), *beats(660, 1200, "Celeste"),
                  ev(1200, "stop", "Celeste", reason="clear")]
        sessions = pipeline.build_sessions(events, now=T0 + 9999)
        self.assertEqual([(s["game"], s["seconds"]) for s in sessions], [("Hades", 600), ("Celeste", 600)])

    def test_crash_ends_at_last_heartbeat(self):
        events = [ev(0, "start"), *beats(60, 1800), ev(5000, "start", "Celeste", run="r2")]
        first = pipeline.build_sessions(events, now=T0 + 5000, current_run="r2")[0]
        self.assertEqual((first["seconds"], first["end_reason"]), (1800, "unclean_exit"))

    def test_sleep_gap_is_not_playtime(self):
        # Heartbeats stop for 2 hours (PC asleep), then resume
        events = [ev(0, "start"), *beats(60, 600), *beats(7800, 8400), ev(8400, "stop", reason="clear")]
        sessions = pipeline.build_sessions(events, now=T0 + 9999)
        self.assertEqual([(s["seconds"], s["end_reason"]) for s in sessions], [(600, "gap"), (600, "clear")])

    def test_idle_stop_is_backdated_and_resume_starts_new(self):
        # Last input at +900s; the 15 min idle threshold trips at +1800s
        events = [ev(0, "start"), *beats(60, 1740), ev(900, "stop", reason="idle"),
                  ev(3000, "start", reason="resume"), *beats(3060, 3600), ev(3600, "stop", reason="exit")]
        sessions = pipeline.build_sessions(events, now=T0 + 9999)
        self.assertEqual([s["seconds"] for s in sessions], [900, 600])

    def test_open_session_runs_to_now_only_for_current_run(self):
        events = [ev(0, "start"), *beats(60, 600)]
        [live] = pipeline.build_sessions(events, now=T0 + 630, current_run="r1")
        self.assertEqual((live["seconds"], live["is_open"]), (630, 1))
        [old] = pipeline.build_sessions(events, now=T0 + 630, current_run="other")
        self.assertEqual((old["seconds"], old["is_open"]), (600, 0))

    def test_short_sessions_dropped(self):
        events = [ev(0, "start"), ev(20, "stop", reason="switch")]
        self.assertEqual(pipeline.build_sessions(events, now=T0 + 100), [])


class SplitByDayTest(unittest.TestCase):
    def test_session_across_midnight(self):
        start = int(datetime(2026, 10, 1, 23, 0).timestamp())
        end = int(datetime(2026, 10, 2, 1, 30).timestamp())
        rows = pipeline.split_by_day([{"start": start, "end": end, "game": "Hades", "console": "PC"}])
        self.assertEqual([(r["day"], r["seconds"]) for r in rows],
                         [("2026-10-01", 3600), ("2026-10-02", 5400)])


# Clocks go forward at 01:00 UTC on 29 March 2026: local time is UTC+1 before, UTC+2 after
DST_SWITCH = int(datetime(2026, 3, 29, 1, 0, tzinfo=timezone.utc).timestamp())
EPOCH = datetime(1970, 1, 1)


class SpringForward(datetime):
    """Naive local datetimes in a zone with daylight saving, whatever the test machine's zone."""

    @classmethod
    def fromtimestamp(cls, ts, tz=None):
        local = EPOCH + timedelta(seconds=ts + (2 if ts >= DST_SWITCH else 1) * 3600)
        return cls(*local.timetuple()[:6])

    def timestamp(self):
        local = (self.replace(tzinfo=None) - EPOCH).total_seconds()
        return local - (2 if local >= DST_SWITCH + 2 * 3600 else 1) * 3600


class DaylightSavingTest(unittest.TestCase):
    def test_short_day_has_23_hours(self):
        start = SpringForward(2026, 3, 28, 22, 0).timestamp()
        end = SpringForward(2026, 3, 30, 1, 0).timestamp()
        self.assertEqual(end - start, 26 * 3600)  # an hour went missing overnight
        with mock.patch.object(pipeline, "datetime", SpringForward):
            rows = pipeline.split_by_day([{"start": start, "end": end, "game": "Hades", "console": "PC"}])
        self.assertEqual([(r["day"], r["seconds"] / 3600) for r in rows],
                         [("2026-03-28", 2), ("2026-03-29", 23), ("2026-03-30", 1)])


def random_history(rng, days=6):
    """Events like the app writes them: runs, games, idle stops, gaps, crashes, clock jumps."""
    events, ts = [], T0
    for run in range(rng.randint(2, 5)):
        run_id = f"run{run}"
        playing = False
        for _ in range(rng.randint(20, 300)):
            roll = rng.random()
            if not playing or roll < 0.03:
                events.append((ts, "start", rng.choice(["Hades", "Okami", "Ico"]), "PC", rng.choice([None, "resume"]), run_id))
                playing = True
            elif roll < 0.06:
                # idle stops are back-dated
                events.append((ts - rng.choice([0, 30, 900]), "stop", None, None, rng.choice(["clear", "idle"]), run_id))
                playing = False
            else:
                events.append((ts, "heartbeat", "Hades", "PC", None, run_id))
            ts += rng.choice([60] * 20 + [59, 61, 120, 179, 180, 181, 400, 3600, -30])
        # most runs end cleanly, some crash
        if rng.random() < 0.7 and playing:
            events.append((ts, "stop", None, None, "exit", run_id))
        ts += rng.choice([5, 600, 86400])
    return events[: max(1, len(events))]


def apply_compaction(events, before, keep_run=None):
    """compactable_heartbeats applied to an in-memory list, as compact() does to the table."""
    numbered = [(i, e[0], e[1], e[5]) for i, e in enumerate(events)]
    delete, mark = pipeline.compactable_heartbeats(numbered, before=before, keep_run=keep_run)
    delete, mark = set(delete), dict(mark)
    return [(mark[i], "alive", *e[2:]) if i in mark else e
            for i, e in enumerate(events) if i not in delete]


class CompactionTest(unittest.TestCase):
    def test_sessions_are_identical_after_compaction(self):
        import random
        for seed in range(300):
            rng = random.Random(seed)
            events = random_history(rng)
            now = events[-1][0] + rng.choice([0, 60, 9999])
            current = rng.choice([None, events[-1][5]])
            before = rng.choice([events[len(events) // 2][0], now + 1])
            compacted = apply_compaction(events, before, keep_run=current)
            again = apply_compaction(compacted, before, keep_run=current)  # compacting twice is harmless
            expected = pipeline.build_sessions(events, now=now, current_run=current)
            with self.subTest(seed=seed):
                self.assertEqual(pipeline.build_sessions(compacted, now=now, current_run=current), expected)
                self.assertEqual(pipeline.build_sessions(again, now=now, current_run=current), expected)

    def test_a_long_session_shrinks_to_a_few_rows(self):
        events = [ev(0, "start"), *beats(60, 6 * 3600), ev(6 * 3600 + 30, "stop", reason="clear")]
        compacted = apply_compaction(events, before=T0 + 10 ** 9)
        self.assertEqual([e[1] for e in compacted], ["start", "alive", "stop"])

    def test_gaps_are_kept(self):
        # PC asleep for an hour in the middle: still two sessions afterwards
        events = [ev(0, "start"), *beats(60, 3600), *beats(7200, 9000), ev(9030, "stop", reason="clear")]
        compacted = apply_compaction(events, before=T0 + 10 ** 9)
        self.assertEqual(len(pipeline.build_sessions(compacted, now=T0 + 10 ** 6)), 2)
        self.assertLessEqual(len(compacted), 5)

    def test_compact_leaves_recent_history_and_the_running_app_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "sessions.db")
            old = [ev(0, "start"), *beats(60, 7200), ev(7230, "stop", reason="clear")]
            running = [ev(9 * 86400, "start", run="now"), *beats(9 * 86400 + 60, 9 * 86400 + 3600, run="now")]
            conn = session_log.connect(db)
            with conn:
                conn.executemany(
                    "INSERT INTO events (ts, kind, game, console, reason, run_id) VALUES (?, ?, ?, ?, ?, ?)",
                    old + running)
            conn.close()
            now = T0 + 10 * 86400
            before_sessions, _ = pipeline.run(db, now=now, current_run="now")
            removed = pipeline.compact(db, now=now, keep_run="now")
            self.assertEqual(removed, len(old) - 3)
            self.assertEqual(pipeline.run(db, now=now, current_run="now")[0], before_sessions)
            self.assertEqual(pipeline.compact(db, now=now, keep_run="now"), 0)
            conn = session_log.connect(db)
            try:
                kinds = [k for (k,) in conn.execute("SELECT kind FROM events WHERE run_id = 'now'")]
            finally:
                conn.close()
            self.assertEqual(kinds.count("heartbeat"), 60)  # the running app's heartbeats are untouched


class ExportTest(unittest.TestCase):
    def test_exports_the_period_as_readable_csv(self):
        oct5, sep30 = 4 * 86400, -21 * 3600  # T0 is 1 Oct 20:00
        events = [ev(sep30, "start", game="Celeste"), *beats(sep30 + 60, sep30 + 3540, game="Celeste"),
                  ev(sep30 + 3600, "stop", game="Celeste", reason="clear"),
                  ev(oct5, "start", game="Ōkami", console="PS2"),
                  *[ev(t, "heartbeat", game="Ōkami", console="PS2") for t in range(oct5 + 60, oct5 + 5400, 60)],
                  ev(oct5 + 5400, "stop", game="Ōkami", console="PS2", reason="switch")]
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "sessions.db")
            conn = session_log.connect(db)
            with conn:
                conn.executemany(
                    "INSERT INTO events (ts, kind, game, console, reason, run_id) VALUES (?, ?, ?, ?, ?, ?)",
                    events)
            conn.close()
            pipeline.run(db, now=T0 + 30 * 86400)
            out = os.path.join(tmp, "export")
            sessions_path, daily_path = stats.export_csv(out, "This month", db, today=date(2026, 10, 13))
            self.assertEqual(os.path.basename(sessions_path), "playtime-this-month-2026-10-13-sessions.csv")
            with open(sessions_path, "rb") as f:
                self.assertEqual(f.read(3), b"\xef\xbb\xbf")  # Excel's UTF-8 marker
            with open(sessions_path, encoding="utf-8-sig", newline="") as f:
                sessions = list(csv.DictReader(f))
            with open(daily_path, encoding="utf-8-sig", newline="") as f:
                daily = list(csv.DictReader(f))
        # Celeste was played in September, so only Ōkami is in this month
        self.assertEqual(len(sessions), 1)
        self.assertEqual({k: sessions[0][k] for k in ("Start", "Hours", "Game", "Console", "Ended by")},
                         {"Start": "2026-10-05 20:00:00", "Hours": "1.5", "Game": "Ōkami",
                          "Console": "PS2", "Ended by": "Switched game"})
        self.assertEqual([(d["Day"], d["Game"], d["Seconds"]) for d in daily], [("2026-10-05", "Ōkami", "5400")])

    def test_empty_history_still_writes_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = stats.export_csv(tmp, "All time", os.path.join(tmp, "sessions.db"))
            with open(paths[0], encoding="utf-8-sig") as f:
                self.assertEqual(f.read().strip(), ",".join(stats.SESSION_COLUMNS))


class EndToEndTest(unittest.TestCase):
    def test_average_session_ignores_time_before_the_period(self):
        # A 2h session from 30 Sep 23:00 (counts 1h in October) and a 1h session on 5 Oct
        sep30 = -21 * 3600
        oct5 = 4 * 86400
        events = [ev(sep30, "start"), *beats(sep30 + 60, sep30 + 7140), ev(sep30 + 7200, "stop", reason="clear"),
                  ev(oct5, "start"), *beats(oct5 + 60, oct5 + 3540), ev(oct5 + 3600, "stop", reason="clear")]
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "sessions.db")
            conn = session_log.connect(db)
            with conn:
                conn.executemany(
                    "INSERT INTO events (ts, kind, game, console, reason, run_id) VALUES (?, ?, ?, ?, ?, ?)",
                    events)
            conn.close()
            pipeline.run(db, now=T0 + 30 * 86400)
            summary = stats.summarize("This month", db, today=date(2026, 10, 13))
        self.assertEqual(summary["total"], 2 * 3600)
        self.assertEqual(summary["session_count"], 1)
        self.assertEqual(summary["avg_session"], 3600)

    def test_run_and_summarize(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "sessions.db")
            with session_log.connect(db) as conn:
                conn.executemany(
                    "INSERT INTO events (ts, kind, game, console, reason, run_id) VALUES (?, ?, ?, ?, ?, ?)",
                    [ev(0, "start"), *beats(60, 7200), ev(7200, "stop", reason="clear")])
            conn.close()
            pipeline.run(db, now=T0 + 9999)
            summary = stats.summarize("This month", db, today=date(2026, 10, 13))
            self.assertEqual(summary["total"], 7200)
            self.assertEqual(summary["headline"], "You played 2h 00m of Hades this month.")
            self.assertEqual(len(summary["buckets"]), 13)


if __name__ == "__main__":
    unittest.main()

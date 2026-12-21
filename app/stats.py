"""
Stats queries over the derived tables built by pipeline.py.
"""
import csv
import os
from datetime import date, datetime, timedelta

from . import session_log

PERIODS = ("7 days", "30 days", "This month", "All time")
PERIOD_PHRASES = {
    "7 days": "in the last 7 days",
    "30 days": "in the last 30 days",
    "This month": "this month",
    "All time": "in total",
}


def period_range(period, today):
    """(first_day, last_day) for a period, or (None, today) for all time."""
    if period == "7 days":
        return today - timedelta(days=6), today
    if period == "30 days":
        return today - timedelta(days=29), today
    if period == "This month":
        return today.replace(day=1), today
    return None, today


def format_duration(seconds):
    """Compact duration: 45m, 3h 20m, 41h."""
    minutes = int(seconds) // 60
    hours, minutes = divmod(minutes, 60)
    if hours >= 10:
        return f"{hours}h"
    if hours:
        return f"{hours}h {minutes:02}m"
    return f"{minutes}m"


def summarize(period, db_path=None, today=None):
    """Everything the Stats tab shows for one period, as plain Python data."""
    today = today or date.today()
    first, last = period_range(period, today)
    conn = session_log.connect(db_path)
    try:
        has_tables = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name IN ('sessions', 'daily_playtime')").fetchone()[0] == 2
        if not has_tables:
            daily, sessions = [], []
        else:
            daily = conn.execute(
                "SELECT day, game, console, seconds FROM daily_playtime WHERE day >= ? AND day <= ?",
                ((first or date.min).isoformat(), last.isoformat())).fetchall()
            sessions = conn.execute(
                'SELECT start, "end", seconds, game, console, is_open FROM sessions ORDER BY start DESC').fetchall()
    finally:
        conn.close()

    sessions = [s for s in sessions
                if (first is None or datetime.fromtimestamp(s[0]).date() >= first)
                and datetime.fromtimestamp(s[0]).date() <= last]

    by_game = {}
    by_day = {}
    for day, game, console, seconds in daily:
        key = (game, console)
        by_game[key] = by_game.get(key, 0) + seconds
        by_day[day] = by_day.get(day, 0) + seconds
    top_games = sorted(((g, c, sec) for (g, c), sec in by_game.items()), key=lambda r: -r[2])

    total = sum(by_day.values())
    headline = None
    if top_games:
        game, _, seconds = top_games[0]
        headline = f"You played {format_duration(seconds)} of {game} {PERIOD_PHRASES[period]}."

    return {
        "total": total,
        "session_count": len(sessions),
        # From the sessions themselves: `total` is clipped to the period, so a session that
        # started before it would count in the total but not in the session count
        "avg_session": sum(s[2] for s in sessions) / len(sessions) if sessions else 0,
        "active_days": len(by_day),
        "headline": headline,
        "top_games": top_games,
        "buckets": _buckets(period, first, last, by_day),
        "recent": sessions[:8],
    }


def _buckets(period, first, last, by_day):
    """Chart bars: one per day, or one per month for all time.

    Returns a list of (axis label, seconds, tooltip label).
    """
    if period != "All time":
        days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        return [(d.strftime("%a")[0] if period == "7 days" else str(d.day),
                 by_day.get(d.isoformat(), 0),
                 d.strftime("%a %d %b"))
                for d in days]

    by_month = {}
    for day, seconds in by_day.items():
        by_month[day[:7]] = by_month.get(day[:7], 0) + seconds
    if not by_month:
        return []
    year, month = map(int, min(by_month).split("-"))
    buckets = []
    while (year, month) <= (last.year, last.month):
        d = date(year, month, 1)
        buckets.append((d.strftime("%b"), by_month.get(f"{year:04}-{month:02}", 0), d.strftime("%b %Y")))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return buckets[-24:]


# ------------------------------------------------------------------- CSV export

EXPORT_SLUGS = {"7 days": "last-7-days", "30 days": "last-30-days",
                "This month": "this-month", "All time": "all-time"}
SESSION_COLUMNS = ["Start", "End", "Hours", "Seconds", "Game", "Console", "Ended by", "In progress"]
DAILY_COLUMNS = ["Day", "Game", "Console", "Hours", "Seconds"]
# Why a session ended, as written in the sessions table, in words
END_REASONS = {"switch": "Switched game", "clear": "Status cleared", "disconnect": "Discord disconnected",
               "exit": "App closed", "idle": "Idle", "gap": "PC asleep or app frozen",
               "unclean_exit": "App stopped unexpectedly", "open": "", "stop": "Stopped"}


def export_paths(out_dir, period, today=None):
    """The (sessions, daily) CSV files export_csv writes for a period."""
    stem = f"playtime-{EXPORT_SLUGS.get(period, 'export')}-{(today or date.today()).isoformat()}"
    return (os.path.join(out_dir, f"{stem}-sessions.csv"),
            os.path.join(out_dir, f"{stem}-daily.csv"))


def export_rows(period, db_path=None, today=None):
    """(session rows, daily rows) for a period, as dicts with readable columns.

    Uses the same periods as the Stats tab: sessions that started in it, and
    daily totals of the days in it. Times are local, oldest first.
    """
    today = today or date.today()
    first, last = period_range(period, today)
    conn = session_log.connect(db_path)
    try:
        if conn.execute("SELECT COUNT(*) FROM sqlite_master "
                        "WHERE name IN ('sessions', 'daily_playtime')").fetchone()[0] != 2:
            return [], []
        sessions = conn.execute('SELECT start, "end", seconds, game, console, end_reason, is_open '
                                'FROM sessions ORDER BY start').fetchall()
        daily = conn.execute("SELECT day, game, console, seconds FROM daily_playtime "
                             "WHERE day >= ? AND day <= ? ORDER BY day, game, console",
                             ((first or date.min).isoformat(), last.isoformat())).fetchall()
    finally:
        conn.close()

    def local(ts):
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")

    session_rows = []
    for start, end, seconds, game, console, reason, is_open in sessions:
        day = datetime.fromtimestamp(start).date()
        if (first is None or day >= first) and day <= last:
            session_rows.append({
                "Start": local(start), "End": local(end), "Hours": round(seconds / 3600, 2),
                "Seconds": seconds, "Game": game, "Console": console or "",
                "Ended by": END_REASONS.get(reason, reason or ""), "In progress": "yes" if is_open else "",
            })
    daily_rows = [{"Day": day, "Game": game, "Console": console or "",
                   "Hours": round(seconds / 3600, 2), "Seconds": seconds}
                  for day, game, console, seconds in daily]
    return session_rows, daily_rows


def export_csv(out_dir, period, db_path=None, today=None):
    """Write the period's sessions and daily totals as two CSV files; returns their paths.

    Files are UTF-8 with Excel's marker, so game names with accents open
    correctly in Excel. Existing files with the same names are replaced.
    """
    sessions, daily = export_rows(period, db_path, today)
    paths = export_paths(out_dir, period, today)
    os.makedirs(out_dir, exist_ok=True)
    for path, columns, rows in zip(paths, (SESSION_COLUMNS, DAILY_COLUMNS), (sessions, daily)):
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
            os.replace(tmp, path)  # PermissionError if the old file is open in Excel
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return paths

"""
Stats queries over the derived tables built by pipeline.py.
"""
import csv
import os
from datetime import date, datetime, timedelta

from . import media, session_log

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


# ------------------------------------------------------------ streaks and year in review

STREAK_MIN_SECONDS = 60  # a day counts towards a streak with at least this much playtime
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")


def _tables(conn):
    return conn.execute("SELECT COUNT(*) FROM sqlite_master "
                        "WHERE name IN ('sessions', 'daily_playtime')").fetchone()[0] == 2


def _daily_rows(db_path):
    """Every (day as date, game, console, seconds) row of daily_playtime."""
    conn = session_log.connect(db_path)
    try:
        if not _tables(conn):
            return [], []
        daily = conn.execute("SELECT day, game, console, seconds FROM daily_playtime").fetchall()
        sessions = conn.execute('SELECT start, seconds, game, console FROM sessions').fetchall()
    finally:
        conn.close()
    return [(date.fromisoformat(d), g, c, s) for d, g, c, s in daily], sessions


def runs(days):
    """Runs of consecutive dates in `days`, as (first, last), oldest first."""
    result = []
    for day in sorted(set(days)):
        if result and day - result[-1][1] == timedelta(days=1):
            result[-1] = (result[-1][0], day)
        else:
            result.append((day, day))
    return result


def streaks(days, today):
    """Your play streaks from the dates you played.

    {'current': days, 'current_start': date or None, 'current_end': date or None,
     'longest': days, 'longest_start': date or None, 'longest_end': date or None}.
    A streak that reached yesterday is still current: today isn't over yet.
    """
    all_runs = runs(d for d in days if d <= today)
    current, current_start, current_end = 0, None, None
    if all_runs and all_runs[-1][1] >= today - timedelta(days=1):
        current_start, current_end = all_runs[-1]
        current = (current_end - current_start).days + 1
    longest = max(all_runs, key=lambda r: ((r[1] - r[0]).days, r[1]), default=None)
    return {'current': current, 'current_start': current_start, 'current_end': current_end,
            'longest': (longest[1] - longest[0]).days + 1 if longest else 0,
            'longest_start': longest[0] if longest else None,
            'longest_end': longest[1] if longest else None}


def played_days(daily, year=None):
    """Dates with at least STREAK_MIN_SECONDS of playtime, optionally only in one year."""
    totals = {}
    for day, _game, _console, seconds in daily:
        if year is None or day.year == year:
            totals[day] = totals.get(day, 0) + seconds
    return {day for day, seconds in totals.items() if seconds >= STREAK_MIN_SECONDS}


def streak_summary(db_path=None, today=None):
    daily, _ = _daily_rows(db_path)
    return streaks(played_days(daily), today or date.today())


def review_years(db_path=None, today=None):
    """Years with any playtime, newest first; this year first even before you've played in it."""
    daily, _ = _daily_rows(db_path)
    years = {day.year for day, *_ in daily}
    years.add((today or date.today()).year)
    return sorted(years, reverse=True)


def year_review(year, db_path=None, today=None):
    """Everything the Year in review window shows for one year, as plain Python data.

    Totals, days, months, weekdays, streaks and the longest session count all
    you logged, as the Stats tab does. Top games, new games and the top console
    are only about games; anime, reading and work have a part each.
    """
    today = today or date.today()
    daily, sessions = _daily_rows(db_path)
    rows = [r for r in daily if r[0].year == year]
    year_sessions = [s for s in sessions if datetime.fromtimestamp(s[0]).year == year]

    by_day, by_month, by_weekday = {}, [0] * 12, [0] * 7
    games, consoles = {}, {}
    others = {media.ANIME: {}, media.READING: {}, media.WORK: {}}  # kind -> {title: seconds}
    for day, game, console, seconds in rows:
        by_day[day] = by_day.get(day, 0) + seconds
        by_month[day.month - 1] += seconds
        by_weekday[day.weekday()] += seconds
        kind = media.kind_of(console)
        if kind in others:
            others[kind][game] = others[kind].get(game, 0) + seconds
        else:
            games[(game, console)] = games.get((game, console), 0) + seconds
            if console:
                consoles[console] = consoles.get(console, 0) + seconds

    first_played = {}
    for day, game, console, seconds in daily:
        if media.is_game(console) and seconds > 0 and (game not in first_played or day < first_played[game]):
            first_played[game] = day
    new_games = sorted(g for g, day in first_played.items() if day.year == year)

    days_so_far = ((today - date(year, 1, 1)).days + 1 if year == today.year
                   else (date(year + 1, 1, 1) - date(year, 1, 1)).days)
    longest = max(year_sessions, key=lambda s: s[1], default=None)
    total = sum(by_day.values())
    best_month = max(range(12), key=lambda m: by_month[m]) if total else None
    best_weekday = max(range(7), key=lambda d: by_weekday[d]) if total else None
    biggest_day = max(by_day.items(), key=lambda item: item[1], default=None)
    return {
        'year': year,
        'total': total,
        'sessions': len(year_sessions),
        'days_played': len(played_days(rows)),
        'days_in_year': max(0, days_so_far),
        'months': by_month,
        'busiest_month': (MONTHS[best_month], by_month[best_month]) if best_month is not None else None,
        'weekday': (WEEKDAYS[best_weekday], by_weekday[best_weekday]) if best_weekday is not None else None,
        'biggest_day': biggest_day,
        'longest_session': ({'game': longest[2], 'console': longest[3], 'seconds': longest[1],
                             'day': datetime.fromtimestamp(longest[0]).date()} if longest else None),
        'streak': streaks(played_days(rows), date(year, 12, 31)),
        'top_games': sorted(((g, c, s) for (g, c), s in games.items()), key=lambda r: -r[2]),
        'games_count': len({g for g, _ in games}),
        'new_games': new_games,
        'top_console': max(consoles.items(), key=lambda item: item[1], default=None),
        **{kind: {'total': sum(titles.values()), 'titles': len(titles),
                  'top': sorted(titles.items(), key=lambda item: -item[1])}
           for kind, titles in others.items()},
    }


def review_text(review):
    """The year as a few lines of text to paste into a chat."""
    year = review['year']
    if not review['total']:
        return f"My {year}: nothing played yet."
    lines = [f"My {year} in games",
             f"⏱ {format_duration(review['total'])} over {review['days_played']} days and "
             f"{review['sessions']} sessions"]
    if review['top_games']:
        top = " · ".join(f"{n}. {g} {format_duration(s)}" for n, (g, _c, s) in enumerate(review['top_games'][:3], 1))
        lines.append(f"🏆 {top}")
    extras = []
    if review['games_count']:
        extras.append(f"🎮 {review['games_count']} games, {len(review['new_games'])} new")
    if review['top_console']:
        extras.append(f"most on {review['top_console'][0]}")
    if extras:
        lines.append(", ".join(extras))
    if review['busiest_month']:
        lines.append(f"📅 Busiest month {review['busiest_month'][0]}, favourite day {review['weekday'][0]}")
    if review['streak']['longest'] > 1:
        lines.append(f"🔥 Longest streak {review['streak']['longest']} days")
    if review['longest_session']:
        session = review['longest_session']
        lines.append(f"⌛ Longest session {format_duration(session['seconds'])} of {session['game']}")
    if review['anime']['titles']:
        anime = review['anime']
        lines.append(f"📺 {format_duration(anime['total'])} of anime across {anime['titles']} "
                     f"title{'s' if anime['titles'] != 1 else ''}, most of all {anime['top'][0][0]}")
    for kind, icon, text in ((media.READING, "📖", "of reading"), (media.WORK, "💼", "of work")):
        if review[kind]['titles']:
            lines.append(f"{icon} {format_duration(review[kind]['total'])} {text}, "
                         f"most of all {review[kind]['top'][0][0]}")
    return "\n".join(lines)


def game_seconds(game, console=None, db_path=None):
    """All the time logged for one game (on one console, or with none), from the derived tables."""
    conn = session_log.connect(db_path)
    try:
        if not _tables(conn):
            return 0
        if console:
            row = conn.execute("SELECT SUM(seconds) FROM daily_playtime WHERE game = ? AND console = ?",
                               (game, console)).fetchone()
        else:
            row = conn.execute("SELECT SUM(seconds) FROM daily_playtime "
                               "WHERE game = ? AND (console IS NULL OR console = '')", (game,)).fetchone()
    finally:
        conn.close()
    return row[0] or 0

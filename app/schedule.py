"""Scheduled statuses: at a time of day, on some days, set a favourite or clear the status.

An entry is {'time': 'HH:MM', 'days': one of DAYS, 'action': a favourite's name or CLEAR}.
Times are local. The app checks every few seconds; when an entry's time has passed since the
last check it's due, and when several are (e.g. after the PC slept) the latest one wins.
"""
import json
import os
import re
from datetime import datetime, timedelta

from .app_state import _save_json, default_data_dir

CLEAR = "Clear status"
WEEKDAY_NAMES = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")
DAYS = ("Every day", "Weekdays", "Weekends") + WEEKDAY_NAMES
LIMIT = 50
TIME_PATTERN = re.compile(r"^(\d{1,2})(?:[:.](\d{2}))?$")


def parse_time(text):
    """(hour, minute) from "9", "9:30", "09:30" or "21.30"; None if it isn't a time of day."""
    match = TIME_PATTERN.match(str(text or "").strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def format_time(text):
    """A time parse_time accepts, as HH:MM: "9" and "9.05" become "09:00" and "09:05"."""
    hour, minute = parse_time(text)
    return f"{hour:02d}:{minute:02d}"


def time_problem(text):
    if parse_time(text) is None:
        return "Enter a time of day in 24-hour form, e.g. 9:00 or 21:30."
    return None


def runs_on(days, weekday):
    """Whether an entry for `days` runs on weekday (0 = Monday)."""
    if days == "Every day":
        return True
    if days == "Weekdays":
        return weekday < 5
    if days == "Weekends":
        return weekday >= 5
    return days in WEEKDAY_NAMES and WEEKDAY_NAMES.index(days) == weekday


def last_run(entry, now):
    """The latest time at or before now that the entry was due (within the past week), or None."""
    when = parse_time(entry.get('time'))
    if when is None:
        return None
    for back in range(8):
        day = now - timedelta(days=back)
        moment = day.replace(hour=when[0], minute=when[1], second=0, microsecond=0)
        if moment <= now and runs_on(entry.get('days'), moment.weekday()):
            return moment
    return None


def due(entries, since, now):
    """The entry that came due after `since` and up to `now` (the latest if several), or None."""
    best, best_time = None, None
    for entry in entries:
        moment = last_run(entry, now)
        if moment is not None and moment > since and (best_time is None or moment >= best_time):
            best, best_time = entry, moment
    return best


def describe(entry):
    """E.g. "Weekdays 09:00: Working"."""
    return f"{entry['days']} {entry['time']}: {entry['action']}"


def sort_key(entry):
    return parse_time(entry['time']), DAYS.index(entry['days']) if entry['days'] in DAYS else 0


def schedule_path():
    return os.path.join(default_data_dir(), "schedule.json")


def valid(entry):
    return (isinstance(entry, dict) and parse_time(entry.get('time')) is not None
            and entry.get('days') in DAYS and str(entry.get('action') or '').strip())


def load(path=None):
    """Saved entries, sorted by time; [] if there isn't a readable file."""
    try:
        with open(path or schedule_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    entries = [{'time': format_time(e['time']), 'days': e['days'], 'action': e['action'].strip()}
               for e in data if valid(e)]
    return sorted(entries, key=sort_key)[:LIMIT]


def save(entries, path=None):
    _save_json(list(entries), path or schedule_path())

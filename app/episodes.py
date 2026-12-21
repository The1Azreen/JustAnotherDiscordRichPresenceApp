"""
Episode tracking for anime: which episode you're on, shown as the state line
("Episode 7 of 26"), and remembered for each title between runs.
"""
import json
import os
import re
import time

from .session_log import default_data_dir

AUTO_STATE = re.compile(r"^Episode \d+(?: of \d+)?$")
PROGRESS_LIMIT = 1000  # titles remembered; the least recently watched go first


def parse_count(text):
    """A positive whole number from a box, or None."""
    text = str(text or "").strip()
    return int(text) if text.isdigit() and int(text) > 0 else None


def format_state(episode, total=None):
    """ "Episode 7 of 26", "Episode 7", or "" without an episode."""
    if not episode:
        return ""
    return f"Episode {episode} of {total}" if total else f"Episode {episode}"


def is_auto_state(text):
    """True for a state line written by format_state (so it can be replaced)."""
    return bool(AUTO_STATE.match(str(text or "").strip()))


def next_episode(episode, total=None):
    """The episode after this one, or None after the last (when the total is known)."""
    following = (episode or 0) + 1
    return None if total and following > total else following


def progress_path():
    return os.path.join(default_data_dir(), "anime_progress.json")


class Progress:
    """Episode and total for each (sheet, title), saved as JSON in the user data folder."""

    def __init__(self, path=None):
        self.path = path or progress_path()
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.data = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def key(console, title):
        return f"{str(console or '').strip()}|{str(title or '').strip()}"

    def get(self, console, title):
        """(episode, total) for a title, either None when unknown; None if never tracked."""
        entry = self.data.get(self.key(console, title))
        if not isinstance(entry, dict):
            return None
        return parse_count(entry.get("episode")), parse_count(entry.get("total"))

    def set(self, console, title, episode, total):
        """Remember a title's place (forgetting it when both are empty) and save."""
        if not str(title or "").strip():
            return
        key = self.key(console, title)
        if episode is None and total is None:
            if self.data.pop(key, None) is None:
                return
        else:
            self.data[key] = {"episode": episode, "total": total, "updated": int(time.time())}
            if len(self.data) > PROGRESS_LIMIT:
                oldest = sorted(self.data, key=lambda k: self.data[k].get("updated", 0)
                                if isinstance(self.data[k], dict) else 0)
                for stale in oldest[:len(self.data) - PROGRESS_LIMIT]:
                    del self.data[stale]
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"Could not save your episode progress: {e}")

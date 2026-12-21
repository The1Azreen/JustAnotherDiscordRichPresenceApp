"""
Detect which PC game is running, from the process list.

Games are matched by executable, using Discord's public list of detectable
games (the same list Discord uses to show "Playing ..." on its own) plus any
'Process' column in the user's game database. Console games running in an
emulator are found by emulator_detect instead.
"""
import json
import os
import time
import urllib.request

from .session_log import default_data_dir

DETECTABLE_URL = "https://discord.com/api/v9/applications/detectable"
CACHE_MAX_AGE = 7 * 24 * 3600  # refresh Discord's list weekly
ICON_URL = "https://cdn.discordapp.com/app-icons/{id}/{icon}.png?size=512"
PC_CONSOLE = "PC"

try:
    import psutil
except ImportError:  # detection is optional; the rest of the app works without it
    psutil = None


def cache_path():
    return os.path.join(default_data_dir(), "detectable_games.json")


def slim_detectable(apps):
    """Keep only what matching needs from Discord's (13 MB) list: Windows game executables."""
    games = []
    for app in apps:
        exes = sorted({e["name"].lower().replace("\\", "/") for e in app.get("executables") or []
                       if e.get("os") == "win32" and not e.get("is_launcher")
                       and e.get("name") and not e["name"].startswith(">")})
        if exes and app.get("name"):
            games.append({"id": app.get("id"), "name": app["name"], "icon": app.get("icon_hash"),
                          "exes": exes})
    return games


def download_detectable(path=None, timeout=30):
    """Fetch Discord's list, keep the Windows games, and cache them. Returns the games."""
    request = urllib.request.Request(DETECTABLE_URL, headers={"User-Agent": "JustAnotherDRP"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        games = slim_detectable(json.load(response))
    path = path or cache_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"fetched": time.time(), "games": games}, f, separators=(",", ":"))
    os.replace(tmp, path)
    return games


def load_cached(path=None):
    """(games, fetched time) from the cache, or ([], 0) if there isn't a readable one."""
    try:
        with open(path or cache_path(), encoding="utf-8") as f:
            data = json.load(f)
        return list(data["games"]), float(data.get("fetched", 0))
    except (OSError, ValueError, KeyError, TypeError):
        return [], 0.0


def load_detectable(path=None, refresh=True):
    """Cached games, downloading the list when it's missing or a week old.

    Falls back to a stale cache when Discord can't be reached. Call it off
    the UI thread: the first download takes a few seconds.
    """
    games, fetched = load_cached(path)
    if refresh and (not games or time.time() - fetched > CACHE_MAX_AGE):
        try:
            games = download_detectable(path)
        except Exception as e:
            print(f"Could not download Discord's game list: {e}")
    return games


def custom_exe_names(exe):
    """Executable names to match for one Process entry from the user's database.

    "hades" also matches hades.exe, since Windows process names always have
    the extension; the name as written is kept too, in case the game's file
    really has no .exe (or another extension). Quotes, as Windows' "Copy as
    path" adds them, are removed.
    """
    exe = str(exe).strip().strip('"\'').strip().lower().replace("\\", "/")
    if not exe:
        return []
    return [exe] if exe.endswith(".exe") else [exe, exe + ".exe"]


class GameMatcher:
    """Finds a known game among running processes."""

    def __init__(self, detectable=(), custom=()):
        """
        Args:
            detectable: games from load_detectable()
            custom: (executable, game title, console) from the user's database;
                these win over Discord's list
        """
        # Executable file name -> [(path suffix, game)], so a process is checked
        # only against games with the same file name
        self.by_name = {}
        for exe, title, console in custom:
            game = {"name": title, "console": console or PC_CONSOLE, "custom": True}
            for name in reversed(custom_exe_names(exe)):  # reversed: each goes first in its list
                self._add(name, game, first=True)
        for game in detectable:
            game = {**game, "console": PC_CONSOLE, "custom": False}
            for exe in game.get("exes", ()):
                self._add(exe, game)

    def _add(self, exe, game, first=False):
        entries = self.by_name.setdefault(exe.rsplit("/", 1)[-1], [])
        entry = (exe, game)
        if first:
            entries.insert(0, entry)
        else:
            entries.append(entry)

    def __len__(self):
        return len(self.by_name)

    def match(self, name, exe_path=None):
        """The game for one process (by file name and, if known, full path), or None."""
        entries = self.by_name.get((name or "").lower())
        if not entries:
            return None
        path = (exe_path or "").lower().replace("\\", "/")
        for suffix, game in entries:
            if "/" not in suffix:
                return game
            # "game/eldenring.exe" must match the end of the path, not just the file name
            if path and (path == suffix or path.endswith("/" + suffix)):
                return game
        return None

    def running_games(self, processes, skip_listed=None):
        """Games found in [(name, exe path)], custom ones first, without duplicates.

        skip_listed(name) -> True leaves that process out of matches from Discord's
        list (custom Process entries still match it): emulators are on Discord's
        list as themselves, and the game inside one is found from its window instead.
        """
        found = {}
        for name, exe in processes:
            game = self.match(name, exe)
            if game and not game["custom"] and skip_listed and skip_listed(name):
                continue
            if game and game["name"] not in found:
                found[game["name"]] = game
        return sorted(found.values(), key=lambda g: not g["custom"])


def running_processes():
    """[(file name, full path or None)] of running processes; empty without psutil."""
    if psutil is None:
        return []
    processes = []
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            info = proc.info
        except (psutil.Error, OSError):
            continue
        if info.get("name"):
            processes.append((info["name"], info.get("exe")))
    return processes


def icon_url(game):
    """Discord's icon for a game from its list, or None."""
    if game.get("id") and game.get("icon"):
        return ICON_URL.format(id=game["id"], icon=game["icon"])
    return None

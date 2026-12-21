"""
Session logging: records play sessions as raw events in a local SQLite file.

The database lives in the user's app-data folder (never inside the repo), so
play history is not committed or shared by accident. Events are append-only;
`pipeline.py` turns them into sessions and daily rollups.
"""
import os
import sqlite3
import sys
import time
import uuid

APP_DIR_NAME = "JustAnotherDiscordRichPresenceApp"
HEARTBEAT_SECONDS = 60


def default_data_dir():
    """Per-user data folder: %APPDATA% on Windows, XDG data dir elsewhere.

    Set JADRPA_DATA_DIR to override (handy for demos and tests).
    """
    override = os.environ.get("JADRPA_DATA_DIR")
    if override:
        return override
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, APP_DIR_NAME)


def default_db_path():
    return os.path.join(default_data_dir(), "sessions.db")


def connect(db_path=None):
    """Open the database, creating the folder and raw events table if needed."""
    db_path = db_path or default_db_path()
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            ts      INTEGER NOT NULL,   -- unix seconds (UTC)
            kind    TEXT    NOT NULL,   -- start | stop | heartbeat | alive (compacted heartbeats)
            game    TEXT,
            console TEXT,
            reason  TEXT,               -- why a session stopped
            run_id  TEXT    NOT NULL    -- one per app launch
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)")
    return conn


def seconds_since_last_input():
    """Seconds since the last keyboard/mouse input (Windows only, else 0)."""
    if sys.platform != "win32":
        return 0
    try:
        import ctypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0
        millis = (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
        return millis // 1000
    except (AttributeError, OSError):  # API unavailable: treat the user as active
        return 0


class Gamepads:
    """Notices Xbox-style controller input, which GetLastInputInfo doesn't count.

    XInput bumps a controller's packet number whenever its state changes, so a
    different number since the last poll means it was used in between. Polled
    once a minute, that's accurate enough for an idle timeout in minutes.
    """

    MAX_CONTROLLERS = 4

    def __init__(self, xinput=None):
        self.xinput = xinput if xinput is not None else self._load_xinput()
        self.packets = None      # packet number per controller slot at the last poll
        self.last_active = None  # time controller input was last seen

    @staticmethod
    def _load_xinput():
        if sys.platform != "win32":
            return None
        import ctypes
        for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                return ctypes.windll.LoadLibrary(name).XInputGetState
            except (AttributeError, OSError):
                continue
        return None

    def _poll(self):
        """Packet number per connected controller slot, or None without XInput."""
        if self.xinput is None:
            return None
        import ctypes

        class XINPUT_STATE(ctypes.Structure):
            _fields_ = [("dwPacketNumber", ctypes.c_uint32), ("gamepad", ctypes.c_byte * 12)]

        packets = {}
        for slot in range(self.MAX_CONTROLLERS):
            state = XINPUT_STATE()
            try:
                if self.xinput(slot, ctypes.byref(state)) == 0:  # ERROR_SUCCESS: connected
                    packets[slot] = state.dwPacketNumber
            except OSError:
                return None
        return packets

    def seconds_since_input(self, now=None):
        """Seconds since a controller was last used, or None if none has been seen."""
        now = time.time() if now is None else now
        packets = self._poll()
        if packets is None:
            return None
        if self.packets is not None and any(
                slot not in self.packets or self.packets[slot] != number
                for slot, number in packets.items()):
            self.last_active = now
        self.packets = packets
        return None if self.last_active is None else max(0, int(now - self.last_active))


_gamepads = None


def seconds_since_any_input():
    """Seconds since the last keyboard, mouse or controller input."""
    global _gamepads
    if _gamepads is None:
        _gamepads = Gamepads()
    idle = seconds_since_last_input()
    pad_idle = _gamepads.seconds_since_input()
    return idle if pad_idle is None else min(idle, pad_idle)


class SessionLogger:
    """Tracks the game currently shown on Discord and logs session boundaries.

    A session starts when presence is set for a game, and ends when the game
    changes, presence is cleared, Discord disconnects, the app closes, or the
    PC has been idle longer than `idle_minutes` (0 disables idle detection).
    An idle-ended session resumes automatically when input returns.

    Idle is only checked for sessions where `pauses_when_idle(console)` is
    true: a game played on a console leaves the PC idle while you play.
    """

    def __init__(self, db_path=None, idle_minutes=15, pauses_when_idle=None,
                 idle_seconds_source=None):
        self.db_path = db_path or default_db_path()
        self.idle_seconds = max(0, int(idle_minutes)) * 60
        self.pauses_when_idle = pauses_when_idle or (lambda console: True)
        self.idle_seconds_source = idle_seconds_source or seconds_since_any_input
        self.run_id = uuid.uuid4().hex
        self.game = None
        self.console = None
        self.paused_for_idle = False
        self.enabled = True
        try:
            connect(self.db_path).close()
        except Exception as e:
            print(f"Session logging disabled: {e}")
            self.enabled = False

    def _write(self, kind, ts=None, reason=None):
        if not self.enabled:
            return
        try:
            conn = connect(self.db_path)
            try:
                with conn:  # commits; closing is separate
                    conn.execute(
                        "INSERT INTO events (ts, kind, game, console, reason, run_id) VALUES (?, ?, ?, ?, ?, ?)",
                        (int(ts or time.time()), kind, self.game, self.console, reason, self.run_id))
            finally:
                conn.close()
        except Exception as e:
            print(f"Failed to log session event: {e}")

    @property
    def active(self):
        return self.game is not None and not self.paused_for_idle

    def start(self, game, console=None):
        """Begin a session, ending the previous one if the game changed."""
        game = (game or "").strip()
        if not game:
            return
        if self.active and game == self.game and console == self.console:
            return  # same game, e.g. only the state text changed
        if self.active:
            self._write("stop", reason="switch")
        self.game, self.console = game, console
        self.paused_for_idle = False
        self._write("start")

    def stop(self, reason):
        """End the current session, if any."""
        if self.active:
            self._write("stop", reason=reason)
        self.game = self.console = None
        self.paused_for_idle = False

    def heartbeat(self):
        """Call about once a minute: records liveness and handles idle."""
        if self.game is None:
            return
        checks_idle = self.idle_seconds and self.pauses_when_idle(self.console)
        idle = self.idle_seconds_source() if checks_idle else 0
        if checks_idle and idle >= self.idle_seconds:
            if not self.paused_for_idle:
                # Back-date the stop to when input actually stopped
                self._write("stop", ts=time.time() - idle, reason="idle")
                self.paused_for_idle = True
        elif self.paused_for_idle:
            self.paused_for_idle = False
            self._write("start", reason="resume")
        else:
            self._write("heartbeat")

"""Away (AFK) status: what Discord shows after you step away from the PC.

Idle means no keyboard, mouse or controller input (see session_log.seconds_since_any_input).
Games played on a console, anime and reading never go away: the PC sits untouched
meanwhile. Work does.
"""
import time

MODE_AWAY, MODE_CLEAR = "Show Away", "Clear the status"
MODES = (MODE_AWAY, MODE_CLEAR)
DEFAULT_MINUTES = 10
DEFAULT_TEXT = "Away from keyboard"
MAX_MINUTES = 24 * 60
MAX_TEXT = 128  # Discord's limit for the state line


def minutes_problem(value):
    """Why value isn't a usable number of minutes, or None."""
    value = str(value or "").strip()
    if not value.isdigit():
        return "Enter a whole number of minutes, e.g. 10."
    if not 1 <= int(value) <= MAX_MINUTES:
        return f"Enter between 1 and {MAX_MINUTES} minutes."
    return None


def away_kwargs(kwargs, text):
    """The status as sent (DiscordRPC.update_presence arguments) with the state line saying you're away.

    The game, details and images stay, so friends still see what you were playing.
    """
    away = dict(kwargs)
    away.update(state=(text or DEFAULT_TEXT)[:MAX_TEXT], state_url=None, party_size=None)
    return away


class AwayWatch:
    """Says when you've gone away and when you're back, from how long the PC has been idle."""

    def __init__(self, minutes=DEFAULT_MINUTES, idle_seconds=None):
        self.minutes = minutes
        self.idle_seconds = idle_seconds  # function returning seconds since the last input
        self.since = None                 # Unix time input stopped, while away

    @property
    def away(self):
        return self.since is not None

    def check(self, eligible, now=None):
        """'away' when you've just gone idle long enough, 'back' when input returns, else None.

        Only an eligible status (one that's set, for a game played on this PC) goes away.
        """
        now = time.time() if now is None else now
        if not self.away and not eligible:
            return None
        idle = self.idle_seconds()
        if not self.away:
            if idle < self.minutes * 60:
                return None
            self.since = int(now - idle)
            return 'away'
        if idle < self.minutes * 60:
            self.since = None
            return 'back'
        return None

    def reset(self):
        """Forget being away, e.g. after a status was sent or cleared some other way."""
        self.since = None

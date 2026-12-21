"""Your total playtime for a game, shown on its Discord status ("42h played").

Only whole hours are shown, so the status changes at most once an hour, and
nothing is shown before the first hour.
"""

PLACES = ("State line", "Large image hover", "Small image hover")
FIELDS = {"State line": "state", "Large image hover": "large_text", "Small image hover": "small_text"}
MIN_SECONDS = 3600
MAX_TEXT = 128  # Discord's limit for these fields
SEPARATOR = " · "


def label(seconds, anime=False):
    """E.g. "42h played" ("watched" for anime), or None under an hour."""
    if not seconds or seconds < MIN_SECONDS:
        return None
    return f"{int(seconds // 3600):,}h {'watched' if anime else 'played'}"


def decorate(kwargs, text, place):
    """The status (DiscordRPC.update_presence arguments) with text added to the chosen field.

    Added after what's there ("Chapter 3 · 42h played"), shortening that if both
    wouldn't fit. The small image's hover text needs a small image, so without
    one it goes on the large image's instead.
    """
    if not text:
        return kwargs
    field = FIELDS.get(place, "state")
    if field == "small_text" and not kwargs.get('small_image'):
        field = "large_text"
    out = dict(kwargs)
    existing = (out.get(field) or "").strip()
    if not existing:
        out[field] = text
    else:
        room = MAX_TEXT - len(SEPARATOR) - len(text)
        if len(existing) > room:
            existing = existing[:max(0, room - 1)].rstrip() + "…"
        out[field] = existing + SEPARATOR + text
    return out

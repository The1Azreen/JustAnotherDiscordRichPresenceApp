"""
Update checker: asks GitHub for the repo's latest Release and compares its tag
(e.g. v1.2.0) with the running VERSION. Nothing is downloaded or installed;
the app offers the Release page instead.

Only an anonymous request for the Release is sent. GitHub allows 60 of those
an hour per address, far more than one check at startup and once a day.
"""
import json
import re
import urllib.error
import urllib.request

from . import VERSION

REPO = "The1Azreen/JustAnotherDiscordRichPresenceApp"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
USER_AGENT = f"JustAnotherDRP/{VERSION}"
VERSION_PATTERN = re.compile(r"^v?(\d+(?:\.\d+){0,3})$", re.I)
NOTES_LIMIT = 600  # characters of release notes shown when asking whether to download


class CheckFailed(Exception):
    """GitHub couldn't be asked (offline, rate limited...): try again later."""


def parse_version(text):
    """(1, 2, 0) from "v1.2" or "1.2.0"; None for anything else (e.g. "nightly", "2.0-beta")."""
    match = VERSION_PATTERN.match(str(text or "").strip())
    if not match:
        return None
    parts = [int(p) for p in match.group(1).split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def is_newer(latest, current=VERSION):
    """Whether version text `latest` is later than `current`. Unreadable versions never are."""
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def _fetch_json(url, timeout=15):
    """The JSON at url, None for 404 (no release yet); CheckFailed if GitHub can't be asked."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        if e.code in (403, 429):
            raise CheckFailed("GitHub is limiting requests; try again later") from e
        raise CheckFailed(f"HTTP {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise CheckFailed(str(getattr(e, "reason", e)) or type(e).__name__) from e


def latest_release(fetch=_fetch_json):
    """{'version', 'name', 'url', 'download', 'notes'} for the latest release, or None if there's none.

    'download' is the release's .exe, if one is attached, else None.
    """
    data = fetch(LATEST_RELEASE_API)
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "").strip()
    if parse_version(tag) is None:
        return None
    exe = next((a.get("browser_download_url") for a in data.get("assets") or []
                if isinstance(a, dict) and str(a.get("name", "")).lower().endswith(".exe")), None)
    notes = str(data.get("body") or "").strip()
    if len(notes) > NOTES_LIMIT:
        notes = notes[:NOTES_LIMIT].rsplit(" ", 1)[0] + "..."
    return {'version': tag.lstrip("vV"), 'name': str(data.get("name") or tag).strip(),
            'url': data.get("html_url") or RELEASES_PAGE, 'download': exe, 'notes': notes}


def check(fetch=_fetch_json, current=VERSION):
    """The latest release if it's newer than the running version, else None."""
    release = latest_release(fetch)
    if release and is_newer(release['version'], current):
        return release
    return None

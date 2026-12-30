"""
Cover art for titles without a Large Image: games from English Wikipedia
(the cover in the article's infobox, the source of most images in the
database) and books the same way, anime from AniList (which also knows the episode count).

Only the title (and, on Wikipedia, whether it's a video game or a book) is sent. Results,
including "nothing found", are cached in the user data folder, so each title
is looked up once; a failed request (offline, rate limited) isn't cached.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .emulator_detect import normalize
from .session_log import default_data_dir

USER_AGENT = "JustAnotherDRP/1.0"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
ANILIST_API = "https://graphql.anilist.co"
MISS_DAYS = 30  # look again for a title that had no cover after this long
CACHE_LIMIT = 5000

ANILIST_QUERY = """query ($search: String) {
  Page(perPage: 8) {
    media(search: $search, type: ANIME) {
      title { romaji english native }
      synonyms format episodes siteUrl
      coverImage { extraLarge large }
    }
  }
}"""

INFOBOX_IMAGE = re.compile(r"\|\s*image\s*=\s*(?:\[\[)?\s*(?:File:|Image:)?\s*([^|\]\n<{}]+)", re.I)
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp")
FORMAT_HINTS = {"film": "MOVIE", "movie": "MOVIE", "ova": "OVA", "ona": "ONA", "special": "SPECIAL"}


class LookupFailed(Exception):
    """The service couldn't be asked (offline, rate limited...): try again later."""


def _http_json(url, data=None, timeout=15):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode("utf-8")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers),
                                    timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise LookupFailed("the service is busy; try again in a minute") from e
        raise LookupFailed(f"HTTP {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise LookupFailed(str(getattr(e, "reason", e)) or type(e).__name__) from e


def _plain(title):
    """Title words for comparing, without "(film)", "(2006 video game)" and the like."""
    return normalize(re.sub(r"\([^()]*\)", " ", str(title)))


def titles_match(wanted, found):
    """Same title, or one is the other plus a subtitle ("Alundra 2" for "Alundra 2: A New
    Legend Begins"), as long as the shorter one isn't a single word."""
    a, b = _plain(wanted), _plain(found)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return long_.startswith(short + " ") and len(short.split()) >= 2


class Finder:
    """Looks up covers. fetch(url, data=None) -> parsed JSON can be swapped for tests."""

    def __init__(self, fetch=_http_json):
        self.fetch = fetch

    # ---------------------------------------------------------------- games and books
    def wikipedia(self, title, infobox="video game"):
        """{'image', 'source', 'page'} for a game (or, with infobox="book", a book), or None."""
        query = _plain(title) or str(title)
        found = self._wiki(action="query", list="search", srlimit="5",
                           srsearch=f'{query} hastemplate:"Infobox {infobox}"')
        pages = [r["title"] for r in found.get("query", {}).get("search", [])]
        page = next((p for p in pages if titles_match(title, p)), None)
        if page is None:
            return None
        content = self._wiki(action="query", prop="revisions", rvprop="content", rvslots="main",
                             rvsection="0", titles=page, redirects="1")
        text = (((content.get("query", {}).get("pages") or [{}])[0].get("revisions") or [{}])[0]
                .get("slots", {}).get("main", {}).get("content", ""))
        match = INFOBOX_IMAGE.search(text)
        name = match.group(1).strip() if match else ""
        if not name.lower().endswith(IMAGE_EXTENSIONS):  # none, or an SVG logo Discord can't show
            return None
        info = self._wiki(action="query", titles="File:" + name, prop="imageinfo", iiprop="url")
        url = (((info.get("query", {}).get("pages") or [{}])[0].get("imageinfo") or [{}])[0]).get("url")
        if not url:
            return None
        return {"image": url.split("?")[0], "source": "Wikipedia",
                "page": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(page.replace(" ", "_"))}

    def _wiki(self, **params):
        params.update(format="json", formatversion="2")
        return self.fetch(WIKIPEDIA_API + "?" + urllib.parse.urlencode(params))

    # ---------------------------------------------------------------- anime
    def anilist(self, title):
        """{'image', 'source', 'page', 'episodes'} for an anime, or None."""
        search = re.sub(r"\s*\([^()]*\)", "", str(title)).strip() or str(title)
        result = self.fetch(ANILIST_API, {"query": ANILIST_QUERY, "variables": {"search": search}})
        media = (((result or {}).get("data") or {}).get("Page") or {}).get("media") or []
        hint = next((fmt for word, fmt in FORMAT_HINTS.items()
                     if re.search(r"\(([^()]*\b%s\b[^()]*)\)" % word, str(title), re.I)), None)
        matches = [m for m in media
                   if any(_plain(search) == _plain(name)
                          for name in [*(m.get("title") or {}).values(), *(m.get("synonyms") or [])] if name)]
        if hint:
            matches.sort(key=lambda m: m.get("format") != hint)  # "Cyborg 009 (film)": the film first
        for m in matches:
            cover = (m.get("coverImage") or {}).get("extraLarge") or (m.get("coverImage") or {}).get("large")
            if cover:
                return {"image": cover, "source": "AniList", "page": m.get("siteUrl"),
                        "episodes": m.get("episodes")}
        return None

    def find(self, title, anime=False, book=False):
        """The cover for a title, or None if there isn't one. Raises LookupFailed."""
        title = str(title or "").strip()
        if not title:
            return None
        if anime:
            return self.anilist(title)
        return self.wikipedia(title, "book" if book else "video game")


def cache_path():
    return os.path.join(default_data_dir(), "cover_art.json")


class Cache:
    """Lookups already done: {"sheet|title": {"found": {...} or None, "when": unix time}}."""

    def __init__(self, path=None):
        self.path = path or cache_path()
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
        """(True, result or None) when looked up recently enough, else (False, None)."""
        entry = self.data.get(self.key(console, title))
        if not isinstance(entry, dict):
            return False, None
        found = entry.get("found")
        if found is None and time.time() - entry.get("when", 0) > MISS_DAYS * 86400:
            return False, None
        return True, found

    def put(self, console, title, found):
        self.data[self.key(console, title)] = {"found": found, "when": int(time.time())}
        if len(self.data) > CACHE_LIMIT:
            oldest = sorted(self.data, key=lambda k: self.data[k].get("when", 0))
            for stale in oldest[:len(self.data) - CACHE_LIMIT]:
                del self.data[stale]
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"Could not save the cover art cache: {e}")

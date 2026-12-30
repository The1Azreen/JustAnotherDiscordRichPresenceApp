"""
What kind of thing a database sheet holds, from the first word of its name:
"Anime 1990s" is anime, "Work" is work, "Reading" is reading, and anything else
is a console.

Work and Reading need no sheet: there are always built-in activities to pick, and
any title you type gets sensible text. Sheets of your own add to them.
"""
GAMES, ANIME, WORK, READING = "games", "anime", "work", "reading"

BADGES = "https://raw.githubusercontent.com/The1Azreen/JustAnotherDiscordRichPresenceApp/main/assets/badges/"
SCENES = "https://raw.githubusercontent.com/The1Azreen/JustAnotherDiscordRichPresenceApp/main/assets/scenes/"

# The picture for a title without a cover of its own (drawn by tools/make_scenes.py)
WORK_SCENE, READING_SCENE = SCENES + "coding.png", SCENES + "reading.png"

# The sheet each of these kinds uses until your database has one of its own
DEFAULT_SHEETS = {WORK: "Work", READING: "Reading"}

# Built-in activities: {sheet: {title: details line}}
PRESETS = {
    "Work": {
        "Coding": "Writing code",
        "Designing": "Working on a design",
        "Email": "Catching up on email",
        "Meeting": "In a meeting",
        "Planning": "Planning what's next",
        "Research": "Looking things up",
        "Studying": "Studying",
        "Writing": "Writing",
    },
}

# What your total time on a title is called: "42h played"
VERBS = {GAMES: "played", ANIME: "watched", WORK: "worked", READING: "read"}


def kind_of(sheet):
    name = (sheet or "").strip().lower()
    if name.startswith("anime"):
        return ANIME
    first = name.split()[0] if name else ""  # whole words: "Workshop" isn't work
    return first if first in DEFAULT_SHEETS else GAMES


def is_game(sheet):
    return kind_of(sheet) == GAMES


def with_default_sheets(sheets):
    """The database's sheets, plus "Work" and "Reading" when it has none of that kind."""
    sheets = list(sheets)
    kinds = {kind_of(s) for s in sheets}
    return sheets + [name for kind, name in DEFAULT_SHEETS.items() if kind not in kinds]


def titles_with_presets(sheet, titles):
    """The sheet's own titles, then the built-in ones it doesn't already have."""
    titles = list(titles)
    return titles + [t for t in PRESETS.get(sheet, {}) if t not in titles]


def has_cover(image):
    """False for no image, or the picture that stands in until a cover is found."""
    return image.strip() not in ("", WORK_SCENE, READING_SCENE)


def starter_row(sheet, title):
    """Database-style fields for a Work or Reading title that isn't in the database, else None."""
    kind = kind_of(sheet)
    if not title or kind not in DEFAULT_SHEETS:
        return None
    row = {'Game Title': title}  # columns left out count as empty
    if kind == WORK:
        row.update({'Details': PRESETS.get(sheet, {}).get(title) or f"Working on {title}",
                    'Large Image': WORK_SCENE, 'Large Image Text': "Work",
                    'Small Image': BADGES + "work.png", 'Small Image Text': "Work"})
    else:
        row.update({'Details': f"Reading {title}", 'Large Image': READING_SCENE,
                    'Large Image Text': title if len(title) >= 2 else "",
                    'Small Image': BADGES + "reading.png", 'Small Image Text': "Reading"})
    return row

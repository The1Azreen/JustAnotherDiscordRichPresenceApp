"""
Detect which console game is running in an emulator, from its window title.

Emulators put the game in their window title ("Dolphin 2412 | JIT64 | Super
Mario Sunshine (GMSE01)", "RetroArch Snes9x 1.62 || Super Mario World (USA)").
The title is cut into pieces at the usual separators, cleaned of region tags,
disc IDs, versions and file extensions, and every run of pieces is looked up
in the user's game database. Only titles in the database are detected, so an
emulator sitting in its game list, or a title we can't read, sets nothing.
"""
import os
import re
import unicodedata

from . import media

try:
    import psutil
except ImportError:  # detection is optional; the rest of the app works without it
    psutil = None

# Consoles, by the names the database uses. A name that isn't in the user's
# database is ignored.
NES, SNES, N64, GC, WII, WIIU, SWITCH = "NES", "SNES", "Nintendo 64", "GameCube", "Wii", "Wii U", "Nintendo Switch"
GB, GBC, GBA, DS, N3DS = "Game Boy", "Game Boy Color", "Game Boy Advance", "Nintendo DS", "Nintendo 3DS"
PS1, PS2, PS3, PS4, PSP, VITA = "PS1", "PS2", "PS3", "PS4", "PSP", "PS Vita"
SMS, GG, SG1000, GEN, SCD, S32X, SAT, DC = ("Master System", "Game Gear", "SG-1000", "Genesis", "Sega CD",
                                            "32X", "Saturn", "Dreamcast")
XBOX, X360 = "OG Xbox", "Xbox 360"
PCE, PCECD, SGX, PCFX = "TurboGrafx-16", "TurboGrafx-CD", "SuperGrafx", "PC-FX"
NEOGEO, NEOCD, NGP = "Neo Geo", "Neo Geo CD", "Neo Geo Pocket"
WS, WSC = "WonderSwan", "WonderSwan Color"

SEGA_8_16 = [GEN, SMS, GG, SCD, S32X, SG1000]
NEC = [PCE, PCECD, SGX]

# Executable name (lower case, without .exe) -> (emulator, consoles it plays).
# A process matches when its name is this or starts with it followed by
# -, _, a space or a digit (pcsx2-qtx64, desmume_0.9.13_x64, mame64).
EMULATORS = {
    "retroarch": ("RetroArch", []),  # the console comes from the core; see RETROARCH_CORES
    "pcsx2": ("PCSX2", [PS2]),
    "duckstation": ("DuckStation", [PS1]),
    "pcsx-redux": ("PCSX-Redux", [PS1]),
    "epsxe": ("ePSXe", [PS1]),
    "xebra": ("XEBRA", [PS1]),
    "rpcs3": ("RPCS3", [PS3]),
    "shadps4": ("shadPS4", [PS4]),
    "ppsspp": ("PPSSPP", [PSP]),  # PPSSPPWindows64.exe
    "vita3k": ("Vita3K", [VITA]),
    "dolphin": ("Dolphin", [GC, WII]),
    "cemu": ("Cemu", [WIIU]),
    "ryujinx": ("Ryujinx", [SWITCH]),
    "yuzu": ("yuzu", [SWITCH]),
    "suyu": ("suyu", [SWITCH]),
    "sudachi": ("Sudachi", [SWITCH]),
    "citron": ("Citron", [SWITCH]),
    "eden": ("Eden", [SWITCH]),
    "citra": ("Citra", [N3DS]),
    "lime3ds": ("Lime3DS", [N3DS]),
    "azahar": ("Azahar", [N3DS]),
    "melonds": ("melonDS", [DS]),
    "desmume": ("DeSmuME", [DS]),
    "mgba": ("mGBA", [GBA, GBC, GB]),
    "visualboyadvance": ("VisualBoyAdvance-M", [GBA, GBC, GB]),
    "vba": ("VisualBoyAdvance", [GBA, GBC, GB]),
    "sameboy": ("SameBoy", [GBC, GB]),
    "bgb": ("BGB", [GBC, GB]),
    "gambatte": ("Gambatte", [GBC, GB]),
    "snes9x": ("Snes9x", [SNES]),
    "bsnes": ("bsnes", [SNES]),
    "mesen": ("Mesen", [NES, SNES, GB, GBC, GBA, PCE, SMS, GG, WS, WSC]),
    "fceux": ("FCEUX", [NES]),
    "nestopia": ("Nestopia", [NES]),
    "project64": ("Project64", [N64]),
    "simple64": ("simple64", [N64]),
    "rmg": ("Rosalie's Mupen GUI", [N64]),
    "mupen64plus": ("Mupen64Plus", [N64]),
    "ares": ("ares", [NES, SNES, N64, GB, GBC, GBA, PS1] + SEGA_8_16 + NEC + [NGP, WS, WSC, NEOGEO]),
    "higan": ("higan", [NES, SNES, GB, GBC, GBA] + SEGA_8_16 + NEC + [WS, WSC]),
    "fusion": ("Kega Fusion", SEGA_8_16),
    "blastem": ("BlastEm", [GEN]),
    "gens": ("Gens", [GEN, SCD, S32X]),
    "yabause": ("Yabause", [SAT]),
    "kronos": ("Kronos", [SAT]),
    "ssf": ("SSF", [SAT]),
    "flycast": ("Flycast", [DC]),
    "redream": ("redream", [DC]),
    "demul": ("Demul", [DC]),
    "nulldc": ("nullDC", [DC]),
    "xemu": ("xemu", [XBOX]),
    "xenia": ("Xenia", [X360]),  # xenia_canary.exe
    "magicengine": ("MagicEngine", NEC),
    "mednafen": ("Mednafen", [PS1, SAT, GB, GBC, GBA, NES, SNES, PCFX, NGP, WS, WSC] + SEGA_8_16 + NEC),
    "oswan": ("Oswan", [WS, WSC]),
    "neoragex": ("NeoRAGEx", [NEOGEO]),
    "mame": ("MAME", [NEOGEO]),
    "fbneo": ("FinalBurn Neo", [NEOGEO]),
}
# Too short or common to match by prefix ("aresgame.exe", "fusionlauncher.exe")
EXACT_ONLY = {"ares", "bgb", "ssf", "vba", "gens", "rmg", "eden", "fusion"}

# RetroArch puts the core's name in its title ("RetroArch Genesis Plus GX 1.20 ||
# Sonic the Hedgehog"). Lower case; the longest one in the title wins.
RETROARCH_CORES = {
    "genesis plus gx": SEGA_8_16, "picodrive": [GEN, S32X, SCD, SMS], "blastem": [GEN],
    "gearsystem": [SMS, GG, SG1000], "smsplus": [SMS, GG],
    "snes9x": [SNES], "bsnes": [SNES], "mesen-s": [SNES], "mesen": [NES],
    "nestopia": [NES], "fceumm": [NES], "quicknes": [NES],
    "mupen64plus": [N64], "parallel n64": [N64], "parallel-n64": [N64],
    "mgba": [GBA, GBC, GB], "vba-m": [GBA, GBC, GB], "gpsp": [GBA], "meteor": [GBA],
    "gambatte": [GBC, GB], "sameboy": [GBC, GB], "gearboy": [GBC, GB], "tgb dual": [GBC, GB],
    "melonds": [DS], "desmume": [DS], "citra": [N3DS], "dolphin": [GC, WII],
    "beetle psx": [PS1], "mednafen psx": [PS1], "swanstation": [PS1], "pcsx rearmed": [PS1],
    "pcsx-rearmed": [PS1], "duckstation": [PS1], "ppsspp": [PSP], "pcsx2": [PS2], "lrps2": [PS2],
    "beetle saturn": [SAT], "mednafen saturn": [SAT], "yabause": [SAT], "kronos": [SAT], "yaba sanshiro": [SAT],
    "flycast": [DC],
    "beetle pce": NEC, "beetle pce fast": NEC, "mednafen pce": NEC, "beetle supergrafx": [SGX, PCE],
    "beetle pc-fx": [PCFX], "mednafen pc-fx": [PCFX],
    "beetle neopop": [NGP], "race": [NGP], "beetle wonderswan": [WS, WSC], "beetle cygne": [WS, WSC],
    "finalburn neo": [NEOGEO], "fbneo": [NEOGEO], "mame": [NEOGEO], "neocd": [NEOCD],
}

# A ROM's file extension says which console it's for
EXTENSION_CONSOLES = {
    "nes": NES, "fds": NES, "sfc": SNES, "smc": SNES, "n64": N64, "z64": N64, "v64": N64,
    "gb": GB, "gbc": GBC, "gba": GBA, "nds": DS, "3ds": N3DS, "cci": N3DS, "cia": N3DS,
    "md": GEN, "gen": GEN, "smd": GEN, "32x": S32X, "sms": SMS, "gg": GG, "sg": SG1000,
    "pce": PCE, "sgx": SGX, "ngp": NGP, "ngc": NGP, "ws": WS, "wsc": WSC,
    "gcm": GC, "rvz": None, "wbfs": WII, "wua": WIIU, "rpx": WIIU, "nsp": SWITCH, "xci": SWITCH,
    "cso": PSP, "pbp": None, "iso": None, "chd": None, "cue": None, "bin": None, "zip": None, "7z": None,
}

SEPARATORS = re.compile(r"\s*(?:\|\|?|\s[-\u2013\u2014]\s|:\s|\s:)\s*|[\[\]]")
PARENS = re.compile(r"\([^()]*\)|\{[^{}]*\}|<[^<>]*>")
# "Pokémon Ultra Sun and Ultra Moon" is one row for two games, each of which
# shows on its own in an emulator
PAIRED = re.compile(r"^(pokemon) (.+) and (.+)$")
EXTENSION = re.compile(r"\.([a-z0-9]{1,4})$", re.I)
TRAILING_VERSION = re.compile(r"\s+v?\d+(?:\.\d+)+\w*$", re.I)  # Ryujinx: "... Kingdom v1.2.1"
LEADING_SERIAL = re.compile(r"^[A-Z]{4}[-_]?\d{5}\s*")  # PPSSPP: "ULUS10041 : Grand Theft Auto"


def normalize(title):
    """Compare titles without case, accents, punctuation or "the":

    "Legend of Zelda, The - A Link to the Past" and "The Legend of Zelda: A Link
    to the Past" both become "legend of zelda a link to past".
    """
    text = unicodedata.normalize("NFKD", str(title))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = text.replace("&", " and ").replace("'", "").replace("\u2019", "")
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return " ".join(w for w in words if w != "the")


def clean_piece(piece):
    """(text, console from its file extension or None) for one piece of a window title."""
    piece = PARENS.sub(" ", piece).strip()
    console = None
    match = EXTENSION.search(piece)
    if match and match.group(1).lower() in EXTENSION_CONSOLES:
        console = EXTENSION_CONSOLES[match.group(1).lower()]
        piece = piece[:match.start()]
    piece = LEADING_SERIAL.sub("", piece)
    piece = TRAILING_VERSION.sub("", piece)
    return piece.strip(" .,"), console


def emulator_for(process_name):
    """(key, emulator name, consoles) for a process name like "Dolphin.exe", or None."""
    stem = (process_name or "").lower()
    if stem.endswith(".exe"):
        stem = stem[:-4]
    best = None
    for key in EMULATORS:
        if stem == key or (key not in EXACT_ONLY and stem.startswith(key)
                           and (stem[len(key)] in "-_ " or stem[len(key)].isdigit()
                                or stem[len(key):] in ("windows", "windows64", "gui", "qt", "-qt"))):
            if best is None or len(key) > len(best):
                best = key
    if best is None:
        return None
    name, consoles = EMULATORS[best]
    return best, name, consoles


def is_emulator(process_name):
    return emulator_for(process_name) is not None


class EmulatorMatcher:
    """Finds a database game in emulator window titles."""

    def __init__(self, titles):
        """
        Args:
            titles: (game title, console) for every game in the database. Anime,
                work and reading are left out: nobody runs them in an emulator.
        """
        self.index = {}  # normalized title -> [(title, console)]
        self.consoles = set()
        for title, console in titles:
            title, console = str(title or "").strip(), str(console or "").strip()
            if not title or not console or not media.is_game(console):
                continue
            key = normalize(clean_piece(title)[0])
            if len(key.replace(" ", "")) < 2:
                continue
            keys = [key]
            pair = PAIRED.match(key)
            if pair:
                keys += [f"{pair[1]} {pair[2]}", f"{pair[1]} {pair[3]}"]
            for k in keys:
                self.index.setdefault(k, []).append((title, console))
            self.consoles.add(console)
        self.console_names = {normalize(c) for c in self.consoles}
        self.cache = {}  # (process name, window title) -> game or None

    def __len__(self):
        return len(self.index)

    def match(self, process_name, window_title):
        """The game for one emulator window, or None. Results are cached by title."""
        cache_key = (process_name.lower(), window_title)
        if cache_key not in self.cache:
            if len(self.cache) > 500:
                self.cache.clear()
            self.cache[cache_key] = self._match(process_name, window_title)
        return self.cache[cache_key]

    def _match(self, process_name, window_title):
        emulator = emulator_for(process_name)
        if emulator is None or not window_title:
            return None
        key, name, consoles = emulator
        if key == "retroarch":
            consoles = self.retroarch_consoles(window_title)
        consoles = [c for c in consoles if c in self.consoles] if consoles else []

        pieces, hinted = [], []
        own_name = normalize(name)
        for raw in SEPARATORS.split(window_title):
            text, console = clean_piece(raw)
            text = normalize(text)
            if text and text not in (own_name, key) and text not in self.console_names:
                pieces.append(text)
            if console and console in self.consoles:
                hinted.append(console)

        # Every run of pieces, longest text first: "Legend of Zelda | Tears of the
        # Kingdom" was cut at ": " but is one title
        best = None
        for i in range(len(pieces)):
            for j in range(i + 1, min(len(pieces), i + 4) + 1):
                text = " ".join(pieces[i:j])
                # ROM names say "Pokemon - Emerald Version" for "Pokémon Emerald"
                for text in (text, text[:-8] if text.endswith(" version") else None):
                    if text in self.index and (best is None or len(text) > len(best)):
                        if self._pick(self.index[text], consoles, hinted):
                            best = text
        if best is None:
            return None
        title, console = self._pick(self.index[best], consoles, hinted)
        return {"name": title, "console": console, "custom": True, "emulator": name}

    @staticmethod
    def _pick(candidates, consoles, hinted):
        """The (title, console) on the ROM's console, else the emulator's first, else None.

        An emulator with no known consoles (a RetroArch core we don't know) takes
        the game from whichever console has it.
        """
        for wanted in hinted + consoles:
            for title, console in candidates:
                if console == wanted:
                    return title, console
        if not consoles and not hinted:
            return candidates[0]
        return None

    @staticmethod
    def retroarch_consoles(window_title):
        lower = window_title.lower()
        found = [core for core in RETROARCH_CORES if re.search(r"(?<![a-z])" + re.escape(core) + r"(?![a-z])", lower)]
        return RETROARCH_CORES[max(found, key=len)] if found else []

    def running_games(self, windows):
        """Games found in [(process name, window title)], without duplicates."""
        found = {}
        for process_name, title in windows:
            game = self.match(process_name, title)
            if game and game["name"] not in found:
                found[game["name"]] = game
        return list(found.values())


def emulator_windows():
    """[(process name, window title)] of visible, titled windows of running emulators.

    Windows only; empty elsewhere or without psutil.
    """
    if os.name != "nt" or psutil is None:
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    titles = []  # (pid, title)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def on_window(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                titles.append((pid.value, buffer.value))
        return True

    user32.EnumWindows(on_window, 0)
    names, result = {}, []
    for pid, title in titles:
        if pid not in names:
            try:
                names[pid] = psutil.Process(pid).name()
            except (psutil.Error, OSError):
                names[pid] = ""
        if names[pid] and is_emulator(names[pid]):
            result.append((names[pid], title))
    return result

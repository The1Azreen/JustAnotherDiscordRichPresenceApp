"""Tests for finding console games in emulator windows. Run with: python -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import emulator_detect  # noqa: E402
from app import game_detect  # noqa: E402

TITLES = [
    ("Gran Turismo 4", "PS2"),
    ("Final Fantasy VII", "PS1"),
    ("Final Fantasy VIII", "PS1"),
    ("Super Mario Sunshine", "GameCube"),
    ("The Legend of Zelda: Tears of the Kingdom", "Nintendo Switch"),
    ("The Legend of Zelda: A Link to the Past", "SNES"),
    ("Sonic the Hedgehog", "Genesis"),
    ("Sonic the Hedgehog", "Master System"),
    ("1942", "NES"),
    ("1942", "Game Boy Color"),
    ("Pokémon Emerald", "Game Boy Advance"),
    ("Pokémon Ultra Sun and Ultra Moon", "Nintendo 3DS"),
    ("Grand Theft Auto: Liberty City Stories", "PSP"),
    ("Grand Theft Auto: Liberty City Stories", "PS2"),
    ("Halo 3", "Xbox 360"),
    ("Cowboy Bebop", "Anime 1990s"),
]


def found(window_title, process="retroarch.exe", titles=TITLES):
    game = emulator_detect.EmulatorMatcher(titles).match(process, window_title)
    return game and (game["name"], game["console"])


class EmulatorForTests(unittest.TestCase):
    def test_known_executables_and_variants(self):
        for exe, name in [("pcsx2-qtx64.exe", "PCSX2"), ("duckstation-qt-x64-ReleaseLTCG.exe", "DuckStation"),
                          ("Dolphin.exe", "Dolphin"), ("PPSSPPWindows64.exe", "PPSSPP"),
                          ("xenia_canary.exe", "Xenia"), ("mame64.exe", "MAME"), ("citra-qt.exe", "Citra"),
                          ("Fusion.exe", "Kega Fusion")]:
            self.assertEqual(emulator_detect.emulator_for(exe)[1], name, exe)

    def test_other_programs_are_not_emulators(self):
        for exe in ["notepad.exe", "fusionlauncher.exe", "aresgame.exe", "dolphinsdance.exe", ""]:
            self.assertFalse(emulator_detect.is_emulator(exe), exe)


class MatchTests(unittest.TestCase):
    def test_title_only(self):
        self.assertEqual(found("Gran Turismo 4", "pcsx2-qtx64.exe"), ("Gran Turismo 4", "PS2"))

    def test_title_among_other_pieces(self):
        self.assertEqual(found("Dolphin 2412 | JIT64 DC | Vulkan | HLE | Super Mario Sunshine (GMSE01)",
                               "Dolphin.exe"), ("Super Mario Sunshine", "GameCube"))
        self.assertEqual(found("PPSSPP v1.17.1 - ULUS10041 : Grand Theft Auto: Liberty City Stories",
                               "PPSSPPWindows64.exe"), ("Grand Theft Auto: Liberty City Stories", "PSP"))

    def test_colon_title_with_version_and_ids(self):
        self.assertEqual(
            found("Ryujinx 1.1.1376 - The Legend of Zelda: Tears of the Kingdom v1.2.1 (0100F2C0115B6000) (64-bit)",
                  "Ryujinx.exe"),
            ("The Legend of Zelda: Tears of the Kingdom", "Nintendo Switch"))

    def test_disc_numbers_and_tags_are_dropped(self):
        self.assertEqual(found("Final Fantasy VII (Disc 1)", "duckstation-qt.exe"), ("Final Fantasy VII", "PS1"))
        self.assertEqual(found("Xenia-canary (x) | Halo 3 <1.0>", "xenia_canary.exe"), ("Halo 3", "Xbox 360"))

    def test_rom_names(self):
        self.assertEqual(found("RetroArch Snes9x 1.62 || Legend of Zelda, The - A Link to the Past (USA)"),
                         ("The Legend of Zelda: A Link to the Past", "SNES"))
        self.assertEqual(found("mGBA - Pokemon - Emerald Version (USA, Europe) (0.10.2)", "mGBA.exe"),
                         ("Pokémon Emerald", "Game Boy Advance"))

    def test_paired_pokemon_titles(self):
        self.assertEqual(found("Citra Nightly 2104 | Pokémon Ultra Sun", "citra-qt.exe"),
                         ("Pokémon Ultra Sun and Ultra Moon", "Nintendo 3DS"))

    def test_retroarch_core_and_extension_pick_the_console(self):
        self.assertEqual(found("RetroArch Genesis Plus GX 1.20 || Sonic The Hedgehog (USA, Europe) || 60 fps"),
                         ("Sonic the Hedgehog", "Genesis"))
        self.assertEqual(found("RetroArch Gambatte v0.5 || 1942 (USA)"), ("1942", "Game Boy Color"))
        self.assertEqual(found("RetroArch Mesen 0.9.9 || 1942 (Japan, USA).nes"), ("1942", "NES"))
        self.assertEqual(found("RetroArch Genesis Plus GX || Sonic the Hedgehog (Europe).sms"),
                         ("Sonic the Hedgehog", "Master System"))

    def test_game_on_another_console_is_not_matched(self):
        # PCSX2 only plays PS2 games: a PSP-only title in its window isn't it
        self.assertIsNone(found("Pokémon Emerald", "pcsx2.exe"))

    def test_no_game_open(self):
        self.assertIsNone(found("RetroArch"))
        self.assertIsNone(found("Dolphin 2412", "Dolphin.exe"))
        self.assertIsNone(found("", "Dolphin.exe"))

    def test_similar_titles_are_not_confused(self):
        self.assertIsNone(found("Final Fantasy IX", "duckstation.exe"))
        self.assertEqual(found("Final Fantasy VIII", "duckstation.exe"), ("Final Fantasy VIII", "PS1"))

    def test_only_emulators_and_not_anime(self):
        self.assertIsNone(found("Gran Turismo 4", "notepad.exe"))
        self.assertIsNone(found("Cowboy Bebop", "mednafen.exe"))

    def test_running_games_without_duplicates(self):
        matcher = emulator_detect.EmulatorMatcher(TITLES)
        games = matcher.running_games([("pcsx2.exe", "Gran Turismo 4"), ("pcsx2.exe", "Gran Turismo 4 | 60 fps"),
                                       ("Dolphin.exe", "Dolphin 2412")])
        self.assertEqual([(g["name"], g["emulator"]) for g in games], [("Gran Turismo 4", "PCSX2")])


class DiscordListTests(unittest.TestCase):
    def test_emulators_can_be_left_out_of_discords_list(self):
        matcher = game_detect.GameMatcher(
            [{"id": "1", "name": "Dolphin", "exes": ["dolphin.exe"]}, {"id": "2", "name": "Hades", "exes": ["hades.exe"]}],
            custom=[("dolphin.exe", "My Dolphin row", "PC")])
        processes = [("Dolphin.exe", None), ("hades.exe", None)]
        # Your own Process entry for an emulator still counts
        self.assertEqual([g["name"] for g in matcher.running_games(processes, emulator_detect.is_emulator)],
                         ["My Dolphin row", "Hades"])
        listed_only = game_detect.GameMatcher([{"id": "1", "name": "Dolphin", "exes": ["dolphin.exe"]}])
        self.assertEqual([g["name"] for g in listed_only.running_games(processes)], ["Dolphin"])
        self.assertEqual(listed_only.running_games(processes, emulator_detect.is_emulator), [])


if __name__ == "__main__":
    unittest.main()

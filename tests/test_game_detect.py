"""Tests for PC game detection. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import time
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import game_detect  # noqa: E402
from app.database import GameDatabase, GAME_FIELDS  # noqa: E402

# Shaped like Discord's /applications/detectable response
DISCORD_APPS = [
    {"id": "1", "name": "Hades", "icon_hash": "abc",
     "executables": [{"is_launcher": False, "name": "hades.exe", "os": "win32"}]},
    {"id": "2", "name": "ELDEN RING", "icon_hash": None,
     "executables": [{"is_launcher": False, "name": "game/eldenring.exe", "os": "win32"},
                     {"is_launcher": True, "name": "start_protected_game.exe", "os": "win32"}]},
    {"id": "3", "name": "Minecraft", "icon_hash": "def",
     "executables": [{"is_launcher": False, "name": ">javaw.exe", "os": "win32"},
                     {"is_launcher": False, "name": "minecraft", "os": "linux"}]},
]


class SlimTests(unittest.TestCase):
    def test_keeps_windows_game_executables_only(self):
        games = {g["name"]: g for g in game_detect.slim_detectable(DISCORD_APPS)}
        self.assertEqual(games["Hades"]["exes"], ["hades.exe"])
        self.assertEqual(games["ELDEN RING"]["exes"], ["game/eldenring.exe"])  # launcher dropped
        self.assertNotIn("Minecraft", games)  # argument matches and other OSes can't be used


class MatcherTests(unittest.TestCase):
    def setUp(self):
        self.matcher = game_detect.GameMatcher(game_detect.slim_detectable(DISCORD_APPS),
                                               custom=[("MyGame.exe", "My Game", "PC")])

    def test_file_name(self):
        self.assertEqual(self.matcher.match("Hades.exe")["name"], "Hades")
        self.assertIsNone(self.matcher.match("notepad.exe"))

    def test_path_suffix_must_match(self):
        path = r"D:\Steam\steamapps\common\ELDEN RING\Game\eldenring.exe"
        self.assertEqual(self.matcher.match("eldenring.exe", path)["name"], "ELDEN RING")
        self.assertIsNone(self.matcher.match("eldenring.exe", r"C:\Other\eldenring.exe"))
        self.assertIsNone(self.matcher.match("eldenring.exe", None))  # path unknown

    def test_custom_wins_and_comes_first(self):
        matcher = game_detect.GameMatcher(game_detect.slim_detectable(DISCORD_APPS),
                                          custom=[("hades.exe", "Hades (my row)", "PC")])
        self.assertEqual(matcher.match("hades.exe")["name"], "Hades (my row)")
        games = self.matcher.running_games([("hades.exe", None), ("mygame.exe", None), ("hades.exe", None)])
        self.assertEqual([g["name"] for g in games], ["My Game", "Hades"])

    def test_custom_process_without_exe(self):
        matcher = game_detect.GameMatcher(custom=[("Celeste", "Celeste", "PC"),
                                                  ("hades", "Hades (my row)", "PC")])
        self.assertEqual(matcher.match("Celeste.exe")["name"], "Celeste")
        self.assertEqual(matcher.match("celeste")["name"], "Celeste")  # a file without an extension
        self.assertEqual(matcher.match("Hades.exe")["name"], "Hades (my row)")

    def test_custom_exe_names(self):
        names = game_detect.custom_exe_names
        self.assertEqual(names("Hades.exe"), ["hades.exe"])
        self.assertEqual(names("hades"), ["hades", "hades.exe"])
        self.assertEqual(names("game.bin"), ["game.bin", "game.bin.exe"])
        self.assertEqual(names('"C:\\Games\\Hades\\Hades"'), ["c:/games/hades/hades", "c:/games/hades/hades.exe"])
        self.assertEqual(names("  "), [])

    def test_custom_path_without_exe_matches_the_full_path(self):
        matcher = game_detect.GameMatcher(custom=[('"C:\\Games\\Hades\\Hades"', "Hades", "PC")])
        self.assertEqual(matcher.match("Hades.exe", r"C:\Games\Hades\Hades.exe")["name"], "Hades")
        self.assertIsNone(matcher.match("Hades.exe", r"D:\Other\Hades.exe"))

    def test_icon_url(self):
        hades = self.matcher.match("hades.exe")
        self.assertEqual(game_detect.icon_url(hades), "https://cdn.discordapp.com/app-icons/1/abc.png?size=512")
        self.assertIsNone(game_detect.icon_url(self.matcher.match("mygame.exe")))

    def test_running_processes_lists_this_process(self):
        if game_detect.psutil is None:
            self.skipTest("psutil not installed")
        names = [name.lower() for name, _ in game_detect.running_processes()]
        self.assertIn(os.path.basename(sys.executable).lower(), names)


class CacheTests(unittest.TestCase):
    def test_uses_fresh_cache_without_downloading(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "games.json")
            games = game_detect.slim_detectable(DISCORD_APPS)
            import json
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"fetched": time.time(), "games": games}, f)
            original = game_detect.download_detectable
            game_detect.download_detectable = lambda *a, **k: self.fail("should not download")
            try:
                self.assertEqual(game_detect.load_detectable(path), games)
            finally:
                game_detect.download_detectable = original

    def test_stale_cache_kept_when_download_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "games.json")
            import json
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"fetched": 0, "games": [{"name": "Old", "exes": ["old.exe"]}]}, f)

            def offline(*a, **k):
                raise OSError("offline")
            original = game_detect.download_detectable
            game_detect.download_detectable = offline
            try:
                self.assertEqual(game_detect.load_detectable(path)[0]["name"], "Old")
            finally:
                game_detect.download_detectable = original


class ProcessColumnTests(unittest.TestCase):
    def test_process_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "games.xlsx")
            rows = [{"Game Title": "Hades", "Process": "hades.exe; hades2.exe"},
                    {"Game Title": "No exe", "Process": ""}]
            with pd.ExcelWriter(path) as writer:
                pd.DataFrame(rows).to_excel(writer, sheet_name="PC", index=False)
            db = GameDatabase(db_path=path)
            self.assertIn("Process", GAME_FIELDS)
            self.assertEqual(db.process_list(), [("hades.exe", "Hades", "PC"), ("hades2.exe", "Hades", "PC")])


class CountdownTests(unittest.TestCase):
    def test_countdown_problem(self):
        from main import countdown_problem
        self.assertIsNone(countdown_problem(""))
        self.assertIsNone(countdown_problem("90"))
        self.assertIsNone(countdown_problem("1.5"))
        self.assertIsNotNone(countdown_problem("abc"))
        self.assertIsNotNone(countdown_problem("0"))
        self.assertIsNotNone(countdown_problem("-5"))
        self.assertIsNotNone(countdown_problem("20000"))


if __name__ == "__main__":
    unittest.main()

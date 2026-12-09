"""Tests for loading the game database. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import GameDatabase, GAME_FIELDS  # noqa: E402


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write_xlsx(self, sheets):
        path = os.path.join(self.tmp.name, "games.xlsx")
        with pd.ExcelWriter(path) as writer:
            for name, rows in sheets.items():
                pd.DataFrame(rows).to_excel(writer, sheet_name=name, index=False)
        return path

    def test_sheets_become_consoles(self):
        path = self.write_xlsx({
            "PS2": [{"Game Title": "Okami", "Details": "Painting"}],
            "Wii": [{"Game Title": "Okami", "Details": "Waggling"}, {"Game Title": "Zelda"}],
        })
        db = GameDatabase(db_path=path)
        self.assertEqual(db.get_consoles(), ["PS2", "Wii"])
        self.assertEqual(db.get_all_game_titles_by_console("Wii"), ["Okami", "Zelda"])
        self.assertEqual(db.get_game_data("Okami", "Wii")["Details"], "Waggling")
        self.assertEqual(db.get_game_data("Okami", "PS2")["Details"], "Painting")

    def test_missing_and_optional_columns_are_empty(self):
        path = self.write_xlsx({"PC": [{"Game Title": "Hades", "Activity": "Watching",
                                        "Button 1 Label": "Store", "Button 1 URL": "https://store"}]})
        game = GameDatabase(db_path=path).get_game_data("Hades")
        for column in GAME_FIELDS:
            self.assertIn(column, game)
        self.assertEqual(game["State"], "")
        self.assertEqual(game["Activity"], "Watching")
        self.assertEqual(game["Button 1 URL"], "https://store")

    def test_long_format_is_pivoted(self):
        path = self.write_xlsx({"PC": [
            {"Game Title": "Hades", "Field": "Details", "Value": "Run 12"},
            {"Game Title": "Hades", "Field": "Details Link", "Value": "https://wiki"},
        ]})
        game = GameDatabase(db_path=path).get_game_data("Hades")
        self.assertEqual(game["Details"], "Run 12")
        self.assertEqual(game["Details Link"], "https://wiki")

    def test_csv_is_one_console(self):
        path = os.path.join(self.tmp.name, "games.csv")
        pd.DataFrame([{"Game Title": "Hades", "Details": "Run 12"}]).to_csv(path, index=False)
        db = GameDatabase(db_path=path)
        self.assertEqual(db.get_consoles(), ["All"])
        self.assertEqual(db.get_game_data("Hades")["Details"], "Run 12")

    def test_missing_file_gives_empty_database(self):
        db = GameDatabase(db_path=os.path.join(self.tmp.name, "nope.xlsx"))
        self.assertEqual(db.get_consoles(), [])
        self.assertIsNone(db.get_game_data("Hades"))
        self.assertEqual(db.process_list(), [])
        self.assertIn("not found", db.last_error)

    def test_number_titles_are_text_and_blank_rows_are_dropped(self):
        path = self.write_xlsx({
            "Arcade": [{"Game Title": "Hades", "State": 3}, {"Game Title": 1942, "Details": "Loop 2"},
                       {"Game Title": None, "Details": "orphan"}, {"Game Title": "Tetris"}],
            # A column of numbers with a blank is read as floats: 2048.0
            "Mobile": [{"Game Title": 2048}, {"Game Title": None}],
        })
        db = GameDatabase(db_path=path)
        self.assertEqual(db.get_all_game_titles_by_console("Arcade"), ["Hades", "1942", "Tetris"])
        self.assertEqual(db.get_all_game_titles_by_console("Mobile"), ["2048"])
        self.assertEqual(db.get_game_data("1942", "Arcade")["Details"], "Loop 2")
        self.assertEqual(db.get_game_data("Hades")["State"], "3")

    def test_sheet_with_only_blank_titles_is_skipped(self):
        path = self.write_xlsx({"PS2": [{"Game Title": "Okami"}], "Notes": [{"Game Title": None, "Details": "x"}]})
        self.assertEqual(GameDatabase(db_path=path).get_consoles(), ["PS2"])

    def test_failed_reload_keeps_the_previous_games(self):
        path = self.write_xlsx({"PS2": [{"Game Title": "Okami"}]})
        db = GameDatabase(db_path=path)
        with open(path, "w") as f:
            f.write("not a spreadsheet")
        self.assertFalse(db.reload_database())
        self.assertTrue(db.last_error)
        self.assertEqual(db.get_all_game_titles_by_console("PS2"), ["Okami"])
        self.assertIsNotNone(db.get_game_data("Okami", "PS2"))

    def test_failed_switch_keeps_the_previous_source(self):
        path = self.write_xlsx({"PS2": [{"Game Title": "Okami"}]})
        db = GameDatabase(db_path=path)
        self.assertFalse(db.switch_to_local_file(os.path.join(self.tmp.name, "nope.xlsx")))
        self.assertEqual(db.db_path, path)
        self.assertFalse(db.switch_to_google_sheets("not-a-sheet", os.path.join(self.tmp.name, "nope.json")))
        self.assertFalse(db.use_google_sheets)
        self.assertEqual(db.get_consoles(), ["PS2"])
        self.assertTrue(db.reload_database())
        self.assertIsNone(db.last_error)


if __name__ == "__main__":
    unittest.main()

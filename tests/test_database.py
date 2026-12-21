"""Tests for loading the game database. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import GameDatabase, GAME_FIELDS  # noqa: E402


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


class SaveGameTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "games.xlsx")

    def tearDown(self):
        self.tmp.cleanup()

    def write_xlsx(self, sheets):
        with pd.ExcelWriter(self.path) as writer:
            for name, rows in sheets.items():
                pd.DataFrame(rows).to_excel(writer, sheet_name=name, index=False)

    def test_adds_a_game_and_keeps_the_other_sheets_and_columns(self):
        self.write_xlsx({"PS2": [{"Game Title": "Okami", "Notes": "mine", "Details": "Painting"}],
                         "Wii": [{"Game Title": "Zelda"}]})
        db = GameDatabase(db_path=self.path)
        self.assertEqual(db.save_game("Ico", {"Details": "Holding hands", "State": ""}, console="PS2"), "added")
        self.assertEqual(db.get_consoles(), ["PS2", "Wii"])
        self.assertEqual(db.get_all_game_titles_by_console("PS2"), ["Okami", "Ico"])
        self.assertEqual(db.get_game_data("Ico", "PS2")["Details"], "Holding hands")
        sheet = pd.read_excel(self.path, sheet_name="PS2")
        self.assertEqual(list(sheet.columns), ["Game Title", "Notes", "Details"])  # no empty State column added
        self.assertEqual(sheet.loc[0, "Notes"], "mine")
        self.assertTrue(os.path.exists(self.path + ".bak"))

    def test_updates_the_row_and_leaves_columns_the_form_does_not_have(self):
        self.write_xlsx({"Arcade": [{"Game Title": 1942, "Details": "Loop 1", "Process": "1942.exe"}]})
        db = GameDatabase(db_path=self.path)
        self.assertEqual(db.save_game("1942", {"Details": "Loop 2", "State": "Boss"}, console="Arcade"), "updated")
        game = db.get_game_data("1942", "Arcade")
        self.assertEqual((game["Details"], game["State"], game["Process"]), ("Loop 2", "Boss", "1942.exe"))
        self.assertEqual(db.get_all_game_titles_by_console("Arcade"), ["1942"])

    def test_clearing_a_field_empties_its_cell(self):
        self.write_xlsx({"PS2": [{"Game Title": "Okami", "Details": "Painting"}]})
        db = GameDatabase(db_path=self.path)
        db.save_game("Okami", {"Details": ""}, console="PS2")
        self.assertEqual(db.get_game_data("Okami", "PS2")["Details"], "")

    def test_new_console_gets_a_new_sheet(self):
        self.write_xlsx({"PS2": [{"Game Title": "Okami"}]})
        db = GameDatabase(db_path=self.path)
        db.save_game("Hades", {"Details": "Run 1"}, console="PC")
        self.assertEqual(db.get_consoles(), ["PC", "PS2"])
        self.assertEqual(db.get_game_data("Hades", "PC")["Details"], "Run 1")

    def test_creates_the_file_when_there_is_none(self):
        db = GameDatabase(db_path=self.path)
        self.assertEqual(db.save_game("Hades", {"Details": "Run 1"}, console="PC/Steam"), "added")
        self.assertEqual(db.get_consoles(), ["PCSteam"])  # / isn't allowed in sheet names
        self.assertFalse(os.path.exists(self.path + ".bak"))

    def test_long_format_rows_are_replaced(self):
        self.write_xlsx({"PC": [{"Game Title": "Hades", "Field": "Details", "Value": "Run 1"},
                                {"Game Title": "Hades", "Field": "State", "Value": "Tartarus"},
                                {"Game Title": "Celeste", "Field": "Details", "Value": "Climbing"}]})
        db = GameDatabase(db_path=self.path)
        self.assertEqual(db.save_game("Hades", {"Details": "Run 2", "State": ""}, console="PC"), "updated")
        hades = db.get_game_data("Hades", "PC")
        self.assertEqual((hades["Details"], hades["State"]), ("Run 2", ""))
        self.assertEqual(db.get_game_data("Celeste", "PC")["Details"], "Climbing")

    def test_csv_keeps_excels_utf8_marker(self):
        path = os.path.join(self.tmp.name, "games.csv")
        pd.DataFrame([{"Game Title": "Pokémon Red"}]).to_csv(path, index=False, encoding="utf-8-sig")
        db = GameDatabase(db_path=path)
        self.assertEqual(db.save_game("Ōkami", {"Details": "Painting"}, console="ignored"), "added")
        self.assertEqual(db.get_all_game_titles_by_console("All"), ["Pokémon Red", "Ōkami"])
        with open(path, "rb") as f:
            self.assertEqual(f.read(3), b"\xef\xbb\xbf")

    def test_unsupported_sources_are_refused(self):
        db = GameDatabase(db_path=os.path.join(self.tmp.name, "games.xls"))
        with self.assertRaisesRegex(ValueError, ".xlsx"):
            db.save_game("Hades", {}, console="PC")
        db.use_google_sheets = True
        with self.assertRaisesRegex(ValueError, "read-only"):
            db.save_game("Hades", {}, console="PC")


if __name__ == "__main__":
    unittest.main()

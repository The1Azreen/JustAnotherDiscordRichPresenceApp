"""Tests for favourites. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

import main  # noqa: E402
from app import app_state, tray  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402


class StorageTests(unittest.TestCase):
    def test_saved_in_order_and_replaced_in_place(self):
        favourites = app_state.put_favourite([], "Okami", {'game': "Okami"})
        favourites = app_state.put_favourite(favourites, "Hades", {'game': "Hades"})
        favourites = app_state.put_favourite(favourites, "Okami", {'game': "Okami", 'details': "Speedrun"})
        self.assertEqual([(f['name'], f['form'].get('details')) for f in favourites],
                         [("Okami", "Speedrun"), ("Hades", None)])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "favourites.json")
            app_state.save_favourites(favourites, path)
            self.assertEqual(app_state.load_favourites(path), favourites)

    def test_unreadable_or_odd_entries_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "favourites.json")
            app_state.save_favourites([{'name': "", 'form': {}}, {'name': "A", 'form': "x"},
                                       {'name': "B", 'form': {}}, {'name': "B", 'form': {'game': 1}}], path)
            self.assertEqual(app_state.load_favourites(path), [{'name': "B", 'form': {}}])
            with open(path, "w") as f:
                f.write("{")
            self.assertEqual(app_state.load_favourites(path), [])


class TrayTests(unittest.TestCase):
    def test_items_set_their_favourite(self):
        posted = []
        t = tray.Tray("missing.ico", post=lambda func, *args: posted.append((func, args)),
                      on_show=None, on_clear=None, on_quit=None, on_favourite="apply")
        self.assertEqual(t._favourite_items(), [])  # hidden while empty
        t.set_favourites(["Okami · PS2", "Ratchet & Clank"])
        okami, ratchet = t._favourite_items()
        self.assertEqual(ratchet.text, "Ratchet && Clank")
        okami(None)
        self.assertEqual(posted, [("apply", ("Okami · PS2",))])


class FavouriteUITests(AppTestCase):
    def prepare(self):
        pd.DataFrame([{"Game Title": "Okami", "Details": "Painting"}, {"Game Title": "Rez"}]).to_excel(
            "games_database.xlsx", sheet_name="PS2", index=False)

    def pick(self, title):
        self.app.game_combo.set(title)
        self.app.on_game_selected(None)

    def test_save_with_the_game_name_or_your_own(self):
        app = self.app
        self.pick("Okami")
        app.save_favourite()
        app.favourite_combo.set("Okami speedrun")
        app.details_entry.delete(0, "end")
        app.details_entry.insert(0, "Any% run")
        app.save_favourite()
        self.assertEqual([f['name'] for f in app.favourites], ["Okami · PS2", "Okami speedrun"])
        self.assertEqual(tuple(app.favourite_combo['values']), ("Okami · PS2", "Okami speedrun"))
        self.assertEqual(app.tray.favourites, ("Okami · PS2", "Okami speedrun"))
        self.assertEqual([f['name'] for f in app_state.load_favourites()], ["Okami · PS2", "Okami speedrun"])

    def test_nothing_to_save(self):
        self.app.game_combo.set("")
        self.app.save_favourite()
        self.assertEqual(self.app.favourites, [])

    def test_replacing_asks_first(self):
        app = self.app
        self.pick("Okami")
        app.save_favourite()
        app.details_entry.insert("end", "!")
        with mock.patch.object(main.messagebox, "askyesno", return_value=False) as ask:
            app.save_favourite()
        ask.assert_called_once()
        self.assertEqual(app.favourites[0]['form']['details'], "Painting")
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            app.save_favourite()
        self.assertEqual(app.favourites[0]['form']['details'], "Painting!")

    def test_loading_fills_the_form_without_sending(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        self.pick("Okami")
        app.favourite_combo.set("Painting time")
        app.save_favourite()
        self.pick("Rez")
        app.load_favourite("Painting time")
        self.assertEqual((app.game_combo.get(), app.details_entry.get()), ("Okami", "Painting"))
        self.assertEqual(app.rpc.updates, 0)

    def test_tray_sets_it_as_your_status(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        self.pick("Okami")
        app.save_favourite()
        self.pick("Rez")
        app.apply_favourite("Okami · PS2")
        self.assertEqual(app.rpc.updates, 1)
        self.assertEqual(app.rpc.sent[-1]["details"], "Painting")

    def test_remove_asks_and_forgets(self):
        app = self.app
        self.pick("Okami")
        app.save_favourite()
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            app.remove_favourite()
        self.assertEqual(app.favourites, [])
        self.assertEqual(app.tray.favourites, ())
        self.assertEqual(app_state.load_favourites(), [])


if __name__ == "__main__":
    unittest.main()

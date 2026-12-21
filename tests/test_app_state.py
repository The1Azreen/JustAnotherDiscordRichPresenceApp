"""Tests for config saving, the saved status and field checks. Run with: python -m unittest discover tests"""
import configparser
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app_state  # noqa: E402
from app import discord_rpc  # noqa: E402

EXAMPLE = """[Discord]
# Get your Client ID from https://discord.com/developers/applications
CLIENT_ID = YOUR_CLIENT_ID_HERE

[Settings]
# Auto-connect on startup
AUTO_CONNECT = True

# CLIENT_ID = commented out, must not change
UPDATE_INTERVAL = 15
"""


def parse(text):
    config = configparser.ConfigParser()
    config.read_string(text)
    return config


class UpdateIniTextTests(unittest.TestCase):
    def test_replaces_value_and_keeps_comments(self):
        text = app_state.update_ini_text(EXAMPLE, {("Discord", "CLIENT_ID"): "123"})
        self.assertEqual(parse(text).get("Discord", "CLIENT_ID"), "123")
        self.assertIn("# Get your Client ID", text)
        self.assertIn("# CLIENT_ID = commented out, must not change", text)

    def test_matches_case_insensitively(self):
        text = app_state.update_ini_text(EXAMPLE, {("settings", "auto_connect"): False})
        self.assertFalse(parse(text).getboolean("Settings", "AUTO_CONNECT"))
        self.assertEqual(text.count("AUTO_CONNECT"), 1)

    def test_adds_missing_key_inside_its_section(self):
        text = app_state.update_ini_text(EXAMPLE, {("Discord", "EXTRA"): "x"})
        config = parse(text)
        self.assertEqual(config.get("Discord", "EXTRA"), "x")
        # Added before the blank line that ends [Discord], not after [Settings]
        self.assertLess(text.index("EXTRA"), text.index("[Settings]"))

    def test_adds_missing_section(self):
        text = app_state.update_ini_text(EXAMPLE, {("GoogleSheets", "SHEET_URL"): "https://x"})
        self.assertEqual(parse(text).get("GoogleSheets", "SHEET_URL"), "https://x")

    def test_empty_file(self):
        text = app_state.update_ini_text("", {("Discord", "CLIENT_ID"): "1"})
        self.assertEqual(parse(text).get("Discord", "CLIENT_ID"), "1")


class SaveConfigTests(unittest.TestCase):
    def test_starts_from_template_then_updates_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, template = os.path.join(tmp, "config.ini"), os.path.join(tmp, "config.ini.example")
            with open(template, "w", encoding="utf-8") as f:
                f.write(EXAMPLE)
            app_state.save_config({("Discord", "CLIENT_ID"): "1"}, path, template)
            app_state.save_config({("Settings", "AUTO_CONNECT"): False}, path, template)
            with open(path, encoding="utf-8") as f:
                config = parse(f.read())
            self.assertEqual(config.get("Discord", "CLIENT_ID"), "1")
            self.assertFalse(config.getboolean("Settings", "AUTO_CONNECT"))
            with open(template, encoding="utf-8") as f:
                self.assertEqual(f.read(), EXAMPLE)  # the example is never modified


class LastStatusTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "last_status.json")
            data = {"active": True, "kwargs": {"name": "Pokémon", "buttons": [{"label": "a", "url": "https://b"}]}}
            app_state.save_last_status(data, path)
            self.assertEqual(app_state.load_last_status(path), data)

    def test_missing_or_broken_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "last_status.json")
            self.assertIsNone(app_state.load_last_status(path))
            with open(path, "w") as f:
                f.write("{not json")
            self.assertIsNone(app_state.load_last_status(path))


class RecentStatusTests(unittest.TestCase):
    def form(self, game, console="PS2", details=""):
        return {"game": game, "console": console, "details": details}

    def test_newest_first_without_duplicates_and_limited(self):
        recent = []
        for game in ("Okami", "Ico", "Okami"):
            recent = app_state.add_recent(recent, self.form(game))
        self.assertEqual([f["game"] for f in recent], ["Okami", "Ico"])
        recent = app_state.add_recent(recent, self.form("Okami", "Wii"))  # same game, other console
        self.assertEqual(len(recent), 3)
        for n in range(10):
            recent = app_state.add_recent(recent, self.form(f"Game {n}"))
        self.assertEqual(len(recent), app_state.RECENT_LIMIT)
        self.assertEqual(recent[0]["game"], "Game 9")

    def test_latest_settings_replace_the_older_copy(self):
        recent = app_state.add_recent([self.form("Okami", details="Painting")], self.form("Okami", details="Boss"))
        self.assertEqual([f["details"] for f in recent], ["Boss"])

    def test_status_without_a_game_is_not_added(self):
        self.assertEqual(app_state.add_recent([], self.form("  ")), [])

    def test_round_trip_and_broken_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "recent.json")
            self.assertEqual(app_state.load_recent_statuses(path), [])
            app_state.save_recent_statuses([self.form("Ōkami")], path)
            self.assertEqual(app_state.load_recent_statuses(path), [self.form("Ōkami")])
            with open(path, "w", encoding="utf-8") as f:
                f.write('[{"game": "Ico"}, "junk", {"details": "no game"}, 5]')
            self.assertEqual(app_state.load_recent_statuses(path), [{"game": "Ico"}])
            with open(path, "w", encoding="utf-8") as f:
                f.write("{not json")
            self.assertEqual(app_state.load_recent_statuses(path), [])


class FieldCheckTests(unittest.TestCase):
    def test_text_lengths(self):
        self.assertIsNone(discord_rpc.text_problem(""))
        self.assertIsNone(discord_rpc.text_problem("ok"))
        self.assertIsNotNone(discord_rpc.text_problem("a"))
        self.assertIsNone(discord_rpc.text_problem("x" * 128))
        self.assertIsNotNone(discord_rpc.text_problem("x" * 129))

    def test_links(self):
        self.assertIsNone(discord_rpc.link_problem(""))
        self.assertIsNone(discord_rpc.link_problem("https://example.com"))
        self.assertIsNotNone(discord_rpc.link_problem("example.com"))
        self.assertIsNotNone(discord_rpc.link_problem("https://" + "x" * 600))

    def test_buttons(self):
        self.assertEqual(discord_rpc.button_problems("", ""), (None, None))
        self.assertEqual(discord_rpc.button_problems("Watch", "https://x"), (None, None))
        label, url = discord_rpc.button_problems("", "https://x")
        self.assertIsNotNone(label)
        self.assertIsNone(url)
        label, url = discord_rpc.button_problems("Watch", "")
        self.assertIsNone(label)
        self.assertIsNotNone(url)
        self.assertIsNotNone(discord_rpc.button_problems("x" * 33, "https://x")[0])
        self.assertIsNotNone(discord_rpc.button_problems("Watch", "ftp://x")[1])

    def test_make_buttons_skips_incomplete(self):
        buttons = discord_rpc.make_buttons([("A", "https://a"), ("B", "nope"), ("", "https://c")])
        self.assertEqual(buttons, [{"label": "A", "url": "https://a"}])
        self.assertIsNone(discord_rpc.make_buttons([("", "")]))


if __name__ == "__main__":
    unittest.main()

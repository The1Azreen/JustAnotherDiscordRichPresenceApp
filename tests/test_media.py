"""Tests for the Work and Reading sections. Run with: python -m unittest discover tests"""
import os
import sys
import unittest
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


import main  # noqa: E402
from app import covers, emulator_detect, media, pipeline, session_log, stats, theme  # noqa: E402
from test_covers import fake_service  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC, HADES  # noqa: E402
from test_year_review import add_session  # noqa: E402


class KindTests(unittest.TestCase):
    def test_kinds_come_from_the_first_word(self):
        for sheet, kind in (("Anime 1990s", "anime"), ("Work", "work"), ("work 2026", "work"),
                            ("Reading", "reading"), ("Reading list", "reading"), ("PS2", "games"),
                            ("Workshop", "games"), ("", "games"), (None, "games")):
            self.assertEqual(media.kind_of(sheet), kind, sheet)

    def test_default_sheets_only_when_there_is_none_of_that_kind(self):
        self.assertEqual(media.with_default_sheets(["PS2"]), ["PS2", "Work", "Reading"])
        self.assertEqual(media.with_default_sheets(["Work 2026"]), ["Work 2026", "Reading"])

    def test_emulators_ignore_work_and_reading(self):
        matcher = emulator_detect.EmulatorMatcher([("Metro 2033", "Reading"), ("Coding", "Work")])
        self.assertEqual(len(matcher), 0)

    def test_badges_are_bundled(self):
        for name in ("work.png", "reading.png"):
            self.assertTrue(os.path.exists(os.path.join(main.BADGE_DIR, name)))
        self.assertEqual(media.BADGES, main.BADGE_URL)

    def test_scenes_are_bundled(self):
        for url in (media.WORK_SCENE, media.READING_SCENE):
            self.assertTrue(os.path.exists(os.path.join(main.SCENE_DIR, url[len(media.SCENES):])))
            self.assertFalse(media.has_cover(url))
        self.assertFalse(media.has_cover(" "))
        self.assertTrue(media.has_cover("https://x/dune.jpg"))

    def test_book_covers_ask_for_books(self):
        fetch = fake_service(search_titles=("Dune (novel)",), infobox="| image = Dune.jpg\n")
        self.assertIsNotNone(covers.Finder(fetch).find("Dune", book=True))
        self.assertIn("Infobox+book", fetch.asked[0][0])


class SectionTests(AppTestCase):

    def test_work_has_activities_without_a_sheet(self):
        app = self.app
        app.on_media_selected(main.MEDIA_WORK)
        self.assertEqual(tuple(app.console_combo['values']), ("Work",))
        self.assertEqual(theme.BRAND, "work")
        self.assertEqual((app.game_combo.get(), app.details_entry.get()), ("Coding", "Writing code"))
        app.game_combo.set("Thesis")
        app.on_game_selected(None)
        self.assertEqual(app.details_entry.get(), "Working on Thesis")

    def test_reading_starts_empty_and_takes_any_title(self):
        app = self.app
        app.game_combo.set("Okami")
        app.on_game_selected(None)
        app.on_media_selected(main.MEDIA_READING)
        self.assertEqual((app.game_combo.get(), app.large_text_entry.get()), ("", ""))
        self.assertEqual(theme.BRAND, "reading")
        app.game_combo.set("Dune")
        app.on_game_selected(None)
        self.assertEqual(app.details_entry.get(), "Reading Dune")
        app.state_entry.insert(0, "Chapter 3")
        app.on_game_selected(None)  # leaving the box again keeps your edits
        self.assertEqual(app.state_entry.get(), "Chapter 3")

    def test_scenes_fill_in_and_give_way_to_a_cover(self):
        app = self.app
        app.on_media_selected(main.MEDIA_WORK)
        self.assertEqual(app.large_image_entry.get(), media.WORK_SCENE)
        app.on_media_selected(main.MEDIA_READING)
        app.game_combo.set("Dune")
        app.on_game_selected(None)
        self.assertEqual(app.large_image_entry.get(), media.READING_SCENE)
        self.assertIn(media.READING_SCENE, app.image_cache)  # the preview reads it locally
        app.on_cover_found("Dune", "Reading", {'image': "https://x/dune.jpg"}, True, None)
        self.assertEqual(app.large_image_entry.get(), "https://x/dune.jpg")
        app.on_cover_found("Dune", "Reading", {'image': "https://x/other.jpg"}, True, None)
        self.assertEqual(app.large_image_entry.get(), "https://x/dune.jpg")

    def test_saving_creates_the_sheet_and_keeps_the_built_in_activities(self):
        app = self.app
        app.on_media_selected(main.MEDIA_READING)
        app.game_combo.set("Dune")
        app.on_game_selected(None)
        app.save_as_game()
        self.assertEqual(app.db.get_consoles(), ["PS2", "Reading"])
        self.assertEqual(app.game_titles, ["Dune"])

        app.on_media_selected(main.MEDIA_WORK)
        app.game_combo.set("Thesis")
        app.on_game_selected(None)
        app.save_as_game()
        self.assertEqual(app.game_titles[0], "Thesis")
        self.assertIn("Coding", app.game_titles)

    def test_status_round_trip_and_detected_game(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.on_media_selected(main.MEDIA_READING)
        app.game_combo.set("Dune")
        app.on_game_selected(None)
        app.state_entry.insert(0, "Chapter 3")
        self.assertTrue(app.update_presence(quiet=True))
        self.assertEqual(app.rpc.sent[-1]['details'], "Reading Dune")
        app.on_running_games([HADES])
        self.assertEqual(app.media, main.MEDIA_GAMES)
        app.on_running_games([])
        self.assertEqual((app.media, app.game_combo.get(), app.state_entry.get()),
                         (main.MEDIA_READING, "Dune", "Chapter 3"))

    def test_reloading_the_list_stays_on_work(self):
        app = self.app
        app.on_media_selected(main.MEDIA_WORK)
        app.show_database()
        self.assertEqual((app.media, app.console_combo.get()), (main.MEDIA_WORK, "Work"))
        self.assertIn("Coding", app.game_titles)

    def test_only_work_goes_away_when_idle(self):
        self.assertTrue(main.played_on_pc("Work"))
        self.assertFalse(main.played_on_pc("Reading"))

    def test_work_has_no_cover_lookup(self):
        app = self.app
        app.on_media_selected(main.MEDIA_WORK)
        app.find_cover_art()
        self.assertIn("no cover art", app.cover_hint.cget("text"))


class NoGamesTests(AppTestCase):
    def prepare(self):
        os.remove("games_database.xlsx")

    def test_you_can_get_back_to_games(self):
        app = self.app
        app.on_media_selected(main.MEDIA_WORK)
        app.on_media_selected(main.MEDIA_GAMES)
        self.assertEqual((app.media, app.console_combo.get(), app.game_combo.get(), app.details_entry.get()),
                         (main.MEDIA_GAMES, "", "", ""))


class StatsTests(AppTestCase):
    def prepare(self):
        conn = session_log.connect()
        add_session(conn, "Okami", "PS2", datetime(2026, 3, 7, 10), 60)
        add_session(conn, "Dune", "Reading", datetime(2026, 3, 8, 10), 120)
        add_session(conn, "Coding", "Work", datetime(2026, 3, 9, 10), 180)
        conn.close()
        pipeline.run()

    def test_year_review_keeps_them_apart_from_games(self):
        review = stats.year_review(2026, today=date(2026, 12, 31))
        self.assertEqual([g for g, *_ in review['top_games']], ["Okami"])
        self.assertEqual((review['new_games'], review['top_console'][0]), (["Okami"], "PS2"))
        self.assertEqual(review['reading']['top'], [("Dune", 7200)])
        self.assertEqual(review['work']['total'], 3 * 3600)
        text = stats.review_text(review)
        self.assertIn("2h 00m of reading, most of all Dune", text)
        self.assertIn("of work, most of all Coding", text)

    def test_playtime_wording(self):
        app = self.app
        app.show_playtime = True
        self.assertEqual(app.playtime_label("Dune", "Reading"), "2h read")
        self.assertEqual(app.playtime_label("Coding", "Work"), "3h worked")


if __name__ == "__main__":
    unittest.main()

"""Tests for cover art lookup. Run with: python -m unittest discover tests

Wikipedia and AniList are stood in for: nothing here goes online.
"""
import os
import sys
import tempfile
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

import main  # noqa: E402
from app import covers  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402

OKAMI_URL = "https://upload.wikimedia.org/wikipedia/en/b/be/OkamiNTSCcoverFinal.jpg"
BEBOP_URL = "https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx1.png"


def fake_service(search_titles=("Ōkami",), infobox="| image = OkamiNTSCcoverFinal.jpg\n", fail=None):
    """A fetch() answering like Wikipedia and AniList; records what it was asked."""
    asked = []

    def fetch(url, data=None):
        asked.append((url, data))
        if fail:
            raise covers.LookupFailed(fail)
        if data is not None:  # AniList
            return {"data": {"Page": {"media": [
                {"title": {"romaji": "Cowboy Bebop: Tengoku no Tobira", "english": "Cowboy Bebop: The Movie"},
                 "synonyms": [], "format": "MOVIE", "episodes": 1, "siteUrl": "https://anilist.co/anime/5",
                 "coverImage": {"extraLarge": "https://example.com/movie.jpg"}},
                {"title": {"romaji": "Cowboy Bebop", "english": "Cowboy Bebop"}, "synonyms": [],
                 "format": "TV", "episodes": 26, "siteUrl": "https://anilist.co/anime/1",
                 "coverImage": {"extraLarge": BEBOP_URL}}]}}}
        params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if params.get("list") == "search":
            return {"query": {"search": [{"title": t} for t in search_titles]}}
        if params.get("prop") == "revisions":
            return {"query": {"pages": [{"revisions": [{"slots": {"main": {"content": infobox}}}]}]}}
        return {"query": {"pages": [{"imageinfo": [{"url": OKAMI_URL + "?utm_source=x"}]}]}}
    fetch.asked = asked
    return fetch


class MatchTests(unittest.TestCase):
    def test_titles_match(self):
        self.assertTrue(covers.titles_match("Okami", "Ōkami"))
        self.assertTrue(covers.titles_match("Alundra 2: A New Legend Begins", "Alundra 2"))
        self.assertTrue(covers.titles_match("Doom", "Doom (1993 video game)"))
        self.assertFalse(covers.titles_match("ALIVE", "Dead or Alive 6"))
        self.assertFalse(covers.titles_match("Halo 3", "Halo"))  # a single word isn't enough


class FinderTests(unittest.TestCase):
    def test_game_cover_from_the_infobox(self):
        fetch = fake_service()
        found = covers.Finder(fetch).find("Okami")
        self.assertEqual(found["image"], OKAMI_URL)  # tracking parameters dropped
        self.assertEqual(found["source"], "Wikipedia")
        self.assertIn("okami", fetch.asked[0][0].lower())  # only the title is sent

    def test_no_matching_article_or_no_usable_image(self):
        self.assertIsNone(covers.Finder(fake_service(search_titles=["Dead or Alive 6"])).find("ALIVE"))
        self.assertIsNone(covers.Finder(fake_service(infobox="| image = Logo.svg\n")).find("Okami"))
        self.assertIsNone(covers.Finder(fake_service(infobox="| genre = Action\n")).find("Okami"))

    def test_anime_cover_with_episodes(self):
        found = covers.Finder(fake_service()).find("Cowboy Bebop", anime=True)
        self.assertEqual((found["image"], found["episodes"]), (BEBOP_URL, 26))

    def test_failures_are_raised(self):
        with self.assertRaises(covers.LookupFailed):
            covers.Finder(fake_service(fail="offline")).find("Okami")


class CacheTests(unittest.TestCase):
    def test_hits_and_misses_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cover_art.json")
            covers.Cache(path).put("PS2", "Okami", {"image": OKAMI_URL})
            covers.Cache(path).put("PS2", "Aironauts", None)
            self.assertEqual(covers.Cache(path).get("PS2", "Okami"), (True, {"image": OKAMI_URL}))
            self.assertEqual(covers.Cache(path).get("PS2", "Aironauts"), (True, None))
            self.assertEqual(covers.Cache(path).get("PS2", "Hades"), (False, None))

    def test_misses_expire(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = covers.Cache(os.path.join(tmp, "cover_art.json"))
            cache.put("PS2", "Aironauts", None)
            cache.data[cache.key("PS2", "Aironauts")]["when"] -= (covers.MISS_DAYS + 1) * 86400
            self.assertEqual(cache.get("PS2", "Aironauts"), (False, None))


class CoverUITests(AppTestCase):
    def prepare(self):
        with pd.ExcelWriter("games_database.xlsx") as writer:
            pd.DataFrame([{"Game Title": "Okami"}, {"Game Title": "Rez", "Large Image": "https://x/rez.jpg"}]).to_excel(
                writer, sheet_name="PS2", index=False)
            pd.DataFrame([{"Game Title": "Cowboy Bebop", "Activity": "Watching"}]).to_excel(
                writer, sheet_name="Anime 1990s", index=False)

    def use(self, fetch):
        self.app.cover_finder = covers.Finder(fetch)
        return fetch

    def pick(self, title):
        self.app.game_combo.set(title)
        self.app.on_game_selected(None)

    def test_button_fills_the_cover_and_hover_text(self):
        app = self.app
        self.use(fake_service())
        self.pick("Okami")
        app.find_cover_art()
        self.run_background_work()
        self.assertEqual(app.large_image_entry.get(), OKAMI_URL)
        self.assertEqual(app.large_text_entry.get(), "Okami")
        self.assertIn("Wikipedia", app.cover_hint.cget("text"))

        # The second time it comes from the cache, without asking again
        fetch = self.use(fake_service())
        app.large_image_entry.delete(0, "end")
        app.find_cover_art()
        self.assertEqual(app.large_image_entry.get(), OKAMI_URL)
        self.assertEqual(fetch.asked, [])

    def test_anime_cover_fills_the_episode_total(self):
        app = self.app
        self.use(fake_service())
        app.on_media_selected(main.MEDIA_ANIME)
        app.find_cover_art()
        self.run_background_work()
        self.assertEqual(app.large_image_entry.get(), BEBOP_URL)
        self.assertEqual(app.episodes_total_var.get(), "26")

    def test_answer_for_a_title_you_left_is_dropped(self):
        app = self.app
        self.use(fake_service())
        self.pick("Okami")
        app.find_cover_art()
        app.game_combo.set("Something else")
        self.run_background_work()
        self.assertEqual(app.large_image_entry.get(), "")

    def test_failure_is_reported_and_not_cached(self):
        app = self.app
        self.use(fake_service(fail="the service is busy; try again in a minute"))
        self.pick("Okami")
        app.find_cover_art()
        self.run_background_work()
        self.assertIn("busy", app.cover_hint.cget("text"))
        self.assertEqual(app.cover_cache.get("PS2", "Okami"), (False, None))

    def test_automatic_lookup_only_with_the_setting_and_no_image(self):
        app = self.app
        self.pick("Okami")
        self.assertIsNone(app.cover_job)  # setting off
        app.lookup_covers_var.set(True)
        self.pick("Rez")
        self.assertIsNone(app.cover_job)  # already has an image
        app.form_game = None
        self.pick("Okami")
        self.assertIsNotNone(app.cover_job)

    def test_cover_for_the_status_showing_is_sent_straight_away(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        self.use(fake_service())
        self.pick("Okami")
        app.update_presence(quiet=True)
        app.find_cover_art(automatic=True)
        self.run_background_work()
        self.assertEqual(app.rpc.updates, 2)
        self.assertEqual(app.rpc.sent[-1]["large_image"], OKAMI_URL)


if __name__ == "__main__":
    unittest.main()

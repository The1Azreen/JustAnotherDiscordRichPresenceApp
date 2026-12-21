"""Tests for the update checker. Run with: python -m unittest discover tests"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
from app import VERSION, updates  # noqa: E402
from test_detection_ui import AppTestCase  # noqa: E402


def github(release):
    """A fetch that answers the latest-release request with `release` (None: no release yet)."""
    def fetch(url):
        assert url == updates.LATEST_RELEASE_API, url
        return release
    return fetch


RELEASE = {"tag_name": "v9.1", "name": "Big one", "html_url": "https://github.com/x/releases/tag/v9.1",
           "body": "New stuff", "draft": False, "prerelease": False,
           "assets": [{"name": "notes.txt", "browser_download_url": "https://x/notes.txt"},
                      {"name": "JustAnotherDRP.exe", "browser_download_url": "https://x/JustAnotherDRP.exe"}]}


class VersionTests(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(updates.parse_version("v1.2"), (1, 2, 0, 0))
        self.assertEqual(updates.parse_version("1.2.3"), (1, 2, 3, 0))
        for bad in ("", "nightly", "1.2-beta", "v", "1..2"):
            self.assertIsNone(updates.parse_version(bad), bad)
        self.assertTrue(updates.is_newer("1.0.1", "1.0.0"))
        self.assertTrue(updates.is_newer("v1.10", "1.9.9"))
        self.assertFalse(updates.is_newer("1.0", "1.0.0"))
        self.assertFalse(updates.is_newer("0.9", "1.0.0"))
        self.assertFalse(updates.is_newer("beta", "1.0.0"))
        self.assertIsNotNone(updates.parse_version(VERSION))

    def test_newer_release(self):
        found = updates.check(github(RELEASE), current="1.0.0")
        self.assertEqual(found, {'version': "9.1", 'name': "Big one", 'url': RELEASE['html_url'],
                                 'download': "https://x/JustAnotherDRP.exe", 'notes': "New stuff"})

    def test_nothing_newer(self):
        self.assertIsNone(updates.check(github(None), current="1.0.0"))  # no release yet
        self.assertIsNone(updates.check(github(dict(RELEASE, tag_name="v1.0.0")), current="1.0.0"))
        self.assertIsNone(updates.check(github(dict(RELEASE, prerelease=True)), current="1.0.0"))
        self.assertIsNone(updates.check(github(dict(RELEASE, tag_name="latest")), current="1.0.0"))

    def test_long_notes_are_shortened(self):
        found = updates.check(github(dict(RELEASE, body="word " * 500)), current="1.0.0")
        self.assertLessEqual(len(found['notes']), updates.NOTES_LIMIT + 3)
        self.assertTrue(found['notes'].endswith("..."))


class UpdateUITests(AppTestCase):
    FOUND = {'version': "9.1", 'name': "Big one", 'url': "https://github.com/x/releases/tag/v9.1",
             'download': None, 'notes': "New stuff"}

    def check(self, automatic, found=None, problem=None):
        side_effect = updates.CheckFailed(problem) if problem else None
        with mock.patch.object(updates, "check", return_value=found, side_effect=side_effect):
            self.app.check_for_updates(automatic=automatic)
            self.run_background_work()

    def test_automatic_check_notifies_once_per_version(self):
        app = self.app
        with mock.patch.object(app.tray, "notify") as notify, \
                mock.patch.object(main.messagebox, "askyesno") as ask:
            self.check(True, self.FOUND)
            self.check(True, self.FOUND)
        self.assertEqual(notify.call_count, 1)
        ask.assert_not_called()  # no dialog out of the blue
        self.assertTrue(app.update_button.winfo_manager())
        self.assertIn("9.1", app.update_status.cget("text"))
        with open("config.ini", encoding="utf-8") as f:
            self.assertIn("NOTIFIED = 9.1", f.read())

    def test_check_now_offers_the_page(self):
        with mock.patch.object(main.messagebox, "askyesno", return_value=True) as ask, \
                mock.patch.object(main.webbrowser, "open") as open_page:
            self.check(False, self.FOUND)
        self.assertIn("New stuff", ask.call_args[0][1])
        open_page.assert_called_once_with(self.FOUND['url'])

    def test_latest_and_failures(self):
        app = self.app
        self.check(False)
        self.assertFalse(app.update_button.winfo_manager())
        self.assertIn("the latest", app.update_status.cget("text"))
        self.check(False, problem="offline")
        self.assertIn("offline", app.update_status.cget("text"))
        self.assertEqual(str(app.check_now_button.cget("state")), "normal")

    def test_turned_off_doesnt_check(self):
        app = self.app
        app.check_updates_var.set(False)
        with mock.patch.object(app, "check_for_updates") as check, mock.patch.object(app.root, "after"):
            app.update_tick()
        check.assert_not_called()


if __name__ == "__main__":
    unittest.main()

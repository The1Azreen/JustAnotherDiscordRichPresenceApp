"""Tests for backup and restore. Run with: python -m unittest discover tests"""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
from app import app_state, backup  # noqa: E402
from test_detection_ui import AppTestCase  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class BackupFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.data = os.path.join(root, "data")
        self.config = os.path.join(root, "app", "config.ini")
        self.database = os.path.join(root, "app", "games.xlsx")
        write(self.config, "[Discord]\nCLIENT_ID = 1\n")
        write(self.database, "rows")
        write(os.path.join(self.data, "favourites.json"), '[{"name": "Okami", "form": {}}]')
        write(os.path.join(self.data, "instance.lock"), "not backed up")
        self.history = sqlite3.connect(os.path.join(self.data, "sessions.db"))
        self.history.execute("CREATE TABLE events (game TEXT)")
        self.history.execute("INSERT INTO events VALUES ('Okami')")
        self.history.commit()  # left open, as if the app were writing
        self.addCleanup(self.history.close)
        self.zip = os.path.join(root, "backup.zip")

    def test_round_trip(self):
        included = backup.create(self.zip, self.config, self.database, self.data)
        self.assertEqual(included, ["config.ini", "favourites.json", "sessions.db", "games.xlsx"])
        with zipfile.ZipFile(self.zip) as z:
            self.assertNotIn("data/instance.lock", z.namelist())
        self.assertEqual(backup.read_manifest(self.zip)['files'], included)

        write(self.config, "[Discord]\nCLIENT_ID = changed\n")
        write(os.path.join(self.data, "favourites.json"), "[]")
        self.history.execute("DELETE FROM events")
        self.history.commit()
        self.history.close()
        os.remove(self.database)
        restored, database = backup.restore(self.zip, self.config, self.data)
        self.assertEqual(sorted(restored), ["config.ini", "favourites.json", "games.xlsx", "sessions.db"])
        self.assertEqual(database, self.database)
        self.assertIn("CLIENT_ID = 1", read(self.config))
        self.assertIn("Okami", read(os.path.join(self.data, "favourites.json")))
        self.assertEqual(read(self.database), "rows")
        conn = sqlite3.connect(os.path.join(self.data, "sessions.db"))
        self.assertEqual(conn.execute("SELECT game FROM events").fetchall(), [("Okami",)])
        conn.close()

    def test_database_goes_to_the_app_folder_when_its_folder_is_gone(self):
        backup.create(self.zip, self.config, self.database, self.data)
        elsewhere = os.path.join(self.tmp.name, "new place")
        os.makedirs(elsewhere)
        with zipfile.ZipFile(self.zip, "a") as z:  # recorded somewhere that doesn't exist here
            manifest = json.loads(z.read(backup.MANIFEST))
        manifest['database_path'] = os.path.join(self.tmp.name, "gone", "games.xlsx")
        self.rewrite_manifest(manifest)
        _, database = backup.restore(self.zip, self.config, self.data, database_dir=elsewhere)
        self.assertEqual(database, os.path.join(elsewhere, "games.xlsx"))

    def rewrite_manifest(self, manifest, extra=None):
        with zipfile.ZipFile(self.zip) as z:
            entries = {n: z.read(n) for n in z.namelist() if n != backup.MANIFEST}
        entries.update(extra or {})
        with zipfile.ZipFile(self.zip, "w") as z:
            for name, data in entries.items():
                z.writestr(name, data)
            z.writestr(backup.MANIFEST, json.dumps(manifest))

    def test_only_known_files_are_written(self):
        backup.create(self.zip, self.config, None, self.data)
        manifest = backup.read_manifest(self.zip)
        manifest['database'] = "../../evil.xlsx"
        self.rewrite_manifest(manifest, {"database/../../evil.xlsx": b"x", "data/../../evil.json": b"[]"})
        restored, database = backup.restore(self.zip, self.config, self.data)
        self.assertIsNone(database)
        self.assertNotIn("evil.xlsx", restored)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "evil.json")))

    def test_damaged_backup_writes_nothing(self):
        backup.create(self.zip, self.config, None, self.data)
        self.rewrite_manifest(backup.read_manifest(self.zip), {"data/recent_statuses.json": b"{"})
        write(os.path.join(self.data, "favourites.json"), "[]")
        with self.assertRaises(backup.BackupError):
            backup.restore(self.zip, self.config, self.data)
        self.assertEqual(read(os.path.join(self.data, "favourites.json")), "[]")

    def test_not_a_backup(self):
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("hello.txt", "hi")
        with self.assertRaises(backup.BackupError):
            backup.read_manifest(self.zip)
        write(self.zip, "not a zip")
        with self.assertRaises(backup.BackupError):
            backup.read_manifest(self.zip)

    def test_kept_backups_rotate_and_weekly_is_due(self):
        self.assertTrue(backup.auto_due(self.data))
        for day in range(1, 7):
            backup.create_kept(backup.AUTO_PREFIX, backup.AUTO_KEEP, self.config, None, self.data,
                               now=datetime(2026, 12, day))
        names = sorted(os.listdir(os.path.join(self.data, "backups")))
        self.assertEqual(names, [f"auto-2026-12-0{d}-000000.zip" for d in range(3, 7)])
        self.assertFalse(backup.auto_due(self.data))
        self.assertTrue(backup.auto_due(self.data, now=time.time() + 8 * 86400))


class RelaunchTests(unittest.TestCase):
    def test_exe_starts_a_fresh_copy(self):
        with mock.patch.object(main.subprocess, "Popen") as popen, \
                mock.patch.object(main.sys, "frozen", True, create=True), \
                mock.patch.object(main.sys, "executable", r"C:\Apps\JustAnotherDRP.exe"):
            main.relaunch()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [r"C:\Apps\JustAnotherDRP.exe"])
        self.assertEqual(kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], "1")

    def test_script_runs_main_py_again(self):
        with mock.patch.object(main.subprocess, "Popen") as popen:
            main.relaunch()
        self.assertEqual(popen.call_args[0][0], [sys.executable, os.path.abspath(main.__file__)])


class BackupUITests(AppTestCase):
    def test_back_up_and_restore_restarts(self):
        app = self.app
        app_state.save_favourites([{'name': "Okami", 'form': {}}])
        app.save_settings(**{'Discord.CLIENT_ID': "123"})
        out = os.path.join(self.tmp.name, "out", "mine.zip")
        with mock.patch.object(main.filedialog, "asksaveasfilename", return_value=out), \
                mock.patch.object(main.messagebox, "showinfo"):
            app.back_up()
        self.assertIn("games_database.xlsx", backup.read_manifest(out)['files'])

        app_state.save_favourites([])
        with mock.patch.object(main.filedialog, "askopenfilename", return_value=out), \
                mock.patch.object(main.messagebox, "askyesno", return_value=True) as ask, \
                mock.patch.object(main.messagebox, "showinfo"), \
                mock.patch.object(app, "on_closing") as close:
            app.restore_backup()
        self.assertIn("favourites.json", ask.call_args[0][1])
        self.assertEqual(app_state.load_favourites(), [{'name': "Okami", 'form': {}}])
        safety = [n for n in os.listdir(backup.backups_dir()) if n.startswith(backup.SAFETY_PREFIX)]
        self.assertEqual(len(safety), 1)
        self.assertTrue(app.restart_after_close)
        close.assert_called_once()

    def test_restore_cancelled_changes_nothing(self):
        app = self.app
        out = os.path.join(self.tmp.name, "mine.zip")
        backup.create(out, app_state.CONFIG_PATH)
        with mock.patch.object(main.filedialog, "askopenfilename", return_value=out), \
                mock.patch.object(main.messagebox, "askyesno", return_value=False), \
                mock.patch.object(app, "on_closing") as close:
            app.restore_backup()
        close.assert_not_called()
        self.assertTrue(app.session_logger.enabled)
        self.assertFalse(os.path.exists(backup.backups_dir()))

    def test_weekly_backup(self):
        app = self.app
        app.auto_backup_var.set(True)
        self.run_background_work()
        self.assertEqual(len(os.listdir(backup.backups_dir())), 1)


if __name__ == "__main__":
    unittest.main()

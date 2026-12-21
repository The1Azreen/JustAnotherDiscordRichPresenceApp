"""
Backup and restore: your settings, favourites, history and the rest in one zip file.

A backup holds config.ini, the user data folder's files (DATA_FILES, with the
play history copied safely even while it's being written) and, for a local
database, the database file. Google credentials are never included: they're a
secret key, kept where you put them.

Restoring only ever writes the files a backup is known to hold, to their usual
places, and saves a "before restore" backup of what was there first.
"""
import json
import os
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime

from . import VERSION
from .session_log import default_data_dir

APP_NAME = "JustAnotherDRP"
MANIFEST = "manifest.json"
DATA_FILES = ("last_status.json", "recent_statuses.json", "favourites.json", "anime_progress.json",
              "schedule.json", "cover_art.json")
HISTORY = "sessions.db"
CONFIG_ENTRY = "config/config.ini"
DATABASE_DIR = "database/"
SQLITE_HEADER = b"SQLite format 3\x00"
AUTO_PREFIX, SAFETY_PREFIX = "auto-", "before-restore-"
AUTO_KEEP, SAFETY_KEEP = 4, 5
AUTO_EVERY_DAYS = 7
DATABASE_EXTENSIONS = (".xlsx", ".xls", ".csv")


class BackupError(Exception):
    """The file isn't a backup from this app, or couldn't be read or written."""


def backups_dir():
    return os.path.join(default_data_dir(), "backups")


def default_name(now=None):
    return f"{APP_NAME}-backup-{(now or datetime.now()):%Y-%m-%d}.zip"


def _copy_history(source, dest):
    """A consistent copy of the play history, even if the app is writing to it."""
    src = sqlite3.connect(source)
    try:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()


def create(dest, config_path="config.ini", database_path=None, data_dir=None):
    """Write a backup zip to dest. Returns the names of what's in it, e.g. ['config.ini', 'favourites.json']."""
    data_dir = data_dir or default_data_dir()
    included = []
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    tmp = dest + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            if config_path and os.path.isfile(config_path):
                z.write(config_path, CONFIG_ENTRY)
                included.append("config.ini")
            for name in DATA_FILES:
                path = os.path.join(data_dir, name)
                if os.path.isfile(path):
                    z.write(path, f"data/{name}")
                    included.append(name)
            history = os.path.join(data_dir, HISTORY)
            if os.path.isfile(history):
                with tempfile.TemporaryDirectory() as work:
                    copy = os.path.join(work, HISTORY)
                    _copy_history(history, copy)
                    z.write(copy, f"data/{HISTORY}")
                included.append(HISTORY)
            database = None
            if database_path and os.path.isfile(database_path):
                database = os.path.basename(database_path)
                z.write(database_path, DATABASE_DIR + database)
                included.append(database)
            z.writestr(MANIFEST, json.dumps({
                'app': APP_NAME, 'version': VERSION, 'created': int(time.time()),
                'database': database, 'database_path': database_path if database else None,
                'files': included}, indent=1))
        os.replace(tmp, dest)
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise BackupError(f"Couldn't write the backup: {e}") from e
    return included


def read_manifest(path):
    """The backup's manifest ({'created', 'version', 'files', ...}); BackupError if it isn't one of ours."""
    try:
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read(MANIFEST).decode("utf-8"))
    except KeyError as e:
        raise BackupError("This zip file isn't a backup from this app.") from e
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        raise BackupError(f"Couldn't read the backup: {e}") from e
    if not isinstance(manifest, dict) or manifest.get('app') != APP_NAME:
        raise BackupError("This zip file isn't a backup from this app.")
    return manifest


def _write_atomically(data, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".restore-tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _restore_history(data, path):
    """Copy a backup's play history into the database at path, in place.

    SQLite's own copy works while another connection has the file open, which
    replacing the file wouldn't on Windows.
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        source = os.path.join(work, HISTORY)
        with open(source, "wb") as f:
            f.write(data)
        _copy_history(source, path)


def restore(path, config_path="config.ini", data_dir=None, database_dir="."):
    """Put a backup's files back. Returns (names restored, database path written or None).

    The database goes back where it was if that folder exists, else into database_dir.
    """
    data_dir = data_dir or default_data_dir()
    manifest = read_manifest(path)
    restored, database_written = [], None
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            # Read and check everything before writing anything
            files = {}
            for name in DATA_FILES + (HISTORY,):
                if f"data/{name}" in names:
                    files[name] = z.read(f"data/{name}")
            if HISTORY in files and not files[HISTORY].startswith(SQLITE_HEADER):
                raise BackupError("The play history in this backup is damaged.")
            for name in DATA_FILES:
                if name in files:
                    try:
                        json.loads(files[name].decode("utf-8"))
                    except ValueError as e:
                        raise BackupError(f"{name} in this backup is damaged.") from e
            config = z.read(CONFIG_ENTRY) if CONFIG_ENTRY in names else None
            database = manifest.get('database')
            database_data = None
            if (isinstance(database, str) and os.path.basename(database) == database
                    and database.lower().endswith(DATABASE_EXTENSIONS) and DATABASE_DIR + database in names):
                database_data = z.read(DATABASE_DIR + database)
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        raise BackupError(f"Couldn't read the backup: {e}") from e

    try:
        for name, data in files.items():
            target = os.path.join(data_dir, name)
            if name == HISTORY:
                _restore_history(data, target)
            else:
                _write_atomically(data, target)
            restored.append(name)
        if config is not None:
            _write_atomically(config, config_path)
            restored.append("config.ini")
        if database_data is not None:
            original = manifest.get('database_path')
            target = (original if isinstance(original, str) and os.path.basename(original) == database
                      and os.path.isdir(os.path.dirname(os.path.abspath(original)))
                      else os.path.join(database_dir, database))
            _write_atomically(database_data, target)
            restored.append(database)
            database_written = target
    except (OSError, sqlite3.Error) as e:
        if restored:
            raise BackupError(f"Only part of the backup was restored ({', '.join(restored)}): {e}") from e
        raise BackupError(f"Couldn't restore the backup: {e}") from e
    return restored, database_written


def _rotate(folder, prefix, keep):
    """Delete all but the newest `keep` backups starting with prefix."""
    try:
        names = sorted(n for n in os.listdir(folder) if n.startswith(prefix) and n.endswith(".zip"))
    except OSError:
        return
    for name in names[:-keep] if keep else names:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass


def create_kept(prefix, keep, config_path="config.ini", database_path=None, data_dir=None, now=None):
    """A backup in the backups folder named prefix + date and time, keeping the newest `keep` of them."""
    folder = os.path.join(data_dir or default_data_dir(), "backups")
    dest = os.path.join(folder, f"{prefix}{(now or datetime.now()):%Y-%m-%d-%H%M%S}.zip")
    create(dest, config_path, database_path, data_dir)
    _rotate(folder, prefix, keep)
    return dest


def latest_auto(data_dir=None):
    """Unix time of the newest automatic backup, or None."""
    folder = os.path.join(data_dir or default_data_dir(), "backups")
    try:
        times = [os.path.getmtime(os.path.join(folder, n)) for n in os.listdir(folder)
                 if n.startswith(AUTO_PREFIX) and n.endswith(".zip")]
    except OSError:
        return None
    return max(times) if times else None


def auto_due(data_dir=None, now=None):
    latest = latest_auto(data_dir)
    now = time.time() if now is None else now
    return latest is None or now - latest >= AUTO_EVERY_DAYS * 86400

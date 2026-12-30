"""
Main GUI application for Discord Rich Presence Game Selector.
"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import base64
import configparser
import copy
import queue
import io
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from app import VERSION, app_state, autostart, away, backup, covers, database, emulator_detect, episodes, game_detect, hotkeys, media, pipeline, playtime, ratelimit, schedule, single_instance, stats, theme, updates
from app import tray as tray_module
from app.database import GameDatabase
from app.discord_rpc import (DiscordRPC, ACTIVITY_TYPES, STATUS_DISPLAY_TYPES, MAX_BUTTON_LABEL, make_buttons,
                         text_problem, link_problem, button_problems)
from app.session_log import SessionLogger, HEARTBEAT_SECONDS, seconds_since_any_input
import time
from datetime import date, datetime

try:
    # Decodes JPG cover art for the preview; without it the preview shows initials
    from PIL import Image, ImageOps, ImageTk
except ImportError:
    Image = None


TAB_NAMES = ("Presence", "Images", "Buttons", "Stats", "Settings", "Log")
DEFAULT_LOCAL_DB = "games_database.xlsx"
WATCHDOG_MS = 10_000  # how often to check the Discord connection, and retry when it's gone
COVER_DELAY_MS = 1000  # wait this long after a title is picked before looking up its cover
DETECT_MS = 15_000    # how often to look for a running PC game
AWAY_CHECK_MS = 5_000  # how often to check whether you've stepped away (or come back)
SCHEDULE_CHECK_MS = 15_000  # how often to look for a scheduled status that has come due
UPDATE_FIRST_MS = 20_000          # look for a new version this long after startup...
UPDATE_EVERY_MS = 24 * 3600_000   # ...and then once a day
BACKUP_FIRST_MS = 60_000          # make a due weekly backup this long after startup...
BACKUP_EVERY_MS = 6 * 3600_000    # ...or when it comes due while the app runs
APP_ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "app.ico")
MAX_COUNTDOWN_MINUTES = 7 * 24 * 60
PREVIEW_FETCH_DELAY_MS = 600  # download a preview image once the link hasn't changed for this long
COMPACT_FIRST_MS = 30_000          # shrink old play history this long after startup...
COMPACT_EVERY_MS = 24 * 3600_000   # ...and then once a day
LOG_MAX_LINES = 1000               # the Log tab keeps this many recent lines


def countdown_problem(value):
    """Why the countdown input isn't usable, or None. Empty means no countdown."""
    value = str(value or "").strip()
    if not value:
        return None
    try:
        minutes = float(value)
    except ValueError:
        return "Enter a number of minutes, e.g. 90 for an hour and a half."
    if minutes <= 0:
        return "Enter more than 0 minutes, or leave it empty for the elapsed timer."
    if minutes > MAX_COUNTDOWN_MINUTES:
        return f"Enter at most {MAX_COUNTDOWN_MINUTES} minutes (a week)."
    return None


def open_folder(path):
    """Show a folder in Explorer (or the system's file manager)."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            import subprocess
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
    except OSError as e:
        print(f"Could not open {path}: {e}")


def played_on_pc(console):
    """False for a console the app recognises (PS2, Xbox 360, Switch, Saturn...), else True.

    Anime and reading count as not on the PC too: nobody touches the keyboard during an
    episode or a chapter. Work is on the PC.
    """
    return media.kind_of(console) == media.WORK or theme.brand_for(console) == "default"


# The Games / Anime / Work / Reading switch on the Presence tab: which sheets the Console dropdown lists
MEDIA_GAMES, MEDIA_ANIME, MEDIA_WORK, MEDIA_READING = media.GAMES, media.ANIME, media.WORK, media.READING
# mode -> (button, dropdown label, title box label, what one title is called)
MEDIA_LABELS = {
    MEDIA_GAMES: ("Games", "Console", "Game", "game"),
    MEDIA_ANIME: ("Anime", "Decade", "Title", "title"),
    MEDIA_WORK: ("Work", "List", "Task", "task"),
    MEDIA_READING: ("Reading", "List", "Title", "title"),
}


def media_of(console):
    return media.kind_of(console)


ACTIVITY_CHOICES = tuple(ACTIVITY_TYPES)        # "Playing", "Listening to", ...
STATUS_CHOICES = tuple(STATUS_DISPLAY_TYPES)    # "Game name", "State", "Details"
# What happens when a countdown reaches 0
COUNTDOWN_KEEP, COUNTDOWN_ELAPSED, COUNTDOWN_CLEAR = "Keep the status", "Show elapsed time", "Clear the status"
COUNTDOWN_ACTIONS = (COUNTDOWN_KEEP, COUNTDOWN_ELAPSED, COUNTDOWN_CLEAR)

# Console badges from tools/make_badges.py, as linked from the game database. The
# preview reads these from the bundled assets/badges/ folder instead of downloading them.
BADGE_URL = "https://raw.githubusercontent.com/The1Azreen/JustAnotherDiscordRichPresenceApp/main/assets/badges/"
BADGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "badges")
# The Work and Reading pictures from tools/make_scenes.py, read locally the same way
SCENE_DIR = os.path.join(os.path.dirname(BADGE_DIR), "scenes")


def days_text(days):
    return f"{days} day{'s' if days != 1 else ''}"


def short_date(day, today):
    """E.g. "Mon 14 Dec", with the year when it isn't this year."""
    return f"{day:%a} {day.day} {day:%b}" + (f" {day.year}" if day.year != today.year else "")


def long_date(day):
    return f"{day:%A} {day.day} {day:%B}"


def date_range_text(first, last, today):
    """E.g. "12 Mar to 25 Mar", or one date for a one-day streak."""
    def text(day):
        return f"{day.day} {day:%b}" + (f" {day.year}" if day.year != today.year else "")
    return text(first) if first == last else f"{text(first)} to {text(last)}"


def draw_columns(c, buckets, hover=None):
    """Column chart of playtime per bucket (axis label, seconds, tooltip) on canvas c.

    Returns (left, slot width) for working out which column the mouse is over, or None.
    """
    c.delete("all")
    width, height = c.winfo_width(), int(c.cget("height"))
    if width < 50 or not buckets or not any(s for _, s, _ in buckets):
        c.create_text(width / 2, height / 2, text="Nothing to chart yet", fill=theme.TEXT_MUTED,
                      font=theme.FONT_SMALL)
        return None

    left, top, bottom = 34, 18, height - 22
    peak_hours = max(s for _, s, _ in buckets) / 3600
    step = next((n for n in (0.5, 1, 2, 4, 5, 10, 20, 25, 50, 100) if peak_hours / n <= 3), 200)
    ticks = max(1, -int(-peak_hours // step))
    scale_max = ticks * step * 3600

    # Recessive hairline grid with hour labels
    for i in range(ticks + 1):
        y = bottom - (bottom - top) * i / ticks
        c.create_line(left, y, width, y, fill=theme.DIVIDER)
        c.create_text(left - 6, y, text=f"{step * i:g}h", anchor="e", fill=theme.TEXT_MUTED,
                      font=theme.FONT_SMALL)

    n = len(buckets)
    slot = (width - left) / n
    bar = max(2, min(24, slot - 2))
    label_every = 1 if n <= 12 else 5
    peak_index = max(range(n), key=lambda i: buckets[i][1])
    for i, (axis_label, seconds, _) in enumerate(buckets):
        cx = left + slot * i + slot / 2
        x1, x2 = cx - bar / 2, cx + bar / 2
        if seconds > 0:
            # Rounded data-end, square at the baseline
            y = bottom - (bottom - top) * seconds / scale_max
            fill = theme.BLURPLE_HOVER if i == hover else theme.BLURPLE
            radius = min(4, bar / 2)
            if bottom - y > radius * 2:
                theme.round_rect(c, x1, y, x2, bottom, radius, fill=fill)
                c.create_rectangle(x1, y + radius, x2, bottom, fill=fill, outline="")
            else:
                c.create_rectangle(x1, min(y, bottom - 1), x2, bottom, fill=fill, outline="")
            if i == peak_index and hover is None:
                c.create_text(cx, y - 4, text=stats.format_duration(seconds), anchor="s",
                              fill=theme.TEXT, font=theme.FONT_SMALL)
        if i % label_every == 0 or (i == n - 1 and (n - 1) % label_every >= 3):
            c.create_text(cx, bottom + 4, text=axis_label, anchor="n", fill=theme.TEXT_MUTED,
                          font=theme.FONT_SMALL)

    if hover is not None:
        _, seconds, tooltip = buckets[hover]
        text = f"{tooltip}  {stats.format_duration(seconds) if seconds else 'no play'}"
        cx = left + slot * hover + slot / 2
        item = c.create_text(0, 0, text=text, anchor="n", fill=theme.TEXT_STRONG, font=theme.FONT_BODY)
        x1, _, x2, _ = c.bbox(item)
        half = (x2 - x1) / 2
        c.coords(item, min(max(cx, left + half + 8), width - half - 8), 0)
        x1, y1, x2, y2 = c.bbox(item)
        box = c.create_rectangle(x1 - 8, y1, x2 + 8, y2, fill=theme.BG_TERTIARY, outline="")
        c.tag_raise(item, box)
    return left, slot


class DiscordRPCApp:
    """Main application window for Discord Rich Presence."""

    def __init__(self, root, start_minimized=False):
        """Initialize the application."""
        self.root = root
        self.root.title("Discord Rich Presence - Game Selector")
        self.root.geometry("560x760")
        self.root.minsize(540, 560)  # room for six tabs in the pixel font

        # Initialize variables
        self.client_id = None
        self.rpc = None
        self.connected = False
        self.field_vars = []
        self.db = None
        self.start_time = None
        self.use_google_sheets = False
        self.google_sheet_url = ""
        self.credentials_path = ""
        self.idle_minutes = 15
        self.away_enabled = False     # show Away (or clear the status) after no input for a while
        self.away_minutes = away.DEFAULT_MINUTES
        self.away_mode = away.MODE_AWAY
        self.away_text = away.DEFAULT_TEXT
        self.schedule_enabled = False
        self.schedule_entries = schedule.load()  # [{'time', 'days', 'action'}], by time
        self.schedule_checked = datetime.now()   # entries due after this haven't run yet
        self.schedule_pending = None  # a due entry waiting for Discord, or for a detected game to close
        self.check_updates = True     # look for a newer release on GitHub
        self.update_notified = ''     # version a notification was last shown for, so it's shown once
        self.update_found = None      # updates.latest_release() of a newer version, once found
        self.update_checking = False
        self.auto_backup = False      # a backup in the backups folder once a week
        self.show_playtime = False    # add "42h played" to the status
        self.playtime_place = playtime.PLACES[0]
        self.playtime_cache = {}      # (game, console) -> (label or None, time looked up)
        self.playtime_sent = None     # the playtime label Discord was last sent
        self.playtime_tables_at = 0   # when the Stats tables were last brought up to date for it
        self.presence_limit = ratelimit.RateLimit()  # Discord takes 5 status updates every 20 seconds
        self.presence_pending = None  # ('update', kwargs) or ('clear', None) waiting for the limit
        self.presence_job = None      # after() id of the send of presence_pending
        self.backup_running = False
        self.restart_after_close = False  # set by a restore: main() starts the app again
        self.keep_timer = False
        self.auto_connect = False
        self.local_db_path = DEFAULT_LOCAL_DB
        self.want_connection = False  # keep reconnecting until the user disconnects
        self.waiting_for_discord = False  # "Waiting for Discord" already logged
        self.end_time = None          # countdown end (Unix seconds) while a countdown is applied
        self.applied_countdown = None  # minutes of the countdown last applied
        self.finished_end_time = None  # end_time of the countdown whose end was already handled
        self.detect_games = False
        self.detect_emulators = False
        self.minimize_to_tray = False
        self.matcher = None           # game_detect.GameMatcher once Discord's game list is loaded
        self.emulator_matcher = None  # emulator_detect.EmulatorMatcher, loaded with it
        self.matcher_has_list = False  # whether self.matcher has Discord's list (PC games) in it
        self.matcher_loading = False
        self.scan_running = False
        self.detected = None          # {'game', 'prev' status, 'overridden', 'form_before' or 'failed'} while a detected game runs
        self.applying_detected = False
        self.tray_hint_logged = False
        self.hotkeys_enabled = False
        self.hotkey_bindings = dict(hotkeys.DEFAULTS)  # action -> "Ctrl+Alt+F7", or "" for none
        self.hotkeys = hotkeys.Hotkeys(lambda action: self.post(self.on_hotkey, action))
        self.hotkey_rows = {}         # action -> (input box, entry, problem label)
        self.recent_cycle = None      # (recent keys when Next recent game was first pressed, position)
        self.episode_progress = episodes.Progress()  # anime: the episode you're on, per title
        self.episode_loading = False  # filling the episode boxes from saved progress, not from you
        self.applied_episode = None   # (title, episode) last sent, so a new episode restarts the timer
        self.lookup_covers = False    # look up cover art when a title without one is picked
        self.cover_finder = covers.Finder()
        self.cover_cache = covers.Cache()
        self.cover_job = None         # after() id of a waiting automatic lookup
        self.cover_request = 0        # bumped for each lookup, so a late answer for another title is dropped
        self.ui_queue = queue.Queue()  # work handed to the Tk thread by other threads
        self.closing = False
        self.last_status = None       # what was last sent to Discord (see remember_status)
        self.last_applied_fields = None  # presence_fields() when last_status was sent
        self.field_checks = {}        # entry -> function returning a problem message or None
        self.field_hints = {}         # entry -> (input box, hint label, normal hint text)
        self.field_tabs = {}          # entry -> name of the tab it is on
        self.building_tab = None
        self.current_tab = None
        self.game_titles = []      # all titles for the selected console
        self.loaded_game = None    # database row of the selected game
        self.form_game = None      # (title, console) whose details the form holds; see on_game_selected
        self.applied = None        # snapshot of the fields last sent to Discord
        self.reset_buttons = []    # (entry, database column, button)
        self.stats_period = "This month"
        self.recent_statuses = app_state.load_recent_statuses()  # forms of recent games, newest first
        self.favourites = app_state.load_favourites()  # [{'name', 'form'}] you saved, in your order
        self.export_dir = None         # folder of the last stats export, offered again next time
        self.preview_urls = {}     # slot ("large"/"small") -> URL currently shown
        self.preview_photos = {}   # slot -> PhotoImage, kept alive while displayed
        self.image_cache = {}      # URL -> decoded image, or None if it failed to load
        self.preview_fetch_jobs = {}  # slot -> pending after() id of a download waiting for typing to pause
        self.db_loading = False    # a database is loading in the background (see load_database_async)
        self.all_consoles = []     # every sheet, plus Work and Reading; the dropdown lists one mode's
        self.media = MEDIA_GAMES   # Games / Anime / Work / Reading: which sheets the Console dropdown lists
        
        # Load configuration
        self.load_config()

        # Play sessions are logged to the user's app-data folder, not the repo
        # Idle only means "stepped away" for PC games: playing on a console (PS5, Switch...)
        # leaves the PC untouched, so those sessions never pause for idle
        self.session_logger = SessionLogger(idle_minutes=self.idle_minutes,
                                            pauses_when_idle=played_on_pc)
        self.away_watch = away.AwayWatch(self.away_minutes, seconds_since_any_input)
        self.root.after(COMPACT_FIRST_MS, self.compact_history)
        
        # Initialize database based on config
        self.init_database()
        
        # Create UI
        self.create_widgets()
        self.restore_last_status()
        if self.sheet_pending:
            self.load_startup_sheet()

        self.tray = tray_module.Tray(APP_ICON, self.post, on_show=self.show_window,
                                     on_clear=lambda: self.clear_presence(quiet=True), on_quit=self.on_closing,
                                     on_recent=self.apply_recent_status,
                                     on_next_episode=lambda: self.send_next_episode(),
                                     on_favourite=self.apply_favourite)
        self.refresh_tray_recent()
        self.refresh_favourites()
        if self.hotkeys_enabled:
            self.register_hotkeys()
        self.root.bind("<Unmap>", self.on_unmap, add="+")
        self.root.after(200, self.poll_ui_queue)
        if start_minimized:
            self.root.after(300, self.minimize_on_start)
        try:
            autostart.refresh()  # keep the sign-in entry pointing at this copy of the app
        except OSError as e:
            print(f"Could not update the start-with-Windows entry: {e}")
        if self.detect_games or self.detect_emulators:
            self.start_game_detection()
        self.root.after(DETECT_MS, self.detection_tick)
        self.root.after(AWAY_CHECK_MS, self.away_tick)
        self.root.after(SCHEDULE_CHECK_MS, self.schedule_tick)
        self.root.after(UPDATE_FIRST_MS, self.update_tick)
        self.root.after(BACKUP_FIRST_MS, self.backup_tick)

        # Auto-connect if enabled; the watchdog keeps retrying until Discord is up
        if self.auto_connect and self.client_id:
            self.want_connection = True
            self.root.after(500, self.try_reconnect)
        self.root.after(WATCHDOG_MS, self.connection_watchdog)
    
    def load_config(self):
        """Load configuration from config.ini file."""
        config = configparser.ConfigParser()
        
        # Check if config.ini exists, otherwise use example
        if os.path.exists('config.ini'):
            config.read('config.ini')
        elif os.path.exists('config.ini.example'):
            print("config.ini not found, using config.ini.example")
            config.read('config.ini.example')
        else:
            print("No configuration file found")
            return
        
        def get_bool(section, key, default):
            try:
                return config.getboolean(section, key, fallback=default)
            except ValueError:
                print(f"config.ini: [{section}] {key} should be True or False; using {default}")
                return default

        # Load Discord settings
        self.client_id = config.get('Discord', 'CLIENT_ID', fallback='').strip() or None
        if self.client_id == "YOUR_CLIENT_ID_HERE":
            self.client_id = None
            print("Please set your Discord Client ID in config.ini")

        # Load general settings
        self.auto_connect = get_bool('Settings', 'AUTO_CONNECT', False)
        self.keep_timer = get_bool('Settings', 'KEEP_TIMER_ON_SWITCH', False)
        self.detect_games = get_bool('Settings', 'DETECT_GAMES', False)
        self.detect_emulators = get_bool('Settings', 'DETECT_EMULATORS', False)
        self.minimize_to_tray = get_bool('Settings', 'MINIMIZE_TO_TRAY', False)
        self.hotkeys_enabled = get_bool('Hotkeys', 'ENABLED', False)
        self.lookup_covers = get_bool('Settings', 'LOOKUP_COVER_ART', False)
        for action in hotkeys.DEFAULTS:
            self.hotkey_bindings[action] = config.get('Hotkeys', action, fallback=hotkeys.DEFAULTS[action]).strip()
        self.local_db_path = config.get('Settings', 'LOCAL_DATABASE', fallback='').strip() or DEFAULT_LOCAL_DB
        try:
            self.idle_minutes = config.getint('Stats', 'IDLE_MINUTES', fallback=15)
        except ValueError:
            print("config.ini: [Stats] IDLE_MINUTES should be a whole number; using 15")
            self.idle_minutes = 15
        self.away_enabled = get_bool('Away', 'ENABLED', False)
        self.schedule_enabled = get_bool('Schedule', 'ENABLED', False)
        self.check_updates = get_bool('Updates', 'CHECK', True)
        self.auto_backup = get_bool('Backup', 'AUTO', False)
        self.show_playtime = get_bool('Settings', 'SHOW_PLAYTIME', False)
        place = config.get('Settings', 'PLAYTIME_PLACE', fallback=playtime.PLACES[0]).strip()
        self.playtime_place = place if place in playtime.PLACES else playtime.PLACES[0]
        self.update_notified = config.get('Updates', 'NOTIFIED', fallback='').strip()
        minutes = config.get('Away', 'MINUTES', fallback=str(away.DEFAULT_MINUTES)).strip()
        if away.minutes_problem(minutes):
            print(f"config.ini: [Away] MINUTES should be 1 to {away.MAX_MINUTES}; using {away.DEFAULT_MINUTES}")
            minutes = away.DEFAULT_MINUTES
        self.away_minutes = int(minutes)
        mode = config.get('Away', 'MODE', fallback=away.MODE_AWAY).strip()
        self.away_mode = mode if mode in away.MODES else away.MODE_AWAY
        self.away_text = config.get('Away', 'TEXT', fallback=away.DEFAULT_TEXT).strip() or away.DEFAULT_TEXT

        # Load Google Sheets settings
        self.use_google_sheets = get_bool('GoogleSheets', 'USE_GOOGLE_SHEETS', False)
        self.google_sheet_url = config.get('GoogleSheets', 'SHEET_URL', fallback='').strip()
        self.credentials_path = config.get('GoogleSheets', 'CREDENTIALS_PATH', fallback='').strip() or 'credentials.json'

    def save_settings(self, **values):
        """Write settings to config.ini so they survive a restart.

        Keys are 'SECTION.KEY', e.g. save_settings(**{'Discord.CLIENT_ID': '123'}).
        """
        try:
            app_state.save_config({tuple(k.split('.', 1)): v for k, v in values.items()})
        except OSError as e:
            self.log_message(f"WARNING: Could not save settings to config.ini: {e}")
    
    def init_database(self):
        """Initialize the database based on configuration.

        A Google Sheet starts empty and is loaded in the background once the
        window is up (see load_database_async), so a slow connection can't
        hold up startup.
        """
        self.sheet_pending = False
        try:
            if self.use_google_sheets and self.google_sheet_url:
                self.db = GameDatabase(
                    use_google_sheets=True,
                    google_sheet_url=self.google_sheet_url,
                    credentials_path=self.credentials_path,
                    load=False,
                )
                self.sheet_pending = True
            else:
                self.db = GameDatabase(db_path=self.local_db_path)
        except Exception as e:
            print(f"Error initializing database: {e}")
            # Fallback to local database
            self.db = GameDatabase(db_path=self.local_db_path)
            self.use_google_sheets = False
    
    def create_widgets(self):
        """Create all GUI widgets."""
        theme.apply_theme(self.root)
        theme.route_mousewheel(self.root)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        self.build_header()
        self.build_tab_bar()

        # Tab pages live inside one website-style window
        self.main_window = theme.Window(self.root)
        self.main_window.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self.tab_container = tk.Frame(self.main_window.content, bg=theme.BG)
        self.tab_container.pack(fill="both", expand=True)
        self.tab_container.columnconfigure(0, weight=1)
        self.tab_container.rowconfigure(0, weight=1)
        self.tabs = {}
        self.build_presence_tab()
        self.build_images_tab()
        self.build_buttons_tab()
        self.build_stats_tab()
        self.build_settings_tab()
        self.build_log_tab()

        self.build_footer()

        self.show_tab("Presence")
        self.set_connected(False)
        self.tick()
        self.root.after(HEARTBEAT_SECONDS * 1000, self.session_heartbeat)

        # Initial log message
        self.log_message("Application started. Please connect to Discord.")
        if not self.client_id:
            self.log_message("WARNING: Client ID not configured. Please enter your Discord Client ID.")
        no_database_yet = (not self.db.use_google_sheets and self.db.db_path == DEFAULT_LOCAL_DB
                           and not os.path.exists(DEFAULT_LOCAL_DB))
        if self.db.last_error and not no_database_yet:
            self.log_message(f"WARNING: Could not load your game database: {self.db.last_error}")

    def build_header(self):
        """Top bar with avatar, connection status and shortcut icons."""
        header = tk.Frame(self.root, bg=theme.DESKTOP, padx=16, pady=12)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)

        self.avatar = tk.Canvas(header, width=42, height=42, bg=theme.DESKTOP,
                                highlightthickness=0)
        self.avatar_photo = None
        self.draw_avatar()
        self.avatar.grid(row=0, column=0, rowspan=2, padx=(0, 10))

        self.header_title = tk.Label(header, text="Rich Presence Manager", bg=theme.DESKTOP,
                                     fg=theme.BORDER, font=theme.FONT_TITLE)
        self.header_title.grid(row=0, column=1, sticky="sw")
        self.connection_status = tk.Label(header, text="Disconnected", bg=theme.DESKTOP,
                                          fg=theme.TEXT_MUTED, font=theme.FONT_SMALL)
        self.connection_status.grid(row=1, column=1, sticky="nw")

        # Shown once a newer version is found (see on_update_checked)
        self.update_button = theme.FlatButton(header, text="Update available", variant="primary", padx=8, pady=0,
                                              font=theme.FONT_SMALL, command=lambda: self.offer_update())
        self.update_button.grid(row=1, column=1, sticky="e", padx=(0, 6))
        self.update_button.grid_remove()
        theme.FlatButton(header, text="?", variant="ghost", padx=10, pady=2,
                         font=theme.FONT_TITLE,
                         command=self.show_google_sheets_help).grid(row=0, column=3, rowspan=2)
        theme.FlatButton(header, text="⚙", variant="ghost", padx=8, pady=2,
                         font=(theme.SYMBOL, 14),
                         command=lambda: self.show_tab("Settings")).grid(row=0, column=4, rowspan=2, padx=(4, 0))

    def draw_avatar(self, initial=None):
        """Round avatar with a status dot: the Discord user's picture once known."""
        c = self.avatar
        c.delete("all")
        if self.avatar_photo:
            c.create_image(19, 19, image=self.avatar_photo)
            # Mask the square corners with a ring in the header colour
            c.create_oval(-1.5, -1.5, 39.5, 39.5, outline=theme.DESKTOP, width=7)
        else:
            c.create_oval(3, 3, 35, 35, fill=theme.BLURPLE, outline=theme.BORDER, width=2)
            if initial:
                c.create_text(19, 20, text=initial, fill=theme.ACCENT_FG, font=theme.FONT_TITLE)
            else:
                # Drawn rather than a ▶ glyph, which falls back to another font and sits off-centre;
                # the triangle's centroid is nudged right of the circle centre so it looks centred
                c.create_polygon(15, 11, 15, 27, 28, 19, fill=theme.ACCENT_FG, outline="")
        self.status_dot = c.create_oval(26, 26, 41, 41, outline=theme.DESKTOP, width=3,
                                        fill=theme.GREEN if self.connected else theme.OFFLINE)

    def show_discord_user(self, user):
        """Show the connected Discord account in the header, like the Discord client."""
        self.avatar_photo = None
        if not user:
            self.header_title.config(text="Rich Presence Manager")
            self.draw_avatar()
            return
        name = user.get("global_name") or user.get("username") or "Discord user"
        self.header_title.config(text=theme.ellipsize(name, 20))
        self.draw_avatar(initial=name[:1].upper())
        if user.get("avatar") and user.get("id"):
            url = f"https://cdn.discordapp.com/avatars/{user['id']}/{user['avatar']}.png?size=32"
            threading.Thread(target=self.fetch_avatar, args=(url,), daemon=True).start()

    def fetch_avatar(self, url):
        """Download the avatar off the UI thread, then hand it back to Tk."""
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                data = base64.b64encode(response.read())
        except Exception as e:
            print(f"Could not load Discord avatar: {e}")
            return
        self.post(self.set_avatar, data)

    def set_avatar(self, data):
        if not self.connected:
            return
        try:
            self.avatar_photo = tk.PhotoImage(data=data)
        except tk.TclError:
            return
        self.draw_avatar()

    def build_tab_bar(self):
        """Segmented tab buttons under the header."""
        bar = tk.Frame(self.root, bg=theme.DESKTOP, padx=12)
        bar.grid(row=1, column=0, sticky="ew")
        self.tab_buttons = {}
        for i, name in enumerate(TAB_NAMES):
            bar.columnconfigure(i, weight=1, uniform="tabs")
            button = theme.FlatButton(bar, text=name, variant="tab", font=theme.FONT_BUTTON, padx=8,
                                      command=lambda n=name: self.show_tab(n))
            button.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0), pady=(0, 12))
            self.tab_buttons[name] = button

    def show_tab(self, name):
        """Raise the given tab and highlight its button."""
        self.current_tab = name
        self.tabs[name].tkraise()
        self.main_window.set_title(name)
        for tab_name, button in self.tab_buttons.items():
            button.config(variant="tab_active" if tab_name == name else "tab")
        if name == "Stats":
            self.refresh_stats()

    def add_tab(self, name):
        """Create a scrollable tab page and return a Form to fill it."""
        page = theme.ScrollFrame(self.tab_container)
        page.grid(row=0, column=0, sticky="nsew")
        page.inner.configure(padx=24, pady=20)
        self.tabs[name] = page
        self.building_tab = name
        return theme.Form(page.inner)

    def add_field(self, form, label, hint=None, live_preview=True, reset_key=None, check=None):
        """Add a labelled text input to a form and return the entry.

        With reset_key, a button beside the input restores the value from the
        game database after it has been edited. With check, a function of the
        entry's text returning a problem message (or None), problems replace
        the hint in red and block applying the status.
        """
        var = tk.StringVar()
        self.field_vars.append(var)
        if live_preview:
            var.trace_add("write", self.update_preview)
        form.add(theme.section_label(form.body, label), pady=(0, 6))
        holder = tk.Frame(form.body, bg=theme.BG)
        holder.columnconfigure(0, weight=1)
        row = tk.Frame(holder, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        row.grid(row=0, column=0, sticky="ew")
        box, entry = theme.make_entry(row, textvariable=var)
        box.grid(row=0, column=0, sticky="ew")
        if reset_key:
            button = self.icon_button(row, "⟲", command=lambda: self.reset_field(entry, reset_key))
            button.grid(row=0, column=1, sticky="ns", padx=(8, 0))
            self.reset_buttons.append((entry, reset_key, button))
        hint_widget = theme.hint_label(holder, hint or "")
        hint_widget.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        if not hint:
            hint_widget.grid_remove()  # shown only for problems
        form.add(holder, pady=(0, 16))
        self.field_tabs[entry] = self.building_tab
        if check:
            self.field_checks[entry] = check
            self.field_hints[entry] = (box, hint_widget, hint or "")
        return entry

    def add_choice(self, form, label, choices, hint=None):
        """Add a labelled read-only dropdown; returns (variable, hint label)."""
        var = tk.StringVar(value=choices[0])
        form.add(theme.section_label(form.body, label), pady=(0, 6))
        combo = ttk.Combobox(form.body, state='readonly', font=theme.FONT_BODY,
                             values=choices, textvariable=var)
        form.add(combo, pady=(0, 0 if hint is not None else 16))
        hint_widget = None
        if hint is not None:
            hint_widget = form.add(theme.hint_label(form.body, hint), pady=(6, 16))
        var.trace_add("write", self.update_preview)
        return var, hint_widget

    @staticmethod
    def icon_button(parent, glyph, command=None, variant="icon"):
        """Small square button holding a single symbol."""
        return theme.FlatButton(parent, text=glyph, variant=variant, padx=10, pady=0,
                                font=(theme.SYMBOL, 11), command=command)

    def reset_field(self, entry, key):
        """Restore a field to the value stored in the game database."""
        if self.loaded_game:
            entry.delete(0, tk.END)
            entry.insert(0, self.loaded_game.get(key, ''))

    def build_presence_tab(self):
        """Game picker, presence text and a live Discord-style preview."""
        form = self.add_tab("Presence")
        form.add(self.build_preview_card(form.body), pady=(0, 20))
        self.build_favourites_row(form)

        # Games / Anime / Work / Reading switch, styled like the tab bar; Anime needs an anime sheet
        self.media_row = tk.Frame(form.body, bg=theme.BG)
        self.media_buttons = {}
        for column, (mode, (text, *_)) in enumerate(MEDIA_LABELS.items()):
            button = theme.FlatButton(self.media_row, text=text, variant="tab", padx=12, pady=6,
                                      command=lambda m=mode: self.on_media_selected(m))
            button.grid(row=0, column=column, padx=(0, 6))
            self.media_buttons[mode] = button
        form.add(self.media_row, sticky="w", pady=(0, 16))

        # Console dropdown (decades for anime)
        self.console_label = form.add(theme.section_label(form.body, "Console"), pady=(0, 6))
        self.console_combo = ttk.Combobox(form.body, state='readonly', font=theme.FONT_BODY)
        form.add(self.console_combo, pady=(0, 16))
        self.console_combo.bind('<<ComboboxSelected>>', self.on_console_selected)
        # Game box label, renamed to Title for anime
        self.game_label = theme.section_label(form.body, "Game")
        # Populate consoles if available
        try:
            self.set_consoles(self.db.get_consoles() if self.db else [])
        except Exception:
            self.set_consoles([])

        # Game box: pick from the list, or type to filter it
        form.add(self.game_label, pady=(0, 6))
        row = tk.Frame(form.body, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        self.game_combo = ttk.Combobox(row, font=theme.FONT_BODY)
        self.game_combo.grid(row=0, column=0, sticky="ew")
        self.game_check = tk.Label(row, text="✔", bg=theme.BG, fg=theme.BG, font=(theme.SYMBOL, 12))
        self.game_check.grid(row=0, column=1, padx=(8, 0))
        form.add(row)
        self.game_hint = theme.hint_label(form.body, "")
        form.add(self.game_hint, pady=(6, 0))
        self.save_game_button = theme.FlatButton(form.body, text="Add to database", variant="secondary",
                                                 padx=10, pady=4, command=self.save_as_game)
        form.add(self.save_game_button, sticky="w", pady=(10, 0))
        self.build_episode_row(form)
        # Initialize games based on selected console
        initial_console = self.console_combo.get()
        try:
            if initial_console:
                titles = self.sheet_titles(initial_console)
            else:
                titles = self.db.get_all_game_titles()
        except Exception:
            titles = []
        self.set_game_titles(titles)
        self.game_combo.bind('<<ComboboxSelected>>', self.on_game_selected)
        self.game_combo.bind('<KeyRelease>', self.on_game_typed)
        self.game_combo.bind('<Return>', self.on_game_selected)
        self.game_combo.bind('<FocusOut>', self.on_game_selected)

        form.add(theme.divider(form.body), pady=20)

        self.activity_var, _ = self.add_choice(form, "Activity", ACTIVITY_CHOICES,
                                               "The word Discord puts before the name, e.g. "
                                               "\"Watching\" for a stream or VOD.")

        self.details_entry = self.add_field(form, "Details", "The first line shown under the game name.",
                                            reset_key='Details', check=text_problem)
        self.details_url_entry = self.add_field(form, "Details link",
                                                "Optional http(s) link opened by clicking the details line.",
                                                reset_key='Details Link', check=link_problem)
        self.state_entry = self.add_field(form, "State", "The second line, e.g. what you're doing in game.",
                                          reset_key='State', check=text_problem)
        self.state_url_entry = self.add_field(form, "State link",
                                              "Optional http(s) link opened by clicking the state line.",
                                              reset_key='State Link', check=link_problem)

        # Party size: "(1 of 4)" after the state line
        form.add(theme.section_label(form.body, "Party size"), pady=(0, 6))
        row = tk.Frame(form.body, bg=theme.BG)
        self.party_vars = []
        for i in range(2):
            var = tk.StringVar()
            var.trace_add("write", self.update_preview)
            self.party_vars.append(var)
            box, entry = theme.make_entry(row, textvariable=var)
            entry.config(width=5, justify="center")
            box.grid(row=0, column=i * 2)
        tk.Label(row, text="of", bg=theme.BG, fg=theme.TEXT_MUTED, font=theme.FONT_BODY).grid(
            row=0, column=1, padx=10)
        form.add(row, sticky="w")
        form.add(theme.hint_label(form.body, "Optional, e.g. 1 of 4. Leave empty to hide. Shown "
                                             "after the state line."), pady=(6, 16))

        # Which line the member list shows: "Playing Hades" vs "Playing Exploring Kanto"
        self.status_display_var, self.status_hint = self.add_choice(form, "Status shows", STATUS_CHOICES, "")

        form.add(theme.divider(form.body), pady=(4, 20))

        # Show elapsed time toggle
        row = tk.Frame(form.body, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        tk.Label(row, text="Show elapsed time", bg=theme.BG, fg=theme.TEXT_STRONG,
                 font=theme.FONT_BODY).grid(row=0, column=0, sticky="w")
        self.show_time_var = tk.BooleanVar(value=True)
        self.show_time_var.trace_add("write", self.update_preview)
        theme.Toggle(row, variable=self.show_time_var).grid(row=0, column=1, sticky="e")
        form.add(row)
        form.add(theme.hint_label(form.body, "Displays a timer that starts when you apply your status. "
                                             "Also toggled by the ⌛ button below."), pady=(6, 16))
        self.countdown_entry = self.add_field(
            form, "Countdown (minutes)",
            "Optional. Shows time left instead of elapsed time, e.g. 90 for a match or a movie. "
            "It starts when you apply and keeps running when you change other fields.",
            check=countdown_problem)
        self.countdown_action_var, _ = self.add_choice(
            form, "When the countdown ends", COUNTDOWN_ACTIONS,
            "Elapsed time counts from when you applied the status. When the window is in the tray, "
            "the tray icon tells you the countdown is over.")

    def build_episode_row(self, form):
        """Anime only: the episode you're on, of how many, with - and + buttons."""
        self.episode_row = tk.Frame(form.body, bg=theme.BG)
        self.episode_row.columnconfigure(0, weight=1)
        theme.section_label(self.episode_row, "Episode").grid(row=0, column=0, sticky="w", pady=(16, 6))
        row = tk.Frame(self.episode_row, bg=theme.BG)
        row.grid(row=1, column=0, sticky="w")
        self.episode_var, self.episodes_total_var = tk.StringVar(), tk.StringVar()
        self.icon_button(row, "−", command=lambda: self.step_episode(-1)).grid(row=0, column=0, sticky="ns")
        box, self.episode_entry = theme.make_entry(row, textvariable=self.episode_var)
        self.episode_entry.config(width=5, justify="center")
        box.grid(row=0, column=1, padx=(6, 0))
        tk.Label(row, text="of", bg=theme.BG, fg=theme.TEXT_MUTED, font=theme.FONT_BODY).grid(
            row=0, column=2, padx=10)
        box, self.episodes_total_entry = theme.make_entry(row, textvariable=self.episodes_total_var)
        self.episodes_total_entry.config(width=5, justify="center")
        box.grid(row=0, column=3)
        self.icon_button(row, "+", command=lambda: self.step_episode(1)).grid(
            row=0, column=4, sticky="ns", padx=(6, 0))
        theme.hint_label(self.episode_row,
                         "Shown as the state line, e.g. \"Episode 7 of 26\"; the total is optional. "
                         "Your place is kept for each title. Next episode in the tray menu (or its "
                         "hotkey) moves on and sets your status, restarting the timer.").grid(
            row=2, column=0, sticky="ew", pady=(6, 0))
        form.add(self.episode_row)
        for var in (self.episode_var, self.episodes_total_var):
            var.trace_add("write", self.on_episode_changed)
        self.update_episode_row()

    def is_anime_form(self):
        return theme.is_anime(self.console_combo.get())

    def update_episode_row(self):
        """Show the episode boxes for anime only."""
        if not hasattr(self, "episode_row"):
            return  # still building the window
        if self.is_anime_form():
            self.episode_row.grid()
        else:
            self.episode_row.grid_remove()

    def episode_numbers(self):
        """(episode, total) from the boxes, each None when empty or not a number."""
        return episodes.parse_count(self.episode_var.get()), episodes.parse_count(self.episodes_total_var.get())

    def set_episode_boxes(self, episode, total):
        """Fill the boxes without it counting as your change (nothing is saved)."""
        self.episode_loading = True
        try:
            self.episode_var.set(str(episode) if episode else "")
            self.episodes_total_var.set(str(total) if total else "")
        finally:
            self.episode_loading = False
        self.write_episode_state()

    def write_episode_state(self):
        """Put "Episode 7 of 26" in the state line, or take it out when the episode is emptied.

        A state line you wrote yourself stays until you set an episode.
        """
        if not self.is_anime_form():
            return
        episode, total = self.episode_numbers()
        text = episodes.format_state(episode, total)
        current = self.state_entry.get()
        if text and current != text:
            self.state_entry.delete(0, tk.END)
            self.state_entry.insert(0, text)
        elif not text and episodes.is_auto_state(current):
            self.state_entry.delete(0, tk.END)

    def on_episode_changed(self, *_):
        if self.episode_loading:
            return
        self.write_episode_state()
        title = self.game_combo.get().strip()
        if self.is_anime_form() and title:
            self.episode_progress.set(self.console_combo.get(), title, *self.episode_numbers())

    def step_episode(self, step):
        """The - and + buttons: change the episode (your status changes when you apply it)."""
        episode, total = self.episode_numbers()
        if step > 0:
            following = episodes.next_episode(episode, total)
            if following is None:
                self.log_message(f"Episode {total} is the last one")
                return
        else:
            following = max(1, (episode or 1) - 1)
        self.episode_var.set(str(following))

    def load_episode_progress(self):
        """A title was picked: show where you got to, or its episode count from the database."""
        if not self.is_anime_form():
            self.set_episode_boxes(None, None)
            return
        saved = self.episode_progress.get(self.console_combo.get(), self.game_combo.get().strip())
        row_total = episodes.parse_count((self.loaded_game or {}).get('Episodes'))
        episode, total = saved if saved else (None, None)
        self.set_episode_boxes(episode, total or row_total)

    def send_next_episode(self):
        """Tray or hotkey: move to the next episode of the anime in the form and set it as your status."""
        title = self.game_combo.get().strip()
        if not self.is_anime_form() or not title:
            message = "Pick an anime title first"
        else:
            episode, total = self.episode_numbers()
            following = episodes.next_episode(episode, total)
            if following is None:
                message = f"That was the last episode of {title}"
            else:
                self.episode_var.set(str(following))
                label = f"{episodes.format_state(following, total)} · {title}"
                if not self.connected:
                    message = f"Not connected to Discord; {label} is ready in the window"
                elif self.update_presence(quiet=True):
                    message = label
                else:
                    message = f"Couldn't set {label}; see the Log tab"
        self.log_message(message)
        self.tray.notify(message)

    # ------------------------------------------------------------ favourites

    def build_favourites_row(self, form):
        """Pick a favourite to load it, or type a name and Save to keep the form as one."""
        form.add(theme.section_label(form.body, "Favourites"), pady=(0, 6))
        row = tk.Frame(form.body, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        self.favourite_combo = ttk.Combobox(row, font=theme.FONT_BODY)
        self.favourite_combo.grid(row=0, column=0, sticky="ew")
        theme.FlatButton(row, text="★ Save", variant="secondary", padx=10, pady=4,
                         command=lambda: self.save_favourite()).grid(row=0, column=1, sticky="ns", padx=(8, 0))
        self.remove_favourite_button = theme.FlatButton(row, text="Remove", variant="secondary", padx=10, pady=4,
                                                        command=lambda: self.remove_favourite())
        self.remove_favourite_button.grid(row=0, column=2, sticky="ns", padx=(8, 0))
        form.add(row)
        form.add(theme.hint_label(form.body, "Pick one to load it into the form. To keep the form as a "
                                             "favourite, type a name (or leave it empty for the game's) "
                                             "and click Save. The tray menu sets a favourite in one click."),
                 pady=(6, 20))
        self.favourite_combo.bind('<<ComboboxSelected>>', lambda e: self.load_favourite(self.favourite_combo.get()))
        self.favourite_combo.bind('<Return>', lambda e: self.save_favourite())
        self.refresh_favourites()

    def favourite_named(self, name):
        return next((f for f in self.favourites if f['name'] == str(name).strip()), None)

    def refresh_favourites(self):
        """Show the favourites in the dropdown and the tray."""
        names = [f['name'] for f in self.favourites]
        if hasattr(self, "favourite_combo"):
            self.favourite_combo['values'] = names
        if hasattr(self, "tray"):
            self.tray.set_favourites(names)
        self.refresh_schedule()  # entries show when their favourite is gone

    def store_favourites(self):
        try:
            app_state.save_favourites(self.favourites)
        except OSError as e:
            self.log_message(f"WARNING: Could not save your favourites: {e}")
        self.refresh_favourites()

    def save_favourite(self):
        """Keep the form as a favourite, under the name typed (or the game's name)."""
        form = self.form_state()
        if not (form.get('game', '').strip() or form.get('details', '').strip() or form.get('state', '').strip()):
            self.log_message("Nothing to save as a favourite: pick a game or fill in the text first")
            return
        name = self.favourite_combo.get().strip() or self.recent_label(form)
        existing = self.favourite_named(name)
        if existing and existing['form'] != form and not messagebox.askyesno(
                "Replace favourite?", f"You already have a favourite called {name}.\n\n"
                                      "Replace it with what's in the form?"):
            return
        if not existing and len(self.favourites) >= app_state.FAVOURITES_LIMIT:
            messagebox.showinfo("Favourites full", f"You can keep up to {app_state.FAVOURITES_LIMIT} "
                                                   "favourites. Remove one to make room.")
            return
        self.favourites = app_state.put_favourite(self.favourites, name, copy.deepcopy(form))
        self.store_favourites()
        self.favourite_combo.set(name)
        self.log_message(f"{'Updated' if existing else 'Saved'} favourite: {name}")

    def load_favourite(self, name):
        """Picked from the dropdown: fill the form (Apply status sends it, like any edit)."""
        favourite = self.favourite_named(name)
        if favourite is None:
            return
        self.restore_form(copy.deepcopy(favourite['form']))
        self.update_preview()
        self.log_message(f"Loaded favourite: {favourite['name']}")

    def remove_favourite(self):
        favourite = self.favourite_named(self.favourite_combo.get())
        if favourite is None:
            self.log_message("Pick the favourite to remove first")
            return
        if not messagebox.askyesno("Remove favourite?", f"Remove {favourite['name']} from your favourites?"):
            return
        self.favourites = [f for f in self.favourites if f is not favourite]
        self.store_favourites()
        self.favourite_combo.set("")
        self.log_message(f"Removed favourite: {favourite['name']}")

    def apply_favourite(self, name):
        """Chosen from the tray: fill the form with a favourite and set it as your status."""
        favourite = self.favourite_named(name)
        if favourite is not None:
            self.favourite_combo.set(favourite['name'])
            self.apply_saved_form(favourite['form'], favourite['name'])

    # ------------------------------------------------------------ cover art lookup

    def schedule_cover_lookup(self):
        """With the setting on, look up a cover for the title in the form if it has none.

        Waits a moment, so going through titles with the arrow keys asks only once.
        """
        if self.cover_job is not None:
            self.root.after_cancel(self.cover_job)
            self.cover_job = None
        if media_of(self.console_combo.get()) == MEDIA_WORK:
            return  # a task has no cover
        enabled = getattr(self, "lookup_covers_var", None)  # Settings is built after Presence
        if (enabled is not None and enabled.get() and self.game_combo.get().strip()
                and not media.has_cover(self.large_image_entry.get())):
            self.cover_job = self.root.after(COVER_DELAY_MS, lambda: self.find_cover_art(automatic=True))

    def find_cover_art(self, automatic=False):
        """Look up the cover for the title in the form, off the UI thread.

        Clicking the button asks again even after nothing was found before; the
        automatic lookup goes by the cache.
        """
        self.cover_job = None
        title, console = self.game_combo.get().strip(), self.console_combo.get().strip()
        if not title:
            if not automatic:
                self.cover_hint.config(text="Pick or type a title first.")
            return
        kind = media_of(console)
        if kind == MEDIA_WORK:
            self.cover_hint.config(text="Work has no cover art to look up. Paste an image link instead.")
            return
        known, found = self.cover_cache.get(console, title)
        if known and (found or automatic):
            self.on_cover_found(title, console, found, automatic, None)
            return
        self.cover_request += 1
        request = self.cover_request
        if not automatic:
            self.find_cover_button.config(state=tk.DISABLED)
            self.cover_hint.config(text=f"Looking up {title}...")

        def lookup():
            try:
                result, problem = self.cover_finder.find(
                    title, anime=kind == MEDIA_ANIME, book=kind == MEDIA_READING), None
            except covers.LookupFailed as e:
                result, problem = None, str(e)
            except Exception as e:  # an answer in a shape we don't expect
                result, problem = None, f"{type(e).__name__}: {e}"
            self.post(self.on_cover_lookup_done, request, title, console, result, automatic, problem)
        threading.Thread(target=lookup, daemon=True).start()

    def on_cover_lookup_done(self, request, title, console, found, automatic, problem):
        if problem is None:
            self.cover_cache.put(console, title, found)
        if request != self.cover_request:
            return  # another lookup has started since
        self.find_cover_button.config(state=tk.NORMAL)
        self.on_cover_found(title, console, found, automatic, problem)

    def on_cover_found(self, title, console, found, automatic, problem):
        """Fill the cover in, if the form still shows that title without one."""
        if problem:
            self.cover_hint.config(text=f"Couldn't look up cover art: {problem}")
            self.log_message(f"WARNING: Couldn't look up cover art for {title}: {problem}")
            return
        if not found:
            self.cover_hint.config(text=f"No cover art found for {title}.")
            if not automatic:
                self.log_message(f"No cover art found for {title}")
            return
        if (self.game_combo.get().strip(), self.console_combo.get().strip()) != (title, console):
            return  # you've moved on to another title
        if automatic and media.has_cover(self.large_image_entry.get()):
            return  # you've put an image in meanwhile
        # Showing this title with nothing else changed: send the cover straight away
        resend = (self.connected and self.applied is not None and self.applied[0] == title
                  and self.presence_fields() == self.applied)
        self.large_image_entry.delete(0, tk.END)
        self.large_image_entry.insert(0, found['image'])
        if not self.large_text_entry.get().strip() and len(title) >= 2:
            self.large_text_entry.insert(0, title)
        if found.get('episodes') and self.is_anime_form() and not self.episodes_total_var.get().strip():
            self.episodes_total_var.set(str(found['episodes']))
        where = found.get('source') or "the web"
        self.cover_hint.config(text=f"Cover art from {where}. Save to database keeps it.")
        self.log_message(f"Cover art for {title} from {where}")
        if resend:
            self.update_presence(quiet=True)

    def build_preview_card(self, parent):
        """Window mimicking the 'Playing' activity on a Discord profile."""
        window = theme.Window(parent, "Playing")
        self.preview_window = window
        card = tk.Frame(window.content, bg=theme.CARD, padx=14, pady=12)
        card.pack(fill="both", expand=True)
        card.columnconfigure(1, weight=1)

        self.preview_art = tk.Canvas(card, width=72, height=72, bg=theme.CARD, highlightthickness=0)
        self.preview_art.create_rectangle(1, 1, 64, 64, fill=theme.BLURPLE, outline=theme.BORDER, width=2)
        self.preview_initials = self.preview_art.create_text(33, 33, text="?", fill=theme.ACCENT_FG,
                                                             font=theme.FONT_DISPLAY)
        # Cover art and console badge, filled in from the image URLs by show_preview_image()
        self.preview_large_image = self.preview_art.create_image(33, 33, state="hidden")
        self.preview_small = self.preview_art.create_oval(46, 46, 70, 70, fill=theme.BG_TERTIARY,
                                                          outline=theme.BORDER, width=2)
        self.preview_small_image = self.preview_art.create_image(58, 58, state="hidden")
        self.preview_art.grid(row=1, column=0, sticky="nw", padx=(0, 10))

        text = tk.Frame(card, bg=theme.CARD)
        text.grid(row=1, column=1, sticky="nsew")
        self.preview_title = tk.Label(text, bg=theme.CARD, fg=theme.TEXT_STRONG, anchor="w",
                                      font=theme.FONT_BODY_LARGE)
        self.preview_details = tk.Label(text, bg=theme.CARD, fg=theme.TEXT, anchor="w",
                                        font=theme.FONT_BODY)
        self.preview_state = tk.Label(text, bg=theme.CARD, fg=theme.TEXT, anchor="w",
                                      font=theme.FONT_BODY)
        self.preview_timer = tk.Label(text, bg=theme.CARD, fg=theme.GREEN, anchor="w",
                                      font=theme.FONT_BUTTON)
        for row, label in enumerate((self.preview_title, self.preview_details,
                                     self.preview_state, self.preview_timer)):
            label.grid(row=row, column=0, sticky="w")

        # Link buttons stacked under the activity, as Discord shows them
        self.preview_button_labels = []
        for row in range(2):
            label = tk.Label(card, bg=theme.BG_TERTIARY, fg=theme.TEXT_STRONG, font=theme.FONT_BUTTON,
                             pady=6, relief="raised", bd=2)
            label.grid(row=2 + row, column=0, columnspan=2, sticky="ew", pady=(8 if row == 0 else 4, 0))
            label.grid_remove()
            self.preview_button_labels.append(label)
        return window

    def build_images_tab(self):
        """Asset key and hover text inputs."""
        form = self.add_tab("Images")
        form.add(theme.hint_label(form.body,
                                  "Use a direct image link (PNG or JPG, not SVG), or the key of an Art "
                                  "Asset uploaded under Rich Presence in the Developer Portal."),
                 pady=(0, 20))
        self.large_image_entry = self.add_field(form, "Large image (URL or asset key)",
                                                reset_key='Large Image')
        self.find_cover_button = theme.FlatButton(form.body, text="Find cover art", variant="secondary",
                                                  padx=10, pady=4, command=lambda: self.find_cover_art())
        form.add(self.find_cover_button, sticky="w", pady=(0, 6))
        self.cover_hint = theme.hint_label(form.body, "Looks up the game or book on Wikipedia, or the anime on "
                                                      "AniList (with its episode count). Only the title is sent.")
        form.add(self.cover_hint, pady=(0, 16))
        self.large_text_entry = self.add_field(form, "Large image text",
                                               "Shown when hovering over the large image.",
                                               reset_key='Large Image Text', check=text_problem)
        self.large_url_entry = self.add_field(form, "Large image link",
                                              "Optional http(s) link opened by clicking the large image.",
                                              reset_key='Large Image Link', check=link_problem)
        form.add(theme.divider(form.body), pady=(4, 20))
        self.small_image_entry = self.add_field(form, "Small image (URL or asset key)",
                                                "Shown as a badge in the corner of the large image.",
                                                reset_key='Small Image')
        self.small_text_entry = self.add_field(form, "Small image text",
                                               "Shown when hovering over the small image.",
                                               reset_key='Small Image Text', check=text_problem)
        self.small_url_entry = self.add_field(form, "Small image link",
                                              "Optional http(s) link opened by clicking the small image.",
                                              reset_key='Small Image Link', check=link_problem)

    def build_buttons_tab(self):
        """Up to two link buttons shown under the activity."""
        form = self.add_tab("Buttons")
        form.add(theme.hint_label(form.body,
                                  f"Up to two buttons under your status. Each needs a label (up to "
                                  f"{MAX_BUTTON_LABEL} characters) and an http(s) link; leave both empty to "
                                  f"hide it. Discord may not show your own buttons to you, so check from "
                                  f"another account."),
                 pady=(0, 20))
        self.button_entries = []
        for n in (1, 2):
            if n > 1:
                form.add(theme.divider(form.body), pady=(4, 20))
            pair = []  # filled below; each check looks at both halves of its button
            label = self.add_field(form, f"Button {n} label", reset_key=f'Button {n} Label',
                                   check=lambda _, p=pair: button_problems(p[0].get(), p[1].get())[0])
            url = self.add_field(form, f"Button {n} link", reset_key=f'Button {n} URL',
                                 check=lambda _, p=pair: button_problems(p[0].get(), p[1].get())[1])
            pair.extend((label, url))
            self.button_entries.append((label, url))

    def presence_buttons(self):
        """Complete buttons from the Buttons tab, in Discord's format, or None."""
        return make_buttons((label.get(), url.get()) for label, url in self.button_entries)

    def build_stats_tab(self):
        """Playtime dashboard built from the logged sessions."""
        form = self.add_tab("Stats")

        segment = tk.Frame(form.body, bg=theme.BG)
        self.period_buttons = {}
        for i, period in enumerate(stats.PERIODS):
            segment.columnconfigure(i, weight=1, uniform="period")
            button = theme.FlatButton(segment, text=period, variant="tab", font=theme.FONT_BUTTON, padx=6,
                                      command=lambda p=period: self.select_stats_period(p))
            button.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            self.period_buttons[period] = button
        form.add(segment, pady=(0, 20))

        self.stats_headline = tk.Label(form.body, bg=theme.BG, fg=theme.TEXT_STRONG, anchor="w",
                                       justify="left", font=theme.FONT_BODY_LARGE, wraplength=470)
        form.add(self.stats_headline, pady=(0, 16))

        tiles = tk.Frame(form.body, bg=theme.BG)
        self.stat_values = {}
        for i, name in enumerate(("Total", "Sessions", "Avg session")):
            tiles.columnconfigure(i, weight=1, uniform="tiles")
            tile = tk.Frame(tiles, bg=theme.CARD, padx=12, pady=10)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            theme.section_label(tile, name, bg=theme.CARD).pack(anchor="w")
            value = tk.Label(tile, bg=theme.CARD, fg=theme.TEXT_STRONG, font=theme.FONT_TITLE, anchor="w")
            value.pack(anchor="w", pady=(8, 0))
            self.stat_values[name] = value
        form.add(tiles, pady=(0, 8))

        # Streaks are about every day you've played, whatever the period
        streak_row = tk.Frame(form.body, bg=theme.BG)
        self.streak_values = {}
        for i, name in enumerate(("Current streak", "Longest streak")):
            streak_row.columnconfigure(i, weight=1, uniform="streaks")
            tile, value, note = self.stat_tile(streak_row, name)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            self.streak_values[name] = (value, note)
        form.add(streak_row, pady=(0, 12))
        self.review_button = theme.FlatButton(form.body, text=f"★ Your {date.today().year} in review",
                                              variant="secondary", command=lambda: self.show_year_review())
        form.add(self.review_button, sticky="w", pady=(0, 24))

        self.chart_title = theme.section_label(form.body, "Playtime per day")
        form.add(self.chart_title, pady=(0, 8))
        self.chart = tk.Canvas(form.body, height=170, bg=theme.BG, highlightthickness=0)
        form.add(self.chart, pady=(0, 24))
        self.chart_buckets = []
        self.chart_geometry = None
        self.chart.bind("<Configure>", lambda e: self.draw_chart())
        self.chart.bind("<Motion>", self.on_chart_hover)
        self.chart.bind("<Leave>", lambda e: self.draw_chart())

        form.add(theme.section_label(form.body, "Top games"), pady=(0, 8))
        self.top_games_frame = tk.Frame(form.body, bg=theme.BG)
        self.top_games_frame.columnconfigure(0, weight=1)
        form.add(self.top_games_frame, pady=(0, 24))

        form.add(theme.section_label(form.body, "Recent sessions"), pady=(0, 8))
        self.recent_frame = tk.Frame(form.body, bg=theme.BG)
        self.recent_frame.columnconfigure(0, weight=1)
        form.add(self.recent_frame, pady=(0, 20))

        self.export_button = theme.FlatButton(form.body, text="Export CSV", variant="secondary",
                                              command=self.export_stats)
        form.add(self.export_button, sticky="w")
        self.export_hint = theme.hint_label(form.body, "")
        form.add(self.export_hint, pady=(6, 20))
        self.refresh_export_hint()

        form.add(theme.divider(form.body), pady=(0, 16))
        idle = (f"PC games pause after {self.idle_minutes} minutes without keyboard, mouse or "
                f"Xbox-style controller input (console games don't pause)"
                if self.idle_minutes else "do not pause when idle")
        form.add(theme.hint_label(form.body,
                                  f"Sessions are logged automatically while your presence is set, and {idle}. "
                                  f"Stored locally at {self.session_logger.db_path}"))
        self.refresh_period_buttons()

    def select_stats_period(self, period):
        self.stats_period = period
        self.refresh_period_buttons()
        self.refresh_export_hint()
        self.refresh_stats()

    def refresh_export_hint(self):
        self.export_hint.config(
            text=f"Saves your sessions and daily playtime {stats.PERIOD_PHRASES[self.stats_period]} as two "
                 f"CSV files you can open in Excel or Google Sheets.")

    def export_stats(self):
        """Save the selected period's sessions and daily totals as CSV files in a folder you pick."""
        folder = filedialog.askdirectory(title="Choose a folder for the CSV files",
                                         initialdir=self.export_dir or os.path.expanduser("~/Documents"),
                                         mustexist=True)
        if not folder:
            return
        self.export_dir = folder
        paths = stats.export_paths(folder, self.stats_period)
        existing = [os.path.basename(p) for p in paths if os.path.exists(p)]
        if existing and not messagebox.askyesno(
                "Replace files?", "These files are already in that folder:\n\n" + "\n".join(existing) +
                                  "\n\nReplace them?"):
            return
        try:
            pipeline.run(self.session_logger.db_path, current_run=self.session_logger.run_id)
            stats.export_csv(folder, self.stats_period, self.session_logger.db_path)
        except PermissionError:
            messagebox.showerror("Couldn't export", "A file with the same name is open in another program, "
                                                    "probably Excel.\n\nClose it there and try again.")
            return
        except Exception as e:
            self.log_message(f"ERROR: Could not export stats: {e}")
            messagebox.showerror("Couldn't export", f"Could not export your stats:\n\n{e}")
            return
        names = ", ".join(os.path.basename(p) for p in paths)
        self.log_message(f"Exported stats to {folder}: {names}")
        if messagebox.askyesno("Exported", f"Saved {names} in\n{folder}\n\nOpen the folder?"):
            open_folder(folder)

    def refresh_period_buttons(self):
        for period, button in self.period_buttons.items():
            button.config(variant="tab_active" if period == self.stats_period else "tab")

    def session_heartbeat(self):
        """Once a minute: keep the session log alive and the Stats tab fresh."""
        was_active = self.session_logger.active
        self.session_logger.heartbeat()
        if was_active and not self.session_logger.active:
            self.log_message(f"Session paused: idle for {self.idle_minutes}+ minutes")
        elif not was_active and self.session_logger.active:
            self.log_message("Session resumed")
        if self.current_tab == "Stats":
            self.refresh_stats()
        try:
            self.refresh_playtime()
        except Exception as e:  # stats trouble mustn't stop the heartbeat
            self.log_message(f"WARNING: Couldn't update your playtime: {e}")
        self.root.after(HEARTBEAT_SECONDS * 1000, self.session_heartbeat)

    def compact_history(self):
        """Shrink old play history in the background (the stats stay the same); repeats daily."""
        if not self.session_logger.enabled:
            return
        db_path, run_id = self.session_logger.db_path, self.session_logger.run_id

        def work():
            try:
                removed = pipeline.compact(db_path, keep_run=run_id)
                if removed:
                    print(f"Compacted play history: {removed} rows removed")
            except Exception as e:  # e.g. the file is busy; try again tomorrow
                print(f"Could not compact play history: {e!r}")
        threading.Thread(target=work, daemon=True).start()
        self.root.after(COMPACT_EVERY_MS, self.compact_history)

    def refresh_stats(self):
        """Rebuild the derived tables and redraw the Stats tab."""
        try:
            pipeline.run(self.session_logger.db_path, current_run=self.session_logger.run_id)
            summary = stats.summarize(self.stats_period, self.session_logger.db_path)
        except Exception as e:
            self.log_message(f"ERROR: Failed to load stats - {e}")
            return

        self.stats_headline.config(text=summary["headline"] or
                                   "No sessions yet. Set your presence for a game and your playtime "
                                   "will show up here.")
        self.stat_values["Total"].config(text=stats.format_duration(summary["total"]))
        self.stat_values["Sessions"].config(text=str(summary["session_count"]))
        self.stat_values["Avg session"].config(text=stats.format_duration(summary["avg_session"]))

        self.show_streaks()
        self.chart_title.config(text="PLAYTIME PER MONTH" if self.stats_period == "All time"
                                else "PLAYTIME PER DAY")
        self.chart_buckets = summary["buckets"]
        self.draw_chart()
        self.fill_top_games(summary["top_games"][:5])
        self.fill_recent(summary["recent"])

    def draw_chart(self, hover=None):
        self.chart_geometry = draw_columns(self.chart, self.chart_buckets, hover)

    def on_chart_hover(self, event):
        if not self.chart_geometry:
            return
        left, slot = self.chart_geometry
        index = int((event.x - left) // slot)
        self.draw_chart(hover=index if 0 <= index < len(self.chart_buckets) else None)

    def fill_top_games(self, games, frame=None, empty="No games played in this period."):
        """Ranked list of the most played games with proportional bars."""
        frame = frame or self.top_games_frame
        for child in frame.winfo_children():
            child.destroy()
        if not games:
            theme.hint_label(frame, empty).grid(sticky="w")
            return
        peak = games[0][2] or 1
        for row, (game, console, seconds) in enumerate(games):
            name = theme.ellipsize(game, 30) + (f"  ·  {console}" if console else "")
            tk.Label(frame, text=name, bg=theme.BG, fg=theme.TEXT, anchor="w",
                     font=theme.FONT_BODY).grid(row=row * 2, column=0, sticky="w")
            tk.Label(frame, text=stats.format_duration(seconds), bg=theme.BG,
                     fg=theme.TEXT_STRONG, font=theme.FONT_BODY).grid(row=row * 2, column=1, sticky="e")
            track = tk.Canvas(frame, height=6, bg=theme.BG, highlightthickness=0)
            track.grid(row=row * 2 + 1, column=0, columnspan=2, sticky="ew", pady=(2, 10))
            track.bind("<Configure>", lambda e, t=track, f=seconds / peak: self.draw_track(t, f))

    @staticmethod
    def draw_track(canvas, fraction):
        canvas.delete("all")
        width = canvas.winfo_width()
        theme.round_rect(canvas, 0, 0, width, 6, 3, fill=theme.BG_TERTIARY)
        theme.round_rect(canvas, 0, 0, max(6, width * fraction), 6, 3, fill=theme.BLURPLE)

    @staticmethod
    def stat_tile(parent, name):
        """A card with a small heading, a big value and a note under it: (tile, value, note)."""
        tile = tk.Frame(parent, bg=theme.CARD, padx=12, pady=10)
        theme.section_label(tile, name, bg=theme.CARD).pack(anchor="w")
        value = tk.Label(tile, bg=theme.CARD, fg=theme.TEXT_STRONG, font=theme.FONT_TITLE, anchor="w")
        value.pack(anchor="w", pady=(8, 0))
        note = tk.Label(tile, bg=theme.CARD, fg=theme.TEXT_MUTED, font=theme.FONT_SMALL, anchor="w",
                        justify="left", wraplength=200)
        note.pack(anchor="w", pady=(4, 0))
        return tile, value, note

    def show_streaks(self):
        """Days in a row with playtime: the run you're on and your best ever."""
        today = date.today()
        try:
            streak = stats.streak_summary(self.session_logger.db_path, today)
        except Exception as e:
            self.log_message(f"ERROR: Failed to work out your streaks - {e}")
            return
        value, note = self.streak_values["Current streak"]
        value.config(text=days_text(streak['current']))
        if not streak['current']:
            note.config(text="Play today to start one")
        elif streak['current_end'] < today:
            note.config(text="Play today to keep it going")
        else:
            note.config(text=f"Since {short_date(streak['current_start'], today)}")
        value, note = self.streak_values["Longest streak"]
        value.config(text=days_text(streak['longest']))
        note.config(text=date_range_text(streak['longest_start'], streak['longest_end'], today)
                    if streak['longest'] else "")

    def show_year_review(self, year=None):
        """Open (or bring back) the Year in review window, on a year (this year by default)."""
        window = getattr(self, "review_window", None)
        if window is not None and window.winfo_exists():
            window.deiconify()
            window.lift()
            if year is not None:
                self.review_year_var.set(str(year))
            return
        window = self.review_window = tk.Toplevel(self.root)
        window.title("Year in review")
        window.geometry("540x760")
        window.configure(bg=theme.BG)
        theme.apply_dark_title_bar(window)

        bar = tk.Frame(window, bg=theme.BG)
        bar.pack(side=tk.BOTTOM, fill=tk.X, padx=16, pady=12)
        theme.FlatButton(bar, text="Close", command=window.destroy).pack(side=tk.RIGHT)
        self.review_copy_button = theme.FlatButton(bar, text="Copy summary", variant="secondary",
                                                   command=lambda: self.copy_year_review())
        self.review_copy_button.pack(side=tk.RIGHT, padx=(0, 8))

        page = theme.ScrollFrame(window)
        page.pack(fill=tk.BOTH, expand=True)
        page.inner.configure(padx=24, pady=20)
        page.inner.columnconfigure(0, weight=1)
        top = tk.Frame(page.inner, bg=theme.BG)
        top.columnconfigure(0, weight=1)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        tk.Label(top, text="Year in review", bg=theme.BG, fg=theme.BORDER, font=theme.FONT_TITLE).grid(
            row=0, column=0, sticky="w")
        try:
            years = stats.review_years(self.session_logger.db_path)
        except Exception as e:
            self.log_message(f"ERROR: Failed to load stats - {e}")
            years = [date.today().year]
        self.review_year_var = tk.StringVar(value=str(year or years[0]))
        ttk.Combobox(top, state='readonly', font=theme.FONT_BODY, width=6, values=[str(y) for y in years],
                     textvariable=self.review_year_var).grid(row=0, column=1, sticky="e")
        self.review_body = tk.Frame(page.inner, bg=theme.BG)
        self.review_body.columnconfigure(0, weight=1)
        self.review_body.grid(row=1, column=0, sticky="ew")
        self.review_year_var.trace_add("write", lambda *_: self.fill_year_review())
        self.fill_year_review()

    def fill_year_review(self):
        """Show the chosen year in the Year in review window."""
        year = int(self.review_year_var.get())
        try:
            pipeline.run(self.session_logger.db_path, current_run=self.session_logger.run_id)
            review = stats.year_review(year, self.session_logger.db_path)
        except Exception as e:
            self.log_message(f"ERROR: Failed to load stats - {e}")
            return
        self.review = review
        body = self.review_body
        for child in body.winfo_children():
            child.destroy()
        form = theme.Form(body)
        today = date.today()
        if not review['total']:
            form.add(theme.hint_label(body, f"Nothing logged in {year} yet. Set your presence for a game "
                                            "and it counts towards your year."))
            return

        form.add(tk.Label(body, text=f"{stats.format_duration(review['total'])} played", bg=theme.BG,
                          fg=theme.TEXT_STRONG, font=theme.FONT_TITLE, anchor="w"))
        games = review['games_count']
        sub = (f"On {review['days_played']} of {review['days_in_year']} days, in {review['sessions']} "
               f"session{'s' if review['sessions'] != 1 else ''}")
        if games:
            sub += f", across {games} game{'s' if games != 1 else ''} ({len(review['new_games'])} new)"
        form.add(theme.hint_label(body, sub + "."), pady=(6, 16))

        tiles = tk.Frame(body, bg=theme.BG)
        cards = []
        streak = review['streak']
        if streak['longest']:
            cards.append(("Longest streak", days_text(streak['longest']),
                          date_range_text(streak['longest_start'], streak['longest_end'], today)))
        session = review['longest_session']
        if session:
            cards.append(("Longest session", stats.format_duration(session['seconds']),
                          f"{theme.ellipsize(session['game'], 26)}, {short_date(session['day'], today)}"))
        if review['biggest_day']:
            day, seconds = review['biggest_day']
            cards.append(("Biggest day", stats.format_duration(seconds), long_date(day)))
        if review['busiest_month']:
            month, seconds = review['busiest_month']
            cards.append(("Busiest month", month, stats.format_duration(seconds)))
        if review['weekday']:
            weekday, seconds = review['weekday']
            cards.append(("Favourite day", weekday, f"{stats.format_duration(seconds)} in all"))
        if review['top_console']:
            console, seconds = review['top_console']
            cards.append(("Top console", theme.ellipsize(console, 16), stats.format_duration(seconds)))
        for n, (name, value_text, note_text) in enumerate(cards):
            tiles.columnconfigure(n % 2, weight=1, uniform="review")
            tile, value, note = self.stat_tile(tiles, name)
            value.config(text=value_text)
            note.config(text=note_text)
            tile.grid(row=n // 2, column=n % 2, sticky="nsew", padx=(0 if n % 2 == 0 else 8, 0), pady=(0, 8))
        form.add(tiles, pady=(0, 16))

        form.add(theme.section_label(body, "Playtime per month"), pady=(0, 8))
        chart = tk.Canvas(body, height=150, bg=theme.BG, highlightthickness=0)
        buckets = [(stats.MONTHS[m][:3], seconds, f"{stats.MONTHS[m]} {year}")
                   for m, seconds in enumerate(review['months'])]
        geometry = {}

        def draw(hover=None):
            geometry['value'] = draw_columns(chart, buckets, hover)

        def on_hover(event):
            if geometry.get('value'):
                left, slot = geometry['value']
                index = int((event.x - left) // slot)
                draw(index if 0 <= index < len(buckets) else None)

        chart.bind("<Configure>", lambda e: draw())
        chart.bind("<Motion>", on_hover)
        chart.bind("<Leave>", lambda e: draw())
        form.add(chart, pady=(0, 20))

        if review['top_games']:
            form.add(theme.section_label(body, "Top games"), pady=(0, 8))
            ranking = tk.Frame(body, bg=theme.BG)
            ranking.columnconfigure(0, weight=1)
            self.fill_top_games(review['top_games'][:5], ranking)
            form.add(ranking, pady=(0, 12))
        if review['new_games']:
            names = review['new_games']
            shown = ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")
            form.add(theme.section_label(body, f"New this year ({len(names)})"), pady=(0, 6))
            form.add(theme.hint_label(body, shown), pady=(0, 20))

        for mode in (MEDIA_ANIME, MEDIA_READING, MEDIA_WORK):
            part = review[mode]
            if not part['titles']:
                continue
            heading, _, _, noun = MEDIA_LABELS[mode]
            form.add(theme.section_label(body, heading), pady=(0, 6))
            form.add(theme.hint_label(body, f"{stats.format_duration(part['total'])} {media.VERBS[mode]} across "
                                            f"{part['titles']} {noun}{'s' if part['titles'] != 1 else ''}."),
                     pady=(0, 8))
            ranking = tk.Frame(body, bg=theme.BG)
            ranking.columnconfigure(0, weight=1)
            self.fill_top_games([(title, None, seconds) for title, seconds in part['top'][:3]], ranking)
            form.add(ranking, pady=(0, 12))

    def copy_year_review(self):
        """Put the year's summary on the clipboard, to paste into Discord."""
        review = getattr(self, "review", None)
        if review is None:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(stats.review_text(review))
        self.review_copy_button.config(text="Copied!")
        self.root.after(1500, lambda: self.review_copy_button.winfo_exists()
                        and self.review_copy_button.config(text="Copy summary"))
        self.log_message(f"Copied your {review['year']} in review")

    def fill_recent(self, sessions):
        """Latest sessions in this period, newest first."""
        for child in self.recent_frame.winfo_children():
            child.destroy()
        if not sessions:
            theme.hint_label(self.recent_frame, "No sessions in this period.").grid(sticky="w")
            return
        for row, (start, _end, seconds, game, console, is_open) in enumerate(sessions):
            card = tk.Frame(self.recent_frame, bg=theme.CARD, padx=12, pady=6)
            card.grid(row=row, column=0, sticky="ew", pady=(0, 6))
            card.columnconfigure(0, weight=1)
            tk.Label(card, text=theme.ellipsize(game, 34), bg=theme.CARD, fg=theme.TEXT_STRONG,
                     anchor="w", font=theme.FONT_BODY).grid(row=0, column=0, sticky="w")
            when = datetime.fromtimestamp(start).strftime("%a %d %b, %H:%M")
            tk.Label(card, text=when + (f"  ·  {console}" if console else ""), bg=theme.CARD,
                     fg=theme.TEXT_MUTED, anchor="w", font=theme.FONT_SMALL).grid(row=1, column=0, sticky="w")
            duration = stats.format_duration(seconds) + ("  ● now" if is_open else "")
            tk.Label(card, text=duration, bg=theme.CARD, fg=theme.GREEN if is_open else theme.TEXT,
                     font=theme.FONT_BODY).grid(row=0, column=1, rowspan=2, sticky="e")

    def build_settings_tab(self):
        """Client ID and database source settings."""
        form = self.add_tab("Settings")

        self.client_id_entry = self.add_field(form, "Discord Client ID",
                                              "Your Application ID from the Discord Developer Portal.",
                                              live_preview=False)
        if self.client_id:
            self.client_id_entry.insert(0, self.client_id)

        form.add(theme.divider(form.body), pady=(4, 20))

        self.auto_connect_var = self.add_setting_toggle(
            form, "Connect on startup", self.auto_connect,
            "Connects when the app opens, waiting for Discord if it isn't running yet, and "
            "sets your last status again.",
            lambda on: self.save_settings(**{'Settings.AUTO_CONNECT': on}))
        if autostart.supported():
            self.autostart_var = self.add_setting_toggle(
                form, "Start with Windows", autostart.is_enabled(),
                "Opens the app minimized when you sign in. Turn on Connect on startup too, so your "
                "status is set without opening the window.",
                self.set_autostart)
        if tray_module.supported():
            self.minimize_to_tray_var = self.add_setting_toggle(
                form, "Minimize to tray", self.minimize_to_tray,
                "Minimizing hides the window to the system tray, where your status keeps running. "
                "Double-click the tray icon to bring it back.",
                lambda on: self.save_settings(**{'Settings.MINIMIZE_TO_TRAY': on}))
        else:
            self.minimize_to_tray_var = tk.BooleanVar(value=False)
        self.keep_timer_var = self.add_setting_toggle(
            form, "Keep timer when switching games", self.keep_timer,
            "Your elapsed time won't reset when you apply a different game.",
            lambda on: self.save_settings(**{'Settings.KEEP_TIMER_ON_SWITCH': on}))
        self.build_playtime_settings(form)
        self.detect_games_var = self.add_setting_toggle(
            form, "Detect PC games", self.detect_games,
            "Sets your status when a PC game starts, using Discord's list of known games (plus a "
            "Process column in your database), and puts your previous status back when it closes. "
            "Discord may also show the game itself; turn off Settings > Activity Privacy > Share "
            "your detected activities in Discord if you see it twice.",
            self.set_detect_games)
        self.detect_emulators_var = self.add_setting_toggle(
            form, "Detect emulator games", self.detect_emulators,
            "Reads the window title of emulators (RetroArch, PCSX2, DuckStation, Dolphin, RPCS3, Cemu, "
            "Ryujinx, yuzu, Citra, melonDS, mGBA, PPSSPP, Flycast, xemu, Xenia and more) and sets "
            "the game from your database, on its console. Games not in your database aren't detected.",
            self.set_detect_emulators)
        self.lookup_covers_var = self.add_setting_toggle(
            form, "Look up missing cover art", self.lookup_covers,
            "When you pick a title with no large image, finds its cover on Wikipedia (games) or "
            "AniList (anime, with the episode count) and fills it in. Only the title is sent. "
            "Save to database keeps it.",
            lambda on: self.save_settings(**{'Settings.LOOKUP_COVER_ART': on}), pady=(6, 0))

        self.build_away_settings(form)
        self.build_schedule_settings(form)
        if hotkeys.supported():
            self.build_hotkey_settings(form)

        form.add(theme.divider(form.body), pady=20)

        # Database source segmented control
        form.add(theme.section_label(form.body, "Database source"), pady=(0, 6))
        self.db_source_var = tk.StringVar(value="Google Sheets" if self.use_google_sheets else "Local File")
        segment = tk.Frame(form.body, bg=theme.BG)
        self.source_buttons = {}
        for i, value in enumerate(("Local File", "Google Sheets")):
            segment.columnconfigure(i, weight=1, uniform="source")
            button = theme.FlatButton(segment, text=value, variant="tab", font=theme.FONT_BUTTON,
                                      command=lambda v=value: self.select_db_source(v))
            button.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            self.source_buttons[value] = button
        form.add(segment, pady=(0, 16))
        self.db_source_var.trace_add("write", self.refresh_source_buttons)
        self.refresh_source_buttons()

        holder = tk.Frame(form.body, bg=theme.BG)
        holder.columnconfigure(0, weight=1)
        form.add(holder)

        # Local file selection
        self.local_file_frame = tk.Frame(holder, bg=theme.BG)
        self.local_file_frame.grid(row=0, column=0, sticky="ew")
        self.local_file_frame.columnconfigure(0, weight=1)
        theme.section_label(self.local_file_frame, "Database file").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        box, self.local_file_entry = theme.make_entry(self.local_file_frame)
        box.grid(row=1, column=0, sticky="ew")
        # The file from config.ini, or the default if it's there
        if self.local_db_path != DEFAULT_LOCAL_DB or os.path.exists(DEFAULT_LOCAL_DB):
            self.local_file_entry.insert(0, self.local_db_path)
        self.browse_file_button = theme.FlatButton(self.local_file_frame, text="Browse", variant="secondary",
                                                   command=self.browse_local_file)
        self.browse_file_button.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        self.load_local_button = theme.FlatButton(self.local_file_frame, text="Load",
                                                  command=self.load_local_file)
        self.load_local_button.grid(row=1, column=2, sticky="ns", padx=(8, 0))
        theme.hint_label(self.local_file_frame, "Excel (.xlsx) or CSV file with your games.").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # Google Sheets URL entry
        self.sheets_url_frame = tk.Frame(holder, bg=theme.BG)
        self.sheets_url_frame.grid(row=0, column=0, sticky="ew")
        self.sheets_url_frame.columnconfigure(0, weight=1)
        theme.section_label(self.sheets_url_frame, "Google Sheets URL").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        box, self.sheets_url_entry = theme.make_entry(self.sheets_url_frame)
        box.grid(row=1, column=0, sticky="ew")
        if self.google_sheet_url:
            self.sheets_url_entry.insert(0, self.google_sheet_url)
        self.load_sheets_button = theme.FlatButton(self.sheets_url_frame, text="Load",
                                                   command=self.load_google_sheets)
        self.load_sheets_button.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        help_link = tk.Label(self.sheets_url_frame, text="How do I set up Google Sheets?",
                             bg=theme.BG, fg=theme.LINK, font=theme.FONT_SMALL, cursor="hand2")
        help_link.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        help_link.bind("<Button-1>", lambda e: self.show_google_sheets_help())

        # Update state based on current source
        if self.use_google_sheets:
            self.local_file_frame.grid_remove()
        else:
            self.sheets_url_entry.config(state=tk.DISABLED)
            self.load_sheets_button.config(state=tk.DISABLED)
            self.sheets_url_frame.grid_remove()

        form.add(theme.divider(form.body), pady=20)

        form.add(theme.FlatButton(form.body, text="Reload Database", variant="secondary",
                                  command=self.reload_database), sticky="w")
        form.add(theme.hint_label(form.body, "Re-read the current source after editing your games."),
                 pady=(6, 0))

        self.build_backup_settings(form)
        self.build_update_settings(form)

    def build_away_settings(self, form):
        """Away status: an on/off switch, how long until you're away, and what Discord shows then."""
        form.add(theme.divider(form.body), pady=20)
        self.away_var = self.add_setting_toggle(
            form, "Away status", self.away_enabled,
            "After a while without keyboard, mouse or controller input, your status says you're "
            "away, and goes back the moment you return. Console games, anime and reading never go "
            "away: you don't touch the PC meanwhile.",
            self.set_away_enabled, pady=(6, 12))

        def setting_row(label, widget_maker):
            row = tk.Frame(form.body, bg=theme.BG)
            row.columnconfigure(0, weight=1)
            tk.Label(row, text=label, bg=theme.BG, fg=theme.TEXT, font=theme.FONT_BODY).grid(
                row=0, column=0, sticky="w")
            widget = widget_maker(row)
            problem = theme.hint_label(row, "")
            problem.config(fg=theme.RED)
            problem.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
            problem.grid_remove()
            form.add(row, pady=(0, 8))
            return widget, problem

        def text_box(width):
            def make(row):
                box, entry = theme.make_entry(row)
                entry.config(width=width)
                box.grid(row=0, column=1, sticky="e")
                return entry
            return make

        self.away_minutes_entry, self.away_minutes_problem = setting_row("Away after (minutes)", text_box(6))
        self.away_minutes_entry.insert(0, str(self.away_minutes))
        self.away_mode_var = tk.StringVar(value=self.away_mode)

        def mode_box(row):
            combo = ttk.Combobox(row, state='readonly', font=theme.FONT_BODY, width=16,
                                 values=away.MODES, textvariable=self.away_mode_var)
            combo.grid(row=0, column=1, sticky="e")
            return combo

        setting_row("When you're away", mode_box)
        self.away_text_entry, _ = setting_row("Away text", text_box(22))
        self.away_text_entry.insert(0, self.away_text)
        form.add(theme.hint_label(form.body, "Show Away keeps your game and pictures, puts the away "
                                  "text in the state line and times how long you've been gone."),
                 pady=(0, 0))
        for entry, save in ((self.away_minutes_entry, self.save_away_minutes),
                            (self.away_text_entry, self.save_away_text)):
            entry.bind("<FocusOut>", lambda e, s=save: s(), add="+")
            entry.bind("<Return>", lambda e, s=save: s(), add="+")
        self.away_mode_var.trace_add("write", lambda *_: self.set_away_mode(self.away_mode_var.get()))

    def set_away_enabled(self, enabled):
        self.save_settings(**{'Away.ENABLED': enabled})
        self.away_enabled = enabled
        if not enabled and self.away_watch.away:
            self.come_back()
        self.log_message("Away status on" if enabled else "Away status off")

    def save_away_minutes(self):
        value = self.away_minutes_entry.get().strip()
        problem = away.minutes_problem(value)
        if problem:
            self.away_minutes_problem.config(text=problem)
            self.away_minutes_problem.grid()
            return
        self.away_minutes_problem.grid_remove()
        if int(value) != self.away_minutes:
            self.away_minutes = self.away_watch.minutes = int(value)
            self.save_settings(**{'Away.MINUTES': self.away_minutes})

    def save_away_text(self):
        text = self.away_text_entry.get().strip()[:away.MAX_TEXT]
        if not text:  # empty means the default, shown again in the box
            text = away.DEFAULT_TEXT
            self.away_text_entry.insert(0, text)
        if text != self.away_text:
            self.away_text = text
            self.save_settings(**{'Away.TEXT': text})

    def set_away_mode(self, mode):
        if mode in away.MODES and mode != self.away_mode:
            self.away_mode = mode
            self.save_settings(**{'Away.MODE': mode})

    def away_tick(self):
        """Every few seconds: notice when you step away from the PC, and when you're back."""
        try:
            self.check_away()
        finally:
            self.root.after(AWAY_CHECK_MS, self.away_tick)

    def away_eligible(self):
        """Whether the status Discord shows can go away: it's set, and for something played on this PC."""
        status = self.last_status
        if not (self.away_enabled and self.connected and self.rpc and status and status.get('active')):
            return False
        session = status.get('session') or [None, None]
        return played_on_pc(session[1] if len(session) > 1 else None)

    def check_away(self):
        if not self.away_enabled and not self.away_watch.away:
            return  # don't poll the keyboard and controllers for nothing
        change = self.away_watch.check(self.away_eligible())
        if change == 'away':
            self.go_away()
        elif change == 'back':
            self.come_back()

    def go_away(self):
        """Swap the status for the away one (or clear it). Your real status is kept to come back to."""
        if self.away_mode == away.MODE_CLEAR:
            ok = self.send_clear()
            what = "status cleared until you're back"
        else:
            kwargs = away.away_kwargs(self.last_status['kwargs'], self.away_text)
            ok = self.send_presence(start_timestamp=self.away_watch.since, **kwargs)
            what = "status shows you're away"
        if ok:
            self.log_message(f"Away: no input for {self.away_minutes}+ minutes; {what}")
        elif self.rpc.is_connected():
            # Stay "away" so this isn't retried every few seconds; coming back sends your status
            self.log_message(f"ERROR: Could not set your away status: {self.rpc.last_error}")
        else:
            self.session_logger.stop("disconnect")
            self.set_connected(False)  # the watchdog reconnects and sends your real status

    def come_back(self):
        """You're back (or Away status was turned off): send your real status again."""
        self.away_watch.reset()
        self.log_message("Welcome back")
        self.resend_last_status()

    # ------------------------------------------------------------ playtime on the status

    PLAYTIME_CACHE_SECONDS = 60

    def build_playtime_settings(self, form):
        self.show_playtime_var = self.add_setting_toggle(
            form, "Show playtime on your status", self.show_playtime,
            "Adds your total time on the game, e.g. \"42h played\" (\"watched\" for anime, \"read\" or \"worked\"), from your "
            "Stats. Shown from the first full hour and kept up to date while you play.",
            self.set_show_playtime, pady=(6, 8))
        row = tk.Frame(form.body, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        tk.Label(row, text="Show it on the", bg=theme.BG, fg=theme.TEXT, font=theme.FONT_BODY).grid(
            row=0, column=0, sticky="w")
        self.playtime_place_var = tk.StringVar(value=self.playtime_place)
        ttk.Combobox(row, state='readonly', font=theme.FONT_BODY, width=17, values=playtime.PLACES,
                     textvariable=self.playtime_place_var).grid(row=0, column=1, sticky="e")
        form.add(row, pady=(0, 20))
        self.playtime_place_var.trace_add("write", lambda *_: self.set_playtime_place(self.playtime_place_var.get()))

    def set_show_playtime(self, enabled):
        self.save_settings(**{'Settings.SHOW_PLAYTIME': enabled})
        self.show_playtime = enabled
        self.log_message("Playtime on your status on" if enabled else "Playtime on your status off")
        self.update_preview()
        self.refresh_playtime(force=True)

    def set_playtime_place(self, place):
        if place in playtime.PLACES and place != self.playtime_place:
            self.playtime_place = place
            self.save_settings(**{'Settings.PLAYTIME_PLACE': place})
            self.update_preview()
            self.refresh_playtime(force=True)

    def playtime_label(self, game, console=None):
        """"42h played" for a game (cached for a minute), or None when off, under an hour or unknown."""
        game = (game or "").strip()
        if not self.show_playtime or not game or not self.session_logger.enabled:
            return None
        key = (game, console or None)
        cached = self.playtime_cache.get(key)
        if cached and time.time() - cached[1] < self.PLAYTIME_CACHE_SECONDS:
            return cached[0]
        try:
            if time.time() - self.playtime_tables_at >= self.PLAYTIME_CACHE_SECONDS:
                pipeline.run(self.session_logger.db_path, current_run=self.session_logger.run_id)
                self.playtime_tables_at = time.time()
            seconds = stats.game_seconds(game, console, self.session_logger.db_path)
        except Exception as e:
            print(f"Could not read playtime for {game}: {e}")
            seconds = 0
        text = playtime.label(seconds, media.VERBS[media_of(console)])
        self.playtime_cache[key] = (text, time.time())
        return text

    def with_playtime(self, kwargs, session):
        """The status to send: kwargs with the playtime added, when that's turned on."""
        session = list(session or [None, None]) + [None, None]
        return playtime.decorate(kwargs, self.playtime_label(session[0], session[1]), self.playtime_place)

    def refresh_playtime(self, force=False):
        """Once a minute: when the playtime of the game on Discord has gone up an hour, send it again."""
        status = self.last_status
        if not (self.connected and self.rpc and status and status.get('active') and self.applied is not None):
            return
        if self.away_watch.away:
            return  # the away status is showing; coming back sends the playtime
        if not force and not self.show_playtime:
            return
        self.playtime_cache.clear()
        self.playtime_tables_at = 0  # look again, with the minute just played
        label = self.playtime_label(*status['session'])
        if label == self.playtime_sent and not force:
            return
        start, end = (None, self.end_time) if self.end_time else (self.start_time, None)
        if self.send_presence(start_timestamp=start, end_timestamp=end,
                                    **self.with_playtime(status['kwargs'], status['session'])):
            if label != self.playtime_sent and label:
                self.log_message(f"Status updated: {label}")
            self.playtime_sent = label
        elif not self.rpc.is_connected():
            self.session_logger.stop("disconnect")
            self.set_connected(False)

    # ------------------------------------------------------------ backup and restore

    def build_backup_settings(self, form):
        form.add(theme.divider(form.body), pady=20)
        form.add(theme.section_label(form.body, "Backup and restore"), pady=(0, 6))
        row = tk.Frame(form.body, bg=theme.BG)
        for n, (text, command) in enumerate((("Back up...", self.back_up), ("Restore...", self.restore_backup),
                                             ("Backups folder", self.open_backups_folder))):
            theme.FlatButton(row, text=text, variant="secondary", padx=10, pady=4, command=command).grid(
                row=0, column=n, padx=(0 if n == 0 else 8, 0))
        form.add(row, sticky="w")
        form.add(theme.hint_label(form.body, "One zip file with your settings, favourites, recent games, "
                                             "schedule, anime progress, play history and local game database. "
                                             "Your Google credentials file is never included."),
                 pady=(6, 16))
        self.auto_backup_var = self.add_setting_toggle(
            form, "Weekly backups", self.auto_backup,
            f"Makes a backup once a week in the backups folder, keeping the last {backup.AUTO_KEEP}. "
            "Restoring also saves what you had there first.",
            self.set_auto_backup, pady=(6, 0))

    def backup_database_path(self):
        """The local database file, to include in backups; None for Google Sheets."""
        if self.db is None or self.db.use_google_sheets:
            return None
        path = getattr(self.db, "db_path", None)
        return path if path and os.path.isfile(path) else None

    def set_auto_backup(self, enabled):
        self.save_settings(**{'Backup.AUTO': enabled})
        self.auto_backup = enabled
        self.log_message("Weekly backups on" if enabled else "Weekly backups off")
        if enabled:
            self.make_auto_backup()

    def open_backups_folder(self):
        folder = backup.backups_dir()
        os.makedirs(folder, exist_ok=True)
        open_folder(folder)

    def back_up(self):
        path = filedialog.asksaveasfilename(
            title="Save a backup", defaultextension=".zip", initialfile=backup.default_name(),
            initialdir=self.export_dir or os.path.expanduser("~"), filetypes=[("Backup", "*.zip")])
        if not path:
            return
        try:
            included = backup.create(path, app_state.CONFIG_PATH, self.backup_database_path())
        except backup.BackupError as e:
            self.log_message(f"ERROR: {e}")
            messagebox.showerror("Backup failed", str(e))
            return
        self.export_dir = os.path.dirname(path)
        self.log_message(f"Backed up {', '.join(included) or 'nothing'} to {path}")
        messagebox.showinfo("Backup saved", f"Saved {len(included)} files to\n{path}")

    def backup_tick(self):
        try:
            if self.auto_backup and backup.auto_due():
                self.make_auto_backup()
        finally:
            self.root.after(BACKUP_EVERY_MS, self.backup_tick)

    def make_auto_backup(self):
        """This week's backup, in the background."""
        if self.backup_running:
            return
        self.backup_running = True
        database = self.backup_database_path()

        def work():
            try:
                dest, problem = backup.create_kept(backup.AUTO_PREFIX, backup.AUTO_KEEP,
                                                   app_state.CONFIG_PATH, database), None
            except backup.BackupError as e:
                dest, problem = None, str(e)
            self.post(self.on_auto_backup_done, dest, problem)

        threading.Thread(target=work, daemon=True).start()

    def on_auto_backup_done(self, dest, problem):
        self.backup_running = False
        if problem:
            self.log_message(f"WARNING: Weekly backup failed: {problem}")
        else:
            self.log_message(f"Weekly backup saved: {os.path.basename(dest)}")

    def restore_backup(self):
        path = filedialog.askopenfilename(
            title="Restore a backup", initialdir=self.export_dir or backup.backups_dir(),
            filetypes=[("Backup", "*.zip")])
        if not path:
            return
        try:
            manifest = backup.read_manifest(path)
        except backup.BackupError as e:
            messagebox.showerror("Can't restore", str(e))
            return
        created = manifest.get('created')
        when = (datetime.fromtimestamp(created).strftime("%d %b %Y, %H:%M")
                if isinstance(created, (int, float)) else "an unknown date")
        files = manifest.get('files') if isinstance(manifest.get('files'), list) else []
        if not messagebox.askyesno(
                "Restore backup?",
                f"Restore the backup from {when}?\n\n"
                f"It replaces these with the backup's: {', '.join(map(str, files)) or 'nothing'}.\n\n"
                "What you have now is saved first, in the backups folder. The app restarts to finish."):
            return
        # Nothing may write to the play history between the safety backup and the restore
        self.session_logger.stop("exit")
        self.session_logger.enabled = False
        database = self.backup_database_path()
        try:
            safety = backup.create_kept(backup.SAFETY_PREFIX, backup.SAFETY_KEEP, app_state.CONFIG_PATH, database)
        except backup.BackupError as e:
            self.session_logger.enabled = True
            messagebox.showerror("Can't restore", f"Couldn't save what you have now first, so nothing was "
                                                  f"restored.\n\n{e}")
            return
        try:
            restored, database_written = backup.restore(path, app_state.CONFIG_PATH)
            if database_written and database_written != manifest.get('database_path'):
                # Its old folder is gone: point the restored settings at where it went
                app_state.save_config({('Settings', 'LOCAL_DATABASE'): database_written})
        except (backup.BackupError, OSError) as e:
            messagebox.showerror("Restore failed", f"{e}\n\nWhat you had before is saved as\n{safety}\n\n"
                                                   "The app restarts now.")
        else:
            messagebox.showinfo("Backup restored", f"Restored {len(restored)} files. The app restarts now.")
        self.restart_after_close = True
        self.on_closing()

    # ------------------------------------------------------------ updates

    def build_update_settings(self, form):
        """The running version, the update check switch and a Check now button."""
        form.add(theme.divider(form.body), pady=20)
        self.check_updates_var = self.add_setting_toggle(
            form, "Check for updates", self.check_updates,
            "Looks for a newer release of the app on GitHub at startup and once a day, and lets you "
            "know. Nothing is downloaded or installed until you choose to.",
            self.set_check_updates, pady=(6, 12))
        row = tk.Frame(form.body, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        self.update_status = tk.Label(row, text=f"Version {VERSION}", bg=theme.BG, fg=theme.TEXT,
                                      font=theme.FONT_BODY, anchor="w", justify="left", wraplength=300)
        self.update_status.grid(row=0, column=0, sticky="w")
        self.check_now_button = theme.FlatButton(row, text="Check now", variant="secondary", padx=10, pady=4,
                                                 command=lambda: self.check_for_updates())
        self.check_now_button.grid(row=0, column=1, sticky="e", padx=(8, 0))
        form.add(row)

    def set_check_updates(self, enabled):
        self.save_settings(**{'Updates.CHECK': enabled})
        self.check_updates = enabled
        self.log_message("Update checks on" if enabled else "Update checks off")

    def update_tick(self):
        try:
            if self.check_updates:
                self.check_for_updates(automatic=True)
        finally:
            self.root.after(UPDATE_EVERY_MS, self.update_tick)

    def check_for_updates(self, automatic=False):
        """Ask GitHub for the latest release in the background; on_update_checked shows the answer."""
        if self.update_checking:
            return
        self.update_checking = True
        if not automatic:
            self.update_status.config(text="Checking...")
            self.check_now_button.config(state=tk.DISABLED)

        def work():
            try:
                release, problem = updates.check(), None
            except updates.CheckFailed as e:
                release, problem = None, str(e)
            except Exception as e:  # never let a surprise in GitHub's answer reach the user as a crash
                release, problem = None, repr(e)
            self.post(self.on_update_checked, release, problem, automatic)

        threading.Thread(target=work, daemon=True).start()

    def on_update_checked(self, release, problem, automatic):
        self.update_checking = False
        self.check_now_button.config(state=tk.NORMAL)
        if problem:
            self.update_status.config(text=f"Version {VERSION}. Couldn't check for updates: {problem}")
            if not automatic:
                self.log_message(f"WARNING: Couldn't check for updates: {problem}")
            return
        if release is None:
            self.update_found = None
            self.update_button.grid_remove()
            self.update_status.config(text=f"Version {VERSION}: the latest")
            if not automatic:
                self.log_message(f"You have the latest version ({VERSION})")
            return
        self.update_found = release
        self.update_button.grid()
        self.update_status.config(text=f"Version {VERSION}. Version {release['version']} is available: "
                                       "click Update available at the top.")
        message = f"Version {release['version']} of the app is available"
        if not automatic or release['version'] != self.update_notified:
            self.log_message(f"{message}; click Update available at the top of the window")
        if automatic and release['version'] != self.update_notified:
            self.update_notified = release['version']
            self.save_settings(**{'Updates.NOTIFIED': release['version']})
            self.tray.notify(f"{message}. Open the window and click Update available.")
        if not automatic:
            self.offer_update()

    def offer_update(self):
        """Say what the new version is and open its download page if you want it."""
        release = self.update_found
        if release is None:
            return
        what = "Download the new JustAnotherDRP.exe from" if release['download'] else "Get it from"
        text = f"Version {release['version']} is available (you have {VERSION})."
        if release['notes']:
            text += f"\n\n{release['notes']}"
        text += f"\n\n{what} its GitHub page?"
        if messagebox.askyesno("Update available", text):
            webbrowser.open(release['url'])

    # ------------------------------------------------------------ scheduled statuses

    def build_schedule_settings(self, form):
        """Scheduled statuses: an on/off switch, the entries, and a row to add one."""
        form.add(theme.divider(form.body), pady=20)
        self.schedule_var = self.add_setting_toggle(
            form, "Scheduled statuses", self.schedule_enabled,
            "Sets one of your favourites, or clears your status, at a time of day. Save the status "
            "as a favourite on the Presence tab first. If Discord isn't connected or a detected game "
            "is running when one comes due, it waits until that's over.",
            self.set_schedule_enabled, pady=(6, 12))
        self.schedule_list = tk.Frame(form.body, bg=theme.BG)
        self.schedule_list.columnconfigure(0, weight=1)
        form.add(self.schedule_list)

        add = tk.Frame(form.body, bg=theme.BG)
        add.columnconfigure(2, weight=1)

        def label(text, row):
            tk.Label(add, text=text, bg=theme.BG, fg=theme.TEXT, font=theme.FONT_BODY).grid(
                row=row, column=0, sticky="w", padx=(0, 8))

        label("At", 0)
        box, self.schedule_time_entry = theme.make_entry(add)
        self.schedule_time_entry.config(width=6)
        box.grid(row=0, column=1, sticky="w", padx=(0, 8))
        self.schedule_days_var = tk.StringVar(value=schedule.DAYS[0])
        ttk.Combobox(add, state='readonly', font=theme.FONT_BODY, width=11, values=schedule.DAYS,
                     textvariable=self.schedule_days_var).grid(row=0, column=2, columnspan=2, sticky="ew")
        label("Set", 1)
        self.schedule_action_var = tk.StringVar()
        self.schedule_action_combo = ttk.Combobox(add, state='readonly', font=theme.FONT_BODY,
                                                  textvariable=self.schedule_action_var)
        self.schedule_action_combo.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        theme.FlatButton(add, text="Add", variant="secondary", padx=10, pady=4,
                         command=lambda: self.add_schedule_entry()).grid(
            row=1, column=3, sticky="ns", padx=(8, 0), pady=(8, 0))
        self.schedule_problem = theme.hint_label(add, "")
        self.schedule_problem.config(fg=theme.RED)
        self.schedule_problem.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.schedule_problem.grid_remove()
        form.add(add, pady=(4, 0))
        self.schedule_time_entry.bind("<Return>", lambda e: self.add_schedule_entry())
        self.refresh_schedule()

    def refresh_schedule(self):
        """List the entries, and offer your favourites to add."""
        if not hasattr(self, "schedule_list"):
            return
        for child in self.schedule_list.winfo_children():
            child.destroy()
        names = [f['name'] for f in self.favourites]
        for n, entry in enumerate(self.schedule_entries):
            row = tk.Frame(self.schedule_list, bg=theme.BG)
            row.columnconfigure(0, weight=1)
            missing = entry['action'] != schedule.CLEAR and entry['action'] not in names
            text = schedule.describe(entry) + ("  (no such favourite)" if missing else "")
            tk.Label(row, text=text, bg=theme.BG, fg=theme.RED if missing else theme.TEXT_STRONG,
                     font=theme.FONT_BODY, anchor="w", justify="left", wraplength=380).grid(
                row=0, column=0, sticky="w")
            self.icon_button(row, "✕", command=lambda e=entry: self.remove_schedule_entry(e)).grid(
                row=0, column=1, sticky="e", padx=(8, 0))
            row.grid(row=n, column=0, sticky="ew", pady=(0, 6))
        if not self.schedule_entries:
            theme.hint_label(self.schedule_list, "Nothing scheduled yet.").grid(
                row=0, column=0, sticky="w", pady=(0, 6))
        choices = names + [schedule.CLEAR]
        self.schedule_action_combo['values'] = choices
        if self.schedule_action_var.get() not in choices:
            self.schedule_action_var.set(choices[0])

    def store_schedule(self):
        try:
            schedule.save(self.schedule_entries)
        except OSError as e:
            self.log_message(f"WARNING: Could not save your schedule: {e}")
        self.refresh_schedule()

    def add_schedule_entry(self):
        time_text = self.schedule_time_entry.get()
        action = self.schedule_action_var.get()
        problem = schedule.time_problem(time_text)
        if not problem and action not in self.schedule_action_combo['values']:
            problem = "Pick a favourite, or Clear status."
        entry = None
        if not problem:
            entry = {'time': schedule.format_time(time_text), 'days': self.schedule_days_var.get(),
                     'action': action}
            if entry in self.schedule_entries:
                problem = "That's already in your schedule."
            elif len(self.schedule_entries) >= schedule.LIMIT:
                problem = f"You can schedule up to {schedule.LIMIT} statuses. Remove one to make room."
        if problem:
            self.schedule_problem.config(text=problem)
            self.schedule_problem.grid()
            return
        self.schedule_problem.grid_remove()
        self.schedule_entries = sorted(self.schedule_entries + [entry], key=schedule.sort_key)
        self.store_schedule()
        self.schedule_time_entry.delete(0, tk.END)
        self.log_message(f"Scheduled {schedule.describe(entry)}")

    def remove_schedule_entry(self, entry):
        self.schedule_entries = [e for e in self.schedule_entries if e is not entry]
        if self.schedule_pending is entry:
            self.schedule_pending = None
        self.store_schedule()
        self.log_message(f"Removed from your schedule: {schedule.describe(entry)}")

    def set_schedule_enabled(self, enabled):
        self.save_settings(**{'Schedule.ENABLED': enabled})
        self.schedule_enabled = enabled
        self.schedule_checked = datetime.now()  # turning it on doesn't run what was due earlier
        self.schedule_pending = None
        self.log_message("Scheduled statuses on" if enabled else "Scheduled statuses off")

    def schedule_tick(self):
        try:
            self.check_schedule()
        finally:
            self.root.after(SCHEDULE_CHECK_MS, self.schedule_tick)

    def check_schedule(self, now=None):
        """Run the entry that came due since the last check, or one still waiting."""
        now = now or datetime.now()
        since, self.schedule_checked = self.schedule_checked, now
        if not self.schedule_enabled or now < since:  # off, or the clock was set back
            return
        entry = schedule.due(self.schedule_entries, since, now)
        if entry:
            self.run_scheduled(entry)
        else:
            self.run_pending_schedule()

    def schedule_blocker(self):
        """What a due entry waits for (as "until ..." text), or None if it can run now."""
        if not self.connected:
            return "you're connected to Discord"
        detected = self.detected
        if detected and not detected.get('failed') and not detected['overridden']:
            return f"{detected['game']['name']} closes"
        return None

    def run_pending_schedule(self):
        if self.schedule_pending and self.schedule_enabled:
            self.run_scheduled(self.schedule_pending, waiting=True)

    def run_scheduled(self, entry, waiting=False):
        """Set the entry's favourite (or clear the status), or keep it waiting until it can be."""
        blocker = self.schedule_blocker()
        if blocker:
            if not waiting:
                self.log_message(f"Scheduled {schedule.describe(entry)}: waiting until {blocker}")
            self.schedule_pending = entry
            return
        self.schedule_pending = None
        if entry['action'] == schedule.CLEAR:
            self.clear_presence(quiet=True)
            message = "Scheduled: status cleared"
            self.log_message(message)
            self.tray.notify(message)
            return
        favourite = self.favourite_named(entry['action'])
        if favourite is None:
            self.log_message(f"WARNING: Scheduled {schedule.describe(entry)}, but you have no favourite "
                             "called that any more")
            return
        self.favourite_combo.set(favourite['name'])
        self.apply_saved_form(favourite['form'], f"{favourite['name']} (scheduled)")

    def add_setting_toggle(self, form, label, value, hint, on_change, pady=(6, 20)):
        """A labelled on/off switch; on_change(new value) runs whenever it's flipped."""
        row = tk.Frame(form.body, bg=theme.BG)
        row.columnconfigure(0, weight=1)
        tk.Label(row, text=label, bg=theme.BG, fg=theme.TEXT_STRONG,
                 font=theme.FONT_BODY).grid(row=0, column=0, sticky="w")
        var = tk.BooleanVar(value=value)
        theme.Toggle(row, variable=var).grid(row=0, column=1, sticky="e")
        form.add(row)
        form.add(theme.hint_label(form.body, hint), pady=pady)
        var.trace_add("write", lambda *_: on_change(var.get()))
        return var

    def build_hotkey_settings(self, form):
        """Global hotkeys: an on/off switch and a key box per action."""
        form.add(theme.divider(form.body), pady=20)
        self.hotkeys_var = self.add_setting_toggle(
            form, "Global hotkeys", self.hotkeys_enabled,
            "Work while another program, like a game, has focus. Click a box and press the keys to "
            "change one; Backspace turns it off, Esc keeps it as it was.",
            self.set_hotkeys_enabled, pady=(6, 12))
        for action, label, _ in hotkeys.ACTIONS:
            row = tk.Frame(form.body, bg=theme.BG)
            row.columnconfigure(0, weight=1)
            tk.Label(row, text=label, bg=theme.BG, fg=theme.TEXT, font=theme.FONT_BODY).grid(
                row=0, column=0, sticky="w")
            box, entry = theme.make_entry(row)
            entry.config(width=16, cursor="hand2")
            box.grid(row=0, column=1, sticky="e")
            entry.insert(0, self.hotkey_bindings[action] or "None")
            problem = theme.hint_label(row, "")
            problem.config(fg=theme.RED)
            problem.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
            problem.grid_remove()
            form.add(row, pady=(0, 8))
            self.hotkey_rows[action] = (box, entry, problem)
            entry.bind("<KeyPress>", lambda e, a=action: self.record_hotkey(a, e))
            # Registered hotkeys never reach the window: let go of them while choosing keys
            entry.bind("<FocusIn>", lambda e: self.hotkeys.stop(), add="+")
            entry.bind("<FocusOut>", lambda e: self.register_hotkeys(), add="+")

    def set_hotkeys_enabled(self, enabled):
        self.save_settings(**{'Hotkeys.ENABLED': enabled})
        self.hotkeys_enabled = enabled
        self.register_hotkeys()
        self.log_message("Global hotkeys on" if enabled else "Global hotkeys off")

    def record_hotkey(self, action, event):
        """A key pressed in a hotkey box: take it as that action's hotkey."""
        if event.keysym in ("Tab", "ISO_Left_Tab"):
            return None  # move between fields as usual
        entry = self.hotkey_rows[action][1]
        if event.keysym == "Escape":
            self.show_hotkey(action)
            self.root.focus_set()
            return "break"
        if event.keysym in ("BackSpace", "Delete") and not event.state & (hotkeys.TK_CONTROL | hotkeys.TK_ALT):
            text = ""
        else:
            text = hotkeys.from_tk(event.keysym, event.state)
            if text is None:
                return "break"  # only modifiers so far
            try:
                text = hotkeys.parse(text)[2]
            except ValueError as e:
                self.show_hotkey(action, problem=f"{text}: {e}")
                return "break"
            other = next((label for a, label, _ in hotkeys.ACTIONS
                          if a != action and self.hotkey_bindings[a] == text), None)
            if other:
                self.show_hotkey(action, problem=f"{text} is already used for {other.lower()}")
                return "break"
        self.hotkey_bindings[action] = text
        self.save_settings(**{f'Hotkeys.{action}': text})
        self.show_hotkey(action)
        entry.icursor(tk.END)
        return "break"

    def show_hotkey(self, action, problem=None):
        box, entry, label = self.hotkey_rows[action]
        entry.delete(0, tk.END)
        entry.insert(0, self.hotkey_bindings[action] or "None")
        label.config(text=problem or "")
        if problem:
            label.grid()
        else:
            label.grid_remove()
        box.config(highlightbackground=theme.RED if problem else theme.BG_HOVER)

    def register_hotkeys(self):
        """Take the hotkeys from Windows (again), or let them go when they're off."""
        if not self.hotkeys_enabled or not hotkeys.supported():
            self.hotkeys.stop()
            problems = {}
        else:
            problems = self.hotkeys.start(self.hotkey_bindings)
            for action, problem in problems.items():
                self.log_message(f"WARNING: Hotkey for {dict((a, l) for a, l, _ in hotkeys.ACTIONS)[action].lower()} "
                                 f"not set: {problem}")
        for action in self.hotkey_rows:
            self.show_hotkey(action, problems.get(action))

    def on_hotkey(self, action):
        """A global hotkey was pressed (on the Tk thread)."""
        if action == "SHOW_WINDOW":
            # Hide it if you're looking at it, else bring it to the front
            if self.root.state() == "normal" and str(self.root.tk.call("focus")):
                if not (self.minimize_to_tray_var.get() and self.hide_to_tray()):
                    self.root.iconify()
            else:
                self.show_window()
            return
        if action == "NEXT_RECENT":
            self.apply_next_recent()
            return
        if action == "NEXT_EPISODE":
            self.send_next_episode()
            return
        if not self.connected:
            message = "Not connected to Discord"
        elif action == "SET_STATUS":
            ok = self.update_presence(quiet=True)
            message = f"Status set: {self.status_summary()}" if ok else "Couldn't set your status; see the Log tab"
        elif action == "CLEAR_STATUS":
            self.clear_presence(quiet=True)
            message = "Status cleared" if self.applied is None else "Couldn't clear your status; see the Log tab"
        else:
            return
        if message.startswith("Not connected"):
            self.log_message(message)
        self.tray.notify(message)

    def apply_next_recent(self):
        """Set the recent game after the one showing, going round the list.

        Setting a game moves it to the top of the list, so the order is taken
        from the first press and kept while you keep pressing.
        """
        keys = [app_state.recent_key(f) for f in self.recent_statuses]
        if not keys:
            self.log_message("No recent games yet")
            self.tray.notify("No recent games yet")
            return
        status = self.last_status
        showing = (app_state.recent_key(status['form'])
                   if self.applied is not None and status and isinstance(status.get('form'), dict) else None)
        cycle = self.recent_cycle
        if cycle and cycle[0][cycle[1]] == showing and set(cycle[0]) == set(keys):
            order, position = cycle[0], (cycle[1] + 1) % len(cycle[0])
        else:  # a new round: start after the game showing now
            order = keys
            position = (keys.index(showing) + 1) % len(keys) if showing in keys else 0
        self.recent_cycle = (order, position)
        self.apply_recent_status(order[position])

    def set_autostart(self, enabled):
        try:
            autostart.set_enabled(enabled)
            self.log_message("Will start with Windows" if enabled else "Won't start with Windows")
        except OSError as e:
            self.log_message(f"ERROR: Could not change starting with Windows: {e}")

    def set_detect_games(self, enabled):
        self.save_settings(**{'Settings.DETECT_GAMES': enabled})
        self.detection_changed()

    def set_detect_emulators(self, enabled):
        self.save_settings(**{'Settings.DETECT_EMULATORS': enabled})
        self.detection_changed()

    def detection_on(self):
        return self.detect_games_var.get() or self.detect_emulators_var.get()

    def detection_changed(self):
        """After either detection switch flips: load what's needed, or end a detected game."""
        if self.detection_on():
            # Discord's list is only downloaded for PC games; get it if that was just turned on
            if self.matcher is not None and self.detect_games_var.get() and not self.matcher_has_list:
                self.reload_game_matcher()
            else:
                self.start_game_detection()
        elif self.detected:
            self.end_detected_game()

    def build_log_tab(self):
        """Activity log page."""
        page = tk.Frame(self.tab_container, bg=theme.BG, padx=24, pady=20)
        page.grid(row=0, column=0, sticky="nsew")
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        self.tabs["Log"] = page

        theme.section_label(page, "Activity log").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.log_text = tk.Text(page, bg=theme.BG_TERTIARY, fg=theme.TEXT, font=theme.FONT_BODY,
                                relief="flat", bd=0, highlightthickness=0, padx=10, pady=8,
                                wrap=tk.WORD, state=tk.DISABLED, selectbackground=theme.BLURPLE)
        self.log_text.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(page, orient="vertical", style="Dark.Vertical.TScrollbar",
                                  command=self.log_text.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.tag_configure("time", foreground=theme.TEXT_MUTED)
        self.log_text.tag_configure("error", foreground=theme.RED)
        self.log_text.tag_configure("warning", foreground=theme.YELLOW)

    def build_footer(self):
        """Taskbar with the main action, timer clock and secondary actions."""
        edge = tk.Frame(self.root, bg=theme.BORDER)  # bright top edge, like the site's taskbar
        edge.grid(row=3, column=0, sticky="ew")
        footer = tk.Frame(edge, bg=theme.TASKBAR, padx=8, pady=6)
        footer.pack(fill="x", pady=(2, 0))
        footer.columnconfigure(0, weight=1)

        def separator(column):
            tk.Frame(footer, bg=theme.TASKBAR_FG, width=2).grid(row=0, column=column, sticky="ns",
                                                                 padx=6, pady=2)

        self.primary_button = theme.FlatButton(footer, pady=8)
        self.primary_button.grid(row=0, column=0, sticky="ew")
        separator(1)
        self.time_button = self.icon_button(footer, "⌛",
                                            command=lambda: self.show_time_var.set(not self.show_time_var.get()))
        self.time_button.grid(row=0, column=2, sticky="ns")
        # Sunken clock box, like the site's taskbar date
        self.timer_label = tk.Label(footer, bg=theme.TASKBAR, fg=theme.TASKBAR_FG, relief="sunken", bd=2,
                                    font=theme.FONT_BUTTON, padx=8, width=8)
        self.timer_label.grid(row=0, column=3, sticky="ns", padx=(4, 0))
        separator(4)
        self.clear_button = theme.FlatButton(footer, text="Clear", variant="secondary", pady=8,
                                             command=self.clear_presence)
        self.clear_button.grid(row=0, column=5, sticky="ns")
        self.disconnect_button = theme.FlatButton(footer, text="Disconnect", variant="danger", pady=8,
                                                  command=self.disconnect_discord)
        self.disconnect_button.grid(row=0, column=6, sticky="ns", padx=(6, 0))

    def set_connected(self, connected):
        """Reflect the Discord connection state across the UI."""
        self.connected = connected
        state = tk.NORMAL if connected else tk.DISABLED
        self.clear_button.config(state=state)
        self.disconnect_button.config(state=state)
        if not connected:
            self.applied = None
            self.away_watch.reset()  # reconnecting sends your real status
            self.drop_pending_presence()  # likewise
        self.show_discord_user(self.rpc.user if (connected and self.rpc) else None)
        if connected:
            self.connection_status.config(text="Connected", fg=theme.GREEN)
        else:
            self.connection_status.config(text="Disconnected", fg=theme.TEXT_MUTED)
        self.refresh_primary_button()

    def presence_fields(self):
        """Everything that ends up in the Discord status, for change detection."""
        return (self.game_combo.get().strip(),
                *(e.get().strip() for e in (self.details_entry, self.details_url_entry,
                                             self.state_entry, self.state_url_entry,
                                             self.large_image_entry, self.large_text_entry,
                                             self.large_url_entry, self.small_image_entry,
                                             self.small_text_entry, self.small_url_entry)),
                self.activity_var.get(), self.status_display_var.get(),
                str(self.presence_buttons()), self.countdown_entry.get().strip(),
                self.show_time_var.get(), tuple(self.party_size() or ()))

    def party_size(self):
        """[current, max] from the party inputs, or None when empty or invalid."""
        try:
            current, maximum = (int(v.get()) for v in self.party_vars)
        except ValueError:
            return None
        return [current, maximum] if 0 < current <= maximum else None

    def refresh_primary_button(self):
        """Connect -> Apply status -> No pending changes, like a save button."""
        if hasattr(self, "tray"):
            self.tray.set_title(f"{tray_module.TITLE}\n{self.status_summary()}")
            self.refresh_tray_recent()
        if not self.connected:
            self.primary_button.config(text="Connect to Discord", variant="success",
                                       state=tk.NORMAL, command=self.connect_discord)
        elif self.field_problems():
            count = len(self.field_problems())
            self.primary_button.config(text=f"Fix {count} field{'s' if count != 1 else ''}", variant="danger",
                                       state=tk.NORMAL, command=self.jump_to_problem)
        elif self.presence_fields() != self.applied:
            self.primary_button.config(text="Apply status", variant="primary",
                                       state=tk.NORMAL, command=self.update_presence)
        else:
            self.primary_button.config(text="No pending changes", variant="primary",
                                       state=tk.DISABLED)

    def select_db_source(self, source):
        """Handle a click on the database source segmented control."""
        if self.db_source_var.get() != source and not self.database_busy():
            self.db_source_var.set(source)
            self.on_db_source_change()

    def refresh_source_buttons(self, *_):
        """Highlight the active database source."""
        for value, button in self.source_buttons.items():
            button.config(variant="tab_active" if value == self.db_source_var.get() else "tab")

    @staticmethod
    def format_duration(seconds):
        """Seconds as h:mm:ss / m:ss."""
        hours, rest = divmod(max(int(seconds), 0), 3600)
        minutes, seconds = divmod(rest, 60)
        return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"

    def elapsed_text(self):
        """Elapsed time of the current presence as h:mm:ss / m:ss."""
        seconds = int(time.time()) - self.start_time if (self.connected and self.start_time) else 0
        return self.format_duration(seconds)

    def countdown_minutes(self):
        """Minutes from the countdown input, or None when it's empty or not usable."""
        value = self.countdown_entry.get().strip()
        return float(value) if value and not countdown_problem(value) else None

    def countdown_running(self):
        return bool(self.connected and self.end_time and self.applied is not None)

    def timer_text(self):
        """(symbol, text) for the preview and taskbar: time left with a countdown, else elapsed."""
        minutes = (self.countdown_minutes()
                   if hasattr(self, "countdown_entry") and self.show_time_var.get() else None)
        if minutes:
            left = self.end_time - time.time() if self.countdown_running() else minutes * 60
            return "⏳", self.format_duration(left)
        return "▶", self.elapsed_text()

    def update_preview(self, *_):
        """Refresh the 'Playing' preview card from the current inputs."""
        title = self.game_combo.get().strip()
        words = [w for w in title.split() if w[0].isalnum()]
        initials = "".join(w[0] for w in words[:2]).upper() or "?"
        self.preview_art.itemconfig(self.preview_initials, text=initials)
        self.preview_title.config(text=theme.ellipsize(title or "No game selected", 32))

        party = self.party_size()
        state_text = self.state_entry.get().strip()
        if self.show_playtime and self.playtime_place == playtime.PLACES[0]:
            state_text = playtime.decorate({'state': state_text}, self.playtime_label(
                title, self.console_combo.get().strip() or None), playtime.PLACES[0])['state'] or ""
        if party:
            state_text = f"{state_text} ({party[0]} of {party[1]})".strip()
        details_text = self.details_entry.get().strip()
        for label, value, link_entry in ((self.preview_details, details_text, self.details_url_entry),
                                         (self.preview_state, state_text, self.state_url_entry)):
            # Underlined like a link when clicking the line opens one
            linked = link_entry.get().strip().lower().startswith(("http://", "https://"))
            label.config(text=theme.ellipsize(value, 40),
                         font=theme.FONT_BODY + ("underline",) if linked else theme.FONT_BODY)
            if value:
                label.grid()
            else:
                label.grid_remove()

        verb = self.activity_var.get()
        self.preview_window.set_title(verb)
        # Discord falls back to the name when the chosen line is empty
        shown = {"Game name": title, "State": state_text or title,
                 "Details": details_text or title}[self.status_display_var.get()]
        self.status_hint.config(text=f"Member list and short status read: {verb} "
                                     f"{theme.ellipsize(shown or 'your app name', 40)}")

        if hasattr(self, "button_entries"):  # built after the Presence tab
            buttons = self.presence_buttons() or []
            for i, label in enumerate(self.preview_button_labels):
                if i < len(buttons):
                    label.config(text=buttons[i]["label"])
                    label.grid()
                else:
                    label.grid_remove()

        has_small = bool(getattr(self, "small_image_entry", None) and self.small_image_entry.get().strip())
        self.preview_art.itemconfig(self.preview_small, state="normal" if has_small else "hidden")
        if hasattr(self, "small_image_entry"):  # both image fields exist once the Images tab is built
            self.refresh_preview_images()

        if self.show_time_var.get():
            symbol, text = self.timer_text()
            self.preview_timer.config(text=f"{symbol} {text}" + (" left" if symbol == "⏳" else ""))
            self.preview_timer.grid()
        else:
            self.preview_timer.grid_remove()

        if hasattr(self, "primary_button"):
            self.refresh_controls()

    def refresh_preview_images(self):
        """Load the image URLs into the preview when they change (asset keys can't be previewed)."""
        for slot, entry in (("large", self.large_image_entry), ("small", self.small_image_entry)):
            url = entry.get().strip()
            if url == self.preview_urls.get(slot):
                continue
            self.preview_urls[slot] = url
            job = self.preview_fetch_jobs.pop(slot, None)
            if job:
                self.root.after_cancel(job)  # the link changed before its download started
            local = next((os.path.join(folder, url[len(base):]) for base, folder in
                          ((BADGE_URL, BADGE_DIR), (media.SCENES, SCENE_DIR)) if url.startswith(base)), None)
            if Image and local and os.path.isfile(local):
                if url not in self.image_cache:
                    try:
                        self.image_cache[url] = Image.open(local).convert("RGBA")
                    except OSError:
                        self.image_cache[url] = None
                self.show_preview_image(slot, self.image_cache[url])
                continue
            if Image and url.lower().startswith(("http://", "https://")):
                if url in self.image_cache:
                    self.show_preview_image(slot, self.image_cache[url])
                    continue
                # Wait until typing pauses: otherwise every keystroke starts a download
                # ("https://u", "https://up"...)
                self.preview_fetch_jobs[slot] = self.root.after(
                    PREVIEW_FETCH_DELAY_MS, lambda s=slot, u=url: self.start_preview_fetch(s, u))
            self.show_preview_image(slot, None)

    def start_preview_fetch(self, slot, url):
        self.preview_fetch_jobs.pop(slot, None)
        if self.preview_urls.get(slot) == url and url not in self.image_cache:
            threading.Thread(target=self.fetch_preview_image, args=(slot, url), daemon=True).start()

    def fetch_preview_image(self, slot, url):
        """Download and decode an image off the UI thread, then hand it back to Tk."""
        try:
            # Wikimedia and some other hosts refuse requests without a User-Agent
            request = urllib.request.Request(url, headers={"User-Agent": "JustAnotherDRP/1.0"})
            with urllib.request.urlopen(request, timeout=10) as response:
                data = response.read(8 * 1024 * 1024)
            image = Image.open(io.BytesIO(data))
            image = image.convert("RGBA")
        except Exception as e:
            print(f"Could not load preview image {url}: {e}")
            image = None
        self.post(self.on_preview_image, slot, url, image)

    def on_preview_image(self, slot, url, image):
        self.image_cache[url] = image
        if self.preview_urls.get(slot) == url:  # ignore downloads the user has since replaced
            self.show_preview_image(slot, image)

    def show_preview_image(self, slot, image):
        """Show cover art (cropped square) or the console badge (fitted in the circle)."""
        c = self.preview_art
        item = self.preview_large_image if slot == "large" else self.preview_small_image
        if image is None:
            self.preview_photos.pop(slot, None)
            c.itemconfig(item, image="", state="hidden")
            if slot == "large":
                c.itemconfig(self.preview_initials, state="normal")
            return
        if slot == "large":
            picture = ImageOps.fit(image, (60, 60), Image.LANCZOS)
        else:
            picture = ImageOps.contain(image, (24, 24), Image.LANCZOS)  # fills the badge circle
        photo = ImageTk.PhotoImage(picture)
        self.preview_photos[slot] = photo
        c.itemconfig(item, image=photo, state="normal")
        if slot == "large":
            c.itemconfig(self.preview_initials, state="hidden")

    def refresh_controls(self):
        """Sync buttons and markers that depend on the current inputs."""
        self.refresh_primary_button()
        self.show_field_problems(self.field_problems())
        self.time_button.config(variant="icon_active" if self.show_time_var.get() else "icon")
        title = self.game_combo.get().strip()
        known = title in self.game_titles
        self.game_check.config(fg=theme.GREEN if known else theme.BG)
        save_text = "Save to database" if known else "Add to database"
        save_state = tk.NORMAL if title else tk.DISABLED
        if (self.save_game_button.cget("text"), str(self.save_game_button.cget("state"))) != (save_text, save_state):
            self.save_game_button.config(text=save_text, state=save_state)
        for entry, key, button in self.reset_buttons:
            changed = bool(self.loaded_game) and entry.get() != str(self.loaded_game.get(key, ''))
            button.config(state=tk.NORMAL if changed else tk.DISABLED)

    def tick(self):
        """Once-a-second refresh of timers."""
        try:
            self.check_countdown_finished()
            self.update_preview()
            symbol, text = self.timer_text()
            running = self.countdown_running() if symbol == "⏳" else (self.connected and self.start_time)
            self.timer_label.config(text=(symbol + " " if running else "") + text)
        finally:
            self.root.after(1000, self.tick)  # an error once must not stop the refresh for good

    def log_message(self, message):
        """Add a message to the activity log."""
        if message.startswith("ERROR"):
            tag = "error"
        elif message.startswith("WARNING"):
            tag = "warning"
        else:
            tag = ()
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] ", "time")
        self.log_text.insert(tk.END, f"{message}\n", tag)
        # Keep the newest lines only: the app can run for weeks in the tray
        lines = int(self.log_text.index("end-1c").split(".")[0]) - 1
        if lines > LOG_MAX_LINES:
            self.log_text.delete("1.0", f"{lines - LOG_MAX_LINES + 1}.0")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def connect_discord(self):
        """Connect to Discord Rich Presence."""
        # Get client ID from entry if not loaded from config
        client_id = self.client_id_entry.get().strip()
        
        if not client_id or client_id == "YOUR_CLIENT_ID_HERE":
            messagebox.showerror("Error", "Please enter a valid Discord Client ID.\n\n"
                               "Get one from: https://discord.com/developers/applications")
            self.log_message("ERROR: Invalid Client ID")
            return
        
        if client_id != self.client_id:
            self.save_settings(**{'Discord.CLIENT_ID': client_id})
        self.client_id = client_id
        self.rpc = DiscordRPC(self.client_id)

        if self.rpc.connect():
            self.want_connection = True
            self.set_connected(True)
            self.log_message("Successfully connected to Discord")
            self.run_pending_schedule()
        else:
            messagebox.showerror("Connection Error", 
                               "Failed to connect to Discord.\n\n"
                               "Make sure Discord is running and the Client ID is correct.")
            self.log_message(f"ERROR: Failed to connect to Discord: {self.rpc.last_error}")
    
    def disconnect_discord(self):
        """Disconnect from Discord Rich Presence."""
        self.want_connection = False  # don't let the watchdog reconnect
        if self.rpc:
            self.rpc.disconnect()
            self.session_logger.stop("disconnect")
            self.set_connected(False)
            self.log_message("Disconnected from Discord")

    def connection_watchdog(self):
        """Every few seconds: notice when Discord quits, and reconnect once it's back."""
        try:
            if self.connected and self.rpc and not self.rpc.is_alive():
                self.session_logger.stop("disconnect")
                self.set_connected(False)
                self.log_message("WARNING: Discord closed the connection. Reconnecting when it's back...")
            elif not self.connected and self.want_connection:
                self.try_reconnect()
        finally:
            self.root.after(WATCHDOG_MS, self.connection_watchdog)

    def try_reconnect(self):
        """Connect without any dialogs (startup and background retries); resend the last status."""
        if self.connected or not self.client_id:
            return
        if not self.rpc or self.rpc.client_id != str(self.client_id):
            self.rpc = DiscordRPC(self.client_id)
        if not self.rpc.connect():
            # Discord isn't running yet; the watchdog tries again
            if not self.waiting_for_discord:
                self.waiting_for_discord = True
                self.log_message(f"Waiting for Discord... ({self.rpc.last_error})")
            return
        self.waiting_for_discord = False
        self.set_connected(True)
        self.log_message("Connected to Discord")
        self.resend_last_status()
        self.run_pending_schedule()
    
    def reload_database(self):
        """Re-read the current database source (in the background: a Google Sheet can take a while)."""
        db = self.db
        settings = dict(db_path=db.db_path, use_google_sheets=db.use_google_sheets,
                        google_sheet_url=db.google_sheet_url, credentials_path=db.credentials_path)

        def done(new_db, error):
            if error:
                self.log_message(f"ERROR: Failed to reload database - {error}")
                messagebox.showerror("Error", f"Failed to reload database:\n{error}\n\n"
                                              "Your games from the last load are still there.")
                return
            self.db = new_db
            consoles = self.show_database()
            self.log_message(f"Database reloaded. {len(new_db.games_data)} games across {len(consoles)} consoles.")
            messagebox.showinfo("Success", "Database reloaded successfully!")
        self.load_database_async(lambda: GameDatabase(**settings), done)

    def load_database_async(self, make_db, done):
        """Build a GameDatabase with make_db() in a background thread, then call
        done(db, None) or done(None, error) on the Tk thread.

        Returns False (and says why) if a load is already running.
        """
        if self.database_busy():
            return False
        self.db_loading = True
        self.game_hint.config(text="Loading your games...")

        def work():
            try:
                db = make_db()
                error = db.last_error
            except Exception as e:
                db, error = None, str(e) or type(e).__name__
            self.post(finish, db, error)

        def finish(db, error):
            self.db_loading = False
            self.set_game_titles(self.game_titles)  # puts the game count back in the hint
            done(None if error else db, error)
        threading.Thread(target=work, daemon=True).start()
        return True

    def database_busy(self):
        """True (with a note in the log) while the database is loading in the background."""
        if self.db_loading:
            self.log_message("WARNING: Your games are still loading; try again in a moment")
        return self.db_loading

    def set_consoles(self, consoles, console=None):
        """Remember every sheet and list the ones for the current Games / Anime / Work / Reading mode.

        With a console, switches to its mode and selects it; otherwise selects the
        first sheet of the mode. Work and Reading are always there, sheet or not;
        Anime only with anime sheets. Returns the database's own sheets.
        """
        consoles = list(consoles)
        self.all_consoles = media.with_default_sheets(consoles)
        kinds = {media_of(c) for c in self.all_consoles}
        if console in self.all_consoles:
            self.media = media_of(console)
        elif self.media not in kinds:  # e.g. a database of only anime sheets
            self.media = MEDIA_ANIME if self.media == MEDIA_GAMES and MEDIA_ANIME in kinds else MEDIA_GAMES
        for mode, needed in ((MEDIA_ANIME, MEDIA_ANIME in kinds),
                             (MEDIA_GAMES, MEDIA_GAMES in kinds or MEDIA_ANIME not in kinds)):
            if needed:
                self.media_buttons[mode].grid()
            else:
                self.media_buttons[mode].grid_remove()
        shown = [c for c in self.all_consoles if media_of(c) == self.media]
        self.console_combo['values'] = shown
        if console in shown:
            self.console_combo.set(console)
        elif self.console_combo.get() not in shown:
            self.console_combo.set(shown[0] if shown else '')
        _, sheet_label, title_label, _ = MEDIA_LABELS[self.media]
        self.console_label.config(text=sheet_label.upper())
        self.game_label.config(text=title_label.upper())
        for mode, button in self.media_buttons.items():
            button.config(variant="tab_active" if mode == self.media else "tab")
        self.update_episode_row()
        return consoles

    def sheet_titles(self, console):
        """A sheet's titles, with the built-in ones for Work."""
        return media.titles_with_presets(console, self.db.get_all_game_titles_by_console(console))

    def title_row(self, title, console):
        """The database row of a listed title, or its built-in one."""
        return (self.db.get_game_data(title, console or None) or media.starter_row(console, title)
                or self.db.get_game_data(title))

    def select_console(self, console):
        """Select a sheet, switching Games / Anime / Work / Reading to match. False if it isn't one."""
        if console not in self.all_consoles:
            return False
        self.set_consoles(self.all_consoles, console)
        return True

    def show_outside_console(self, console):
        """Show a console that has no sheet (e.g. "PC" for a detected game, or none) under Games."""
        self.media = MEDIA_GAMES
        self.set_consoles(self.all_consoles)
        self.console_combo.set(console)
        self.update_episode_row()

    def on_media_selected(self, mode):
        """Games / Anime / Work / Reading clicked: list that kind of sheet and start on its first title."""
        if mode == self.media:
            return
        first = next((c for c in self.all_consoles if media_of(c) == mode), None)
        if first is None:  # Games, without any in the database: type a name
            self.show_outside_console('')
            self.set_game_titles([])
        else:
            self.set_consoles(self.all_consoles, first)
            self.on_console_selected(None)
        if not self.game_titles:
            self.clear_title()
            return
        self.on_game_selected(None)  # its row sets Activity (Watching for anime) and the text

    def clear_title(self):
        """Empty the title and its text, ready for a new one to be typed."""
        self.game_combo.set('')
        self.loaded_game = self.form_game = None
        for entry, _, _ in self.reset_buttons:
            entry.delete(0, tk.END)
        self.activity_var.set(ACTIVITY_CHOICES[0])
        self.load_episode_progress()

    def show_database(self, preferred_console=None):
        """Fill the console and game lists from self.db; returns the consoles.

        Keeps the selected console if the database has it, else preferred_console,
        else the first one.
        """
        consoles = self.db.get_consoles()
        console = next((c for c in (self.console_combo.get(), preferred_console) if c and c in consoles), None)
        self.set_consoles(consoles, console)
        console = self.console_combo.get()
        self.set_game_titles(self.sheet_titles(console) if console else [])
        game = self.game_combo.get().strip()
        # Fresh database row for the reset buttons; the form's text is left alone
        self.loaded_game = self.title_row(game, console) if game in self.game_titles else None
        self.reload_game_matcher()
        return consoles

    def load_startup_sheet(self):
        """Load the Google Sheet from config.ini once the window is up."""
        settings = dict(use_google_sheets=True, google_sheet_url=self.db.google_sheet_url,
                        credentials_path=self.db.credentials_path)
        preferred = ((self.last_status or {}).get('form') or {}).get('console')

        def done(db, error):
            if error:
                self.log_message(f"WARNING: Could not load your Google Sheet: {error}")
                return
            self.db = db
            consoles = self.show_database(preferred_console=preferred)
            self.log_message(f"Loaded {len(db.games_data)} games from Google Sheets across {len(consoles)} consoles")
        self.load_database_async(lambda: GameDatabase(**settings), done)

    def on_console_selected(self, event):
        """Update games list when console changes."""
        try:
            console = self.console_combo.get()
            titles = self.sheet_titles(console)
            self.set_game_titles(titles)
            if titles:
                self.game_combo.set(titles[0])
            _, sheet_label, _, noun = MEDIA_LABELS[self.media]
            self.log_message(f"{sheet_label} selected: {console} ({len(titles)} {noun}s)")
        except Exception as e:
            self.log_message(f"ERROR: Failed to update games for console - {e}")
    
    def on_db_source_change(self):
        """Handle database source radio button change."""
        source = self.db_source_var.get()
        
        if source == "Google Sheets":
            # Show Sheets frame and enable widgets; hide the local file frame
            self.sheets_url_frame.grid()
            self.sheets_url_entry.config(state=tk.NORMAL)
            self.load_sheets_button.config(state=tk.NORMAL)
            self.local_file_frame.grid_remove()
            self.log_message("Switched to Google Sheets mode")
        else:
            # Hide Sheets frame and disable widgets
            self.sheets_url_entry.config(state=tk.DISABLED)
            self.load_sheets_button.config(state=tk.DISABLED)
            self.sheets_url_frame.grid_remove()
            self.local_file_frame.grid()
            # Switch back to local file using default path if provided
            try:
                path = self.local_file_entry.get().strip()
                if not self.db.switch_to_local_file(db_path=path if path else None):
                    # Keep the sheet's games (and the saved setting) until a file loads
                    self.log_message(f"WARNING: Could not load the local file: {self.db.last_error}. "
                                     "Choose a file and click Load.")
                    return
                # Refresh dropdowns
                self.set_consoles(self.db.get_consoles())
                console = self.console_combo.get()
                titles = self.sheet_titles(console) if console else []
                self.set_game_titles(titles)
                self.log_message("Switched to local file mode")
                self.use_google_sheets = False
                self.save_settings(**{'GoogleSheets.USE_GOOGLE_SHEETS': False})
            except Exception as e:
                self.log_message(f"ERROR: Failed to switch to local file - {e}")

    def browse_local_file(self):
        """Open a file dialog to select a local database file."""
        filetypes = (
            ("Excel files", "*.xlsx *.xls"),
            ("CSV files", "*.csv"),
            ("All files", "*.*"),
        )
        filename = filedialog.askopenfilename(title="Select database file", filetypes=filetypes)
        if filename:
            self.local_file_entry.delete(0, tk.END)
            self.local_file_entry.insert(0, filename)
            self.log_message(f"Selected local file: {os.path.basename(filename)}")

    def load_local_file(self):
        """Load the selected local database file and refresh UI."""
        if self.database_busy():
            return
        path = self.local_file_entry.get().strip()
        if not path:
            messagebox.showwarning("No file selected", "Please choose a local database file.")
            return
        if not os.path.exists(path):
            messagebox.showerror("File not found", f"The file does not exist:\n{path}")
            return
        try:
            # Switch database to selected local file; on failure the previous games stay
            if not self.db.switch_to_local_file(db_path=path):
                raise RuntimeError(self.db.last_error)
            # Refresh consoles and games
            consoles = self.set_consoles(self.db.get_consoles())
            console = self.console_combo.get()
            self.set_game_titles(self.sheet_titles(console) if console else [])
            games_count = sum(len(self.db.get_all_game_titles_by_console(c)) for c in consoles)
            self.log_message(f"Loaded {games_count} games from local file across {len(consoles)} consoles")
            messagebox.showinfo("Success", "Local database loaded successfully!")
            self.use_google_sheets = False
            self.local_db_path = path
            self.reload_game_matcher()
            self.save_settings(**{'GoogleSheets.USE_GOOGLE_SHEETS': False, 'Settings.LOCAL_DATABASE': path})
        except Exception as e:
            self.log_message(f"ERROR: Failed to load local file - {e}")
            messagebox.showerror("Error", f"Failed to load local file:\n{e}")
    
    def load_google_sheets(self):
        """Load database from Google Sheets URL."""
        sheets_url = self.sheets_url_entry.get().strip()
        
        if not sheets_url:
            messagebox.showwarning("Missing URL", "Please enter a Google Sheets URL")
            return
        
        # Check for credentials file
        creds_path = self.credentials_path if self.credentials_path else "credentials.json"
        
        if not os.path.exists(creds_path):
            result = messagebox.askyesno(
                "Credentials Not Found",
                f"Credentials file '{creds_path}' not found.\n\n"
                "You need a Google Service Account credentials JSON file.\n\n"
                "Do you want to see instructions on how to create one?",
                icon='warning'
            )
            if result:
                self.show_google_sheets_help()
            return
        
        def done(db, error):
            if error:
                self.log_message(f"ERROR: Failed to load Google Sheets - {error}")
                messagebox.showerror("Error",
                                     f"Failed to load Google Sheet:\n\n{error}\n\n"
                                     "Make sure:\n"
                                     "1. The sheet URL is correct\n"
                                     "2. The sheet is shared with your service account email\n"
                                     "3. Your credentials file is valid")
                return  # the previous games and source stay
            self.db = db
            consoles = self.show_database()
            games_count = len(db.games_data)
            self.log_message(f"Successfully loaded {games_count} games from Google Sheets across {len(consoles)} consoles")
            messagebox.showinfo("Success", f"Loaded {games_count} games from Google Sheets!")
            self.use_google_sheets = True
            self.google_sheet_url = sheets_url
            self.save_settings(**{'GoogleSheets.USE_GOOGLE_SHEETS': True, 'GoogleSheets.SHEET_URL': sheets_url})

        # In the background: downloading a sheet can take a while
        if self.load_database_async(lambda: GameDatabase(use_google_sheets=True, google_sheet_url=sheets_url,
                                                         credentials_path=creds_path), done):
            self.log_message(f"Loading Google Sheet: {sheets_url[:50]}...")
    
    def show_google_sheets_help(self):
        """Show instructions for setting up Google Sheets API."""
        help_window = tk.Toplevel(self.root)
        help_window.title("Google Sheets Setup Instructions")
        help_window.geometry("600x500")
        help_window.configure(bg=theme.BG)
        theme.apply_dark_title_bar(help_window)

        close_button = theme.FlatButton(help_window, text="Close", command=help_window.destroy)
        close_button.pack(side=tk.BOTTOM, anchor=tk.E, padx=16, pady=12)

        text = tk.Text(help_window, wrap=tk.WORD, padx=16, pady=12, bg=theme.BG_TERTIARY,
                       fg=theme.TEXT, font=theme.FONT_BODY, relief="flat", bd=0,
                       highlightthickness=0, selectbackground=theme.BLURPLE)
        scrollbar = ttk.Scrollbar(help_window, orient="vertical", style="Dark.Vertical.TScrollbar",
                                  command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=(16, 0), padx=(0, 8))
        text.pack(fill=tk.BOTH, expand=True, padx=(16, 0), pady=(16, 0))
        
        instructions = """Google Sheets API Setup Instructions

1. Create a Google Cloud Project:
   - Go to https://console.cloud.google.com/
   - Create a new project (or select existing one)

2. Enable Google Sheets API:
   - In the Google Cloud Console, go to "APIs & Services" > "Library"
   - Search for "Google Sheets API"
   - Click on it and click "Enable"

3. Create Service Account:
   - Go to "APIs & Services" > "Credentials"
   - Click "Create Credentials" > "Service Account"
   - Fill in the service account details and click "Create"
   - Skip the optional permissions and click "Done"

4. Create and Download Key:
   - Click on the service account you just created
   - Go to the "Keys" tab
   - Click "Add Key" > "Create New Key"
   - Choose "JSON" format
   - The key file will download automatically

5. Save the Credentials File:
   - Rename the downloaded file to "credentials.json"
   - Place it in the same folder as this application
   - Or update config.ini with the path to your credentials file

6. Share Your Google Sheet:
   - Open your Google Sheet
   - Click "Share" button
   - Find the "client_email" in your credentials.json file
   - Share the sheet with that email address (viewer or editor access)
   - Example: my-service-account@my-project.iam.gserviceaccount.com

7. Get the Sheet URL:
   - Copy the full URL from your browser
   - Example: https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit
   - Paste it into the Google Sheets URL field in this app

That's it! Click "Load" to import your games from Google Sheets.
"""
        
        text.insert(tk.END, instructions)
        text.config(state=tk.DISABLED)
    
    def set_game_titles(self, titles):
        """Replace the game list (for a console) and clear any search filter."""
        # Every console change lands here, so this is where the colours follow the brand
        changed = theme.set_palette(self.root, theme.brand_for(self.console_combo.get()))
        if changed and hasattr(self, "log_text"):
            self.log_message(f"Theme: {theme.brand_name()}")
        self.game_titles = list(titles)
        self.game_combo['values'] = self.game_titles
        count = len(self.game_titles)
        if hasattr(self, "game_hint"):
            noun = MEDIA_LABELS[self.media][3] + ("s" if count != 1 else "")
            self.game_hint.config(text=f"{count} {noun}. Type to search, or enter any name." if count
                                  else "Type what you're reading and press Enter." if self.media == MEDIA_READING
                                  else "Type a game name, or load a database in Settings.")

    def on_game_typed(self, event):
        """Filter the dropdown to titles containing what has been typed."""
        if event.keysym in ("Return", "Up", "Down", "Escape", "Tab"):
            return
        text = self.game_combo.get().strip().lower()
        matches = [t for t in self.game_titles if text in t.lower()] if text else self.game_titles
        self.game_combo['values'] = matches
        self.update_preview()

    def on_game_selected(self, event):
        """Load the database row when the game box holds a known title (or any Work or Reading one)."""
        game_title = self.game_combo.get().strip()
        key = (game_title, self.console_combo.get())
        if game_title not in self.game_titles and (
                key == self.form_game or media.starter_row(key[1], game_title) is None):
            self.loaded_game = None
            return
        if self.loaded_game is not None and self.form_game == key:
            return
        game_data = self.title_row(game_title, key[1])
        self.loaded_game = game_data
        if key == self.form_game:
            # Back to the game whose details are already in the form (e.g. after fixing a
            # typo in its name): keep your edits rather than reloading them from the database
            return
        self.form_game = key

        if game_data:
            # Every field with a reset button maps to a database column
            for entry, key, _ in self.reset_buttons:
                self.reset_field(entry, key)

            # The Activity column is optional; unknown or empty values mean Playing
            activity = str(game_data.get('Activity', '')).strip().lower()
            matches = [c for c in ACTIVITY_CHOICES
                       if activity and (c.lower() == activity or c.split()[0].lower() == activity)]
            self.activity_var.set(matches[0] if matches else ACTIVITY_CHOICES[0])
            self.load_episode_progress()

            self.log_message(f"Loaded: {game_title}")
            self.schedule_cover_lookup()
    
    def database_values(self):
        """The form as database columns (everything that has a column; not party, timer or countdown)."""
        values = {key: entry.get().strip() for entry, key, _ in self.reset_buttons}
        activity = self.activity_var.get()
        values['Activity'] = "" if activity == ACTIVITY_CHOICES[0] else activity  # empty means Playing
        if self.is_anime_form() and self.episode_numbers()[1]:
            values['Episodes'] = str(self.episode_numbers()[1])
        return values

    def save_as_game(self):
        """Add the game in the form to the local database file, or update its row there."""
        title = self.game_combo.get().strip()
        if not title or self.database_busy():
            return
        if self.db.use_google_sheets:
            messagebox.showinfo("Google Sheets is read-only",
                                "This app can only read your Google Sheet. Add the game in the sheet, "
                                "then click Reload Database in Settings.")
            return
        if self.field_problems():
            self.jump_to_problem()  # don't store what Discord would reject
            return

        path = self.db.db_path
        is_csv = path.lower().endswith('.csv')
        console = 'All' if is_csv else database.sheet_name_for(self.console_combo.get().strip())
        where = os.path.basename(path) + ("" if is_csv else f" ({console})")
        if (self.db.get_game_data(title, console) is not None and not messagebox.askyesno(
                "Replace game?", f"{title} is already in {where}.\n\n"
                                 "Replace its details with what's in the form?")):
            return
        try:
            result = self.db.save_game(title, self.database_values(), console=console)
        except PermissionError:
            messagebox.showerror("Couldn't save", f"{path} is open in another program, probably Excel.\n\n"
                                                  "Close it there and try again.")
            return
        except Exception as e:
            self.log_message(f"ERROR: Could not save {title}: {e}")
            messagebox.showerror("Couldn't save", f"Could not save {title}:\n\n{e}")
            return

        if self.db.last_error:
            self.log_message(f"WARNING: Saved {title}, but the database didn't load again: {self.db.last_error}")
        self.set_consoles(self.db.get_consoles(), console)
        if console in self.all_consoles:
            self.set_game_titles(self.sheet_titles(console))
        self.loaded_game = self.db.get_game_data(title, console)
        self.form_game = (title, self.console_combo.get())  # the form now matches this saved row
        if not self.local_file_entry.get().strip():  # e.g. the first game created the file
            self.local_file_entry.insert(0, path)
        self.reload_game_matcher()
        self.log_message(f"{'Added' if result == 'added' else 'Updated'} {title} in {where}")
        self.refresh_controls()

    def update_presence(self, quiet=False):
        """Send the form to Discord. With quiet (background use), report problems only in the log.

        Returns True when Discord accepted the status.
        """
        if not self.rpc or not self.rpc.is_connected():
            if not quiet:
                messagebox.showwarning("Not Connected", "Please connect to Discord first.")
            return False
        if self.field_problems():
            if quiet:
                self.log_message(f"WARNING: Status not set: {next(iter(self.field_problems().values()))}")
            else:
                self.jump_to_problem()
            return False
        if self.detected and not self.applying_detected:
            self.detected['overridden'] = True  # your own status wins; don't swap it back later

        # The timer restarts for a different game, unless set to keep it
        game = self.game_combo.get().strip()
        switched = self.applied is not None and self.applied[0] != game
        restart = switched and not self.keep_timer_var.get()
        # A new episode of the same anime starts its own timer (and countdown)
        episode = (game, self.episode_numbers()[0]) if self.is_anime_form() and self.episode_numbers()[0] else None
        if episode and self.applied is not None and not switched and episode != self.applied_episode:
            restart = True
        countdown = self.countdown_minutes() if self.show_time_var.get() else None
        if not self.show_time_var.get():
            self.start_time = None
        elif not self.start_time or restart:
            self.start_time = int(time.time())
        if not countdown:
            self.end_time = None
        elif (not self.end_time or restart or countdown != self.applied_countdown
              or self.end_time <= time.time()):
            self.end_time = int(time.time() + countdown * 60)

        kwargs = self.presence_kwargs()
        session = (game or kwargs.get('large_text') or kwargs.get('details'),
                   self.console_combo.get().strip() or None)
        start, end = (None, self.end_time) if countdown else (self.start_time, None)
        sent = self.with_playtime(kwargs, session)
        success = self.send_to_discord(
            lambda: self.send_presence(start_timestamp=start, end_timestamp=end, **sent))

        if success:
            self.playtime_sent = self.playtime_label(*session)
            # A detected game's status is only for this run: don't restore it next start
            self.remember_status(kwargs, session, persist=not self.applying_detected)
            self.applied = self.presence_fields()
            self.applied_countdown = countdown
            self.applied_episode = episode
            self.away_watch.reset()
            self.session_logger.start(*session)
            self.log_message("Presence updated successfully")
            if game and self.rpc.name_accepted is False:
                self.log_message("Discord kept your application's name as the activity title. "
                                 "Rename the app in the Developer Portal to change it.")
            self.refresh_primary_button()
            return True
        if self.rpc.is_connected():
            reason = self.rpc.last_error or "unknown error"
            self.log_message(f"ERROR: Failed to update presence: {reason}")
            if not quiet:
                messagebox.showerror("Error", f"Failed to update presence.\n\n{reason}")
        elif not quiet:
            messagebox.showerror("Connection Lost",
                                 "Lost the connection to Discord.\n\n"
                                 "The app reconnects and sets your status again once Discord is running.")
        return False

    def presence_kwargs(self):
        """The form as DiscordRPC.update_presence arguments (without the timer), JSON-friendly."""
        def text(entry):
            return entry.get().strip() or None
        return {
            'name': self.game_combo.get().strip() or None,
            'details': text(self.details_entry),
            'state': text(self.state_entry),
            'large_image': text(self.large_image_entry),
            'large_text': text(self.large_text_entry),
            'small_image': text(self.small_image_entry),
            'small_text': text(self.small_text_entry),
            'party_size': self.party_size(),
            'activity_type': self.activity_var.get(),
            'status_display_type': self.status_display_var.get(),
            'details_url': text(self.details_url_entry),
            'state_url': text(self.state_url_entry),
            'large_url': text(self.large_url_entry),
            'small_url': text(self.small_url_entry),
            'buttons': self.presence_buttons(),
        }

    def form_entries(self):
        """Text inputs saved with the last status, by name."""
        entries = {
            'details': self.details_entry, 'details_url': self.details_url_entry,
            'state': self.state_entry, 'state_url': self.state_url_entry,
            'large_image': self.large_image_entry, 'large_text': self.large_text_entry,
            'large_url': self.large_url_entry, 'small_image': self.small_image_entry,
            'small_text': self.small_text_entry, 'small_url': self.small_url_entry,
        }
        for n, (label, url) in enumerate(self.button_entries, start=1):
            entries[f'button{n}_label'], entries[f'button{n}_url'] = label, url
        return entries

    def form_state(self):
        state = {name: entry.get() for name, entry in self.form_entries().items()}
        state.update(console=self.console_combo.get(), game=self.game_combo.get(),
                     activity=self.activity_var.get(), status_display=self.status_display_var.get(),
                     party=[v.get() for v in self.party_vars], show_time=self.show_time_var.get(),
                     countdown=self.countdown_entry.get(), countdown_action=self.countdown_action_var.get(),
                     episode=self.episode_var.get(), episodes_total=self.episodes_total_var.get())
        return state

    def set_form_state(self, state):
        """Fill the form from form_state() output, e.g. the status saved last time."""
        console = state.get('console', '')
        if console and self.select_console(console):
            self.set_game_titles(self.sheet_titles(console))
        game = state.get('game', '')
        self.game_combo.set(game)
        # The database row, so the reset buttons work, without overwriting the saved text
        self.loaded_game = self.title_row(game, console) if game in self.game_titles else None
        self.form_game = (game.strip(), self.console_combo.get())
        for name, entry in self.form_entries().items():
            entry.delete(0, tk.END)
            entry.insert(0, state.get(name, ''))
        if state.get('activity') in ACTIVITY_CHOICES:
            self.activity_var.set(state['activity'])
        if state.get('status_display') in STATUS_CHOICES:
            self.status_display_var.set(state['status_display'])
        for var, value in zip(self.party_vars, state.get('party') or ['', '']):
            var.set(value)
        self.show_time_var.set(bool(state.get('show_time', True)))
        self.countdown_entry.delete(0, tk.END)
        self.countdown_entry.insert(0, state.get('countdown', ''))
        if state.get('countdown_action') in COUNTDOWN_ACTIONS:
            self.countdown_action_var.set(state['countdown_action'])
        # Where you got to wins over the episode saved with an older status (e.g. a recent game)
        saved = (self.episode_progress.get(self.console_combo.get(), game.strip())
                 if self.is_anime_form() else None)
        self.set_episode_boxes(*(saved or (episodes.parse_count(state.get('episode')),
                                           episodes.parse_count(state.get('episodes_total')))))

    def remember_status(self, kwargs, session, active=True, persist=True):
        """Keep what was sent, to resend after a reconnect and (with persist) restore on the next start."""
        self.last_status = {'active': active, 'kwargs': kwargs, 'session': list(session),
                            'show_time': self.show_time_var.get(), 'form': self.form_state(),
                            'countdown': self.countdown_minutes(), 'end_time': self.end_time}
        self.last_applied_fields = self.presence_fields()
        if persist:
            self.save_last_status()
            self.add_recent_status(self.last_status['form'])

    def save_last_status(self):
        try:
            app_state.save_last_status(self.last_status)
        except OSError as e:
            self.log_message(f"WARNING: Could not save your status for next time: {e}")

    def restore_last_status(self):
        """Put the last status back in the form on startup (it's sent once Discord connects)."""
        saved = app_state.load_last_status()
        if not saved or not isinstance(saved.get('form'), dict) or not isinstance(saved.get('kwargs'), dict):
            return
        try:
            self.set_form_state(saved['form'])
        except Exception as e:  # a hand-edited or outdated file shouldn't stop the app
            self.log_message(f"WARNING: Could not restore your last status: {e}")
            return
        self.last_status = saved
        self.last_applied_fields = self.presence_fields()
        if not self.recent_statuses:  # e.g. the first run of a version with Recent games
            self.recent_statuses = app_state.add_recent([], copy.deepcopy(saved['form']))
        self.update_preview()
        game = saved['form'].get('game') or 'your status'
        self.log_message(f"Restored your last status ({game})" +
                         ("" if saved.get('active') else "; it was cleared, so it won't be sent"))

    def resend_last_status(self):
        """After connecting in the background, set the last status again (unless it was cleared)."""
        status = self.last_status
        if not status or not status.get('active') or not self.connected:
            return
        countdown = status.get('countdown') if status.get('show_time', True) else None
        if not status.get('show_time', True):
            self.start_time = None
        elif not self.start_time:
            self.start_time = int(time.time())
        if countdown:
            saved_end = self.end_time or status.get('end_time')
            action = self.countdown_action_var.get()
            if saved_end and saved_end <= time.time() and action != COUNTDOWN_KEEP:
                # It ran out while Discord (or the app) was away: do what it would have done then
                self.finished_end_time = saved_end
                if action == COUNTDOWN_CLEAR:
                    status['active'] = False
                    self.save_last_status()
                    self.log_message("Your countdown ended while disconnected, so your status wasn't set again")
                elif self.show_elapsed_after_countdown():
                    self.log_message("Your countdown ended while disconnected; your status is set again "
                                     "with elapsed time")
                elif not self.rpc.is_connected():
                    self.set_connected(False)
                return
            if saved_end and saved_end <= time.time():
                # "Keep the status": it stays as Discord showed it, ended; it doesn't start over
                if self.finished_end_time != saved_end:
                    self.finished_end_time = saved_end
                    self.log_message("Your countdown ended while disconnected; your status is set again as it was")
                self.end_time = saved_end
            else:
                # Keep counting down to the same moment (or start, if none was saved)
                self.end_time = saved_end or int(time.time() + countdown * 60)
            status['end_time'] = self.end_time
        else:
            self.end_time = None
        start, end = (None, self.end_time) if countdown else (self.start_time, None)
        if self.send_presence(start_timestamp=start, end_timestamp=end,
                                    **self.with_playtime(status['kwargs'], status['session'])):
            self.playtime_sent = self.playtime_label(*status['session'])
            self.applied = self.last_applied_fields
            self.applied_countdown = countdown
            self.away_watch.reset()
            self.session_logger.start(*status['session'])
            self.log_message("Your status was set again")
            self.refresh_primary_button()
        elif self.rpc.is_connected():
            self.log_message(f"ERROR: Could not set your status again: {self.rpc.last_error}")
        else:
            self.set_connected(False)

    def check_countdown_finished(self):
        """Once a second: when the applied countdown reaches 0, do what 'When the countdown ends' says."""
        if (not self.countdown_running() or self.end_time > time.time()
                or self.end_time == self.finished_end_time):
            return
        self.finished_end_time = self.end_time
        action = self.countdown_action_var.get()
        if action == COUNTDOWN_CLEAR:
            self.clear_presence(quiet=True)
            message = "Countdown finished; status cleared"
        elif action == COUNTDOWN_ELAPSED:
            ok = self.show_elapsed_after_countdown()
            message = "Countdown finished; now showing elapsed time" if ok else "Countdown finished"
            if not ok and not self.rpc.is_connected():
                self.session_logger.stop("disconnect")
                self.set_connected(False)  # the watchdog reconnects and handles it then
        else:
            message = "Countdown finished"
        self.log_message(message)
        self.tray.notify(message)

    def show_elapsed_after_countdown(self):
        """Send the last status again with the elapsed timer in place of its countdown.

        Uses the status as it was sent, not unsent edits in the form. Returns True on success.
        """
        status = self.last_status
        if not status or not self.rpc or not self.rpc.is_connected():
            return False
        # The form is "applied" afterwards only if it held exactly the sent status before
        baseline = self.applied if self.applied is not None else self.last_applied_fields
        unchanged = self.presence_fields() == baseline
        if not self.start_time:
            self.start_time = int(time.time())
        if not self.send_presence(start_timestamp=self.start_time,
                                        **self.with_playtime(status['kwargs'], status['session'])):
            if self.rpc.is_connected():
                self.log_message(f"ERROR: Could not switch to elapsed time: {self.rpc.last_error}")
            return False
        self.end_time = None
        self.applied_countdown = None
        self.away_watch.reset()
        form = status.get('form') if isinstance(status.get('form'), dict) else {}
        if self.countdown_entry.get() == form.get('countdown'):  # the countdown is over, unless you typed a new one
            self.countdown_entry.delete(0, tk.END)
        status.update(countdown=None, end_time=None, show_time=True)
        form['countdown'] = ''
        if unchanged:
            self.applied = self.last_applied_fields = self.presence_fields()
        else:
            self.applied = None  # your unsent edits are still pending
        self.session_logger.start(*status['session'])
        if status.get('active'):
            self.save_last_status()
        self.refresh_primary_button()
        return True

    def field_problems(self):
        """{entry: message} for every input Discord would reject."""
        problems = {}
        for entry, check in self.field_checks.items():
            message = check(entry.get())
            if message:
                problems[entry] = message
        return problems

    def show_field_problems(self, problems):
        """Swap a field's hint for its problem, in red, and outline the input."""
        # Tk's focus path, not focus_get(): that raises while a dropdown list has focus
        focused = str(self.root.tk.call("focus"))
        for entry, (box, label, hint) in self.field_hints.items():
            problem = problems.get(entry)
            text, colour = (problem, theme.RED) if problem else (hint, theme.TEXT_MUTED)
            if label.cget('text') != text or label.cget('fg').lower() != colour.lower():
                label.config(text=text, fg=colour)
                if text:
                    label.grid()
                else:
                    label.grid_remove()
            if str(entry) != focused:
                box.config(highlightbackground=theme.RED if problem else theme.BG_HOVER)

    def jump_to_problem(self):
        """Open the tab of the first field Discord would reject and put the cursor in it."""
        problems = self.field_problems()
        if not problems:
            return
        entry = next(iter(problems))
        self.show_tab(self.field_tabs[entry])
        entry.focus_set()
        self.log_message(f"WARNING: {problems[entry]}")

    # ------------------------------------------------------------ Discord's rate limit

    def send_presence(self, **kwargs):
        """Set the status on Discord (DiscordRPC.update_presence), keeping to Discord's rate limit.

        Past the limit the status waits and True is returned: it goes out, as the
        newest status, as soon as Discord takes another update (see flush_presence).
        """
        return self.send_or_wait('update', kwargs)

    def send_clear(self):
        """Clear the status on Discord, keeping to the rate limit like send_presence."""
        return self.send_or_wait('clear', None)

    def send_or_wait(self, kind, kwargs):
        wait = self.presence_limit.wait() if self.presence_limit else 0
        if wait <= 0 and self.presence_pending is None:
            return self.send_now(kind, kwargs)
        if not self.rpc or not self.rpc.is_connected():
            return False
        if self.presence_pending is None:
            self.log_message(f"Discord takes {ratelimit.LIMIT} status updates every "
                             f"{ratelimit.WINDOW_SECONDS:g} seconds; your latest goes out in {max(1, round(wait))}s")
        self.presence_pending = (kind, kwargs)  # only the newest matters: each one replaces the whole status
        if self.presence_job is None:
            self.presence_job = self.root.after(int(wait * 1000) + 50, self.flush_presence)
        return True

    def send_now(self, kind, kwargs):
        ok = self.rpc.update_presence(**kwargs) if kind == 'update' else self.rpc.clear_presence()
        if self.presence_limit:
            self.presence_limit.record()
        return ok

    def flush_presence(self):
        """Send the status that was waiting for the rate limit."""
        self.presence_job = None
        if self.presence_pending is None or not self.connected or not self.rpc:
            self.presence_pending = None
            return
        wait = self.presence_limit.wait() if self.presence_limit else 0
        if wait > 0:  # e.g. another update went out meanwhile
            self.presence_job = self.root.after(int(wait * 1000) + 50, self.flush_presence)
            return
        pending, self.presence_pending = self.presence_pending, None
        if self.send_now(*pending):
            return
        if self.rpc.is_connected():
            self.log_message(f"ERROR: Discord didn't take your status: {self.rpc.last_error}")
        else:
            self.session_logger.stop("disconnect")
            self.set_connected(False)  # the watchdog reconnects and sends your status

    def drop_pending_presence(self):
        """Forget a status waiting for the rate limit (e.g. Discord went away: reconnecting sends it)."""
        self.presence_pending = None
        if self.presence_job is not None:
            try:
                self.root.after_cancel(self.presence_job)
            except tk.TclError:
                pass
            self.presence_job = None

    def send_to_discord(self, action):
        """Run an RPC call; if Discord dropped the pipe (e.g. it restarted), reconnect and retry once."""
        if action():
            return True
        if self.rpc.is_connected():
            return False  # Discord answered but refused; reconnecting won't help
        self.log_message("WARNING: Lost connection to Discord, reconnecting...")
        if self.rpc.connect():
            self.set_connected(True)
            self.log_message("Reconnected to Discord")
            if action():
                return True
            if self.rpc.is_connected():
                return False
        self.session_logger.stop("disconnect")
        self.set_connected(False)
        self.log_message("ERROR: Could not reconnect to Discord")
        return False

    def clear_presence(self, quiet=False):
        """Clear Discord Rich Presence."""
        if not self.rpc or not self.rpc.is_connected():
            if not quiet:
                messagebox.showwarning("Not Connected", "Please connect to Discord first.")
            return
        if self.detected and not self.applying_detected:
            self.detected['overridden'] = True

        if self.send_to_discord(self.send_clear):
            self.session_logger.stop("clear")
            if self.last_status:  # still restored into the form next time, but not sent
                self.last_status['active'] = False
                self.save_last_status()
            self.start_time = None
            self.end_time = None
            self.applied = None
            self.away_watch.reset()
            self.log_message("Presence cleared")
            self.refresh_primary_button()
        else:
            self.log_message("ERROR: Failed to clear presence")
    
    def on_closing(self):
        """Handle application closing."""
        self.closing = True  # stops poll_ui_queue, which may be what called this (tray Quit)
        self.session_logger.stop("exit")
        self.tray.stop()
        self.hotkeys.stop()
        if self.rpc and self.rpc.is_connected():
            self.rpc.disconnect()
        self.root.destroy()

    # ------------------------------------------------------------ background work and the tray

    def post(self, func, *args):
        """Run func(*args) on the Tk thread; safe to call from any thread."""
        self.ui_queue.put((func, args))

    def poll_ui_queue(self):
        while not self.closing:
            try:
                func, args = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                func(*args)
            except Exception as e:
                print(f"Background task failed: {e!r}")
        if not self.closing:  # after the window is destroyed, Tk can't schedule anything
            self.root.after(200, self.poll_ui_queue)

    # ------------------------------------------------------------ recent games (tray menu)

    @staticmethod
    def recent_label(form):
        game, console = app_state.recent_key(form)
        return f"{game} · {console}" if console else game

    def add_recent_status(self, form):
        """Put a status you set at the top of the tray's Recent games, and save the list."""
        self.recent_statuses = app_state.add_recent(self.recent_statuses, copy.deepcopy(form))
        try:
            app_state.save_recent_statuses(self.recent_statuses)
        except OSError as e:
            self.log_message(f"WARNING: Could not save your recent games: {e}")
        self.refresh_tray_recent()

    def refresh_tray_recent(self):
        """Give the tray the recent games, ticking the one Discord shows now."""
        status = self.last_status
        showing = bool(self.connected and self.applied is not None and status and status.get('active')
                       and isinstance(status.get('form'), dict))
        self.tray.set_recent([(app_state.recent_key(f), self.recent_label(f)) for f in self.recent_statuses],
                             current=app_state.recent_key(status['form']) if showing else None)
        # Next episode, while an anime with an episode is your status
        form = status['form'] if showing else {}
        episode = episodes.parse_count(form.get('episode'))
        total = episodes.parse_count(form.get('episodes_total'))
        following = episodes.next_episode(episode, total) if episode and theme.is_anime(form.get('console')) else None
        self.tray.set_next_episode(f"Next episode ({episodes.format_state(following, total).lower()})"
                                   if following else None)

    def apply_recent_status(self, key):
        """Chosen from the tray: fill the form with a recent game and set it as your status."""
        form = next((f for f in self.recent_statuses if app_state.recent_key(f) == key), None)
        if form is not None:
            self.apply_saved_form(form, self.recent_label(form))

    def apply_saved_form(self, form, label):
        """Fill the form with a saved status (recent or favourite), send it and say how it went."""
        self.restore_form(copy.deepcopy(form))
        if not self.connected:
            message = f"Not connected to Discord; {label} is ready in the window"
        elif self.update_presence(quiet=True):
            message = f"Status set: {label}"
        else:
            message = f"Couldn't set {label}; see the Log tab"
        self.log_message(message)
        self.tray.notify(message)

    def status_summary(self):
        """Short description of what Discord shows, for the tray tooltip."""
        status = self.last_status
        if not self.connected:
            return "Not connected to Discord"
        if not status or not status.get('active') or self.applied is None:
            return "No status set"
        kwargs = status['kwargs']
        if self.away_watch.away:
            return f"Away: {kwargs.get('name') or kwargs.get('details') or 'status'} on hold"
        return f"{kwargs.get('activity_type') or 'Playing'} {kwargs.get('name') or kwargs.get('details') or ''}".strip()

    def on_unmap(self, event):
        """Minimizing hides the window to the tray, when that's turned on."""
        if (event.widget is self.root and self.minimize_to_tray_var.get()
                and self.root.state() == "iconic"):
            self.root.after_idle(self.hide_to_tray)

    def hide_to_tray(self):
        self.tray.set_title(f"{tray_module.TITLE}\n{self.status_summary()}")
        if not self.tray.show():
            return False
        self.root.withdraw()
        if not self.tray_hint_logged:
            self.tray_hint_logged = True
            self.log_message("Running in the system tray. Double-click its icon to open the window again.")
        return True

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.tray.hide()

    def minimize_on_start(self):
        """Started with --minimized (e.g. at sign-in): go to the tray, or the taskbar without it."""
        if not (self.minimize_to_tray_var.get() and self.hide_to_tray()):
            self.root.iconify()

    # ------------------------------------------------------------ PC game detection

    def start_game_detection(self):
        """Load Discord's game list (downloaded weekly) off the UI thread, then start matching."""
        if self.matcher is not None or self.matcher_loading:
            return
        self.matcher_loading = True
        custom = self.db.process_list() if self.db else []
        df = self.db.games_data if self.db else None
        titles = (list(zip(df['Game Title'], df['Console']))
                  if df is not None and 'Console' in df.columns else [])
        with_list = self.detect_games_var.get()  # the 13 MB list is only for PC games

        def load():
            try:
                matcher = game_detect.GameMatcher(game_detect.load_detectable() if with_list else (), custom)
            except Exception as e:
                print(f"Could not load the game list: {e!r}")
                matcher = game_detect.GameMatcher((), custom)
            emulators = emulator_detect.EmulatorMatcher(titles)
            self.post(self.on_matcher_ready, matcher, emulators, with_list)
        threading.Thread(target=load, daemon=True).start()

    def on_matcher_ready(self, matcher, emulators=None, with_list=True):
        self.matcher, self.matcher_loading = matcher, False
        self.emulator_matcher = emulators or emulator_detect.EmulatorMatcher(())
        self.matcher_has_list = with_list
        if self.detect_games_var.get() and not with_list:
            self.reload_game_matcher()  # PC games were turned on while it loaded
            return
        if game_detect.psutil is None:
            self.log_message("WARNING: Game detection needs the psutil package (pip install psutil)")
            return
        if self.detect_games_var.get():
            if len(matcher):
                self.log_message(f"Game detection on: {len(matcher)} game executables known")
            else:
                self.log_message("WARNING: Couldn't get Discord's game list; only games with a "
                                 "Process column in your database will be detected")
        if self.detect_emulators_var.get():
            self.log_message(f"Emulator detection on: {len(self.emulator_matcher)} database titles")
        self.detection_tick(reschedule=False)

    def reload_game_matcher(self):
        """Rebuild after the database changes, so its Process column and titles are picked up."""
        self.matcher = self.emulator_matcher = None
        if self.detection_on():
            self.start_game_detection()

    def detection_tick(self, reschedule=True):
        """Every few seconds, list processes in a thread (it takes about a second)."""
        try:
            if self.detection_on() and self.matcher is not None and not self.scan_running:
                self.scan_running = True
                matcher, emulators = self.matcher, self.emulator_matcher
                pc, emu = self.detect_games_var.get(), self.detect_emulators_var.get()

                def scan():
                    try:
                        games = []
                        if pc:
                            # With emulator detection on, an emulator isn't a game of its own
                            games = matcher.running_games(game_detect.running_processes(),
                                                          emulator_detect.is_emulator if emu else None)
                        if emu and emulators is not None:
                            in_emulators = emulators.running_games(emulator_detect.emulator_windows())
                            # Your own Process entries first, then emulators, then Discord's list
                            ordered = ([g for g in games if g['custom']] + in_emulators
                                       + [g for g in games if not g['custom']])
                            games, seen = [], set()
                            for game in ordered:
                                if game['name'] not in seen:
                                    seen.add(game['name'])
                                    games.append(game)
                    except Exception as e:
                        print(f"Process scan failed: {e!r}")
                        games = None
                    self.post(self.on_running_games, games)
                threading.Thread(target=scan, daemon=True).start()
        finally:
            if reschedule:
                self.root.after(DETECT_MS, self.detection_tick)

    def on_running_games(self, games):
        self.scan_running = False
        if games is None or not self.detection_on():
            return
        names = [g['name'] for g in games]
        if self.detected:
            if self.detected['game']['name'] in names:
                return  # still playing
            self.end_detected_game()
        if games and self.connected:
            self.start_detected_game(games[0])

    def start_detected_game(self, game):
        """Fill the form for a game that just started and send it, remembering what was set before."""
        prev = copy.deepcopy(self.last_status)
        # To put the form (with any unsent edits) and the timers back if Discord won't take it
        form_before, timers_before = self.form_state(), (self.start_time, self.end_time)
        title, console = game['name'], game['console']
        if console in self.all_consoles:
            state = {'console': console}
        else:
            # Not a database console (e.g. "PC"): show it without loading another console's games
            self.show_outside_console(console)
            self.set_game_titles([])
            state = {}
        state.update(game=title, activity=ACTIVITY_CHOICES[0], status_display=STATUS_CHOICES[0], show_time=True)
        self.set_form_state(state)
        if self.loaded_game:  # the game is in your database: use its text and images
            for entry, key, _ in self.reset_buttons:
                self.reset_field(entry, key)
            self.schedule_cover_lookup()
        else:  # only in Discord's list: its name and icon
            icon = game_detect.icon_url(game)
            if icon:
                self.large_image_entry.insert(0, icon)
            self.large_text_entry.insert(0, title if len(title) >= 2 else '')
        self.start_time = None  # a new game, a new timer
        self.end_time = None
        self.applying_detected = True
        try:
            ok = self.update_presence(quiet=True)
        finally:
            self.applying_detected = False
        if ok:
            self.detected = {'game': game, 'prev': prev, 'overridden': False, 'form_before': form_before}
            where = f" in {game['emulator']}" if game.get('emulator') else ""
            self.log_message(f"Detected {title}{where}; status set")
            return
        self.restore_form(form_before)
        self.start_time, self.end_time = timers_before
        if self.connected:
            # Discord or the field checks refused it: trying again every scan would keep
            # overwriting the form, so leave it until this game closes and starts again
            self.detected = {'game': game, 'prev': prev, 'overridden': False, 'failed': True}
            self.log_message(f"Detected {title}, but couldn't set it as your status; "
                             "your form is unchanged")

    def restore_form(self, state):
        """set_form_state, also bringing back a console that isn't in the database (e.g. PC, or none)."""
        console = state.get('console', '')
        if console not in self.all_consoles:
            self.show_outside_console(console)
            self.set_game_titles([])
        self.set_form_state(state)

    def end_detected_game(self):
        """The detected game closed: put back the status from before it, or clear it."""
        try:
            self.put_back_after_detected_game()
        finally:
            self.run_pending_schedule()  # a scheduled status that came due while it ran

    def put_back_after_detected_game(self):
        detected, self.detected = self.detected, None
        title = detected['game']['name']
        if detected.get('failed'):
            return  # it never became your status, so there's nothing to put back
        if detected['overridden']:
            self.log_message(f"{title} closed; keeping the status you set")
            return
        prev = detected['prev']
        # The status from before, or else the form as it was when the game started
        form = prev['form'] if prev else detected.get('form_before')
        if form:
            self.restore_form(form)
        self.last_status = prev
        self.last_applied_fields = self.presence_fields() if prev else None
        self.start_time = self.end_time = None
        if not self.connected:
            self.log_message(f"{title} closed")
            return
        if prev and prev.get('active'):
            self.applied = None
            self.resend_last_status()
            self.log_message(f"{title} closed; your previous status is back")
        else:
            self.applying_detected = True
            try:
                if self.send_clear():
                    self.session_logger.stop("clear")
                    self.applied = None
                    self.refresh_primary_button()
            finally:
                self.applying_detected = False
            self.log_message(f"{title} closed; status cleared")


def main():
    """Main entry point for the application."""
    # Look for config.ini and the database next to the exe (or main.py), even when
    # started from a shortcut or at sign-in with another working directory
    if getattr(sys, "frozen", False):
        os.chdir(os.path.dirname(sys.executable))
    else:
        os.chdir(os.path.dirname(os.path.abspath(__file__)))
    start_minimized = autostart.MINIMIZED_FLAG in sys.argv[1:]

    # One copy at a time: a second one would log every session twice and fight over the status
    instance = single_instance.SingleInstance()
    if not instance.acquire():
        if start_minimized:
            return  # started at sign-in while already running: nothing to show
        if not instance.show_running_copy():
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("Already running", "The app is already running. Look for its icon in the "
                                                   "system tray, or close it in Task Manager first.")
            root.destroy()
        return

    root = tk.Tk()
    if os.path.exists(APP_ICON):
        root.iconbitmap(default=APP_ICON)
    app = DiscordRPCApp(root, start_minimized=start_minimized)
    try:
        instance.listen(lambda: app.post(app.show_window))
    except OSError as e:
        print(f"Other copies won't be able to bring this window back: {e}")
    theme.apply_dark_title_bar(root)
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    try:
        root.mainloop()
    finally:
        instance.release()
    if app.restart_after_close:
        relaunch()


def relaunch():
    """Start the app again (after a restore), now that this copy has let go of the single-instance lock."""
    if getattr(sys, "frozen", False):
        # A fresh copy of the exe, not a child sharing this one's unpacked files
        args, env = [sys.executable], dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    else:
        args, env = [sys.executable, os.path.abspath(__file__)], None
    try:
        subprocess.Popen(args, env=env, close_fds=True)
    except OSError as e:
        print(f"Could not start the app again: {e}")


if __name__ == "__main__":
    main()

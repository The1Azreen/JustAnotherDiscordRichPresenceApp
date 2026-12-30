# Discord Rich Presence - Game Selector

A Python application with a graphical user interface (GUI) that allows you to display custom Discord Rich Presence status for video games. The app reads game information from an Excel/CSV database **or Google Sheets** and displays it on your Discord profile.

## Features

- 🎮 **Game Database**: Store multiple games in Excel/CSV or Google Sheets with custom details
- ☁️ **Google Sheets Support**: Load your game database directly from Google Sheets
- 🖥️ **User-Friendly GUI**: Easy-to-use interface built with tkinter
- 🔄 **Real-Time Updates**: Change your Discord status instantly
- ⏱️ **Elapsed Time**: Optional elapsed time display
- 👥 **Party Size**: Show "(1 of 4)" next to your status
- 🎬 **Activity Type**: Show Playing, Watching, Listening to or Competing in, and choose whether your member-list status shows the game name, state or details
- 🔗 **Links and Buttons**: Make the details, state and images clickable, and add up to two link buttons
- 🔍 **Game Search**: Type to filter your game list, or enter any name
- 📝 **Customizable**: Edit all presence fields directly in the UI
- 💾 **Remembers Everything**: Settings you change in the app are saved to `config.ini`, and your last status is restored (and sent again) the next time you start it
- 🔁 **Auto-Reconnect**: If Discord quits or restarts, the app reconnects when it's back and sets your status again, keeping the elapsed time
- 🕹️ **PC Game Detection**: Sets your status when a PC game starts (Discord's list of ~10,000 known games, plus your own) and puts your previous status back when it closes
- 👾 **Emulator Detection**: Reads the window title of RetroArch, PCSX2, DuckStation, Dolphin, RPCS3, Cemu, Ryujinx, yuzu, Citra, melonDS, mGBA, PPSSPP and ~40 other emulators, and sets the game from your database on its console
- 💤 **Away Status**: After a while without keyboard, mouse or controller input, your status says "Away from keyboard" (or is cleared) and goes back the moment you return. Console games, anime and reading never go away
- ⏰ **Scheduled Statuses**: Set a favourite or clear your status at a time of day, every day, on weekdays, weekends or one day of the week
- 💾 **Backup and Restore**: Your settings, favourites, schedule, anime progress, play history and game database in one zip file, with optional weekly backups
- 🔔 **Update Checker**: Tells you when a newer release is on GitHub, and opens its download page if you want it
- ⌨️ **Global Hotkeys**: Show or hide the window, set or clear your status, or switch to the next recent game from inside a game, without alt-tabbing
- ⏳ **Countdown**: Show "1:29:59 left" instead of elapsed time, and choose what happens when it reaches 0: keep the status, switch to elapsed time, or clear it (a tray notification tells you when the window is hidden)
- 🗔 **System Tray and Start with Windows**: Minimize to the tray and start at sign-in, so your status is set without opening the window. Right-click the tray icon and pick from **Recent games** (your last 5 statuses, with all their text, images and buttons) to switch status without opening the window
- ✅ **Field Checks**: Text Discord would reject (too short or long, links without http(s), half-filled buttons) is marked in red before you apply
- 📊 **Playtime Stats**: Sessions are logged automatically; the Stats tab shows playtime trends, top games and recent sessions
- ⏲️ **Playtime on Your Status**: "Palace 4 · 74h played": your total time on the game, from your Stats, on the state line or an image's hover text
- 🔥 **Streaks and Year in Review**: Your current and longest run of days played, and a wrapped-style look back at any year, with a summary to paste into Discord
- 🎨 **Console Themes**: The UI recolours itself for PlayStation, Xbox, Nintendo, Sega, SNK, Bandai or NEC when you switch console
- 📺 **Anime by Decade**: Anime series, films and OVAs from the 1960s to the 2020s, shown as "Watching", with an anime theme
- 💼 **Work and Reading**: Sections of their own next to Games and Anime, with ready-made work activities (Coding, Meeting, Studying...) and any book or manga title you type
- ⭐ **Favourites**: Save statuses under your own names (several per game, e.g. "Okami speedrun"), load them from the Presence tab, or set one from the tray in one click
- 🖼️ **Cover Art Lookup**: Finds a missing cover on Wikipedia (games and books) or AniList (anime, with its episode count), from a button on the Images tab or automatically when you pick the title
- 🔢 **Episode Tracking**: "Episode 7 of 26" as your anime's state line, your place kept for each title, and Next episode in the tray or on a hotkey, restarting the timer

## Screenshots

The UI is a retro desktop styled after [the1azreen.neocities.org](https://the1azreen.neocities.org/): bordered windows with title bars, bevelled buttons and a taskbar. Six tabs hold everything: Presence, Images, Buttons, Stats, Settings and Log. The Presence tab shows a live preview of your status, your favourites and the game picker. The colours follow the console you pick: PlayStation, Xbox, Nintendo, Sega, SNK, Bandai or NEC. Anime, work and reading have themes of their own.

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/playstation.png" alt="PlayStation theme with Gran Turismo 4 selected" width="200"><br>PlayStation</td>
    <td align="center"><img src="docs/screenshots/xbox.png" alt="Xbox theme with Halo 3 selected" width="200"><br>Xbox</td>
    <td align="center"><img src="docs/screenshots/nintendo.png" alt="Nintendo theme with Zelda: Tears of the Kingdom selected" width="200"><br>Nintendo</td>
    <td align="center"><img src="docs/screenshots/sega.png" alt="Sega theme with Sonic the Hedgehog selected" width="200"><br>Sega</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/snk.png" alt="SNK theme with Metal Slug selected" width="200"><br>SNK</td>
    <td align="center"><img src="docs/screenshots/bandai.png" alt="Bandai theme with Final Fantasy on WonderSwan Color selected" width="200"><br>Bandai</td>
    <td align="center"><img src="docs/screenshots/nec.png" alt="NEC theme with Bonk's Adventure selected" width="200"><br>NEC</td>
    <td align="center"><img src="docs/screenshots/anime.png" alt="Anime theme with Cowboy Bebop from the 1990s selected, showing Watching" width="200"><br>Anime</td>
  </tr>
</table>

## Prerequisites

- Python 3.9 or higher (required by pypresence 4.6)
- Discord Desktop App (must be running)
- Discord Developer Application (for Client ID)

## Installation

1. **Clone the repository**:
   ```bash
   git clone https://github.com/The1Azreen/JustAnotherDiscordRichPresenceApp.git
   cd JustAnotherDiscordRichPresenceApp
   ```

2. **Install required packages**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up Discord Application**:
   - Go to [Discord Developer Portal](https://discord.com/developers/applications)
   - Click "New Application" and give it a name
   - Copy the **Application ID** (this is your Client ID)
   - (Optional) Upload custom images under "Rich Presence > Art Assets"

4. **Configure the app**:
   - Paste the Application ID into **Settings → Discord Client ID** and connect; the app saves it to `config.ini` for you
   - Or edit `config.ini` yourself (copy it from `config.ini.example`) and replace `YOUR_CLIENT_ID_HERE`:
     ```ini
     [Discord]
     CLIENT_ID = 123456789012345678
     ```
    - (Optional) To default to Google Sheets on startup, set in the same file:
       ```ini
       [GoogleSheets]
       USE_GOOGLE_SHEETS = True
       SHEET_URL = https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit
       CREDENTIALS_PATH = credentials.json
       ```

## Windows Exe

To run the app without Python, build a standalone exe:

```bat
build_exe.bat
```

This installs the build tools in an environment of their own (`build\venv`), then writes `dist\JustAnotherDRP.exe` with the pixel-window icon from `assets\app.ico` (regenerate it with `python tools\make_icon.py`). Put `config.ini` and `games_database.xlsx` (and `credentials.json` if you use Google Sheets) next to the exe; it reads them from its own folder.

## Usage

### Using Local Files

1. **Run the application**:
   ```bash
   python main.py
   ```

2. **Select "Local File" as the database source** in the Settings tab

3. **Connect to Discord**:
   - Make sure Discord is running
   - Click **Connect to Discord** in the taskbar at the bottom
   - If configured correctly, the header shows "Connected" in green, with your Discord name and avatar

4. **Select a game** on the Presence tab:
   - Pick the console, then the game (type to search)
   - The fields fill in from your game database, and the preview card shows how it will look

5. **Customize (optional)**:
   - Edit any field: details, state, images (Images tab), link buttons (Buttons tab), party size, timer or countdown
   - Fields Discord would reject are outlined in red, with the reason underneath

6. **Apply your status**:
   - Click **Apply status** in the taskbar
   - Your Discord profile now shows the custom status. The button reads "No pending changes" until you edit something

7. **Clear your status**:
   - Click **Clear** in the taskbar to remove the Rich Presence

### Using Google Sheets

1. **Set up Google Sheets API** (see instructions below)

2. **Run the application**:
   ```bash
   python main.py
   ```

3. **Select "Google Sheets" as the database source**

4. **Enter your Google Sheets URL**:
   - Paste the full URL of your Google Sheet
   - Example: `https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit`

5. **Click "Load"**:
   - The app will load games from your Google Sheet
   - If there are issues, click the help prompt for setup instructions

6. **Continue with steps 3-7 from "Using Local Files"**

### Where to put the Discord Client ID and Google Sheet URL?

- In the app UI:
   - Client ID: Connection section > enter your Client ID in the "Client ID" textbox, then click Connect
   - Google Sheet URL: Game Selection > set Database Source to "Google Sheets" > paste the URL > click "Load"

- In config files (persist between runs):
   - `config.ini` → `[Discord] CLIENT_ID = ...`
   - `config.ini` → `[GoogleSheets] USE_GOOGLE_SHEETS = True` and `SHEET_URL = ...` and `CREDENTIALS_PATH = credentials.json`
   - With these set, the app will prefer the configured defaults; you can still override via the UI.

## Game Database

The game database can be stored in either:
- **Local file**: `games_database.xlsx` (now with multiple sheets)
- **Google Sheets**: A spreadsheet with one tab per console (e.g., PS3, PS4, PS5)

### Database Formats (supported)

1) Wide format (recommended): each row is one game, with these columns:

| Column | Description | Example |
|--------|-------------|---------|
| **Game Title** | Name of the game (shown in dropdown) | Pokemon Red |
| **Details** | First line of Rich Presence | Playing Pokemon Red |
| **State** | Second line of Rich Presence | Exploring Kanto |
| **Large Image** | Image URL or asset key for the large image | https://…/cover.jpg |
| **Large Image Text** | Hover text for large image | Pokemon Red |
| **Small Image** | Image URL or asset key for the small image | https://…/logo.png |
| **Small Image Text** | Hover text for small image | Catching Pokemon |

Optional columns (leave them out, or leave cells empty, if you don't need them):

| Column | Description | Example |
|--------|-------------|---------|
| **Activity** | `Playing` (default), `Watching`, `Listening` or `Competing` | Watching |
| **Details Link** / **State Link** | http(s) link opened by clicking that line | https://bulbapedia.bulbagarden.net |
| **Large Image Link** / **Small Image Link** | http(s) link opened by clicking that image | https://…/store-page |
| **Button 1 Label** / **Button 1 URL** | A link button under your status (label up to 32 characters) | Pokédex / https://… |
| **Button 2 Label** / **Button 2 URL** | A second button | |
| **Process** | PC games: executable(s) to detect, separated by commas; `.exe` is optional | hades.exe |
| **Episodes** | Anime: how many episodes, the total for episode tracking | 26 |

2) Long format (alternative): use columns `Game Title | Field | Value` and put each field in its own row. Supported Fields: `Details`, `State`, `Large Image`, `Large Image Text`, `Small Image`, `Small Image Text`, plus the optional columns above. The app will pivot this into wide format automatically.

### Multi-Sheet by Console

- Create one sheet/tab per console. For example: `PS3`, `PS4`, `PS5`.
- The sheet name becomes the Console value automatically.
- You can mix formats per sheet (wide or long), the app will normalize.
- Tab names also pick the UI colours:

  | Theme | Tab names that use it |
  |---|---|
  | PlayStation | starting with `PS`, or containing `PlayStation` |
  | Xbox | containing `Xbox` |
  | Nintendo | `NES`, `SNES`, `Nintendo 64`, `GameCube`, `Wii`, `Switch`, `Game Boy`, `DS`, `3DS` |
  | Sega | `SG-1000`, `Master System`, `Genesis`/`Mega Drive`, `Sega CD`, `32X`, `Saturn`, `Dreamcast`, `Game Gear` |
  | SNK | `Neo Geo` |
  | Bandai | `WonderSwan` |
  | NEC | `TurboGrafx`, `PC Engine`, `SuperGrafx`, `PC-FX` |
  | Anime | starting with `Anime` |
  | Work | `Work`, or starting with the word `Work` |
  | Reading | `Reading`, or starting with the word `Reading` |
- To use Google Sheets instead: create a spreadsheet with the same tab names and import each sheet of `games_database.xlsx` into its tab (File > Import in Google Sheets).

### Anime by Decade

Sheets named `Anime <decade>` (for example `Anime 1990s`) hold anime TV series, films and OVAs instead of games. When the database has any, an **Anime** button appears next to **Games** above the Console box on the Presence tab. It lists the decades in that box (labelled Decade), renames the Game box to Title, and switches the UI to the anime colours. The rows use the same columns as games, with `Activity` set to `Watching`, so Discord shows "Watching Cowboy Bebop". Anime sessions never pause for idle, because you don't touch the PC during an episode. Their small image is a decade badge from `assets/badges/anime-<decade>.png`.

### Work and Reading

The **Work** and **Reading** buttons are always there, next to Games; they need nothing in your database.

- **Work** has ready-made activities: Coding, Designing, Email, Meeting, Planning, Research, Studying and Writing. Pick one, or type your own and press Enter: "Thesis" fills in "Working on Thesis".
- **Reading** starts empty. Type a book, manga or anything else and press Enter: "Dune" fills in "Reading Dune". The State line is a good place for your chapter or page.
- Both come with a pixel-art picture as the large image: coding at a laptop for Work, reading in an armchair for Reading. A book's own cover replaces it when one is looked up. The pictures are in `assets/scenes/` (made by `python tools/make_scenes.py`) and, like the badges, show in Discord once they're pushed to GitHub.
- **Add to database** keeps a title (with its cover and text) in a `Work` or `Reading` sheet, created the first time. You can also make those sheets yourself, with the same columns as games. Your sheet's version of a ready-made activity replaces the built-in one. A CSV database has no sheets, so titles saved there are listed under Games.
- Discord has no "Working on" or "Reading" activity type, so friends see "Playing Dune" with "Reading Dune" under it. The **Activity** box has the other words Discord allows.
- Work goes away when you leave the PC (see Away Status); reading doesn't.
- Both count in your Stats totals and streaks. In the year in review they have parts of their own, apart from your top games.

### Favourites

Recent games keeps your last 5 statuses; **Favourites** keeps the ones you choose, up to 50, until you remove them. The row is under the preview card on the Presence tab.

- **Save**: type a name in the Favourites box (or leave it empty to use the game's, e.g. "Okami · PS2") and click **★ Save** (or press Enter). Everything in the form is kept: text, images, links, buttons, party size, timer and countdown settings. Several favourites can be the same game with different text, e.g. "Okami speedrun" and "Okami 100%". Saving under a name you already have asks before replacing it.
- **Load**: pick one from the box to fill the form; **Apply status** sends it, like any edit.
- **Set from the tray**: right-click the tray icon, **Favourites**, and pick one to set it as your status straight away.
- **Remove**: pick it in the box and click **Remove**.

They're kept in `favourites.json` in your user data folder. An anime favourite opens at the episode you've got to, not the one it was saved at.

### Cover Art Lookup

For a title with no Large Image, click **Find cover art** on the Images tab, or turn on **Settings → Look up missing cover art** to do it when you pick the title (or a detected game) without one.

- Games: the cover from the game's English Wikipedia article (its infobox image), the same `upload.wikimedia.org` links most of the database uses. Only an article whose title matches is used, so a different game with a similar name isn't picked.
- Reading: the cover from the book's English Wikipedia article, matched the same way. Work has no cover art to look up.
- Anime: the cover from AniList, which also fills in the episode total when it's empty. A title like `Cyborg 009 (film)` prefers the film over the series.
- The cover goes into the Large image field (and the title into its hover text, if empty). If that title is already your status and nothing else changed, the status is updated with the cover straight away. **Save to database** keeps it in your sheet.
- Only the title is sent. Each title is looked up once: results are kept in `cover_art.json` in your user data folder, and a title with no cover is tried again after 30 days (or whenever you click the button).
- Wikipedia limits how fast it's asked. If it's busy, the Images tab says so; try again in a minute.

### Episode Tracking

For an anime title, the Presence tab has an **Episode** row under the Title box: `− [7] of [26] +`.

- The episode becomes the state line, "Episode 7 of 26" (or "Episode 7" without a total), so your profile shows which one you're on. Emptying the episode box takes that line out again. A state line you typed yourself stays until you set an episode.
- Your place is kept for each title (in `anime_progress.json` in your user data folder), so picking the title again, or choosing it from Recent games, puts you back where you were.
- The total comes from an **Episodes** column in the anime sheet, if you add one, or you type it. **Save to database** writes a typed total into that column.
- **−** and **+** change the form; your status changes when you apply it, like any other edit. **Next episode** in the tray menu (shown while an anime with an episode is your status), or its hotkey, moves on one episode and sets your status straight away. It stops after the last episode.
- A new episode of the same title restarts the elapsed timer, and the countdown if you use one (e.g. 24 minutes an episode). Other edits keep the timer running.

### Adding New Games

**From the app (local Excel or CSV files):**
1. Pick the console, type the game's name in the Game box, and fill in the fields (text, images, links, buttons, activity)
2. Click **Add to database** under the Game box (it reads **Save to database** for a game that's already there, and asks before replacing it)

The game is saved into the console's sheet (a new sheet if the console doesn't have one yet; for a CSV, the single list). Only that game's row changes. Your other sheets, extra columns and the Process column stay as they are. If there's no database file yet, `games_database.xlsx` is created. Before each save, the previous file is copied to `<file>.bak`. Close the file in Excel first, because Excel locks files it has open. Party size, the timer and the countdown aren't saved because the database has no columns for them. Old `.xls` files and Google Sheets can't be saved to.

**For Local Files (Excel):**
1. Open `games_database.xlsx` in Excel
2. Select the console tab (e.g., `PS4`)
3. Add a row with your game information (wide) OR multiple rows (long)
4. Save the file
5. Click "Reload Database" in the app

**For Google Sheets:**
1. Open your Google Sheet
2. Select the console tab to edit (e.g., `PS5`)
3. Add your game(s) using wide or long format
4. Click "Reload Database" in the app (or "Load" if first time)

### Using Custom Images

The "Large Image" and "Small Image" fields accept either:

- **A direct image URL** (easiest): a link straight to a PNG, JPG or GIF, such as box art from `upload.wikimedia.org`. SVG files don't render, and the URL must be under 256 characters. Box art works well for the large image.
- **A console badge** for the small image: `assets/badges/` has a readable pixel badge per console (made by `python tools/make_badges.py`), linked as `https://raw.githubusercontent.com/The1Azreen/JustAnotherDiscordRichPresenceApp/main/assets/badges/<name>.png`. New badges show in Discord once they're pushed to GitHub; the app's preview reads them locally.
- **An Art Asset key**: upload images in the [Developer Portal](https://discord.com/developers/applications) under "Rich Presence" > "Art Assets" (1024x1024 recommended for large, 256x256+ for small), then use the name you gave each image. New assets can take a few minutes to appear; restart Discord if one doesn't show up.

Set hover text in "Large Image Text" and "Small Image Text".

## Google Sheets Setup

To use Google Sheets as your game database, you'll need to set up Google Sheets API access:

### Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Click "Select a project" > "New Project"
3. Give it a name (e.g., "Discord Rich Presence")
4. Click "Create"

### Step 2: Enable Google Sheets API

1. In the Cloud Console, go to **"APIs & Services"** > **"Library"**
2. Search for **"Google Sheets API"**
3. Click on it and click **"Enable"**
4. Also search for and enable **"Google Drive API"**

### Step 3: Create a Service Account

1. Go to **"APIs & Services"** > **"Credentials"**
2. Click **"Create Credentials"** > **"Service Account"**
3. Enter a name for your service account (e.g., "discord-rpc-app")
4. Click **"Create and Continue"**
5. Skip the optional permissions (click "Continue")
6. Click **"Done"**

### Step 4: Download Credentials

1. Click on the service account you just created
2. Go to the **"Keys"** tab
3. Click **"Add Key"** > **"Create New Key"**
4. Choose **"JSON"** format
5. Click **"Create"** - the file will download automatically
6. Rename the downloaded file to `credentials.json`
7. Place it in the same folder as your application

### Step 5: Prepare Your Google Sheet

1. Create a new Google Sheet or use an existing one
2. Format it with these columns in the first row:
   - `Game Title` | `Details` | `State` | `Large Image` | `Large Image Text` | `Small Image` | `Small Image Text`
3. Add your game data in the rows below

### Step 6: Share the Sheet

1. Open your Google Sheet
2. Click the **"Share"** button (top right)
3. Open your `credentials.json` file and find the **"client_email"** field
4. Copy that email address (it looks like: `your-service-account@your-project.iam.gserviceaccount.com`)
5. Paste it into the share dialog
6. Give it **"Viewer"** or **"Editor"** access
7. Click **"Share"** or **"Send"**

### Step 7: Get Your Sheet URL

1. Copy the full URL from your browser's address bar
2. Example: `https://docs.google.com/spreadsheets/d/1abc123xyz456/edit`
3. You can use either:
   - The full URL, OR
   - Just the sheet ID (the part between `/d/` and `/edit`)

### Step 8: Configure the App

**Option A: Use config.ini**
```ini
[GoogleSheets]
USE_GOOGLE_SHEETS = True
SHEET_URL = https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit
CREDENTIALS_PATH = credentials.json
```

**Option B: Use the GUI**
1. Run the app
2. Select "Google Sheets" radio button
3. Paste your sheet URL
4. Click "Load"

### Troubleshooting Google Sheets

**"Failed to load Google Sheet"**
- Verify the sheet URL is correct
- Make sure you shared it with the service account email
- Check that `credentials.json` exists in the app folder

**"Credentials file not found"**
- Make sure `credentials.json` is in the same folder as `main.py`
- Or update `CREDENTIALS_PATH` in `config.ini` with the correct path

**"Permission denied"**
- The sheet must be shared with the `client_email` from your credentials file
- Check the sharing settings in Google Sheets

**"API not enabled"**
- Make sure both Google Sheets API and Google Drive API are enabled in Google Cloud Console

## Playtime Stats

Every time you update your presence, the app starts logging a play session for that game. The session ends when you switch games, clear your presence, disconnect, close the app, or step away from the PC for longer than `IDLE_MINUTES` (it resumes automatically when you come back). Using an Xbox-style controller counts as being at the PC. Games on a console the app recognises (PlayStation, Xbox, Nintendo, Sega and the rest of the badge list) never pause for idle, because the PC sits untouched while you play them.

Open the **Stats** tab to see total playtime, session counts, a playtime chart, your top games and your recent sessions, for the last 7 days, the last 30 days, this month or all time.

<p align="center"><img src="docs/screenshots/stats.png" alt="Stats tab showing 60 hours played over the last 30 days, a current and longest streak, and a playtime-per-day chart" width="280"></p>

### Playtime on Your Status

Turn on **Settings → Show playtime on your status** to add your total time on the game to what friends see, e.g. `Palace 4 · 74h played` (`watched` for anime, `read` or `worked` for the other sections). **Show it on the** picks where: the **State line** (the default, after any state text), or the hover text of the **Large image** or **Small image** (the large one when there's no small image).

- It's the game's total from your Stats, on the console you picked, and it's shown from the first full hour, in whole hours, so your status changes at most once an hour. While you play, it goes up by itself.
- Only what's sent to Discord gets it: the form, your favourites and recent games keep your own text. The preview card shows it on the state line too.
- Text too long to fit with it is shortened (Discord allows 128 characters).

### Streaks and Year in Review

Under the totals, **Current streak** counts the days in a row you've played (a day counts with at least a minute logged) and **Longest streak** shows your best run ever, with its dates. A streak that reached yesterday is still going: play today to keep it.

Click **★ Your <year> in review** for a look back at a year (pick another from the box at the top):

- Hours played, on how many days and in how many sessions, and how many games (and how many were new to you that year)
- Your longest streak, longest session, biggest day, busiest month, favourite day of the week and most played console
- Playtime per month, your top games and the games you started that year
- Anime, reading and work, each on its own: hours, titles and the ones you spent most time on

<p align="center"><img src="docs/screenshots/year-review.png" alt="Year in review window showing 618 hours played in 2026, the longest streak, longest session, biggest day, busiest month, favourite day, top console and a playtime-per-month chart" width="280"></p>

**Copy summary** puts it on the clipboard as a few lines of text to paste into Discord. Totals, days and streaks count everything logged, as the Stats tab does; top games, new games and the top console are only about games.

Click **Export CSV** at the bottom of the Stats tab to save the selected period as two spreadsheet files in a folder you choose:

- `playtime-<period>-<date>-sessions.csv`: one row per session, with local start and end times, hours, game, console and why it ended
- `playtime-<period>-<date>-daily.csv`: hours per game per day

They open in Excel and Google Sheets with accented game names intact. Only your own copy is written; nothing is uploaded.

**Your history stays private.** It is stored on your machine in your user data folder, not in the project folder, so it can't be committed by accident:

- Windows: `%APPDATA%\JustAnotherDiscordRichPresenceApp\sessions.db`
- macOS: `~/Library/Application Support/JustAnotherDiscordRichPresenceApp/sessions.db`
- Linux: `~/.local/share/JustAnotherDiscordRichPresenceApp/sessions.db`

History older than two days is compacted automatically, so the file stays small and the Stats tab stays quick even after years of use. Your totals don't change.

### PC Game Detection

Turn on **Settings → Detect PC games** and the app checks every 15 seconds for a running PC game. When one starts, it fills in your status (its name and Discord's icon, or your database row if the game has one) and sends it. When the game closes, your previous status comes back, or the status is cleared if there wasn't one. If you set your own status while the game runs, the app leaves it alone.

- Games are recognised by their executable using Discord's public list of detectable games, the one Discord uses for its own "Playing ..." status. The app downloads it once a week to your user data folder (about 1.5 MB after trimming).
- For games that aren't on that list, add a **Process** column to your database with the executable name, e.g. `MyGame.exe` or just `MyGame`. You can also paste a full path (Explorer's "Copy as path" works, quotes and all) to match only that copy of the game. These entries win over Discord's list.
- Console games running in an emulator are found by **Detect emulator games**; see below.
- Discord may show the game twice: once from its own detection and once from this app. To avoid that, turn off **Activity Privacy → Share your detected activities with others** in Discord.

### Emulator Detection

Turn on **Settings → Detect emulator games** (it works with or without PC detection) and every 15 seconds the app reads the window titles of running emulators. Most emulators show the game there, e.g. `Dolphin 2412 | JIT64 | Vulkan | Super Mario Sunshine (GMSE01)` or `RetroArch Snes9x 1.62 || Legend of Zelda, The - A Link to the Past (USA)`. When the title names a game from your database, the app picks that console and game and sends its row, just like choosing it yourself. Closing the game, or the emulator, puts your previous status back.

- Supported: RetroArch (the console comes from the core), PCSX2, DuckStation, PCSX-Redux, ePSXe, RPCS3, shadPS4, PPSSPP, Vita3K, Dolphin, Cemu, Ryujinx, yuzu, suyu, Sudachi, Citron, Eden, Citra, Lime3DS, Azahar, melonDS, DeSmuME, mGBA, VisualBoyAdvance-M, SameBoy, BGB, Gambatte, Snes9x, bsnes, Mesen, FCEUX, Nestopia, Project64, simple64, Rosalie's Mupen GUI, ares, higan, Kega Fusion, BlastEm, Gens, Yabause, Kronos, SSF, Flycast, redream, Demul, nullDC, xemu, Xenia, MagicEngine, Mednafen, Oswan, NeoRAGEx, MAME and FinalBurn Neo. The list is in `app/emulator_detect.py`.
- Titles are compared without case, accents, punctuation, "The", region tags like `(USA)`, disc IDs, versions and ROM file extensions, so No-Intro file names match too. A ROM extension (`.gbc`, `.sms`, ...) also picks the console when a game is on more than one.
- Only games in your database are detected, and only on a console that emulator plays. Nothing is set while an emulator sits in its game list.
- With PC detection also on, an emulator itself is no longer detected as a PC game from Discord's list. A **Process** entry you added for it still is, and wins over the game in its window.
- The window title formats were written from what each emulator usually shows; versions change them. If a game in your database isn't picked up, its window title is what to compare against your row's Game Title.

Your last status is kept in the same folder, as `last_status.json`; delete it to start with an empty form. Set the `JADRPA_DATA_DIR` environment variable to use a different folder.

### Away Status

Turn on **Settings → Away status** to show friends when you've stepped away from a PC game.

- After **Away after** minutes (10 by default) without keyboard, mouse or Xbox-style controller input, the app swaps your status for the away one. The game, details and pictures stay; the state line says your **Away text** ("Away from keyboard") and the timer counts how long you've been gone.
- Set **When you're away** to **Clear the status** to hide your status instead.
- Touch the keyboard, mouse or controller and your real status comes back within a few seconds, with its own timer where it left off. A countdown that ran out meanwhile does what it was set to do.
- Games on a console (PlayStation, Xbox, Nintendo, Sega...), anime and reading never go away, because the PC sits untouched meanwhile. Only a status you've set counts: nothing happens while it's cleared.
- Your saved and restored status is always the real one, never the away one.

This is separate from the Stats tab's `IDLE_MINUTES`, which pauses play sessions in your playtime stats.

### Scheduled Statuses

Turn on **Settings → Scheduled statuses** to change your status at set times, e.g. a "Working" favourite at 09:00 on weekdays and **Clear status** at 23:30 every day.

- Each entry sets one of your **Favourites** (save the status as one on the Presence tab first) or clears your status. Add one with **At** (a 24-hour time like `9:00` or `21:30`), the days (every day, weekdays, weekends or one day of the week) and **Set**; **✕** removes it.
- If Discord isn't connected, or a detected game is running, when an entry comes due, it waits and runs once you're connected or the game closes.
- If the app wasn't running at the time, the entry is skipped. If the PC was asleep, the latest entry that came due while it slept runs when it wakes, so your status matches the schedule.
- An entry whose favourite you renamed or removed is shown in red and skipped; save a favourite under that name again to bring it back.

The entries are kept in `schedule.json` in your user data folder.

### Backup and Restore

**Settings → Backup and restore**:

- **Back up...** saves one zip file with `config.ini`, your favourites, recent games, last status, schedule, anime progress, cover art finds, play history (Stats) and, if you use a local file, your game database. Your Google `credentials.json` is never included: it's a secret key.
- **Restore...** puts a backup's files back. It first saves what you have now as a `before-restore-...` backup (the last 5 are kept), then restarts the app to load everything. The game database goes back where it was, or next to the app if that folder is gone.
- **Weekly backups** (off by default) makes an `auto-...` backup once a week, keeping the last 4.
- **Backups folder** opens the `backups` folder in your user data folder, where the weekly and before-restore backups are.

A backup from another PC works too, e.g. to move to a new one: install the app, then restore.

### Update Checker

**Settings → Check for updates** (on by default) asks GitHub for this repo's latest Release 20 seconds after startup and once a day. When it's newer than the version you're running (shown in Settings), an **Update available** button appears at the top of the window, the Log says so, and a notification appears if the window is hidden in the tray (once per version). Click the button to read what's new and open the Release page to download it. **Check now** asks straight away.

- Nothing is downloaded or installed by the app. Replace `JustAnotherDRP.exe` with the new one; your `config.ini`, database and user data folder stay as they are.
- Only an anonymous request for the latest Release is sent to GitHub.
- Drafts, pre-releases and tags that aren't version numbers are ignored.

**Publishing an update** (for whoever maintains the repo):

1. Bump `VERSION` in `app/__init__.py` (e.g. `1.0.0` to `1.1.0`) and commit.
2. Run `build_exe.bat`.
3. On GitHub, create a Release with the tag `v1.1.0`, describe what's new, and attach `dist\JustAnotherDRP.exe`.

### Global Hotkeys

Turn on **Settings → Global hotkeys** to use these while another program, like a game, has focus:

| Action | Default |
|---|---|
| Show or hide the window | `Ctrl+Alt+F7` |
| Set status (sends the form, e.g. your last status after clearing it) | `Ctrl+Alt+F8` |
| Clear status | `Ctrl+Alt+F9` |
| Next recent game (goes round your tray's Recent games) | `Ctrl+Alt+F10` |
| Next episode (anime; see Episode Tracking) | `Ctrl+Alt+F11` |

- To change one, click its box and press the keys. **Backspace** turns it off, **Esc** keeps it as it was.
- A letter, digit or Space needs two modifiers (e.g. `Ctrl+Shift+P`), and other keys at least Ctrl, Alt or Win, so other programs keep their shortcuts and typing isn't taken over. The defaults are function keys because `Ctrl+Alt+letter` is AltGr+letter, which types a character on many keyboard layouts.
- If another program already uses a combination, the box turns red and says so; choose another.
- While the window is in the tray, a notification confirms what a hotkey did.
- `Win` combinations can be set in `config.ini` (e.g. `SHOW_WINDOW = Win+Alt+D`); Windows keeps many of them for itself.

### How the data flows

```
session_log.py   raw events (start / stop / heartbeat), append-only
      |
pipeline.py      events -> sessions -> daily_playtime  (rebuilt each run)
      |
stats.py         period summaries for the Stats tab
```

The pipeline cleans up the raw events:
- A crash or forced close ends the session at the last heartbeat (written once a minute).
- A gap in heartbeats longer than 3 minutes (PC asleep, app frozen) isn't counted as playtime.
- Sessions shorter than a minute are dropped as mis-clicks.
- Sessions that run past midnight are split across both days.

You can also run it from the command line:

```bash
python -m app.pipeline                 # rebuild and print a summary
python -m app.pipeline --csv export/   # also export sessions and daily totals as CSV
```

To try the dashboard with fake data:

```bash
python tools/generate_sample_sessions.py      # writes sample_data/sessions.db
set JADRPA_DATA_DIR=sample_data               # Windows cmd (PowerShell: $env:JADRPA_DATA_DIR="sample_data")
python main.py
```

## File Structure

```
JustAnotherDiscordRichPresenceApp/
├── main.py                 # Main GUI application; starts the app
├── app/                    # The app's modules
│   ├── discord_rpc.py      # Discord Rich Presence handler
│   ├── database.py         # Game database reader (local & Google Sheets)
│   ├── session_log.py      # Logs play sessions to SQLite in your user data folder
│   ├── pipeline.py         # Turns raw session events into sessions and daily totals
│   ├── stats.py            # Stats queries for the Stats tab
│   ├── media.py            # Tells games, anime, work and reading apart; built-in work activities
│   ├── theme.py            # Retro window theme, brand palettes and custom widgets
│   ├── app_state.py        # Saves settings to config.ini and remembers the last status
│   ├── game_detect.py      # Detects running PC games from Discord's list of known games
│   ├── emulator_detect.py  # Detects console games from emulator window titles
│   ├── tray.py             # System tray icon
│   ├── hotkeys.py          # Global hotkeys (Windows RegisterHotKey)
│   ├── episodes.py         # Anime episode tracking and saved progress
│   ├── covers.py           # Cover art lookup (Wikipedia, AniList)
│   ├── away.py             # Away status after a while without input
│   ├── schedule.py         # Scheduled statuses (times, days, saved entries)
│   ├── updates.py          # Update checker (GitHub Releases)
│   ├── backup.py           # Backup and restore (one zip file)
│   ├── playtime.py         # Total playtime on the status ("42h played")
│   ├── ratelimit.py        # Keeps to Discord's limit of 5 status updates every 20 seconds
│   ├── autostart.py        # Start with Windows (per-user Run key)
│   └── single_instance.py  # Keeps to one running copy; opening it again shows the window
├── build_exe.bat           # Builds dist\JustAnotherDRP.exe with PyInstaller
├── assets/app.ico          # App icon
├── assets/badges/          # Console badges used as the Discord small image
├── assets/scenes/          # Pictures for Work and Reading titles without a cover
├── fonts/                  # Bundled pixel fonts (Press Start 2P, VT323)
├── tools/                  # Icon, badge, scene and sample session data generators
├── tests/                  # Unit tests (plus a stand-in Discord pipe for the connection tests)
├── docs/screenshots/       # Screenshots used in this README
├── games_database.xlsx     # Local game information database (you provide)
├── credentials.json        # Google Service Account credentials (you provide)
├── config.ini              # Configuration file (create from .example)
├── config.ini.example      # Configuration template
├── requirements.txt        # Python dependencies
├── .gitignore              # Git ignore rules
└── README.md               # This file
```

## Configuration Options

Most of these are also in the Settings tab, which saves your changes to `config.ini` (keeping its comments). You can also edit the file yourself:

```ini
[Discord]
# Your Discord Application ID
CLIENT_ID = YOUR_CLIENT_ID_HERE

[Settings]
# Connect on startup, waiting for Discord if needed, and set your last status again
AUTO_CONNECT = True

# Local game database file (saved when you load one in Settings)
LOCAL_DATABASE = games_database.xlsx

# Keep the elapsed timer running when you apply a different game
KEEP_TIMER_ON_SWITCH = False

# Hide the window to the system tray when you minimize it
MINIMIZE_TO_TRAY = False

# Add your total playtime for the game to your status ("42h played"), on the
# State line, Large image hover or Small image hover
SHOW_PLAYTIME = False
PLAYTIME_PLACE = State line

# Set your status automatically while a PC game is running
DETECT_GAMES = False

# Set your status from the game shown in an emulator's window title
DETECT_EMULATORS = False

# Update interval in seconds (future feature)
UPDATE_INTERVAL = 15

[GoogleSheets]
# Use Google Sheets instead of local file
USE_GOOGLE_SHEETS = False

# Google Sheets URL (full URL or just the sheet ID)
SHEET_URL = 

# Path to Google Service Account credentials
CREDENTIALS_PATH = credentials.json

[Stats]
# End a PC game's play session after this many minutes without keyboard, mouse
# or controller input (it resumes when you come back). Console games never
# pause. 0 disables idle detection.
IDLE_MINUTES = 15

[Away]
# Show you're away after this many minutes without keyboard, mouse or controller
# input (PC games only), and set your status back when you return
ENABLED = False
MINUTES = 10
# Show Away (keep the game, away text as the state) or Clear the status
MODE = Show Away
TEXT = Away from keyboard

[Schedule]
# Set favourites or clear your status at times of day (the times are kept in
# schedule.json in your user data folder and set up in Settings)
ENABLED = False

[Backup]
# Make a backup once a week in the backups folder of your user data folder
AUTO = False

[Updates]
# Look for a newer release on GitHub at startup and once a day (nothing is
# downloaded or installed until you choose to)
CHECK = True
# The version you were last told about (set by the app)
NOTIFIED =
```

## Troubleshooting

### "Failed to connect to Discord"
- Make sure Discord Desktop is running
- Verify your Client ID is correct
- Try restarting Discord

### "Import 'pypresence' could not be resolved"
- Run `pip install -r requirements.txt`
- Make sure you're using the correct Python environment

### "Database file not found"
- Make sure `games_database.xlsx` exists in the same folder as `main.py`
- Try creating a new Excel file with the correct column headers

### Images not showing
- For URLs: check the link opens the image itself (not a web page) and isn't an SVG
- For asset keys: use the exact name from "Art Assets" and wait a few minutes after uploading

### Google Sheets not loading
- See the [Google Sheets Setup](#google-sheets-setup) section above
- Make sure the sheet is shared with your service account email
- Verify both Google Sheets API and Google Drive API are enabled
- Check that credentials.json is in the correct location

### My status took a few seconds to change
- Discord takes at most 5 status updates every 20 seconds. When more than that come in a row (e.g. a detected game closing as a scheduled status comes due, or several statuses set quickly from the tray), the app waits and then sends only the newest one, so Discord always ends up on your latest status. The Log says how long it waits.

## Development

### Running Tests

Run the unit tests:

```bash
python -m unittest discover tests
```

On Windows, `tests/test_discord_rpc.py` connects to a stand-in Discord (`tests/fake_discord.py`) on pipe `discord-ipc-5` to check connecting and reconnecting, so your real Discord can stay open.

Test individual modules:

```bash
# Test database module
python -m app.database

# Test Discord RPC module (requires valid Client ID)
python -m app.discord_rpc
```

### Adding Features

Feel free to fork and modify! Some ideas:
- Multiple profile presets
- Database editor within the GUI
- Export Google Sheets to local file
- Sync between local and Google Sheets

## Dependencies

- `pypresence` - Discord Rich Presence library
- `gspread` - Google Sheets API wrapper
- `google-auth` - Google authentication library
- `openpyxl` - Excel file support
- `pandas` - Data manipulation
- `Pillow` - Cover art in the preview, and the tray icon
- `psutil` - Lists running processes for PC game detection
- `pystray` - System tray icon
- `tkinter` - GUI framework (included with Python)

## License

This project is open source. Feel free to use and modify as needed.

## Credits

Created by The1Azreen

Built with:
- [pypresence](https://github.com/qwertyquerty/pypresence) by qwertyquerty
- Python's tkinter for the GUI
- pandas and openpyxl for data handling

## Support

If you encounter issues:
1. Check the Activity Log in the app for error messages
2. Verify all configuration steps
3. Make sure Discord is running
4. Check that your Client ID is correct

For more help, please open an issue on GitHub.

## Example

Here's what your Discord profile might show:

```
🎮 Playing Pokemon Red
   Exploring Kanto
   [Pokemon Red Icon]
   Started: 15 minutes ago
```

Enjoy customizing your Discord Rich Presence! 🚀

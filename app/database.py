"""
Database module for reading game information from Excel/CSV files and Google Sheets.

Now supports multi-sheet databases where each worksheet corresponds to a console
(e.g., PS3, PS4, PS5). Provides console-aware helpers to list consoles and
filter games by console.
"""
import io
import os

import pandas as pd
try:
    import gspread
    from google.oauth2.service_account import Credentials
    from google.auth.exceptions import GoogleAuthError
except Exception:
    # Allow module import without Google libs; will error only when used
    gspread = None
    Credentials = None
    GoogleAuthError = Exception


# Columns of a game row. Only 'Game Title' is required; missing columns are left empty.
GAME_FIELDS = [
    'Game Title', 'Details', 'State', 'Large Image',
    'Large Image Text', 'Small Image', 'Small Image Text',
    # Optional Rich Presence extras
    'Activity',                     # Playing / Listening to / Watching / Competing in
    'Details Link', 'State Link',   # opened by clicking that line in Discord
    'Large Image Link', 'Small Image Link',
    'Button 1 Label', 'Button 1 URL', 'Button 2 Label', 'Button 2 URL',
    'Process',                      # PC games: executable(s) to detect, e.g. hades.exe
    'Episodes',                     # anime: how many episodes, the total for episode tracking
]

DEFAULT_SHEET = 'Games'  # sheet for a saved game when no console is chosen
SHEET_NAME_BAD_CHARS = '[]:*?/\\'


def sheet_name_for(console):
    """A worksheet name Excel accepts for a console: no []:*?/\\ and at most 31 characters."""
    name = "".join(c for c in str(console or "") if c not in SHEET_NAME_BAD_CHARS).strip()[:31].strip()
    return name or DEFAULT_SHEET


def save_game_to_file(path, console, title, values):
    """Add or update one game in an .xlsx or .csv database file, changing nothing else.

    Args:
        path: the database file; created if it doesn't exist yet
        console: worksheet to save into (created if missing); ignored for CSV
        title: the game title, matched as text against existing rows
        values: {column: text} for the game. Columns the file doesn't have are
            added only for non-empty values; other columns are left as they are.

    Before changing an existing file, it is copied to <path>.bak.
    Returns "added" or "updated". Raises PermissionError when the file is open
    in another program (Excel locks it), ValueError for unsupported files.
    """
    title = str(title).strip()
    if not title:
        raise ValueError("The game needs a title")
    values = {k: str(v or "").strip() for k, v in values.items() if k != 'Game Title'}
    ext = os.path.splitext(path)[1].lower()
    if ext == '.xlsx':
        save = _save_xlsx
    elif ext == '.csv':
        save = _save_csv
    elif ext == '.xls':
        raise ValueError("Saving into old .xls files isn't supported. Open the file in Excel and "
                         "save it as .xlsx, then load that file.")
    else:
        raise ValueError(f"Saving needs an .xlsx or .csv file, not {os.path.basename(path)}")

    if os.path.exists(path):
        with open(path, 'rb') as src, open(path + '.bak', 'wb') as backup:
            backup.write(src.read())
    tmp = path + '.saving' + ext
    try:
        result = save(path, tmp, console, title, values)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return result


def _save_xlsx(path, tmp, console, title, values):
    from openpyxl import Workbook, load_workbook

    name = sheet_name_for(console)
    if os.path.exists(path):
        # From memory: openpyxl keeps a file it loads open, which would block replacing it
        with open(path, 'rb') as f:
            wb = load_workbook(io.BytesIO(f.read()))
        ws = next((s for s in wb.worksheets if s.title.strip() == name), None)
        if ws is None:
            ws = wb.create_sheet(name)
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = name

    headers = {}
    for cell in ws[1]:
        header = GameDatabase._cell_text(cell.value)
        if header and header not in headers:
            headers[header] = cell.column
    if not headers:
        ws.cell(1, 1, 'Game Title')
        headers['Game Title'] = 1

    def column(header):
        """The column of a header, adding it at the end of the header row if missing."""
        if header not in headers:
            headers[header] = max(headers.values()) + 1
            ws.cell(1, headers[header], header)
        return headers[header]

    def row_title(row):
        return GameDatabase._cell_text(ws.cell(row, title_col).value)

    title_col = column('Game Title')
    if {'Field', 'Value'} <= set(headers):
        # Long format: one row per field. Replace this game's rows.
        rows = [r for r in range(2, ws.max_row + 1) if row_title(r) == title]
        for r in reversed(rows):
            ws.delete_rows(r)
        result = "updated" if rows else "added"
        next_row = _last_used_row(ws) + 1
        filled = [(field, value) for field, value in values.items() if value]
        if not filled:
            ws.cell(next_row, title_col, title)  # a game with only a title
        for field, value in filled:
            ws.cell(next_row, title_col, title)
            ws.cell(next_row, headers['Field'], field)
            ws.cell(next_row, headers['Value'], value)
            next_row += 1
    else:
        row = next((r for r in range(2, ws.max_row + 1) if row_title(r) == title), None)
        result = "updated" if row else "added"
        if row is None:
            row = _last_used_row(ws) + 1
            ws.cell(row, title_col, title)
        for field, value in values.items():
            if field in headers or value:
                ws.cell(row, column(field)).value = value or None  # cell(..., None) wouldn't clear it
    wb.save(tmp)
    return result


def _last_used_row(ws):
    """The last row with any value in it (max_row also counts formatted empty rows)."""
    for row in range(ws.max_row, 0, -1):
        if any(cell.value not in (None, "") for cell in ws[row]):
            return row
    return 0


def _save_csv(path, tmp, console, title, values):
    encoding = 'utf-8'
    if os.path.exists(path):
        with open(path, 'rb') as f:
            if f.read(3) == b'\xef\xbb\xbf':  # Excel's UTF-8 marker: keep it, so Excel reads it right
                encoding = 'utf-8-sig'
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding='utf-8-sig')
        df.columns = [str(c).strip() for c in df.columns]
    else:
        df = pd.DataFrame(columns=['Game Title'])
    if 'Game Title' not in df.columns:
        df['Game Title'] = ""
    matches = df.index[df['Game Title'].map(GameDatabase._cell_text) == title]
    result = "updated" if len(matches) else "added"
    if not len(matches):
        row = len(df)
        df.loc[row] = [title if c == 'Game Title' else "" for c in df.columns]
    else:
        row = matches[0]
    for field, value in values.items():
        if field in df.columns or value:
            if field not in df.columns:
                df[field] = ""
            df.at[row, field] = value
    df.to_csv(tmp, index=False, encoding=encoding)
    return result


class GameDatabase:
    """Handles reading and managing game data from local files and Google Sheets."""
    
    def __init__(self, db_path="games_database.xlsx", use_google_sheets=False,
                 google_sheet_url=None, credentials_path=None, load=True):
        """
        Initialize the game database.
        
        Args:
            db_path: Path to the Excel or CSV file containing game data
            use_google_sheets: Whether to load from Google Sheets instead of local file
            google_sheet_url: URL or ID of the Google Sheet
            credentials_path: Path to Google Service Account credentials JSON file
        """
        self.db_path = db_path
        self.use_google_sheets = use_google_sheets
        self.google_sheet_url = google_sheet_url
        self.credentials_path = credentials_path

        # Combined DataFrame containing all games. Will include a 'Console' column
        # when multiple worksheets are present.
        self.games_data = None  # type: pd.DataFrame | None

        # Optional mapping of console name -> DataFrame for that console
        self.games_by_console = {}  # type: dict[str, pd.DataFrame]

        # Google Sheets client
        self.gc = None

        # Why the last load failed, or None after a successful one
        self.last_error = None

        if load:
            self.load_database()
        else:  # empty for now, e.g. while the app loads a Google Sheet in the background
            self.games_data = pd.DataFrame(columns=GAME_FIELDS + ['Console'])

    @staticmethod
    def _cell_text(value):
        """A cell as text: numbers read from a spreadsheet (1942, or 1942.0 in a
        column with blanks) become "1942", and blanks become ""."""
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            return ""
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value).strip()

    @classmethod
    def _clean(cls, df: pd.DataFrame) -> pd.DataFrame:
        """Make every game field text and drop rows without a game title."""
        df = df.copy()
        for col in GAME_FIELDS:
            df[col] = df[col].map(cls._cell_text) if col in df.columns else ""
        return df[df['Game Title'] != ""].reset_index(drop=True)

    @classmethod
    def _normalize_sheet_df(cls, df: pd.DataFrame, console_name: str) -> pd.DataFrame:
        """Normalize a single worksheet DataFrame to wide format with expected columns.

        Supports two input formats:
        - Wide format: columns are already the expected fields.
        - Long format: columns include ['Game Title', 'Field', 'Value'] with one row per field.
        """
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]

        expected_cols = GAME_FIELDS

        # Detect long format
        if {'Game Title', 'Field', 'Value'}.issubset(set(df.columns)):
            # Pivot to wide format
            long_df = df[['Game Title', 'Field', 'Value']].copy()
            long_df['Field'] = long_df['Field'].astype(str).str.strip()
            pivot = long_df.pivot_table(index='Game Title', columns='Field', values='Value', aggfunc='first')
            pivot = pivot.reset_index()
            # Ensure expected columns
            for col in expected_cols:
                if col not in pivot.columns:
                    pivot[col] = ""
            wide = pivot[expected_cols]
        else:
            # Treat as wide; ensure expected columns exist
            for col in expected_cols:
                if col not in df.columns:
                    df[col] = ""
            wide = df[expected_cols]

        wide = cls._clean(wide)
        wide['Console'] = console_name or 'Unknown'
        return wide

    def load_database(self):
        """Load the game database from local file or Google Sheets.

        Returns True on success. On failure, returns False, sets last_error, and
        keeps the games from the last successful load (or an empty database).
        """
        try:
            if self.use_google_sheets:
                games_data, games_by_console = self.load_from_google_sheets()
            else:
                games_data, games_by_console = self.load_from_local_file()
        except Exception as e:
            self.last_error = str(e) or type(e).__name__
            print(f"Error loading database: {self.last_error}")
            if self.games_data is None:
                self.games_data = pd.DataFrame(columns=GAME_FIELDS + ['Console'])
                self.games_by_console = {}
            return False
        self.games_data, self.games_by_console = games_data, games_by_console
        self.last_error = None
        return True

    def load_from_google_sheets(self):
        """Read the game database from Google Sheets.

        Supports multiple worksheets: each worksheet is treated as a console tab.
        The worksheet title will be used as the 'Console' value.

        Returns (all games, {console: games}); raises if the sheet can't be read.
        """
        if not self.google_sheet_url:
            raise ValueError("Google Sheets URL not provided")

        # Set up Google Sheets authentication
        scopes = [
            'https://www.googleapis.com/auth/spreadsheets.readonly',
            'https://www.googleapis.com/auth/drive.readonly'
        ]

        # Try service account authentication first
        if self.credentials_path and os.path.exists(self.credentials_path):
            if Credentials is None or gspread is None:
                raise RuntimeError("Google libraries not installed. Install requirements.")
            creds = Credentials.from_service_account_file(self.credentials_path, scopes=scopes)
            self.gc = gspread.authorize(creds)
            print(f"Authenticated with service account from {self.credentials_path}")
        else:
            # Try to use gspread's built-in service account discovery
            if gspread is None:
                raise RuntimeError("gspread not installed. Install requirements.")
            try:
                self.gc = gspread.service_account(filename=self.credentials_path)
            except Exception as e:
                raise ValueError("Google Sheets authentication failed. "
                                 f"Please provide valid credentials file path. ({e})")
            print("Authenticated with default service account")

        # Open by URL, or treat the text as the sheet ID/key
        try:
            if 'docs.google.com' in self.google_sheet_url:
                sheet = self.gc.open_by_url(self.google_sheet_url)
            else:
                sheet = self.gc.open_by_key(self.google_sheet_url)
        except Exception as e:
            raise ValueError(
                f"Could not open Google Sheet. Make sure:\n"
                f"1. The sheet is shared with your service account email\n"
                f"2. The URL or ID is correct\n"
                f"Error: {e}"
            )

        # Read all worksheets and build console mapping
        frames = {}
        for ws in sheet.worksheets():
            data = ws.get_all_values()
            if not data or len(data) < 2:
                continue  # empty worksheet
            df = pd.DataFrame(data[1:], columns=data[0])
            self._add_console(frames, (ws.title or "").strip(), df)

        if not frames:
            raise ValueError("Google Sheet has no valid data in any worksheet")
        games_data = pd.concat(frames.values(), ignore_index=True)
        print(f"Loaded {len(games_data)} games from Google Sheets across {len(frames)} consoles")
        return games_data, frames

    def _add_console(self, frames, console, df):
        """Normalize one sheet into frames[console], skipping sheets without games."""
        if df is None or df.empty:
            return
        norm = self._normalize_sheet_df(df, console)
        if not norm.empty:
            frames[norm['Console'].iloc[0]] = norm

    def load_from_local_file(self):
        """Read the game database from a local Excel or CSV file.

        - Excel: each sheet is a console tab, named after the sheet.
        - CSV: a single console named 'All'.

        Returns (all games, {console: games}); raises if the file can't be read.
        """
        if not os.path.exists(self.db_path):
            raise FileNotFoundError(f"Database file not found: {self.db_path}")

        frames = {}
        if self.db_path.lower().endswith('.csv'):
            self._add_console(frames, 'All', pd.read_csv(self.db_path))
        else:
            try:
                sheets = pd.read_excel(self.db_path, sheet_name=None)
            except Exception:
                if self.db_path.lower().endswith(('.xlsx', '.xls')):
                    raise
                # Unknown extension and not Excel: try it as CSV
                sheets = {'All': pd.read_csv(self.db_path)}
            for sheet_name, df in sheets.items():
                self._add_console(frames, str(sheet_name).strip(), df)

        columns = GAME_FIELDS + ['Console']
        games_data = (pd.concat(frames.values(), ignore_index=True) if frames
                      else pd.DataFrame(columns=columns))
        print(f"Loaded {len(games_data)} games from local database across {len(frames)} consoles")
        return games_data, frames

    def get_all_game_titles(self):
        """Deprecated. Use get_games_by_console or get_all_game_titles_by_console.

        Kept for backward compatibility; returns all titles across all consoles.
        """
        if self.games_data is None or self.games_data.empty:
            return []
        return self.games_data['Game Title'].tolist()

    def get_consoles(self):
        """Return a sorted list of available console names (worksheet names)."""
        if self.games_by_console:
            return sorted(list(self.games_by_console.keys()))
        if self.games_data is not None and not self.games_data.empty and 'Console' in self.games_data.columns:
            return sorted(self.games_data['Console'].dropna().unique().tolist())
        return []

    def get_all_game_titles_by_console(self, console):
        """Return all game titles for a specific console."""
        if not console:
            return self.get_all_game_titles()
        if self.games_by_console and console in self.games_by_console:
            df = self.games_by_console[console]
            if df is not None and not df.empty:
                return df['Game Title'].dropna().tolist()
            return []
        if self.games_data is None or self.games_data.empty:
            return []
        df = self.games_data[self.games_data['Console'] == console]
        return df['Game Title'].dropna().tolist()
    
    def get_game_data(self, game_title, console: str | None = None):
        """
        Get all data for a specific game.
        
        Args:
            game_title: The title of the game to look up
            console: Optional console to filter by
            
        Returns:
            Dictionary containing game data, or None if not found
        """
        if self.games_data is None or self.games_data.empty:
            return None

        if console:
            df = self.games_by_console.get(console)
            if df is None or df.empty:
                return None
            game_row = df[df['Game Title'] == game_title]
        else:
            game_row = self.games_data[self.games_data['Game Title'] == game_title]

        if game_row.empty:
            return None
        
        # Convert to dictionary, handling NaN values
        game_dict = game_row.iloc[0].to_dict()
        
        # Replace NaN with empty strings
        for key, value in game_dict.items():
            if pd.isna(value):
                game_dict[key] = ""
        
        return game_dict
    
    def reload_database(self):
        """Reload the database from file."""
        return self.load_database()
    
    def save_game(self, title, values, console=None):
        """Add or update a game in the local database file, then reload it.

        Only local .xlsx and .csv files can be saved to; see save_game_to_file.
        Returns "added" or "updated". If the file saved but won't load again,
        last_error says why.
        """
        if self.use_google_sheets:
            raise ValueError("Google Sheets is read-only in this app. Add the game in your sheet, "
                             "then click Reload Database.")
        result = save_game_to_file(self.db_path, console, title, values)
        self.load_database()
        return result

    def switch_to_google_sheets(self, google_sheet_url, credentials_path=None):
        """
        Switch from local file to Google Sheets.
        
        Args:
            google_sheet_url: URL or ID of the Google Sheet
            credentials_path: Path to credentials JSON file
            
        Returns:
            True if successful. Otherwise False, with last_error set and the
            previous source and games kept.
        """
        return self._switch(use_google_sheets=True, google_sheet_url=google_sheet_url,
                            credentials_path=credentials_path)

    def switch_to_local_file(self, db_path=None):
        """
        Switch from Google Sheets to local file.

        Args:
            db_path: Path to local database file (optional)

        Returns:
            True if successful. Otherwise False, with last_error set and the
            previous source and games kept.
        """
        return self._switch(use_google_sheets=False, db_path=db_path or self.db_path)

    def _switch(self, **source):
        """Load from a new source; if that fails, go back to the previous one."""
        previous = {key: getattr(self, key) for key in source}
        for key, value in source.items():
            setattr(self, key, value)
        if self.load_database():
            return True
        for key, value in previous.items():
            setattr(self, key, value)
        return False

    # Backwards-compat convenience alias
    def process_list(self):
        """[(executable, game title, console)] from the optional 'Process' column.

        A cell can hold several executables separated by commas or semicolons.
        """
        df = self.games_data
        if df is None or df.empty or 'Process' not in df.columns:
            return []
        result = []
        for _, row in df[df['Process'].astype(str).str.strip() != ''].iterrows():
            for exe in str(row['Process']).replace(';', ',').split(','):
                if exe.strip():
                    result.append((exe.strip(), row['Game Title'], row.get('Console', '')))
        return result

    def get_games_by_console(self, console):
        return self.get_all_game_titles_by_console(console)


if __name__ == "__main__":
    # Test the database module
    db = GameDatabase()
    print("Available games:")
    for title in db.get_all_game_titles():
        print(f"  - {title}")
    
    # Test retrieving a specific game
    game = db.get_game_data("Pokemon Red")
    if game:
        print("\nPokemon Red data:")
        for key, value in game.items():
            print(f"  {key}: {value}")

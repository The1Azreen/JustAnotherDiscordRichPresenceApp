"""
Global hotkeys: key combinations that work while another program has focus.

Uses Windows' RegisterHotKey, so only the chosen combinations are taken (no
keyboard hook), and a combination another program already holds is reported
instead of silently not working. Hotkeys belong to the thread that registers
them, so a small thread registers them and waits for presses.
"""
import os
import threading

# RegisterHotKey modifiers
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
MODIFIERS = [("Ctrl", MOD_CONTROL), ("Alt", MOD_ALT), ("Shift", MOD_SHIFT), ("Win", MOD_WIN)]
MODIFIER_ALIASES = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT,
                    "win": MOD_WIN, "windows": MOD_WIN}

# Key name (as shown) -> virtual-key code
KEYS = {chr(c): c for c in range(ord("A"), ord("Z") + 1)}
KEYS.update({str(d): ord(str(d)) for d in range(10)})
KEYS.update({f"F{n}": 0x6F + n for n in range(1, 25)})
KEYS.update({f"Numpad{d}": 0x60 + d for d in range(10)})
KEYS.update({"Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24,
             "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D,
             "Delete": 0x2E, "Pause": 0x13})
KEY_ALIASES = {name.lower(): name for name in KEYS}
KEY_ALIASES.update({"pgup": "PageUp", "pgdn": "PageDown", "ins": "Insert", "del": "Delete"})

# Tk key names (event.keysym) that differ from ours
TK_KEYS = {"space": "Space", "Prior": "PageUp", "Next": "PageDown"}
TK_MODIFIER_KEYS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
                    "Win_L", "Win_R", "Meta_L", "Meta_R", "Super_L", "Super_R", "Caps_Lock", "Num_Lock"}
# event.state bits, as Tk reports them on Windows
TK_SHIFT, TK_CONTROL, TK_ALT = 0x1, 0x4, 0x20000

# Actions, in the order they're shown, with their default keys. Function keys,
# since Ctrl+Alt+letter is AltGr+letter, which types a character on many layouts.
ACTIONS = [
    ("SHOW_WINDOW", "Show or hide the window", "Ctrl+Alt+F7"),
    ("SET_STATUS", "Set status", "Ctrl+Alt+F8"),
    ("CLEAR_STATUS", "Clear status", "Ctrl+Alt+F9"),
    ("NEXT_RECENT", "Next recent game", "Ctrl+Alt+F10"),
    ("NEXT_EPISODE", "Next episode (anime)", "Ctrl+Alt+F11"),
]
DEFAULTS = {action: keys for action, _, keys in ACTIONS}


def supported():
    return os.name == "nt"


def parse(text):
    """(modifiers, virtual-key code, text as shown) for "ctrl+alt+f7"; raises ValueError.

    A key needs Ctrl, Alt or Win with it, so the hotkey can't take a key you
    type with (F13 to F24, which no keyboard types with, can go alone), and a
    letter, digit or Space needs two modifiers, so Ctrl+C and the like stay free.
    """
    parts = [p.strip() for p in str(text).replace(" ", "").split("+")]
    if not parts or not parts[-1]:
        raise ValueError("Choose a key")
    mods = 0
    for part in parts[:-1]:
        mod = MODIFIER_ALIASES.get(part.lower())
        if mod is None:
            raise ValueError(f"{part} isn't Ctrl, Alt, Shift or Win")
        mods |= mod
    key = KEY_ALIASES.get(parts[-1].lower())
    if key is None:
        if parts[-1].lower() in MODIFIER_ALIASES:
            raise ValueError("Add a key after the modifiers")
        raise ValueError(f"{parts[-1]} can't be used as a hotkey")
    function_key = key.startswith("F") and key[1:].isdigit()
    if not mods & (MOD_CONTROL | MOD_ALT | MOD_WIN):
        if not (function_key and int(key[1:]) >= 13):
            raise ValueError("Add Ctrl, Alt or Win, so typing isn't taken over")
    elif len(key) == 1 or key == "Space" or key.startswith("Numpad"):
        # Ctrl+V, Alt+F and the like are other programs' shortcuts
        if bin(mods).count("1") < 2:
            raise ValueError("Use two of Ctrl, Alt, Shift and Win with a letter, digit or Space "
                             "(e.g. Ctrl+Shift+P), so other programs keep their shortcuts")
    shown = "+".join([name for name, bit in MODIFIERS if mods & bit] + [key])
    return mods, KEYS[key], shown


def from_tk(keysym, state):
    """The hotkey text for a key pressed in Tk, or None for a modifier on its own."""
    if keysym in TK_MODIFIER_KEYS:
        return None
    key = TK_KEYS.get(keysym, keysym)
    if key.startswith("KP_") and key[3:].isdigit():
        key = "Numpad" + key[3:]
    key = KEY_ALIASES.get(key.lower(), key)
    mods = [name for name, bit in (("Ctrl", TK_CONTROL), ("Alt", TK_ALT), ("Shift", TK_SHIFT)) if state & bit]
    return "+".join(mods + [key])


class Hotkeys:
    """Registers hotkeys on a thread of their own and reports presses.

    on_press(action) runs on that thread: hand it to the Tk thread.
    """

    def __init__(self, on_press):
        self.on_press = on_press
        self.thread = None
        self.thread_id = None

    def start(self, bindings):
        """Register {action: hotkey text} (empty text = none), replacing any before.

        Returns {action: problem} for each hotkey that couldn't be used.
        """
        self.stop()
        problems, wanted, seen = {}, [], {}
        for action, text in bindings.items():
            if not text:
                continue
            try:
                mods, vk, shown = parse(text)
            except ValueError as e:
                problems[action] = str(e)
                continue
            if (mods, vk) in seen:
                problems[action] = f"{shown} is already used for {seen[(mods, vk)]}"
                continue
            seen[(mods, vk)] = dict((a, label) for a, label, _ in ACTIONS).get(action, action).lower()
            wanted.append((action, mods, vk, shown))
        if not wanted or not supported():
            return problems

        ready = threading.Event()
        taken = {}

        def run():
            import ctypes
            from ctypes import wintypes
            user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
            msg = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # make the message queue
            self.thread_id = kernel32.GetCurrentThreadId()
            ids = {}
            for i, (action, mods, vk, shown) in enumerate(wanted, start=1):
                if user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                    ids[i] = action
                else:
                    taken[action] = f"Another program already uses {shown}"
            ready.set()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                        try:
                            self.on_press(ids[msg.wParam])
                        except Exception as e:
                            print(f"Hotkey action failed: {e!r}")
            finally:
                for i in ids:
                    user32.UnregisterHotKey(None, i)

        self.thread = threading.Thread(target=run, name="hotkeys", daemon=True)
        self.thread.start()
        ready.wait(5)
        problems.update(taken)
        return problems

    def stop(self):
        """Release every hotkey."""
        thread, self.thread = self.thread, None
        if thread is None:
            return
        if self.thread_id is not None:
            import ctypes
            from ctypes import wintypes
            post = ctypes.windll.user32.PostThreadMessageW
            post.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            post(self.thread_id, 0x0012, 0, 0)  # WM_QUIT
        thread.join(2)
        self.thread_id = None

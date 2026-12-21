"""
Start the app when you sign in to Windows (per-user Run key, no admin needed).
"""
import os
import sys

try:
    import winreg
except ImportError:  # not Windows
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "JustAnotherDRP"
MINIMIZED_FLAG = "--minimized"


def supported():
    return winreg is not None


def command():
    """The command Windows runs at sign-in: this exe, or pythonw with main.py, started minimized."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {MINIMIZED_FLAG}'
    python = sys.executable
    pythonw = os.path.join(os.path.dirname(python), "pythonw.exe")  # no console window
    if os.path.exists(pythonw):
        python = pythonw
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return f'"{python}" "{script}" {MINIMIZED_FLAG}'


def current_value():
    """The command registered now, or None."""
    if not supported():
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return value
    except OSError:
        return None


def is_enabled():
    return current_value() is not None


def set_enabled(enabled):
    """Add or remove the Run entry. Raises OSError if the registry refuses."""
    if not supported():
        raise OSError("Starting with the system is only supported on Windows")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass


def refresh():
    """If enabled, point the entry at this copy of the app (e.g. after the exe was moved)."""
    if is_enabled() and current_value() != command():
        set_enabled(True)

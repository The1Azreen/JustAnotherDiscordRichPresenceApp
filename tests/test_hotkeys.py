"""Tests for global hotkeys. Run with: python -m unittest discover tests"""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import hotkeys  # noqa: E402
from test_detection_ui import AppTestCase, FakeRPC  # noqa: E402

# Unlikely to be held by anything on the machine running the tests
SPARE = "Ctrl+Alt+Shift+F23"


class ParseTests(unittest.TestCase):
    def test_parses_and_tidies(self):
        mods, vk, shown = hotkeys.parse(" alt + ctrl + f7 ")
        self.assertEqual((mods, vk, shown), (hotkeys.MOD_ALT | hotkeys.MOD_CONTROL, 0x76, "Ctrl+Alt+F7"))
        self.assertEqual(hotkeys.parse("ctrl+shift+p")[2], "Ctrl+Shift+P")
        self.assertEqual(hotkeys.parse("Win+Alt+pgdn")[2], "Alt+Win+PageDown")
        self.assertEqual(hotkeys.parse("F13")[2], "F13")  # no keyboard types with it

    def test_refuses_keys_that_would_take_over_typing_or_shortcuts(self):
        for text in ["D", "Shift+D", "F7", "Shift+F7", "Ctrl+V", "Alt+F", "Ctrl+Space", "Ctrl+Alt",
                     "Ctrl+Alt+", "Hyper+D", "Ctrl+Alt+Banana", ""]:
            with self.assertRaises(ValueError, msg=text):
                hotkeys.parse(text)

    def test_defaults_are_valid_and_distinct(self):
        parsed = [hotkeys.parse(keys)[:2] for keys in hotkeys.DEFAULTS.values()]
        self.assertEqual(len(set(parsed)), len(parsed))

    def test_from_tk(self):
        self.assertEqual(hotkeys.from_tk("F7", hotkeys.TK_CONTROL | hotkeys.TK_ALT), "Ctrl+Alt+F7")
        self.assertEqual(hotkeys.from_tk("p", hotkeys.TK_CONTROL | hotkeys.TK_SHIFT), "Ctrl+Shift+P")
        self.assertEqual(hotkeys.from_tk("Next", hotkeys.TK_ALT), "Alt+PageDown")
        self.assertEqual(hotkeys.from_tk("KP_5", hotkeys.TK_CONTROL), "Ctrl+Numpad5")
        self.assertIsNone(hotkeys.from_tk("Control_L", hotkeys.TK_CONTROL))


class StartTests(unittest.TestCase):
    def test_bad_and_duplicate_bindings_are_reported(self):
        keys = hotkeys.Hotkeys(lambda a: None)
        self.addCleanup(keys.stop)
        problems = keys.start(
            {"SHOW_WINDOW": "Ctrl+V", "SET_STATUS": "", "CLEAR_STATUS": SPARE, "NEXT_RECENT": SPARE.lower()})
        self.assertIn("SHOW_WINDOW", problems)
        self.assertNotIn("SET_STATUS", problems)  # empty: no hotkey, no problem
        self.assertIn("already used for clear status", problems["NEXT_RECENT"])

    @unittest.skipUnless(hotkeys.supported(), "Windows only")
    def test_registers_reports_taken_and_releases(self):
        pressed = threading.Event()
        first = hotkeys.Hotkeys(lambda action: pressed.set() if action == "SHOW_WINDOW" else None)
        second = hotkeys.Hotkeys(lambda action: None)
        self.addCleanup(first.stop)
        self.addCleanup(second.stop)
        if first.start({"SHOW_WINDOW": SPARE}):
            self.skipTest(f"{SPARE} is held by another program")

        # A press arrives as WM_HOTKEY on the hotkey thread
        import ctypes
        ctypes.windll.user32.PostThreadMessageW(first.thread_id, 0x0312, 1, 0)
        self.assertTrue(pressed.wait(2))

        self.assertIn("Another program already uses", second.start({"SET_STATUS": SPARE})["SET_STATUS"])
        first.stop()  # let it go...
        self.assertEqual(second.start({"SET_STATUS": SPARE}), {})  # ...and it's free


class HotkeyUITests(AppTestCase):
    def prepare(self):
        # Don't take real hotkeys while the window is built
        patch = mock.patch.object(hotkeys.Hotkeys, "start", return_value={})
        patch.start()
        self.addCleanup(patch.stop)

    def key(self, action, keysym, state=0):
        event = mock.Mock(keysym=keysym, state=state)
        return self.app.record_hotkey(action, event)

    def test_pressing_keys_in_a_box_sets_and_saves_the_hotkey(self):
        app = self.app
        self.assertEqual(self.key("SET_STATUS", "F5", hotkeys.TK_CONTROL | hotkeys.TK_SHIFT), "break")
        self.assertEqual(app.hotkey_bindings["SET_STATUS"], "Ctrl+Shift+F5")
        self.assertEqual(app.hotkey_rows["SET_STATUS"][1].get(), "Ctrl+Shift+F5")
        with open("config.ini", encoding="utf-8") as f:
            self.assertIn("SET_STATUS = Ctrl+Shift+F5", f.read())

        self.key("SET_STATUS", "BackSpace")  # turned off
        self.assertEqual(app.hotkey_bindings["SET_STATUS"], "")
        self.assertEqual(app.hotkey_rows["SET_STATUS"][1].get(), "None")

    def test_refused_and_duplicate_keys_keep_the_old_hotkey(self):
        app = self.app
        self.key("SET_STATUS", "v", hotkeys.TK_CONTROL)
        self.assertEqual(app.hotkey_bindings["SET_STATUS"], hotkeys.DEFAULTS["SET_STATUS"])
        self.assertIn("Ctrl+V", app.hotkey_rows["SET_STATUS"][2].cget("text"))

        self.key("SET_STATUS", "F9", hotkeys.TK_CONTROL | hotkeys.TK_ALT)  # clear status has it
        self.assertEqual(app.hotkey_bindings["SET_STATUS"], hotkeys.DEFAULTS["SET_STATUS"])
        self.assertIn("clear status", app.hotkey_rows["SET_STATUS"][2].cget("text"))

    def test_modifiers_alone_and_tab_are_left_alone(self):
        self.assertEqual(self.key("SET_STATUS", "Control_L", hotkeys.TK_CONTROL), "break")
        self.assertIsNone(self.key("SET_STATUS", "Tab"))
        self.assertEqual(self.app.hotkey_bindings["SET_STATUS"], hotkeys.DEFAULTS["SET_STATUS"])

    def test_set_and_clear_status(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        app.game_combo.set("Okami")
        app.on_hotkey("SET_STATUS")
        self.assertEqual(app.rpc.updates, 1)
        self.assertIsNotNone(app.applied)
        app.on_hotkey("CLEAR_STATUS")
        self.assertEqual(app.rpc.clears, 1)
        self.assertIsNone(app.applied)

    def test_next_recent_goes_round_the_list(self):
        app = self.app
        app.rpc = FakeRPC(accept=True)
        for game in ["C", "B", "A"]:  # each goes to the top: A, B, C
            app.game_combo.set(game)
            app.update_presence(quiet=True)
        self.assertEqual([f["game"] for f in app.recent_statuses], ["A", "B", "C"])

        shown = []
        for _ in range(4):
            app.on_hotkey("NEXT_RECENT")
            shown.append(app.game_combo.get())
        self.assertEqual(shown, ["B", "C", "A", "B"])


if __name__ == "__main__":
    unittest.main()

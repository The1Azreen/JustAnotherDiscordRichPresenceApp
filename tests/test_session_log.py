"""Tests for session logging and idle detection. Run with: python -m unittest discover tests"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import session_log  # noqa: E402
from main import played_on_pc  # noqa: E402


class FakeXInput:
    """Stands in for XInputGetState: packet numbers per connected controller slot."""

    def __init__(self):
        self.packets = {}

    def __call__(self, slot, state_ref):
        if slot not in self.packets:
            return 1167  # ERROR_DEVICE_NOT_CONNECTED
        state_ref._obj.dwPacketNumber = self.packets[slot]
        return 0


class GamepadTests(unittest.TestCase):
    def test_no_xinput_means_no_controller_info(self):
        self.assertIsNone(session_log.Gamepads(xinput=None).seconds_since_input(100))

    def test_changed_packet_number_counts_as_input(self):
        xinput = FakeXInput()
        pads = session_log.Gamepads(xinput=xinput)
        xinput.packets = {0: 5}
        self.assertIsNone(pads.seconds_since_input(now=1000))  # first poll: nothing to compare yet
        self.assertIsNone(pads.seconds_since_input(now=1060))  # unchanged: still never used
        xinput.packets = {0: 9}
        self.assertEqual(pads.seconds_since_input(now=1120), 0)
        self.assertEqual(pads.seconds_since_input(now=1300), 180)

    def test_newly_connected_controller_counts_as_input(self):
        xinput = FakeXInput()
        pads = session_log.Gamepads(xinput=xinput)
        pads.seconds_since_input(now=1000)
        xinput.packets = {1: 0}
        self.assertEqual(pads.seconds_since_input(now=1060), 0)


class IdleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.idle = 0

    def tearDown(self):
        self.tmp.cleanup()

    def logger(self):
        return session_log.SessionLogger(
            db_path=os.path.join(self.tmp.name, "sessions.db"), idle_minutes=15,
            pauses_when_idle=played_on_pc, idle_seconds_source=lambda: self.idle)

    def kinds(self, logger):
        conn = session_log.connect(logger.db_path)
        try:
            return [row[0] for row in conn.execute("SELECT kind FROM events ORDER BY id")]
        finally:
            conn.close()

    def test_pc_game_pauses_and_resumes(self):
        logger = self.logger()
        logger.start("Hades", "PC")
        self.idle = 20 * 60
        logger.heartbeat()
        self.assertFalse(logger.active)
        self.idle = 0
        logger.heartbeat()
        self.assertTrue(logger.active)
        self.assertEqual(self.kinds(logger), ["start", "stop", "start"])

    def test_console_game_never_pauses_when_pc_is_idle(self):
        for console in ("PS5", "Switch", "Xbox Series", "Saturn"):
            with self.subTest(console=console):
                logger = self.logger()
                logger.start("Some Game", console)
                self.idle = 3 * 3600
                logger.heartbeat()
                self.assertTrue(logger.active)

    def test_unknown_console_names_are_treated_as_pc(self):
        self.assertTrue(played_on_pc("PC"))
        self.assertTrue(played_on_pc("All"))
        self.assertTrue(played_on_pc(None))
        self.assertFalse(played_on_pc("PS2"))


if __name__ == "__main__":
    unittest.main()

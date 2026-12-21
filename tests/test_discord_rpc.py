"""Tests for the Discord RPC wrapper. Run with: python -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pypresence.exceptions import PipeClosed, ServerError  # noqa: E402
from pypresence.payloads import Payload  # noqa: E402

from app import discord_rpc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class FakePresence:
    """Stands in for pypresence's Presence: builds the real payload, or raises."""

    def __init__(self, error=None, echo_name=True):
        self.error, self.echo_name = error, echo_name
        self.sent = []
        self.closed = False

    def update(self, **kwargs):
        if self.error:
            raise self.error
        payload = Payload.set_activity(activity=True, **kwargs).data["args"]["activity"]
        self.sent.append(payload)
        name = kwargs.get("name") if self.echo_name else "My App"
        return {"data": {"name": name}}

    def clear(self):
        if self.error:
            raise self.error
        self.sent.append(None)

    def send_data(self, op, payload):
        pass

    def close(self):
        self.closed = True


def connected_rpc(presence):
    rpc = discord_rpc.DiscordRPC("123")
    rpc.rpc, rpc.connected = presence, True
    return rpc


class PayloadTests(unittest.TestCase):
    def test_full_activity(self):
        fake = FakePresence()
        rpc = connected_rpc(fake)
        buttons = discord_rpc.make_buttons([("Watch", "https://example.com/vod")])
        self.assertTrue(rpc.update_presence(
            name="Hades", details="Run 12", state="Elysium", large_image="https://x/cover.png",
            large_text="Hades", small_image="ps5", party_size=[1, 4], start_timestamp=1700000000,
            activity_type="Watching", status_display_type="State", details_url="https://wiki",
            state_url="https://state", large_url="https://store", small_url="ftp://not-a-link",
            buttons=buttons))
        act = fake.sent[-1]
        self.assertEqual(act["name"], "Hades")
        self.assertEqual(act["type"], 3)                 # Watching
        self.assertEqual(act["status_display_type"], 1)  # State
        self.assertEqual(act["details_url"], "https://wiki")
        self.assertEqual(act["assets"]["large_url"], "https://store")
        self.assertNotIn("small_url", act["assets"])     # not http(s): dropped
        self.assertEqual(act["party"]["size"], [1, 4])
        self.assertEqual(act["timestamps"], {"start": 1700000000})
        self.assertEqual(act["buttons"], [{"label": "Watch", "url": "https://example.com/vod"}])
        self.assertTrue(rpc.name_accepted)

    def test_defaults_and_empty_fields(self):
        fake = FakePresence()
        rpc = connected_rpc(fake)
        rpc.update_presence(details="Run 12", details_url="https://wiki", state_url="https://unused")
        act = fake.sent[-1]
        self.assertEqual(act["type"], 0)  # Playing
        self.assertEqual(act["status_display_type"], 0)
        self.assertNotIn("state_url", act)  # a link without its text isn't sent
        self.assertNotIn("timestamps", act)
        self.assertNotIn("buttons", act)

    def test_countdown(self):
        fake = FakePresence()
        rpc = connected_rpc(fake)
        rpc.update_presence(details="Match", end_timestamp=1700005400)
        self.assertEqual(fake.sent[-1]["timestamps"], {"end": 1700005400})

    def test_name_ignored_by_discord(self):
        rpc = connected_rpc(FakePresence(echo_name=False))
        rpc.update_presence(name="Hades", details="Run 12")
        self.assertIs(rpc.name_accepted, False)


class ErrorTests(unittest.TestCase):
    def test_not_connected(self):
        rpc = discord_rpc.DiscordRPC("123")
        self.assertFalse(rpc.update_presence(details="x"))
        self.assertFalse(rpc.clear_presence())

    def test_closed_pipe_disconnects(self):
        fake = FakePresence(error=PipeClosed)
        rpc = connected_rpc(fake)
        self.assertFalse(rpc.update_presence(details="Run 12"))
        self.assertFalse(rpc.connected)
        self.assertIsNone(rpc.rpc)
        self.assertTrue(fake.closed)

    def test_rejected_payload_stays_connected(self):
        rpc = connected_rpc(FakePresence(error=ServerError("child \"details\" fails")))
        self.assertFalse(rpc.update_presence(details="x"))
        self.assertTrue(rpc.connected)
        self.assertIn("rejected", rpc.last_error)

    def test_clear_on_closed_pipe(self):
        rpc = connected_rpc(FakePresence(error=PipeClosed))
        self.assertFalse(rpc.clear_presence())
        self.assertFalse(rpc.connected)


@unittest.skipUnless(sys.platform == "win32", "uses a Windows named pipe")
class PipeTests(unittest.TestCase):
    """Against a stand-in Discord on discord-ipc-5 (Discord itself uses the lowest free number)."""
    PIPE = 5

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "activities.log")
        open(self.log, "w").close()
        self.servers = []
        # pypresence probes pipes by opening them, which would use up the
        # stand-in's only waiting connection; point it straight at our pipe
        self.original_get_ipc_path = discord_rpc.get_ipc_path
        discord_rpc.get_ipc_path = lambda pipe: rf"\\?\pipe\discord-ipc-{self.PIPE}"

    def tearDown(self):
        discord_rpc.get_ipc_path = self.original_get_ipc_path
        for server in self.servers:
            server.kill()
            server.wait()
            server.stdout.close()
        self.tmp.cleanup()

    def start_discord(self):
        server = subprocess.Popen([sys.executable, os.path.join(HERE, "fake_discord.py"), str(self.PIPE), self.log],
                                  stdout=subprocess.PIPE, text=True)
        self.servers.append(server)
        if server.stdout.readline().strip() != "ready":
            self.skipTest("could not start the stand-in Discord pipe")
        return server

    def stop_discord(self, server):
        server.kill()
        server.wait()
        time.sleep(0.3)  # let the pipe close before checking

    def sent(self):
        with open(self.log, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_failed_connects_dont_leak(self):
        """The watchdog retries every few seconds while Discord is closed."""
        import psutil
        rpc = discord_rpc.DiscordRPC("123", pipe=self.PIPE)  # nothing listening on this pipe
        process = psutil.Process()
        rpc.connect()
        before = process.num_handles()
        for _ in range(30):
            self.assertFalse(rpc.connect())
        self.assertLess(process.num_handles() - before, 10)

    def test_connect_update_and_reconnect(self):
        server = self.start_discord()
        rpc = discord_rpc.DiscordRPC("123", pipe=self.PIPE)
        self.assertTrue(rpc.connect())
        self.assertEqual(rpc.user["global_name"], "Tester")  # kept from the READY handshake
        self.assertTrue(rpc.update_presence(name="Hades", details="Run 12"))
        self.assertTrue(rpc.is_alive())

        self.stop_discord(server)  # Discord quits
        self.assertFalse(rpc.is_alive())
        self.assertFalse(rpc.connected)
        self.assertFalse(rpc.connect())  # nothing to connect to

        self.start_discord()  # and comes back
        self.assertTrue(rpc.connect())
        self.assertTrue(rpc.update_presence(name="Hades", details="Again"))
        self.assertEqual([a["details"] for a in self.sent()], ["Run 12", "Again"])
        rpc.disconnect()


if __name__ == "__main__":
    unittest.main()

"""Stand-in for Discord's IPC pipe on Windows, used by test_discord_rpc.

Run as: python fake_discord.py <pipe number> <log file>
Answers the handshake with READY (with a user) and echoes SET_ACTIVITY, logging
each activity it receives as one JSON line. Prints "ready" once it's listening.
"""
import asyncio
import json
import struct
import sys

PIPE = r"\\.\pipe\discord-ipc-" + sys.argv[1]
LOG = sys.argv[2]
USER = {"id": "1", "username": "tester", "global_name": "Tester", "avatar": None}


def frame(op, data):
    body = json.dumps(data).encode()
    return struct.pack("<II", op, len(body)) + body


class Connection(asyncio.Protocol):
    def connection_made(self, transport):
        self.transport, self.buffer = transport, b""

    def data_received(self, data):
        self.buffer += data
        while len(self.buffer) >= 8:
            op, length = struct.unpack("<II", self.buffer[:8])
            if len(self.buffer) < 8 + length:
                return
            message = json.loads(self.buffer[8:8 + length])
            self.buffer = self.buffer[8 + length:]
            if op == 0:  # handshake
                self.transport.write(frame(1, {"cmd": "DISPATCH", "evt": "READY",
                                               "data": {"v": 1, "user": USER}}))
            elif op == 1:  # command
                activity = message["args"].get("activity")
                with open(LOG, "a", encoding="utf-8") as f:
                    f.write(json.dumps(activity) + "\n")
                self.transport.write(frame(1, {"cmd": message["cmd"], "data": activity,
                                               "evt": None, "nonce": message.get("nonce")}))
            elif op == 2:  # close
                self.transport.close()


async def main():
    await asyncio.get_running_loop().start_serving_pipe(Connection, PIPE)
    await asyncio.sleep(0.5)  # a pipe server isn't connectable the instant it's created
    print("ready", flush=True)
    await asyncio.sleep(3600)


asyncio.run(main())

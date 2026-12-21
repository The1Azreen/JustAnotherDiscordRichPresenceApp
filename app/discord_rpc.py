"""
Discord Rich Presence integration module.
"""
from pypresence import Presence
from pypresence.exceptions import (DiscordNotFound, InvalidPipe, InvalidID, DiscordError,
                                   PipeClosed, ResponseTimeout, ServerError, ConnectionTimeout)
from pypresence.types import ActivityType, StatusDisplayType
from pypresence.utils import get_ipc_path
import asyncio
import json
import struct
import time


# Labels for the activity verb Discord shows before the name ("Playing Hades").
# Discord's other types (Streaming, Custom) can't be set through local RPC.
ACTIVITY_TYPES = {
    "Playing": ActivityType.PLAYING,
    "Listening to": ActivityType.LISTENING,
    "Watching": ActivityType.WATCHING,
    "Competing in": ActivityType.COMPETING,
}

# Which line the member list and short status show after the verb
STATUS_DISPLAY_TYPES = {
    "Game name": StatusDisplayType.NAME,
    "State": StatusDisplayType.STATE,
    "Details": StatusDisplayType.DETAILS,
}

CONNECT_TIMEOUT = 5  # seconds
MAX_BUTTONS = 2
MAX_BUTTON_LABEL = 32
MAX_BUTTON_URL = 512

# Errors that mean the IPC pipe to Discord is gone (Discord quit or restarted).
# A ServerError is Discord rejecting the payload, so the connection is still fine.
CONNECTION_ERRORS = (PipeClosed, ResponseTimeout, ConnectionError, OSError, AssertionError)


def is_link(url):
    """Discord only accepts http(s) links for buttons and clickable fields."""
    return bool(url) and str(url).lower().startswith(("http://", "https://"))


# Discord rejects text fields (details, state, image hover text) outside these lengths
TEXT_MIN, TEXT_MAX = 2, 128


def text_problem(value):
    """Why Discord would reject this text field, or None. Empty means 'not shown'."""
    value = str(value or "").strip()
    if not value:
        return None
    if len(value) < TEXT_MIN:
        return f"Discord needs at least {TEXT_MIN} characters here, or leave it empty."
    if len(value) > TEXT_MAX:
        return f"Discord allows at most {TEXT_MAX} characters here ({len(value)} now)."
    return None


def link_problem(value):
    """Why Discord would reject this link, or None. Empty means no link."""
    value = str(value or "").strip()
    if not value:
        return None
    if not is_link(value):
        return "Links must start with http:// or https://."
    if len(value) > MAX_BUTTON_URL:
        return f"Links can be at most {MAX_BUTTON_URL} characters ({len(value)} now)."
    return None


def button_problems(label, url):
    """(label problem, url problem) for one button; an empty button is fine."""
    label, url = str(label or "").strip(), str(url or "").strip()
    if not label and not url:
        return None, None
    label_problem = url_problem = None
    if not label:
        label_problem = "Add a label, or clear the link to hide this button."
    elif len(label) > MAX_BUTTON_LABEL:
        label_problem = f"Button labels can be at most {MAX_BUTTON_LABEL} characters ({len(label)} now)."
    if not url:
        url_problem = "Add a link, or clear the label to hide this button."
    else:
        url_problem = link_problem(url)
    return label_problem, url_problem


def make_buttons(pairs):
    """Build Discord's button list from (label, url) pairs, skipping incomplete ones."""
    buttons = []
    for label, url in pairs:
        label, url = str(label or "").strip(), str(url or "").strip()
        if label and is_link(url):
            buttons.append({"label": label[:MAX_BUTTON_LABEL], "url": url[:MAX_BUTTON_URL]})
    return buttons[:MAX_BUTTONS] or None


class _Presence(Presence):
    """pypresence's Presence, but keeps the user from Discord's READY handshake.

    Mirrors BaseClient.handshake from pypresence 4.6.2, which discards it.
    """
    user = None

    def connect(self):
        # pypresence's connect() makes a second event loop and drops the one made
        # in __init__ without closing it; with reconnect retries every few seconds
        # that leaks a loop (and its sockets) each time. Use the first one.
        self.loop.run_until_complete(self.handshake())

    def close_loop(self):
        """Close the event loop and pipe; safe to call more than once."""
        writer = self.sock_writer
        self.sock_writer = None
        if writer is not None:
            try:
                writer.close()
            except Exception:  # the pipe may already be gone; nothing else to clean up
                pass
        if not self.loop.is_closed():
            self.loop.run_until_complete(asyncio.sleep(0))  # let the transport finish closing
            self.loop.close()

    async def handshake(self):
        ipc_path = get_ipc_path(self.pipe)
        if not ipc_path:
            raise DiscordNotFound
        await self.create_reader_writer(ipc_path)

        self.send_data(0, {'v': 1, 'client_id': self.client_id})
        # Unlike pypresence, time out here too: a Discord that is still starting up
        # can accept the pipe and never answer, which would freeze the app
        try:
            preamble = await asyncio.wait_for(self.sock_reader.read(8), self.connection_timeout)
            if len(preamble) < 8:
                raise InvalidPipe
            code, length = struct.unpack('<ii', preamble)
            data = json.loads(await asyncio.wait_for(self.sock_reader.readexactly(length),
                                                     self.connection_timeout))
        except (asyncio.TimeoutError, asyncio.IncompleteReadError):
            raise ConnectionTimeout
        if 'code' in data:
            if data['message'] == 'Invalid Client ID':
                raise InvalidID
            raise DiscordError(data['code'], data['message'])
        self.user = (data.get('data') or {}).get('user')
        if self._events_on:
            self.sock_reader.feed_data = self.on_event


class DiscordRPC:
    """Handles Discord Rich Presence connection and updates."""

    def __init__(self, client_id, pipe=None):
        """
        Initialize Discord RPC client.

        Args:
            client_id: Discord application client ID
            pipe: discord-ipc-N pipe number to use; None picks the first that works
        """
        self.client_id = str(client_id)
        self.pipe = pipe
        self.rpc = None
        self.connected = False
        self.current_presence = {}
        self.user = None  # dict with id, username, global_name, avatar once connected
        self.name_accepted = None  # whether Discord kept the custom activity name last time
        self.last_error = None  # text of the last failure, for the app's log

    def connect(self):
        """
        Connect to Discord Rich Presence.

        Returns:
            True if connection successful, False otherwise
        """
        if self.connected:
            return True
        self.rpc = _Presence(self.client_id, pipe=self.pipe, connection_timeout=CONNECT_TIMEOUT)
        try:
            # Short timeout: this runs on the UI thread, also for background reconnects
            self.rpc.connect()
            self.user = self.rpc.user
            self.connected = True
            self.last_error = None
            print("Successfully connected to Discord RPC")
            return True
        except Exception as e:
            print(f"Failed to connect to Discord: {e}")
            self.last_error = str(e) or type(e).__name__
            self.rpc.close_loop()
            self.rpc = None
            self.connected = False
            return False

    def disconnect(self):
        """Disconnect from Discord Rich Presence."""
        rpc, self.rpc = self.rpc, None
        if rpc is None:
            self.connected = False
            return
        try:
            if self.connected:
                # Tell Discord we're leaving (op 2), as pypresence's close() does
                rpc.send_data(2, {"v": 1, "client_id": self.client_id})
                print("Disconnected from Discord RPC")
        except Exception as e:
            # Writing to a pipe Discord already dropped can fail; we're done with it either way
            print(f"Error disconnecting: {e}")
        finally:
            self.connected = False
            if hasattr(rpc, "close_loop"):
                rpc.close_loop()
            else:  # a stand-in client in tests
                rpc.close()

    def is_alive(self):
        """Check, without sending anything, whether Discord still has the pipe open.

        The event loop only runs during calls, so a pipe Discord closed (because
        it quit or restarted) goes unnoticed until the next update. Running the
        loop for a moment lets it see the end-of-file. When the pipe is gone,
        this disconnects and returns False.
        """
        if not self.connected or not self.rpc:
            return False
        try:
            self.rpc.loop.run_until_complete(asyncio.sleep(0.05))
            reader, writer = self.rpc.sock_reader, self.rpc.sock_writer
            closed = reader is None or reader.at_eof() or writer is None or writer.is_closing()
        except Exception as e:
            closed, reason = True, e
        else:
            reason = "pipe closed"
        if closed:
            self._connection_lost(reason)
            return False
        return True

    def _connection_lost(self, error):
        """Forget a pipe that Discord has closed, so the app can reconnect."""
        print(f"Lost connection to Discord: {error!r}")
        self.last_error = "Lost connection to Discord"
        self.disconnect()

    def update_presence(self, details=None, state=None, large_image=None,
                        large_text=None, small_image=None, small_text=None,
                        start_timestamp=None, end_timestamp=None, party_size=None, name=None,
                        activity_type=None, status_display_type=None,
                        details_url=None, state_url=None, large_url=None,
                        small_url=None, buttons=None):
        """
        Update Discord Rich Presence.

        Args:
            name: Activity title, e.g. the game; shown instead of the Discord
                application's name where Discord honours it (see name_accepted)
            details: First line of presence (e.g., "Playing Pokemon Red")
            state: Second line of presence (e.g., "Exploring Kanto")
            large_image: Asset name or URL for large image
            large_text: Hover text for large image
            small_image: Asset name or URL for small image
            small_text: Hover text for small image
            start_timestamp: Unix timestamp (seconds) for elapsed time
            end_timestamp: Unix timestamp (seconds); Discord counts down to it ("2:15 left")
            party_size: [current, max] shown as "(1 of 4)" after the state
            activity_type: an ACTIVITY_TYPES label or ActivityType ("Playing" by default)
            status_display_type: a STATUS_DISPLAY_TYPES label or StatusDisplayType;
                which line the member list shows ("Game name" by default)
            details_url, state_url: links opened by clicking the details / state text
            large_url, small_url: links opened by clicking the images
            buttons: list of {"label", "url"} dicts (see make_buttons), up to 2

        Returns:
            True if update successful, False otherwise. When the pipe to
            Discord has gone, connected becomes False.
        """
        if not self.connected:
            print("Not connected to Discord")
            self.last_error = "Not connected to Discord"
            return False

        if isinstance(activity_type, str):
            activity_type = ACTIVITY_TYPES.get(activity_type)
        if isinstance(status_display_type, str):
            status_display_type = STATUS_DISPLAY_TYPES.get(status_display_type)

        # Only send what's set; pypresence drops None values from the payload
        presence = {
            'details': str(details) if details else None,
            'state': str(state) if state else None,
            'large_image': str(large_image) if large_image else None,
            'large_text': str(large_text) if large_text else None,
            'small_image': str(small_image) if small_image else None,
            'small_text': str(small_text) if small_text else None,
            # pypresence 4.6.2 sends timestamps as given; Discord's RPC takes seconds
            'start': int(start_timestamp) if start_timestamp else None,
            'end': int(end_timestamp) if end_timestamp else None,
            'party_size': [int(n) for n in party_size] if party_size else None,
            'name': str(name) if name else None,
            'activity_type': activity_type,
            'status_display_type': status_display_type,
            'details_url': details_url if details and is_link(details_url) else None,
            'state_url': state_url if state and is_link(state_url) else None,
            'large_url': large_url if large_image and is_link(large_url) else None,
            'small_url': small_url if small_image and is_link(small_url) else None,
            'buttons': list(buttons)[:MAX_BUTTONS] if buttons else None,
        }
        presence = {k: v for k, v in presence.items() if v is not None}

        try:
            response = self.rpc.update(**presence)
        except CONNECTION_ERRORS as e:
            self._connection_lost(e)
            return False
        except ServerError as e:
            # Discord rejected a field (e.g. a bad link); the connection is fine
            print(f"Discord rejected the presence: {e}")
            self.last_error = f"Discord rejected the status: {e}"
            return False
        except Exception as e:
            print(f"Failed to update presence: {e}")
            self.last_error = str(e) or type(e).__name__
            return False

        if name:
            # Discord echoes the activity it stored; a different name means it ignored ours
            stored = ((response or {}).get("data") or {}).get("name")
            self.name_accepted = stored == str(name)
        self.current_presence = presence
        self.last_error = None
        print("Presence updated successfully")
        return True

    def clear_presence(self):
        """Clear the current Discord Rich Presence."""
        if not self.connected:
            return False
        try:
            self.rpc.clear()
        except CONNECTION_ERRORS as e:
            self._connection_lost(e)
            return False
        except Exception as e:
            print(f"Failed to clear presence: {e}")
            self.last_error = str(e) or type(e).__name__
            return False
        self.current_presence = {}
        print("Presence cleared")
        return True

    def is_connected(self):
        """Check if connected to Discord."""
        return self.connected


if __name__ == "__main__":
    # Test the Discord RPC module
    print("Discord RPC Test")
    print("Note: You need a valid Client ID to test this properly")
    print("Get one from: https://discord.com/developers/applications")

    # Example test (will fail without valid client ID)
    client_id = "YOUR_CLIENT_ID_HERE"
    rpc = DiscordRPC(client_id)

    if rpc.connect():
        print("Testing presence update...")
        rpc.update_presence(
            name="Pokemon Red",
            details="Exploring Kanto",
            state="Pallet Town",
            large_image="pokemon",
            large_text="Pokemon Red",
            buttons=make_buttons([("Pokédex", "https://www.pokemon.com/pokedex")]),
        )

        # Keep presence active for 30 seconds
        print("Presence active for 30 seconds...")
        time.sleep(30)

        rpc.disconnect()
    else:
        print("Failed to connect. Check your client ID.")

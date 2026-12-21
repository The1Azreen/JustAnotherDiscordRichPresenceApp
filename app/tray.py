"""
System tray icon, so the window can be hidden while the status stays set.

pystray runs its own thread; every menu action is handed to `post`, which
must run it on the Tk thread (Tk isn't thread-safe).
"""
try:
    import pystray
    from PIL import Image
except ImportError:  # the tray is optional; minimizing then works as usual
    pystray = None

TITLE = "Just Another Discord Rich Presence"


def supported():
    return pystray is not None


def menu_label(text):
    """Shorten a menu entry; '&' is doubled, as Windows menus would underline the next letter."""
    text = text if len(text) <= MENU_LABEL_MAX else text[:MENU_LABEL_MAX - 1].rstrip() + "…"
    return text.replace("&", "&&")


MENU_LABEL_MAX = 40


class Tray:
    def __init__(self, icon_path, post, on_show, on_clear, on_quit, on_recent=None, on_next_episode=None,
                 on_favourite=None):
        """
        Args:
            post: runs a function on the Tk thread
            on_show, on_clear, on_quit: menu actions, run through post
            on_recent: on_recent(key) applies a recent status, run through post
            on_next_episode: moves an anime status on an episode, run through post
            on_favourite: on_favourite(name) sets a favourite as your status, run through post
        """
        self.icon_path = icon_path
        self.post = post
        self.on_show, self.on_clear, self.on_quit = on_show, on_clear, on_quit
        self.on_recent = on_recent
        self.on_next_episode = on_next_episode
        self.on_favourite = on_favourite
        self.favourites = ()  # names, in your order; replaced, never changed in place
        self.next_episode_label = None  # e.g. "Next episode (episode 8 of 26)"; None hides the item
        self.icon = None
        self.title = TITLE
        # (key, label) of recent statuses, newest first. Replaced, never changed in place,
        # since pystray reads it from its own thread when it builds the menu.
        self.recent = ()
        self.current = None  # key of the status Discord shows now, ticked in the menu

    def _image(self):
        try:
            return Image.open(self.icon_path)
        except OSError:
            return Image.new("RGBA", (64, 64), (88, 101, 242, 255))  # plain blurple square

    def _recent_items(self):
        """Menu items for the recent statuses (built each time the menu is)."""
        def apply(key):
            # No arguments: pystray counts default arguments when deciding what to pass
            return lambda: self.post(self.on_recent, key)

        def is_current(key):
            return lambda item: self.current == key

        return [pystray.MenuItem(menu_label(label), apply(key), checked=is_current(key), radio=True)
                for key, label in self.recent]

    def _favourite_items(self):
        """Menu items for the favourites (built each time the menu is)."""
        def apply(name):
            return lambda: self.post(self.on_favourite, name)

        return [pystray.MenuItem(menu_label(name), apply(name)) for name in self.favourites]

    def _create(self):
        menu = pystray.Menu(
            pystray.MenuItem("Show window", lambda: self.post(self.on_show), default=True),
            # Hidden while empty: pystray hides a submenu with no items
            pystray.MenuItem("Favourites", pystray.Menu(self._favourite_items)),
            pystray.MenuItem("Recent games", pystray.Menu(self._recent_items)),
            pystray.MenuItem(lambda item: menu_label(self.next_episode_label or "Next episode"),
                             lambda: self.post(self.on_next_episode),
                             visible=lambda item: bool(self.next_episode_label and self.on_next_episode)),
            pystray.MenuItem("Clear status", lambda: self.post(self.on_clear)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda: self.post(self.on_quit)),
        )
        self.icon = pystray.Icon("JustAnotherDRP", self._image(), self.title, menu)
        self.icon.run_detached()

    def show(self):
        if not supported():
            return False
        if self.icon is None:
            self._create()
        self.icon.visible = True
        return True

    def hide(self):
        if self.icon is not None:
            self.icon.visible = False

    def set_title(self, title):
        """Tooltip on hover, e.g. the current status."""
        title = title[:127]  # Windows limits tray tooltips to 128 characters
        if title == self.title:
            return
        self.title = title
        if self.icon is not None:
            self.icon.title = self.title

    def set_recent(self, recent, current=None):
        """Show [(key, label)] under Recent games, ticking the one whose key is current."""
        recent = tuple(recent)
        if (recent, current) == (self.recent, self.current):
            return
        self.recent, self.current = recent, current
        if self.icon is not None:
            self.icon.update_menu()  # Windows builds the menu ahead of time

    def set_favourites(self, names):
        """List these names under Favourites (hidden while there are none)."""
        names = tuple(names)
        if names == self.favourites:
            return
        self.favourites = names
        if self.icon is not None:
            self.icon.update_menu()

    def set_next_episode(self, label):
        """Show Next episode with this text, or hide it with None."""
        if label == self.next_episode_label:
            return
        self.next_episode_label = label
        if self.icon is not None:
            self.icon.update_menu()

    def notify(self, message):
        """A Windows notification from the tray icon, while the window is hidden in the tray."""
        if self.icon is None or not self.icon.visible:
            return
        try:
            self.icon.notify(message, TITLE)
        except Exception as e:  # not every pystray backend supports notifications
            print(f"Could not show a notification: {e!r}")

    def stop(self):
        if self.icon is not None:
            self.icon.stop()
            self.icon = None

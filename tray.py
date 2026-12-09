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


class Tray:
    def __init__(self, icon_path, post, on_show, on_clear, on_quit):
        self.icon_path = icon_path
        self.post = post
        self.on_show, self.on_clear, self.on_quit = on_show, on_clear, on_quit
        self.icon = None
        self.title = TITLE

    def _image(self):
        try:
            return Image.open(self.icon_path)
        except OSError:
            return Image.new("RGBA", (64, 64), (88, 101, 242, 255))  # plain blurple square

    def _create(self):
        menu = pystray.Menu(
            pystray.MenuItem("Show window", lambda: self.post(self.on_show), default=True),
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

"""
Make sure only one copy of the app runs per user.

Two copies would both log play sessions to the same history (which the
pipeline then reads as constant crashes, counting no playtime at all) and
fight over the Discord status. The first copy holds a lock on a file in the
user's data folder; the operating system releases it when the process ends,
even after a crash. A second copy asks the first to show its window, over a
connection to this PC only, and exits.
"""
import os
import socket
import threading

from .session_log import default_data_dir

try:
    import msvcrt
except ImportError:  # not Windows
    msvcrt = None
    import fcntl

SHOW = b"show\n"


class SingleInstance:
    def __init__(self, data_dir=None):
        data_dir = data_dir or default_data_dir()
        self.lock_path = os.path.join(data_dir, "instance.lock")
        self.port_path = os.path.join(data_dir, "instance.port")
        self.lock_file = None
        self.server = None

    def acquire(self):
        """True if this is the only copy running (and keeps it that way), False if another one is."""
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        lock_file = open(self.lock_path, "a+b")
        try:
            if msvcrt:
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock_file.close()
            return False
        self.lock_file = lock_file
        return True

    def listen(self, on_show):
        """Call on_show() (from a background thread) whenever another copy is started."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))  # this PC only, any free port
        server.listen(4)
        self.server = server
        with open(self.port_path, "w", encoding="ascii") as f:
            f.write(str(server.getsockname()[1]))

        def serve():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:  # closed by release()
                    return
                with conn:
                    conn.settimeout(2)
                    try:
                        if conn.recv(16) == SHOW:
                            on_show()
                    except OSError:
                        pass
        threading.Thread(target=serve, daemon=True).start()

    def show_running_copy(self, timeout=2):
        """Ask the copy that's running to show its window. False if it couldn't be reached."""
        try:
            with open(self.port_path, encoding="ascii") as f:
                port = int(f.read().strip())
            with socket.create_connection(("127.0.0.1", port), timeout=timeout) as conn:
                conn.sendall(SHOW)
            return True
        except (OSError, ValueError):
            return False

    def release(self):
        if self.server is not None:
            self.server.close()
            self.server = None
        if self.lock_file is not None:
            self.lock_file.close()  # also releases the lock
            self.lock_file = None

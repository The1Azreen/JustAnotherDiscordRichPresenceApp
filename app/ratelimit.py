"""
Keeping to Discord's limit on status updates: 5 every 20 seconds.

Away status, scheduled statuses, game detection, playtime and countdowns can
each send an update, sometimes within moments of each other. Past the limit
Discord may drop updates, which could leave an old status showing. The app
asks RateLimit how long to wait, and when it has to wait it sends only the
newest status then (each update replaces the whole status anyway).
"""
import time
from collections import deque

LIMIT = 5
WINDOW_SECONDS = 20.0


class RateLimit:
    def __init__(self, limit=LIMIT, window=WINDOW_SECONDS, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self.sent = deque()  # clock() of each recent send, oldest first

    def _forget_old(self, now):
        while self.sent and now - self.sent[0] >= self.window:
            self.sent.popleft()

    def wait(self):
        """Seconds until another update may be sent; 0 if it can go now."""
        now = self.clock()
        self._forget_old(now)
        if len(self.sent) < self.limit:
            return 0.0
        return self.window - (now - self.sent[0])

    def record(self):
        """Note an update just sent."""
        now = self.clock()
        self._forget_old(now)
        self.sent.append(now)

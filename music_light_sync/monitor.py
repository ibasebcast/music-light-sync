"""Bounded in-memory PCM fan-out; no second SDR connection or recordings."""
import threading
from collections import deque

class Monitor:
    def __init__(self):
        self.condition = threading.Condition()
        self.frames = deque(maxlen=64)
        self.sequence = 0

    def publish(self, pcm):
        with self.condition:
            self.sequence += 1
            self.frames.append((self.sequence, pcm))
            self.condition.notify_all()

    def read(self, after):
        with self.condition:
            self.condition.wait_for(lambda: self.sequence > after, timeout=1)
            # New listeners start at the latest frame, not old buffered audio.
            frames = [(n,b) for n,b in self.frames if n > after]
            if after < 0:
                frames = frames[-1:]
            return self.sequence, b"".join(b for _,b in frames)

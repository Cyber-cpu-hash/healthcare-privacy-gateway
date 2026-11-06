"""Bounded per-tester PDF attempts, independent of conversation creation."""
from collections import deque
import threading
import time
from app.bedrock import GenerationError


class PdfLimiter:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.attempts = {}
        self.global_attempts = deque()

    def admit(self, owner):
        now = self.clock()
        with self.lock:
            for key in list(self.attempts):
                history = self.attempts[key]
                while history and history[0] <= now - 600:
                    history.popleft()
                if not history:
                    del self.attempts[key]
            while self.global_attempts and self.global_attempts[0] <= now - 60:
                self.global_attempts.popleft()
            history = self.attempts.get(owner, ())
            if (history and now - history[-1] < 20) or len(history) >= 3 or len(self.global_attempts) >= 10:
                raise GenerationError('PDF_RATE_LIMIT', 429)
            if owner not in self.attempts and len(self.attempts) >= 1024:
                raise GenerationError('PDF_BUSY', 503)
            self.attempts.setdefault(owner, deque()).append(now)
            self.global_attempts.append(now)

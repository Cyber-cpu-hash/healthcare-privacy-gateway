"""Single-worker, bounded, ephemeral chat state. Never persisted or logged."""
from dataclasses import dataclass, field
import threading
import time
from uuid import uuid4

from app.bedrock import GenerationError

IDLE_SECONDS = 900
LIFETIME_SECONDS = 3600
MAX_SESSIONS = 32
MAX_TURNS = 20
MAX_TOTAL_BUDGET = 60000


@dataclass
class Conversation:
    owner: str
    id: str
    created: float
    touched: float
    version: int = 0
    spent_budget: int = 0
    closed: bool = False
    pdf_used: bool = False
    messages: list = field(default_factory=list)
    mapping: dict = field(default_factory=dict)
    reviews: list = field(default_factory=list)
    lock: object = field(default_factory=threading.Lock)

    def expired(self, now):
        return self.closed or now - self.created >= LIFETIME_SECONDS or now - self.touched >= IDLE_SECONDS

    def clear(self):
        self.messages.clear()
        self.mapping.clear()
        self.reviews.clear()


class ChatStore:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._sessions = {}
        self._lock = threading.Lock()

    def cleanup(self):
        with self._lock:
            for owner, session in list(self._sessions.items()):
                if session.expired(self.clock()) and session.lock.acquire(blocking=False):
                    try:
                        session.clear()
                        del self._sessions[owner]
                    finally:
                        session.lock.release()

    def clear_all(self):
        with self._lock:
            for session in self._sessions.values():
                session.clear()
            self._sessions.clear()

    def open(self, owner):
        self.cleanup()
        with self._lock:
            if owner in self._sessions:
                if self._sessions[owner].closed:
                    raise GenerationError('CHAT_BUSY', 409)
                return self._sessions[owner]
            if len(self._sessions) >= MAX_SESSIONS:
                raise GenerationError('CHAT_CAPACITY', 503)
            now = self.clock()
            session = Conversation(owner, str(uuid4()), now, now)
            self._sessions[owner] = session
            return session

    def acquire(self, owner, conversation_id):
        with self._lock:
            session = self._sessions.get(owner)
            if session is None or session.id != str(conversation_id) or session.closed:
                raise GenerationError('CHAT_NOT_FOUND', 404)
            if not session.lock.acquire(blocking=False):
                raise GenerationError('CHAT_BUSY', 409)
            if session.expired(self.clock()):
                session.clear()
                del self._sessions[owner]
                session.lock.release()
                raise GenerationError('CHAT_NOT_FOUND', 404)
            return session

    def close(self, owner, conversation_id):
        with self._lock:
            session = self._sessions.get(owner)
            if session is None or session.id != str(conversation_id):
                raise GenerationError('CHAT_NOT_FOUND', 404)
            session.closed = True
            if session.lock.acquire(blocking=False):
                try:
                    session.clear()
                    del self._sessions[owner]
                finally:
                    session.lock.release()

    def describe(self, session):
        now = self.clock()
        return {'conversation_id': session.id, 'version': session.version,
                'pdf_used': session.pdf_used,
                'turns_remaining': MAX_TURNS - session.version,
                'idle_seconds_remaining': max(0, int(IDLE_SECONDS - (now - session.touched))),
                'lifetime_seconds_remaining': max(0, int(LIFETIME_SECONDS - (now - session.created)))}

"""Bounded process-memory registry for short-lived import review sessions."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, TypeVar

from ..models import ChangePreview

PREVIEW_TTL_SECONDS = 30 * 60
MAX_ACTIVE_PREVIEWS = 20
T = TypeVar("T")


class PreviewUnavailable(Exception):
    pass


class PreviewExpired(PreviewUnavailable):
    pass


class PreviewBusy(PreviewUnavailable):
    pass


@dataclass
class PreviewSession:
    preview_id: uuid.UUID
    expires_at: datetime
    preview: ChangePreview
    pdf_digest: str
    apply_lock: threading.Lock = field(default_factory=threading.Lock)
    consumed: bool = False


class PreviewRegistry:
    """Store preview state only in RAM; process restart invalidates every ID."""

    def __init__(self, *, ttl_seconds: int = PREVIEW_TTL_SECONDS, capacity: int = MAX_ACTIVE_PREVIEWS):
        self._ttl_seconds = ttl_seconds
        self._capacity = capacity
        self._sessions: dict[uuid.UUID, PreviewSession] = {}
        self._lock = threading.RLock()

    def _purge_expired(self, now: float) -> None:
        expired = [key for key, session in self._sessions.items() if session.expires_at.timestamp() <= now]
        for key in expired:
            self._sessions.pop(key, None)

    def create(self, preview: ChangePreview, pdf_digest: str) -> PreviewSession:
        with self._lock:
            now = time.time()
            self._purge_expired(now)
            if len(self._sessions) >= self._capacity:
                raise PreviewBusy("Preview capacity has been reached.")
            session = PreviewSession(
                preview_id=uuid.uuid4(),
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=self._ttl_seconds),
                preview=preview,
                pdf_digest=pdf_digest,
            )
            self._sessions[session.preview_id] = session
            return session

    def get(self, preview_id: uuid.UUID) -> PreviewSession:
        with self._lock:
            session = self._sessions.get(preview_id)
            if session is not None and session.expires_at.timestamp() <= time.time():
                self._sessions.pop(preview_id, None)
                raise PreviewExpired("Preview has expired.")
            self._purge_expired(time.time())
            session = self._sessions.get(preview_id)
            if session is None:
                raise PreviewUnavailable("Preview is unavailable.")
            return session

    def resolve(self, preview_id: uuid.UUID, preview: ChangePreview) -> PreviewSession:
        with self._lock:
            session = self.get(preview_id)
            if session.consumed:
                raise PreviewBusy("Preview has already been applied.")
            session.preview = preview
            return session

    def apply(self, preview_id: uuid.UUID, callback: Callable[[PreviewSession], T]) -> T:
        session = self.get(preview_id)
        if not session.apply_lock.acquire(blocking=False):
            raise PreviewBusy("An apply attempt is already in progress.")
        try:
            with self._lock:
                if session.consumed:
                    raise PreviewBusy("Preview has already been applied.")
                session.consumed = True
            return callback(session)
        finally:
            session.apply_lock.release()
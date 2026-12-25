"""Bounded process-memory registry for short-lived import review sessions."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, TypeVar

from ..models import ChangePreview

# Idle limit: every read, save or apply renews it, so an active review never expires.
PREVIEW_TTL_SECONDS = 12 * 60 * 60
MAX_ACTIVE_PREVIEWS = 20
T = TypeVar("T")


class PreviewUnavailable(Exception):
    pass


class PreviewExpired(PreviewUnavailable):
    pass


class PreviewBusy(PreviewUnavailable):
    pass


class PreviewRejected(Exception):
    """An apply attempt was refused before any workbook write; the preview stays open."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class PreviewSession:
    preview_id: uuid.UUID
    expires_at: datetime
    preview: ChangePreview
    pdf_digest: str
    applying: bool = False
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
                expires_at=self._deadline(now),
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
            session.expires_at = self._deadline(time.time())
            return session

    def _deadline(self, now: float) -> datetime:
        return datetime.fromtimestamp(now, timezone.utc) + timedelta(seconds=self._ttl_seconds)

    def resolve(self, preview_id: uuid.UUID, preview: ChangePreview) -> PreviewSession:
        with self._lock:
            session = self.get(preview_id)
            if session.consumed or session.applying:
                raise PreviewBusy("Preview has already been applied or is being applied.")
            session.preview = preview
            return session

    def apply(self, preview_id: uuid.UUID, callback: Callable[[PreviewSession], T]) -> T:
        session = self.get(preview_id)
        with self._lock:
            if session.consumed or session.applying:
                raise PreviewBusy("Preview has already been applied or is being applied.")
            session.applying = True
        try:
            result = callback(session)
        except PreviewRejected:
            with self._lock:
                session.applying = False
            raise
        except BaseException:
            # Unknown failure after a possible workbook write: consume so it cannot be retried.
            with self._lock:
                session.applying = False
                session.consumed = True
            raise
        with self._lock:
            session.applying = False
            session.consumed = True
        return result
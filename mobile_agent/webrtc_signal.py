"""Minimal HTTP-polling WebRTC signaling store."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from uuid import uuid4


@dataclass
class WebRtcSession:
    id: str = field(default_factory=lambda: f"rtc_{uuid4().hex[:10]}")
    browser_offer: dict | None = None
    companion_answer: dict | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


class WebRtcSignalStore:
    """Single-session signaling store for browser <-> companion MVP."""

    def __init__(self):
        self._lock = threading.RLock()
        self._session = WebRtcSession()

    def reset(self) -> dict:
        with self._lock:
            self._session = WebRtcSession()
            return self.status()

    def set_browser_offer(self, offer: dict) -> dict:
        with self._lock:
            self._session.browser_offer = offer
            self._session.companion_answer = None
            self._session.updated_at = time.time()
            return self.status()

    def get_browser_offer(self) -> dict:
        with self._lock:
            return {
                "session_id": self._session.id,
                "offer": self._session.browser_offer,
            }

    def set_companion_answer(self, answer: dict) -> dict:
        with self._lock:
            self._session.companion_answer = answer
            self._session.updated_at = time.time()
            return self.status()

    def get_companion_answer(self) -> dict:
        with self._lock:
            return {
                "session_id": self._session.id,
                "answer": self._session.companion_answer,
            }

    def status(self) -> dict:
        with self._lock:
            return {
                "session_id": self._session.id,
                "has_offer": self._session.browser_offer is not None,
                "has_answer": self._session.companion_answer is not None,
                "created_at": self._session.created_at,
                "updated_at": self._session.updated_at,
                "mode": "http_polling_no_trickle_ice",
            }

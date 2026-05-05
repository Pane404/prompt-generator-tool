from __future__ import annotations

import copy
import time
from threading import Lock
import uuid
from typing import Any, Dict

from app.core.config import settings


class InMemorySessionStore:
    """SSE 会话的内存存储。"""

    def __init__(self, ttl_seconds: int | None = None):
        self.ttl_seconds = ttl_seconds or settings.SESSION_TTL
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self._lock = Lock()

    def cleanup_expired(self) -> None:
        with self._lock:
            self._cleanup_expired_locked()

    def create(self, payload: Dict[str, Any]) -> str:
        with self._lock:
            self._cleanup_expired_locked()
            session_id = str(uuid.uuid4())
            self.sessions[session_id] = {
                **payload,
                "status": "pending",
                "created_at": time.time(),
            }
            return session_id

    def get(self, session_id: str) -> Dict[str, Any] | None:
        with self._lock:
            self._cleanup_expired_locked()
            payload = self.sessions.get(session_id)
            return copy.deepcopy(payload) if payload else None

    def get_status(self, session_id: str) -> str | None:
        with self._lock:
            self._cleanup_expired_locked()
            payload = self.sessions.get(session_id)
            if not payload:
                return None
            return str(payload.get("status"))

    def claim(self, session_id: str) -> tuple[str | None, Dict[str, Any] | None]:
        with self._lock:
            self._cleanup_expired_locked()
            payload = self.sessions.get(session_id)
            if not payload:
                return None, None

            status = str(payload.get("status", "pending"))
            if status != "pending":
                return status, None

            payload["status"] = "processing"
            payload["claimed_at"] = time.time()
            return "processing", copy.deepcopy(payload)

    def cancel(self, session_id: str) -> str | None:
        with self._lock:
            self._cleanup_expired_locked()
            payload = self.sessions.get(session_id)
            if not payload:
                return None

            current_status = str(payload.get("status", "pending"))
            if current_status in {"pending", "processing"}:
                payload["status"] = "canceled"
                payload["canceled_at"] = time.time()
                return "canceled"
            return current_status

    def is_canceled(self, session_id: str) -> bool:
        return self.get_status(session_id) == "canceled"

    def set_status(self, session_id: str, status: str, **extra_fields: Any) -> None:
        with self._lock:
            if session_id in self.sessions:
                self.sessions[session_id]["status"] = status
                if extra_fields:
                    self.sessions[session_id].update(extra_fields)

    def remove(self, session_id: str) -> None:
        with self._lock:
            self.sessions.pop(session_id, None)

    def _cleanup_expired_locked(self) -> None:
        current_time = time.time()
        expired = [
            session_id
            for session_id, payload in self.sessions.items()
            if current_time - payload.get("created_at", 0) > self.ttl_seconds
        ]
        for session_id in expired:
            self.sessions.pop(session_id, None)

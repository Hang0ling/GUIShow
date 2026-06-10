"""Lightweight brain-agent coordination state.

This module keeps user-scoped task queues and explicit text handoff requests.
It is intentionally provider-neutral: a future external "brain agent" can poll
the pending input requests and answer them without changing the phone executor.
"""

from __future__ import annotations

import time
import threading
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4


@dataclass
class BrainInputRequest:
    id: str
    user_id: str
    purpose: str
    task_id: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"
    response_text: str | None = None
    created_at: float = field(default_factory=time.time)
    answered_at: float | None = None

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "purpose": self.purpose,
            "task_id": self.task_id,
            "context": self.context,
            "status": self.status,
            "response_text": self.response_text,
            "created_at": self.created_at,
            "answered_at": self.answered_at,
        }


@dataclass
class BrainTaskSpec:
    id: str
    user_id: str
    goal: str
    priority: int = 5
    source: str = "user"
    status: str = "queued"
    eta_seconds: int | None = None
    assigned_agent: str = "phone_operator"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "goal": self.goal,
            "priority": self.priority,
            "source": self.source,
            "status": self.status,
            "eta_seconds": self.eta_seconds,
            "assigned_agent": self.assigned_agent,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class UserSession:
    id: str
    label: str
    created_at: float = field(default_factory=time.time)
    last_seen_at: float = field(default_factory=time.time)

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "created_at": self.created_at,
            "last_seen_at": self.last_seen_at,
        }


class BrainCoordinator:
    """In-memory user/task/input registry for the prototype."""

    def __init__(self) -> None:
        self.users: dict[str, UserSession] = {}
        self.tasks: list[BrainTaskSpec] = []
        self.input_requests: list[BrainInputRequest] = []
        self._condition = threading.Condition()
        self.ensure_user("default", "Default User")

    def ensure_user(self, user_id: str, label: str | None = None) -> UserSession:
        user_id = clean_user_id(user_id)
        session = self.users.get(user_id)
        if session is None:
            session = UserSession(id=user_id, label=label or user_id)
            self.users[user_id] = session
        else:
            session.last_seen_at = time.time()
            if label:
                session.label = label
        return session

    def add_task(
        self,
        *,
        user_id: str,
        goal: str,
        priority: int = 5,
        source: str = "user",
        eta_seconds: int | None = None,
        assigned_agent: str = "phone_operator",
    ) -> BrainTaskSpec:
        user = self.ensure_user(user_id)
        task = BrainTaskSpec(
            id=f"brain_task_{uuid4().hex[:10]}",
            user_id=user.id,
            goal=goal,
            priority=priority,
            source=source,
            eta_seconds=eta_seconds,
            assigned_agent=assigned_agent,
        )
        self.tasks.append(task)
        return task

    def sorted_tasks(self, user_id: str | None = None) -> list[BrainTaskSpec]:
        if user_id:
            user_id = clean_user_id(user_id)
            tasks = [task for task in self.tasks if task.user_id == user_id]
        else:
            tasks = list(self.tasks)
        return sorted(tasks, key=lambda task: (-task.priority, task.created_at))

    def request_input(
        self,
        *,
        user_id: str,
        purpose: str,
        task_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> BrainInputRequest:
        user = self.ensure_user(user_id)
        req = BrainInputRequest(
            id=f"brain_input_{uuid4().hex[:10]}",
            user_id=user.id,
            purpose=purpose,
            task_id=task_id,
            context=context or {},
        )
        with self._condition:
            self.input_requests.append(req)
            self._condition.notify_all()
        return req

    def respond_input(self, request_id: str, response_text: str) -> BrainInputRequest | None:
        with self._condition:
            for req in self.input_requests:
                if req.id == request_id:
                    req.status = "answered"
                    req.response_text = response_text
                    req.answered_at = time.time()
                    self._condition.notify_all()
                    return req
        return None

    def wait_for_response(self, request_id: str, timeout_seconds: float = 120.0) -> BrainInputRequest | None:
        deadline = time.time() + timeout_seconds
        with self._condition:
            while True:
                for req in self.input_requests:
                    if req.id == request_id and req.status == "answered":
                        return req
                remaining = deadline - time.time()
                if remaining <= 0:
                    return None
                self._condition.wait(timeout=remaining)

    def latest_answered_text(self, user_id: str) -> str | None:
        user_id = clean_user_id(user_id)
        answered = [
            req
            for req in self.input_requests
            if req.user_id == user_id and req.status == "answered" and req.response_text
        ]
        if not answered:
            return None
        return sorted(answered, key=lambda req: req.answered_at or 0)[-1].response_text

    def public_state(self, user_id: str | None = None) -> dict[str, Any]:
        return {
            "users": [user.public_dict() for user in self.users.values()],
            "tasks": [task.public_dict() for task in self.sorted_tasks(user_id)],
            "input_requests": [
                req.public_dict()
                for req in sorted(self.input_requests, key=lambda item: item.created_at, reverse=True)
                if not user_id or req.user_id == clean_user_id(user_id)
            ][:50],
        }


def clean_user_id(user_id: str | None) -> str:
    raw = (user_id or "default").strip()
    cleaned = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in raw)
    return cleaned or "default"

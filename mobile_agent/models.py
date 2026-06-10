"""Shared data models for the layered mobile agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from time import time
from typing import Any
from uuid import uuid4


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    BLOCKED = "blocked"
    NEEDS_USER = "needs_user"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class Intent:
    """Structured interpretation of a user task."""

    name: str
    params: dict[str, Any] = field(default_factory=dict)
    risk: RiskLevel = RiskLevel.LOW


@dataclass(frozen=True)
class Action:
    """A concrete action routed to an execution backend."""

    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    layer: str = "L0_ADB"
    description: str = ""
    requires_foreground_lock: bool = True


@dataclass
class Task:
    """A schedulable unit of work."""

    goal: str
    id: str = field(default_factory=lambda: f"task_{uuid4().hex[:10]}")
    user_id: str = "default"
    status: TaskStatus = TaskStatus.QUEUED
    priority: int = 5
    eta_seconds: int | None = None
    intent: Intent | None = None
    current_step: str | None = None
    result: str | None = None
    error: str | None = None
    created_at: float = field(default_factory=time)
    updated_at: float = field(default_factory=time)

    def set_status(self, status: TaskStatus, message: str | None = None) -> None:
        self.status = status
        if message:
            if status == TaskStatus.FAILED:
                self.error = message
            else:
                self.result = message
        self.updated_at = time()


@dataclass(frozen=True)
class ExecutionResult:
    """Result returned by an executor action."""

    ok: bool
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)

"""Task management and foreground execution scheduling."""

from __future__ import annotations

import threading
from dataclasses import asdict
from typing import Any

from mobile_agent.adb_controller import AdbController
from mobile_agent.executor import Executor
from mobile_agent.models import Action, Task, TaskStatus
from mobile_agent.router import ActionRouter
from mobile_agent.safety import SafetyGuard


class TaskManager:
    """Sequential task runner with policy checks and ETA estimation.

    This is deliberately conservative for one phone: only one foreground action
    sequence can own the device at a time. Planning, waiting, and future
    multi-device work can run around this lock.
    """

    def __init__(
        self,
        adb: AdbController | None = None,
        router: ActionRouter | None = None,
        safety: SafetyGuard | None = None,
        pause_event: threading.Event | None = None,
        interrupt_event: threading.Event | None = None,
        brain: Any | None = None,
        brain_input_timeout: float = 120.0,
    ):
        self.adb = adb or AdbController()
        self.router = router or ActionRouter()
        self.safety = safety or SafetyGuard()
        self.executor = Executor(self.adb)
        self.pause_event = pause_event
        self.interrupt_event = interrupt_event
        self.brain = brain
        self.brain_input_timeout = brain_input_timeout
        self._device_lock = threading.Lock()
        self.tasks: list[Task] = []

    def submit(self, goal: str, priority: int = 5, user_id: str = "default") -> Task:
        plan = self.router.parse_and_route(goal)
        task = Task(
            goal=goal,
            user_id=user_id,
            priority=priority,
            intent=plan.intent,
            eta_seconds=plan.eta_seconds,
        )
        self.tasks.append(task)
        return task

    def run_task(self, task: Task, *, require_delete_confirmation: bool = True) -> Task:
        plan = self.router.parse_and_route(task.goal)
        task.intent = plan.intent
        task.eta_seconds = plan.eta_seconds

        if require_delete_confirmation and self.safety.requires_confirmation(plan.intent):
            task.current_step = "waiting for delete confirmation"
            task.set_status(TaskStatus.NEEDS_USER, "delete_content requires confirmation")
            return task

        with self._device_lock:
            task.set_status(TaskStatus.RUNNING)
            for index, action in enumerate(plan.actions, start=1):
                if self._is_paused():
                    task.current_step = "paused by human override"
                    task.set_status(TaskStatus.WAITING, "paused by human override")
                    return task
                if self._is_interrupted():
                    task.current_step = "interrupted"
                    task.set_status(TaskStatus.CANCELLED, "interrupted by human")
                    return task
                task.current_step = f"{index}/{len(plan.actions)} {action.layer}: {action.kind}"
                if require_delete_confirmation and self.safety.requires_confirmation(plan.intent, action):
                    task.set_status(TaskStatus.NEEDS_USER, "delete_content requires confirmation")
                    return task
                action = self._resolve_brain_text_action(action, task=task, index=index, total=len(plan.actions))
                if action is None:
                    return task
                result = self.executor.execute(action)
                if not result.ok:
                    task.set_status(TaskStatus.FAILED, result.message)
                    return task
            task.set_status(TaskStatus.COMPLETED, "completed")
        return task

    def run_next(self) -> Task | None:
        queued = [task for task in self.tasks if task.status == TaskStatus.QUEUED]
        if not queued:
            return None
        task = sorted(queued, key=lambda t: (-t.priority, t.created_at))[0]
        return self.run_task(task)

    def run_actions(self, actions: list[Action], *, user_id: str = "default") -> list[dict]:
        results: list[dict] = []
        with self._device_lock:
            for index, action in enumerate(actions, start=1):
                started = threading.current_thread()
                if self._is_paused():
                    results.append(
                        {
                            "index": index,
                            "action": action.__dict__,
                            "ok": False,
                            "message": "paused by human override",
                            "data": {},
                            "thread": started.name,
                        }
                    )
                    break
                if self._is_interrupted():
                    results.append(
                        {
                            "index": index,
                            "action": action.__dict__,
                            "ok": False,
                            "message": "interrupted by human",
                            "data": {},
                            "thread": started.name,
                        }
                    )
                    break
                action = self._resolve_brain_text_action(action, user_id=user_id, index=index, total=len(actions))
                if action is None:
                    results.append(
                        {
                            "index": index,
                            "action": actions[index - 1].__dict__,
                            "ok": False,
                            "message": "waiting for brain input",
                            "data": {},
                            "thread": started.name,
                        }
                    )
                    break
                result = self.executor.execute(action)
                results.append(
                    {
                        "index": index,
                        "action": action.__dict__,
                        "ok": result.ok,
                        "message": result.message,
                        "data": result.data,
                        "thread": started.name,
                    }
                )
                if not result.ok:
                    break
        return results

    def snapshot(self) -> list[dict]:
        return [asdict(task) for task in self.tasks]

    def _is_paused(self) -> bool:
        return bool(self.pause_event and self.pause_event.is_set())

    def _is_interrupted(self) -> bool:
        if not self.interrupt_event or not self.interrupt_event.is_set():
            return False
        self.interrupt_event.clear()
        return True

    def _resolve_brain_text_action(
        self,
        action: Action,
        *,
        task: Task | None = None,
        user_id: str | None = None,
        index: int,
        total: int,
    ) -> Action | None:
        if not self._needs_brain_text(action):
            return action
        if self.brain is None:
            if task:
                task.set_status(TaskStatus.FAILED, "brain coordinator is not configured")
            return None

        request_user_id = task.user_id if task else (user_id or "default")
        if task:
            task.current_step = f"{index}/{total} waiting for brain text"
            task.set_status(TaskStatus.WAITING, "waiting for brain input")

        req = self.brain.request_input(
            user_id=request_user_id,
            purpose=str(action.params.get("purpose", "next_utterance")),
            task_id=task.id if task else None,
            context={
                "goal": task.goal if task else "",
                "action": action.__dict__,
                "instruction": "Return the exact text the phone agent should type into the active input box.",
            },
        )
        answered = self.brain.wait_for_response(req.id, timeout_seconds=self.brain_input_timeout)
        if answered is None or not answered.response_text:
            if task:
                task.current_step = f"waiting for brain input request {req.id}"
                task.set_status(TaskStatus.WAITING, f"waiting for brain input request {req.id}")
            return None

        params = dict(action.params)
        params["text"] = answered.response_text
        params["brain_input_request_id"] = req.id
        params.pop("source", None)
        if task:
            task.set_status(TaskStatus.RUNNING)
        return Action(
            kind=action.kind,
            params=params,
            layer=action.layer,
            description=action.description or "Type text provided by brain agent.",
            requires_foreground_lock=action.requires_foreground_lock,
        )

    def _needs_brain_text(self, action: Action) -> bool:
        if action.kind != "type_text":
            return False
        source = str(action.params.get("source", "")).lower()
        text = str(action.params.get("text", ""))
        return source == "brain" or text in ("", "__brain__", "{brain}")

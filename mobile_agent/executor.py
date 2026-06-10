"""Action executor for deterministic phone-control layers."""

from __future__ import annotations

import time

from mobile_agent.adb_controller import AdbController
from mobile_agent.models import Action, ExecutionResult


class Executor:
    """Executes routed actions against a phone."""

    def __init__(self, adb: AdbController):
        self.adb = adb

    def execute(self, action: Action) -> ExecutionResult:
        kind = action.kind
        params = action.params

        if kind == "start_activity":
            self.adb.start_activity(params["action"], params.get("data"))
            return ExecutionResult(True, "activity started")

        if kind == "launch_package":
            self.adb.launch_package(params["package"])
            return ExecutionResult(True, "package launched")

        if kind == "wait":
            time.sleep(float(params.get("seconds", 1.0)))
            return ExecutionResult(True, "waited")

        if kind == "tap":
            self.adb.tap(int(params["x"]), int(params["y"]))
            return ExecutionResult(True, "tapped")

        if kind == "swipe":
            self.adb.swipe(
                (int(params["start"][0]), int(params["start"][1])),
                (int(params["end"][0]), int(params["end"][1])),
                int(params.get("duration_ms", 600)),
            )
            return ExecutionResult(True, "swiped")

        if kind == "tap_node":
            node = self.adb.find_node(*params["needles"])
            if not node:
                return ExecutionResult(False, f"node not found: {params['needles']}")
            x, y = node.center
            self.adb.tap(x, y)
            return ExecutionResult(True, f"tapped node at {x},{y}", {"node": node.__dict__})

        if kind == "type_text":
            self.adb.type_text_adb_keyboard(params["text"])
            return ExecutionResult(True, "typed text")

        if kind == "keyevent":
            self.adb.keyevent(params["key"])
            return ExecutionResult(True, f"sent {params['key']}")

        if kind == "vibrate":
            self.adb.vibrate(int(params.get("duration_ms", 300)), int(params.get("amplitude", 255)))
            return ExecutionResult(True, "vibrated")

        if kind == "blocked_delete":
            return ExecutionResult(False, "delete_content requires confirmation")

        if kind == "vlm_fallback":
            return ExecutionResult(False, "VLM fallback is not wired yet")

        return ExecutionResult(False, f"unknown action: {kind}")

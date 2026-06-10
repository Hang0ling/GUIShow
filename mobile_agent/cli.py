"""CLI for the layered mobile agent prototype."""

from __future__ import annotations

import argparse
import json

from mobile_agent.adb_controller import AdbController
from mobile_agent.router import ActionRouter
from mobile_agent.task_manager import TaskManager


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Layered mobile agent prototype")
    parser.add_argument("task", nargs="?", help="Natural-language task to run")
    parser.add_argument("--device-id", "-d", help="ADB device id")
    parser.add_argument("--list-devices", action="store_true", help="List ADB devices")
    parser.add_argument("--dry-run", action="store_true", help="Plan but do not execute")
    parser.add_argument(
        "--allow-delete",
        action="store_true",
        help="Allow delete-like tasks. Default policy blocks them.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    adb = AdbController(device_id=args.device_id)

    if args.list_devices:
        print(adb.devices())
        return

    if not args.task:
        raise SystemExit("Provide a task or use --list-devices.")

    router = ActionRouter()
    plan = router.parse_and_route(args.task)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "intent": plan.intent.__dict__,
                    "eta_seconds": plan.eta_seconds,
                    "actions": [action.__dict__ for action in plan.actions],
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return

    manager = TaskManager(adb=adb, router=router)
    task = manager.submit(args.task)
    result = manager.run_task(task, require_delete_confirmation=not args.allow_delete)
    print(
        json.dumps(
            {
                "id": result.id,
                "goal": result.goal,
                "status": result.status,
                "intent": result.intent.__dict__ if result.intent else None,
                "eta_seconds": result.eta_seconds,
                "current_step": result.current_step,
                "result": result.result,
                "error": result.error,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    main()

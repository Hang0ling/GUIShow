"""Layered mobile agent prototype.

This package is intentionally separate from ``phone_agent``. It provides a
small, testable foundation for a faster phone-control agent that can route
tasks through deterministic ADB/UIAutomator paths before falling back to VLMs.
"""

from mobile_agent.task_manager import TaskManager

__all__ = ["TaskManager"]

"""Safety policy for autonomous phone actions."""

from __future__ import annotations

from mobile_agent.models import Action, Intent


DELETE_KEYWORDS = (
    "delete",
    "remove",
    "clear",
    "erase",
    "wipe",
    "uninstall",
    "删除",
    "移除",
    "清空",
    "清除",
    "卸载",
    "抹掉",
)


class SafetyGuard:
    """Blocks only delete-content actions, per product policy."""

    def requires_confirmation(self, intent: Intent | None, action: Action | None = None) -> bool:
        if intent and self._looks_delete(intent.name, intent.params):
            return True
        if action and self._looks_delete(action.kind, action.params):
            return True
        return False

    def _looks_delete(self, name: str, params: dict) -> bool:
        text = f"{name} {params}".lower()
        return any(keyword in text for keyword in DELETE_KEYWORDS)

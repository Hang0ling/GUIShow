"""Intent parsing and action routing for common phone tasks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote

from mobile_agent.models import Action, Intent, RiskLevel


APP_PACKAGES = {
    "settings": "com.android.settings",
    "系统设置": "com.android.settings",
    "设置": "com.android.settings",
    "chrome": "com.android.chrome",
    "Chrome": "com.android.chrome",
    "浏览器": "com.android.chrome",
    "飞书": "com.ss.android.lark",
    "lark": "com.ss.android.lark",
    "应用宝": "com.tencent.android.qqdownloader",
    "instagram": "com.instagram.android",
    "x": "com.twitter.android",
    "twitter": "com.twitter.android",
    "whatsapp": "com.whatsapp",
    "小红书": "com.xingin.xhs",
    "matsuri": "moe.matsuri.lite",
    "clash": "com.github.kr328.clash.foss",
    "淘宝": "com.taobao.taobao",
    "taobao": "com.taobao.taobao",
}


@dataclass(frozen=True)
class RoutedPlan:
    intent: Intent
    actions: list[Action]
    eta_seconds: int


class ActionRouter:
    """Routes natural-language tasks to deterministic action plans."""

    def parse_and_route(self, goal: str) -> RoutedPlan:
        intent = self.parse_intent(goal)
        return RoutedPlan(
            intent=intent,
            actions=self.route(intent),
            eta_seconds=self.estimate(intent),
        )

    def parse_intent(self, goal: str) -> Intent:
        goal = goal.strip()
        lowered = goal.lower()

        if any(word in goal for word in ("删除", "清空", "清除", "卸载")) or any(
            word in lowered for word in ("delete", "remove", "clear", "uninstall")
        ):
            return Intent("delete_content", {"raw_goal": goal}, RiskLevel.HIGH)

        settings_search = re.search(r"(?:设置|系统设置).*(?:搜索|查找)\s*([A-Za-z0-9_\-\u4e00-\u9fff ]+)", goal)
        if settings_search:
            keyword = settings_search.group(1).strip(" 。.!！")
            return Intent("settings_search", {"keyword": keyword}, RiskLevel.LOW)

        taobao_search = re.search(
            r"(?:打开)?\s*(?:淘宝|taobao).*(?:搜|搜索|查找)\s*([A-Za-z0-9_\-\u4e00-\u9fff ]+)",
            goal,
            re.IGNORECASE,
        )
        if taobao_search:
            keyword = taobao_search.group(1).strip(" 。.!！")
            return Intent("search_product", {"app": "淘宝", "keyword": keyword}, RiskLevel.LOW)

        if "设置" in goal or "settings" in lowered:
            return Intent("open_settings", {}, RiskLevel.LOW)

        if any(word in goal for word in ("打开", "启动")) or any(word in lowered for word in ("open", "launch")):
            for app_name, package in APP_PACKAGES.items():
                if app_name.lower() in lowered:
                    return Intent("open_app", {"app": app_name, "package": package}, RiskLevel.LOW)

        if "桌面" in goal or "home" in lowered:
            return Intent("go_home", {}, RiskLevel.LOW)

        if "震动" in goal or "vibrate" in lowered:
            return Intent("vibrate", {"duration_ms": 500}, RiskLevel.LOW)

        return Intent("vlm_fallback", {"raw_goal": goal}, RiskLevel.MEDIUM)

    def route(self, intent: Intent) -> list[Action]:
        if intent.name == "open_settings":
            return [
                Action(
                    "start_activity",
                    {"action": "android.settings.SETTINGS"},
                    "L1_INTENT",
                    "Open Android Settings with a system intent.",
                )
            ]

        if intent.name == "settings_search":
            keyword = intent.params["keyword"]
            return [
                Action(
                    "start_activity",
                    {"action": "android.settings.SETTINGS"},
                    "L1_INTENT",
                    "Open Settings.",
                ),
                Action("wait", {"seconds": 1.0}, "L0_ADB", "Wait for Settings to render."),
                Action(
                    "tap_node",
                    {"needles": ["search_bar", "Search", "搜索"]},
                    "L2_UIAUTOMATOR",
                    "Find and tap the Settings search field.",
                ),
                Action("wait", {"seconds": 0.5}, "L0_ADB", "Wait for focus."),
                Action(
                    "type_text",
                    {"text": keyword},
                    "L0_ADB_KEYBOARD",
                    f"Type search keyword: {keyword}.",
                ),
                Action("keyevent", {"key": "KEYCODE_ENTER"}, "L0_ADB", "Submit search."),
            ]

        if intent.name == "search_product" and intent.params.get("app") == "淘宝":
            keyword = str(intent.params["keyword"])
            return [
                Action(
                    "start_activity",
                    {
                        "action": "android.intent.action.VIEW",
                        "data": f"taobao://s.taobao.com/search?q={quote(keyword)}",
                    },
                    "L1_DEEP_LINK",
                    f"Open Taobao search results for: {keyword}.",
                ),
                Action("wait", {"seconds": 2.0}, "L0_ADB", "Wait for Taobao to render search results."),
            ]

        if intent.name == "go_home":
            return [Action("keyevent", {"key": "KEYCODE_HOME"}, "L0_ADB", "Go home.")]

        if intent.name == "open_app":
            return [
                Action(
                    "launch_package",
                    {"package": intent.params["package"]},
                    "L1_PACKAGE",
                    f"Launch app: {intent.params.get('app', intent.params['package'])}.",
                )
            ]

        if intent.name == "vibrate":
            return [
                Action(
                    "vibrate",
                    {"duration_ms": intent.params.get("duration_ms", 500)},
                    "L0_ADB",
                    "Trigger a short vibration.",
                )
            ]

        if intent.name == "delete_content":
            return [
                Action(
                    "blocked_delete",
                    {"raw_goal": intent.params.get("raw_goal", "")},
                    "SAFETY",
                    "Delete-like tasks require explicit user confirmation.",
                )
            ]

        return [
            Action(
                "vlm_fallback",
                {"raw_goal": intent.params.get("raw_goal", "")},
                "L3_VLM",
                "No deterministic route yet. Hand off to a VLM/AutoGLM executor.",
            )
        ]

    def estimate(self, intent: Intent) -> int:
        estimates = {
            "open_settings": 3,
            "settings_search": 8,
            "search_product": 5,
            "open_app": 3,
            "go_home": 1,
            "vibrate": 1,
            "delete_content": 0,
            "vlm_fallback": 30,
        }
        return estimates.get(intent.name, 20)

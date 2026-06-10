"""Fast page-state recognition without VLM calls."""

from __future__ import annotations

import time
from typing import Any


DEFAULT_PROBES = [
    {"name": "top_bar", "rect": [0, 0, 1, 0.08]},
    {"name": "center", "rect": [0.25, 0.35, 0.5, 0.3]},
    {"name": "bottom", "rect": [0, 0.9, 1, 0.1]},
]


def recognize_state(*, focus: str, vision_store: Any) -> dict[str, Any]:
    """Classify common phone states from focus and cheap visual probes."""

    started = time.perf_counter()
    package = package_from_focus(focus)
    state_key = "unknown"
    confidence = 0.35
    verifiers: list[dict[str, Any]] = []

    if package == "com.google.android.apps.nexuslauncher":
        state_key = "launcher"
        confidence = 0.95
        verifiers.append({"type": "focus_contains", "value": "com.google.android.apps.nexuslauncher"})
    elif package == "com.autoglm.mobileagent":
        state_key = "companion_app"
        confidence = 0.95
        verifiers.append({"type": "focus_contains", "value": "com.autoglm.mobileagent"})
    elif package == "com.android.chrome":
        state_key = "chrome"
        confidence = 0.9
        verifiers.append({"type": "focus_contains", "value": "com.android.chrome"})
    elif package == "com.twitter.android":
        state_key = "x"
        confidence = 0.9
        verifiers.append({"type": "focus_contains", "value": "com.twitter.android"})
    elif package == "com.google.android.settings.intelligence":
        state_key = "settings_search"
        confidence = 0.9
        verifiers.append({"type": "focus_contains", "value": "com.google.android.settings.intelligence"})
    elif package == "com.android.settings":
        state_key = "settings"
        confidence = 0.85
        verifiers.append({"type": "focus_contains", "value": "com.android.settings"})

    visual = None
    try:
        if vision_store.latest() is not None:
            visual = vision_store.probe_latest(DEFAULT_PROBES)
    except Exception as exc:  # noqa: BLE001
        visual = {"error": str(exc)}

    return {
        "state_key": state_key,
        "confidence": confidence,
        "focus": focus,
        "focused_package": package,
        "visual": visual,
        "fast_verifiers": verifiers,
        "needs_vlm": state_key == "unknown" or confidence < 0.75,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "timestamp": time.time(),
    }


def package_from_focus(focus: str) -> str:
    for token in focus.replace("}", " ").replace("{", " ").split():
        if "/" in token and "." in token:
            return token.split("/", 1)[0]
    return ""

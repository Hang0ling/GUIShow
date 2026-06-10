"""ADB-backed phone control primitives."""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class UiNode:
    text: str
    content_desc: str
    resource_id: str
    class_name: str
    bounds: tuple[int, int, int, int]

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2


@dataclass(frozen=True)
class LaunchableApp:
    package: str
    activity: str
    label: str
    third_party: bool


class AdbController:
    """Thin wrapper around ADB commands used by the layered agent."""

    def __init__(self, device_id: str | None = None, adb_path: str | None = None):
        self.device_id = device_id
        self.adb_path = adb_path or self._find_adb()

    def _find_adb(self) -> str:
        local = Path.cwd() / "tools" / "platform-tools" / "adb"
        if local.exists():
            return str(local)
        found = shutil.which("adb")
        if found:
            return found
        raise FileNotFoundError("adb not found. Install platform-tools or run from project root.")

    def _prefix(self) -> list[str]:
        prefix = [self.adb_path]
        if self.device_id:
            prefix.extend(["-s", self.device_id])
        return prefix

    def run(
        self,
        args: list[str],
        *,
        timeout: float = 15,
        check: bool = False,
        text: bool = True,
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            self._prefix() + args,
            capture_output=True,
            text=text,
            timeout=timeout,
            check=check,
        )

    def shell(self, args: list[str], *, timeout: float = 15) -> str:
        result = self.run(["shell"] + args, timeout=timeout)
        return (result.stdout + result.stderr).strip()

    def devices(self) -> str:
        return self.run(["devices", "-l"]).stdout.strip()

    def launchable_apps(self) -> list[LaunchableApp]:
        output = self.shell(
            [
                "cmd",
                "package",
                "query-activities",
                "--brief",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
            ],
            timeout=15,
        )
        third_party = set(self.run(["shell", "pm", "list", "packages", "-3"], timeout=15).stdout.replace("package:", "").split())
        apps: list[LaunchableApp] = []
        seen: set[tuple[str, str]] = set()
        for line in output.splitlines():
            raw = line.strip()
            if "/" not in raw or raw.startswith("Activity #"):
                continue
            package, activity = raw.split("/", 1)
            if not package or "." not in package:
                continue
            key = (package, activity)
            if key in seen:
                continue
            seen.add(key)
            apps.append(
                LaunchableApp(
                    package=package,
                    activity=activity,
                    label=APP_LABELS.get(package, package.rsplit(".", 1)[-1]),
                    third_party=package in third_party,
                )
            )
        return apps

    def keyevent(self, key: str) -> None:
        self.shell(["input", "keyevent", key])

    def home(self) -> None:
        self.keyevent("KEYCODE_HOME")

    def back(self) -> None:
        self.keyevent("KEYCODE_BACK")

    def tap(self, x: int, y: int) -> None:
        self.shell(["input", "tap", str(x), str(y)])

    def swipe(self, start: tuple[int, int], end: tuple[int, int], duration_ms: int = 600) -> None:
        self.shell(
            [
                "input",
                "swipe",
                str(start[0]),
                str(start[1]),
                str(end[0]),
                str(end[1]),
                str(duration_ms),
            ]
        )

    def start_activity(self, action: str, data: str | None = None) -> None:
        cmd = ["am", "start", "-a", action]
        if data:
            cmd.extend(["-d", data])
        self.shell(cmd)

    def launch_package(self, package: str) -> None:
        self.shell(["monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"])

    def current_focus(self) -> str:
        output = self.shell(["dumpsys", "window"], timeout=8)
        lines = [line.strip() for line in output.splitlines() if "mCurrentFocus" in line or "mFocusedApp" in line]
        return lines[-1] if lines else ""

    def screenshot(self, local_path: str) -> Path:
        path = Path(local_path)
        with path.open("wb") as f:
            result = subprocess.run(
                self._prefix() + ["exec-out", "screencap", "-p"],
                stdout=f,
                stderr=subprocess.PIPE,
                timeout=15,
            )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.decode("utf-8", "ignore"))
        return path

    def screenshot_bytes(self) -> bytes:
        result = self.run(["exec-out", "screencap", "-p"], timeout=15, text=False)
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", "ignore") if result.stderr else ""
            raise RuntimeError(stderr or "screencap failed")
        return result.stdout

    def dump_ui(self, local_path: str = "/tmp/mobile_agent_window.xml") -> list[UiNode]:
        self.shell(["uiautomator", "dump", "/sdcard/window.xml"], timeout=15)
        self.run(["pull", "/sdcard/window.xml", local_path], timeout=10)
        return self._parse_ui(local_path)

    def find_node(self, *needles: str, local_path: str = "/tmp/mobile_agent_window.xml") -> UiNode | None:
        nodes = self.dump_ui(local_path)
        lowered = [needle.lower() for needle in needles if needle]
        for node in nodes:
            haystack = " ".join(
                [node.text, node.content_desc, node.resource_id, node.class_name]
            ).lower()
            if any(needle in haystack for needle in lowered):
                return node
        return None

    def type_text_adb_keyboard(self, text: str) -> None:
        original_ime = self.shell(["settings", "get", "secure", "default_input_method"])
        self.shell(["ime", "set", "com.android.adbkeyboard/.AdbIME"])
        time.sleep(0.4)
        self.shell(["am", "broadcast", "-a", "ADB_CLEAR_TEXT"])
        encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self.shell(["am", "broadcast", "-a", "ADB_INPUT_B64", "--es", "msg", encoded])
        time.sleep(0.4)
        if original_ime and original_ime != "null":
            self.shell(["ime", "set", original_ime])

    def vibrate(self, duration_ms: int = 300, amplitude: int = 255) -> None:
        services = self.shell(["cmd", "-l"])
        if "vibrator_manager" in services:
            self.shell(
                [
                    "cmd",
                    "vibrator_manager",
                    "synced",
                    "-f",
                    "oneshot",
                    "-a",
                    str(duration_ms),
                    str(amplitude),
                ]
            )
            return
        self.shell(["cmd", "vibrator", "vibrate", str(duration_ms)])

    def _parse_ui(self, local_path: str) -> list[UiNode]:
        nodes: list[UiNode] = []
        root = ET.parse(local_path).getroot()
        for raw in root.iter("node"):
            bounds = raw.attrib.get("bounds", "")
            match = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
            if not match:
                continue
            nodes.append(
                UiNode(
                    text=raw.attrib.get("text", ""),
                    content_desc=raw.attrib.get("content-desc", ""),
                    resource_id=raw.attrib.get("resource-id", ""),
                    class_name=raw.attrib.get("class", ""),
                    bounds=tuple(map(int, match.groups())),
                )
            )
        return nodes


APP_LABELS = {
    "com.android.chrome": "Chrome",
    "com.android.settings": "Settings",
    "com.android.vending": "Play Store",
    "com.google.android.GoogleCamera": "Camera",
    "com.google.android.apps.docs": "Drive",
    "com.google.android.apps.maps": "Maps",
    "com.google.android.apps.messaging": "Messages",
    "com.google.android.apps.photos": "Photos",
    "com.google.android.calculator": "Calculator",
    "com.google.android.calendar": "Calendar",
    "com.google.android.contacts": "Contacts",
    "com.google.android.deskclock": "Clock",
    "com.google.android.dialer": "Phone",
    "com.google.android.gm": "Gmail",
    "com.google.android.music": "YouTube Music",
    "com.google.android.youtube": "YouTube",
    "com.github.kr328.clash.foss": "Clash",
    "com.ss.android.lark": "Lark",
    "com.tencent.android.qqdownloader": "应用宝",
    "com.autoglm.mobileagent": "Mobile Agent Companion",
    "com.instagram.android": "Instagram",
    "com.twitter.android": "X",
    "com.vibetech.vibecall": "VibeCall",
    "com.whatsapp": "WhatsApp",
    "com.xingin.xhs": "小红书",
    "moe.matsuri.lite": "Matsuri",
}

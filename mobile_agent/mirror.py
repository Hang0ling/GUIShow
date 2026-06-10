"""scrcpy process management for high-FPS live mirroring."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path


class ScrcpyManager:
    """Starts and stops a local scrcpy mirror window."""

    def __init__(
        self,
        scrcpy_path: str | None = None,
        adb_path: str | None = None,
        device_id: str | None = None,
    ):
        self.scrcpy_path = scrcpy_path or self._find_scrcpy()
        self.adb_path = adb_path
        self.device_id = device_id
        self.process: subprocess.Popen | None = None
        self._logs: deque[str] = deque(maxlen=80)
        self._lock = threading.Lock()

    def _find_scrcpy(self) -> str:
        local = Path.cwd() / "tools" / "scrcpy" / "scrcpy"
        if local.exists():
            return str(local)
        found = shutil.which("scrcpy")
        if found:
            return found
        raise FileNotFoundError("scrcpy not found. Install scrcpy or use tools/scrcpy.")

    def start(
        self,
        *,
        max_size: int = 720,
        max_fps: int = 30,
        video_buffer_ms: int = 0,
        no_audio: bool = True,
    ) -> dict:
        with self._lock:
            if self.is_running():
                return self.status()

            env = os.environ.copy()
            if self.adb_path:
                env["ADB"] = self.adb_path

            cmd = [
                self.scrcpy_path,
                f"--max-size={max_size}",
                f"--max-fps={max_fps}",
                f"--video-buffer={video_buffer_ms}",
                "--window-title",
                "Mobile Agent Live",
            ]
            if no_audio:
                cmd.append("--no-audio")
            if self.device_id:
                cmd.extend(["--serial", self.device_id])

            self._logs.clear()
            self._logs.append("$ " + " ".join(cmd))
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                env=env,
            )
            threading.Thread(target=self._read_logs, daemon=True).start()
            time.sleep(0.3)
            return self.status()

    def stop(self) -> dict:
        with self._lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2)
            self.process = None
            return self.status()

    def is_running(self) -> bool:
        return bool(self.process and self.process.poll() is None)

    def status(self) -> dict:
        managed_running = self.is_running()
        external = self._external_processes()
        return {
            "running": managed_running or bool(external),
            "managed": managed_running,
            "pid": self.process.pid if managed_running and self.process else None,
            "external": external,
            "logs": list(self._logs),
            "scrcpy_path": self.scrcpy_path,
        }

    def _read_logs(self) -> None:
        proc = self.process
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            self._logs.append(line.rstrip())

    def _external_processes(self) -> list[dict]:
        try:
            result = subprocess.run(
                ["ps", "-axo", "pid,command"],
                capture_output=True,
                text=True,
                timeout=3,
            )
        except Exception:
            return []

        current_pid = self.process.pid if self.process else None
        rows: list[dict] = []
        for line in result.stdout.splitlines():
            if "scrcpy" not in line:
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith("PID "):
                continue
            pid_text, _, command = stripped.partition(" ")
            try:
                pid = int(pid_text)
            except ValueError:
                continue
            if pid == current_pid:
                continue
            if self._is_scrcpy_client_command(command):
                rows.append({"pid": pid, "command": command})
        return rows

    def _is_scrcpy_client_command(self, command: str) -> bool:
        first = command.split(" ", 1)[0]
        return first.endswith("/scrcpy") or first == "scrcpy" or first.endswith("tools/scrcpy/scrcpy")

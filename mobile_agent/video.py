"""Video backend status for the mobile agent."""

from __future__ import annotations

import subprocess

from mobile_agent.mirror import ScrcpyManager
from mobile_agent.observation import ObservationStore


def video_status(mirror: ScrcpyManager, observation: ObservationStore) -> dict:
    """Return current video backend capabilities and live status."""

    return {
        "primary_backend": "scrcpy_window",
        "browser_backend": "webrtc_companion_app",
        "browser_embed_ready": True,
        "primary": {
            "description": "High-FPS low-buffer scrcpy window managed by the agent server.",
            "status": mirror.status(),
            "target_max_fps": 30,
            "video_buffer_ms": 0,
        },
        "browser": {
            "description": "Browser-embedded live video via Android MediaProjection + WebRTC. MJPEG snapshots remain available at /stream.mjpg as a slow fallback.",
            "fps": observation.fps,
            "content_type": observation.latest().content_type,
            "frame_seq": observation.latest().frame_seq,
        },
        "next_backends": [
            "scrcpy_protocol_webcodecs",
        ],
        "scrcpy_socket_probe": _scrcpy_socket_probe(),
    }


def _scrcpy_socket_probe() -> list[dict]:
    """Best-effort local socket probe for the running scrcpy client."""

    try:
        result = subprocess.run(
            ["lsof", "-nP", "-iTCP"],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except Exception:
        return []

    rows: list[dict] = []
    for line in result.stdout.splitlines():
        if "scrcpy" not in line and "27183" not in line:
            continue
        parts = line.split()
        if len(parts) < 9:
            continue
        rows.append(
            {
                "command": parts[0],
                "pid": parts[1],
                "fd": parts[3],
                "endpoint": parts[-2] if parts[-1].startswith("(") else parts[-1],
                "state": parts[-1] if parts[-1].startswith("(") else "",
            }
        )
    return rows

"""Always-on observation loop for the mobile agent."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image

from mobile_agent.adb_controller import AdbController


@dataclass
class ObservationSnapshot:
    """Latest known phone state."""

    frame: bytes | None = None
    content_type: str = "image/jpeg"
    frame_at: float | None = None
    focus: str = ""
    focus_at: float | None = None
    frame_seq: int = 0
    errors: list[str] = field(default_factory=list)


class ObservationStore:
    """Continuously samples phone state.

    This is the stage-1 fallback path. It uses ADB screencap polling so the
    product shape can be tested before swapping in scrcpy/WebRTC.
    """

    def __init__(
        self,
        adb: AdbController,
        fps: float = 3.0,
        max_width: int = 720,
        jpeg_quality: int = 55,
        focus_interval: float = 10.0,
    ):
        self.adb = adb
        self.fps = max(0.2, fps)
        self.max_width = max(240, max_width)
        self.jpeg_quality = max(20, min(95, jpeg_quality))
        self.focus_interval = max(0.5, focus_interval)
        self._snapshot = ObservationSnapshot()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_focus_at = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mobile-observer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def latest(self) -> ObservationSnapshot:
        with self._lock:
            return ObservationSnapshot(
                frame=self._snapshot.frame,
                content_type=self._snapshot.content_type,
                frame_at=self._snapshot.frame_at,
                focus=self._snapshot.focus,
                focus_at=self._snapshot.focus_at,
                frame_seq=self._snapshot.frame_seq,
                errors=list(self._snapshot.errors[-10:]),
            )

    def refresh_once(self) -> ObservationSnapshot:
        self._capture()
        return self.latest()

    def _run(self) -> None:
        interval = 1.0 / self.fps
        while not self._stop.is_set():
            started = time.time()
            self._capture()
            elapsed = time.time() - started
            self._stop.wait(max(0.0, interval - elapsed))

    def _capture(self) -> None:
        try:
            png_frame = self.adb.screenshot_bytes()
            frame = self._encode_frame(png_frame)
            now = time.time()
            focus = None
            if now - self._last_focus_at >= self.focus_interval:
                focus = self.adb.current_focus()
                self._last_focus_at = now
            with self._lock:
                self._snapshot.frame = frame
                self._snapshot.content_type = "image/jpeg"
                self._snapshot.frame_at = now
                self._snapshot.frame_seq += 1
                if focus is not None:
                    self._snapshot.focus = focus
                    self._snapshot.focus_at = now
        except Exception as exc:  # noqa: BLE001 - observation should keep running.
            with self._lock:
                self._snapshot.errors.append(str(exc))

    def _encode_frame(self, png_frame: bytes) -> bytes:
        with Image.open(BytesIO(png_frame)) as img:
            img = img.convert("RGB")
            if img.width > self.max_width:
                ratio = self.max_width / img.width
                size = (self.max_width, max(1, int(img.height * ratio)))
                img = img.resize(size, Image.Resampling.BILINEAR)
            out = BytesIO()
            img.save(out, format="JPEG", quality=self.jpeg_quality)
            return out.getvalue()

"""Realtime frame ingestion and optional VLM analysis."""

from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any
from uuid import uuid4

from PIL import Image


@dataclass
class VisionFrame:
    id: str = field(default_factory=lambda: f"frame_{uuid4().hex[:10]}")
    seq: int = 0
    received_at: float = field(default_factory=time.time)
    source: str = "browser_webrtc"
    content_type: str = "image/jpeg"
    width: int = 0
    height: int = 0
    size_bytes: int = 0
    data: bytes = b""

    def public_dict(self, *, include_data: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "seq": self.seq,
            "received_at": self.received_at,
            "source": self.source,
            "content_type": self.content_type,
            "width": self.width,
            "height": self.height,
            "size_bytes": self.size_bytes,
        }
        if include_data and self.data:
            out["data_url"] = to_data_url(self.content_type, self.data)
        return out


@dataclass
class VisionAnalysis:
    frame_id: str
    provider: str
    model: str
    prompt: str
    text: str
    created_at: float = field(default_factory=time.time)
    latency_ms: int = 0
    error: str | None = None

    def public_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "provider": self.provider,
            "model": self.model,
            "prompt": self.prompt,
            "text": self.text,
            "created_at": self.created_at,
            "latency_ms": self.latency_ms,
            "error": self.error,
        }


class VisionFrameStore:
    """Stores the latest browser-fed WebRTC frame for agent observation."""

    def __init__(self, provider: "VisionProvider | None" = None):
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._latest: VisionFrame | None = None
        self._seq = 0
        self._last_analysis: VisionAnalysis | None = None
        self.provider = provider or provider_from_env()

    def ingest_data_url(
        self,
        data_url: str,
        *,
        source: str = "browser_webrtc",
        width: int = 0,
        height: int = 0,
    ) -> VisionFrame:
        content_type, data = parse_data_url(data_url)
        with self._lock:
            self._seq += 1
            frame = VisionFrame(
                seq=self._seq,
                source=source,
                content_type=content_type,
                width=width,
                height=height,
                size_bytes=len(data),
                data=data,
            )
            self._latest = frame
            self._condition.notify_all()
            return frame

    def latest(self) -> VisionFrame | None:
        with self._lock:
            return self._latest

    def wait_for_frame_after(self, timestamp: float, timeout: float = 1.0) -> VisionFrame | None:
        deadline = time.time() + timeout
        with self._condition:
            while True:
                if self._latest is not None and self._latest.received_at >= timestamp:
                    return self._latest
                remaining = deadline - time.time()
                if remaining <= 0:
                    return self._latest
                self._condition.wait(remaining)

    def status(self) -> dict[str, Any]:
        with self._lock:
            latest = self._latest.public_dict() if self._latest else None
            analysis = self._last_analysis.public_dict() if self._last_analysis else None
        return {
            "latest_frame": latest,
            "last_analysis": analysis,
            "provider": self.provider.status(),
        }

    def analyze_latest(self, prompt: str) -> VisionAnalysis:
        frame = self.latest()
        if frame is None:
            raise ValueError("no vision frame has been received")
        started = time.perf_counter()
        try:
            text = self.provider.analyze(frame, prompt)
            analysis = VisionAnalysis(
                frame_id=frame.id,
                provider=self.provider.name,
                model=self.provider.model,
                prompt=prompt,
                text=text,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            analysis = VisionAnalysis(
                frame_id=frame.id,
                provider=self.provider.name,
                model=self.provider.model,
                prompt=prompt,
                text="",
                latency_ms=int((time.perf_counter() - started) * 1000),
                error=str(exc),
            )
        with self._lock:
            self._last_analysis = analysis
        return analysis

    def probe_latest(self, probes: list[dict[str, Any]]) -> dict[str, Any]:
        frame = self.latest()
        if frame is None:
            raise ValueError("no vision frame has been received")
        started = time.perf_counter()
        with Image.open(BytesIO(frame.data)) as img:
            img = img.convert("RGB")
            results = [_probe_region(img, probe) for probe in probes]
        return {
            "frame": frame.public_dict(),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "probes": results,
        }


class VisionProvider:
    name = "disabled"
    model = ""

    def analyze(self, frame: VisionFrame, prompt: str) -> str:
        raise RuntimeError("vision provider is not configured")

    def status(self) -> dict[str, Any]:
        return {"name": self.name, "model": self.model, "configured": False}


class OpenAICompatibleVisionProvider(VisionProvider):
    """Vision provider for OpenAI-compatible chat-completions APIs."""

    name = "openai_compatible"

    def __init__(self, *, base_url: str, api_key: str, model: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def analyze(self, frame: VisionFrame, prompt: str) -> str:
        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": to_data_url(frame.content_type, frame.data),
                                "detail": "low",
                            },
                        },
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": 512,
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "authorization": f"Bearer {self.api_key}",
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"vision API HTTP {exc.code}: {detail}") from exc
        return payload["choices"][0]["message"]["content"]

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "model": self.model,
            "base_url": self.base_url,
            "configured": bool(self.api_key and self.model),
        }


def provider_from_env() -> VisionProvider:
    provider = os.environ.get("MOBILE_AGENT_VISION_PROVIDER", "").strip().lower()
    if provider in {"openai", "openai_compatible", "doubao", "volcengine"}:
        base_url = os.environ.get("MOBILE_AGENT_VISION_BASE_URL")
        if not base_url and provider in {"doubao", "volcengine"}:
            base_url = "https://ark.cn-beijing.volces.com/api/v3"
        api_key = (
            os.environ.get("MOBILE_AGENT_VISION_API_KEY")
            or os.environ.get("ARK_API_KEY")
            or os.environ.get("VOLCANO_ENGINE_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ""
        )
        model = os.environ.get("MOBILE_AGENT_VISION_MODEL", "")
        if base_url and api_key and model:
            return OpenAICompatibleVisionProvider(
                base_url=base_url,
                api_key=api_key,
                model=model,
                timeout=float(os.environ.get("MOBILE_AGENT_VISION_TIMEOUT", "30")),
            )
    return VisionProvider()


def parse_data_url(data_url: str) -> tuple[str, bytes]:
    if not data_url.startswith("data:") or ";base64," not in data_url:
        raise ValueError("expected a base64 data URL")
    header, encoded = data_url.split(",", 1)
    content_type = header.removeprefix("data:").split(";", 1)[0] or "image/jpeg"
    return content_type, base64.b64decode(encoded)


def to_data_url(content_type: str, data: bytes) -> str:
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def _probe_region(img: Image.Image, probe: dict[str, Any]) -> dict[str, Any]:
    name = str(probe.get("name", "region"))
    rect = probe.get("rect", [0, 0, img.width, img.height])
    x, y, w, h = _resolve_rect(rect, img.width, img.height)
    crop = img.crop((x, y, x + w, y + h))
    pixels = list(crop.getdata())
    total = max(1, len(pixels))
    r = sum(p[0] for p in pixels) / total
    g = sum(p[1] for p in pixels) / total
    b = sum(p[2] for p in pixels) / total
    brightness = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
    return {
        "name": name,
        "rect": [x, y, w, h],
        "avg_rgb": [round(r, 1), round(g, 1), round(b, 1)],
        "brightness": round(brightness, 4),
        "hash": _average_hash(crop),
    }


def _resolve_rect(raw: Any, width: int, height: int) -> tuple[int, int, int, int]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError("rect must be [x, y, width, height]")
    values = [float(v) for v in raw]
    if all(0.0 <= v <= 1.0 for v in values):
        x, y, w, h = (
            int(values[0] * width),
            int(values[1] * height),
            int(values[2] * width),
            int(values[3] * height),
        )
    else:
        x, y, w, h = map(int, values)
    x = max(0, min(width - 1, x))
    y = max(0, min(height - 1, y))
    w = max(1, min(width - x, w))
    h = max(1, min(height - y, h))
    return x, y, w, h


def _average_hash(img: Image.Image, size: int = 8) -> str:
    small = img.convert("L").resize((size, size), Image.Resampling.BILINEAR)
    values = list(small.getdata())
    avg = sum(values) / len(values)
    bits = 0
    for value in values:
        bits = (bits << 1) | int(value >= avg)
    return f"{bits:0{size * size // 4}x}"

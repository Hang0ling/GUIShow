"""Local HTTP server for the mobile agent prototype."""

from __future__ import annotations

import argparse
import json
import socket
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from mobile_agent.adb_controller import AdbController, LaunchableApp, UiNode
from mobile_agent.brain import BrainCoordinator, clean_user_id
from mobile_agent.mirror import ScrcpyManager
from mobile_agent.models import Action, Task
from mobile_agent.observation import ObservationStore
from mobile_agent.router import ActionRouter
from mobile_agent.state_recognizer import recognize_state
from mobile_agent.task_manager import TaskManager
from mobile_agent.video import video_status
from mobile_agent.vision import VisionFrameStore
from mobile_agent.webrtc_signal import WebRtcSignalStore


INDEX_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Mobile Agent</title>
  <style>
    :root { color-scheme: dark; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    body { margin: 0; background: #111; color: #eee; display: grid; grid-template-columns: minmax(320px, 420px) 1fr; min-height: 100vh; }
    aside { border-right: 1px solid #333; padding: 18px; }
    main { display: grid; place-items: center; padding: 18px; }
    h1 { font-size: 18px; margin: 0 0 14px; }
    input, select, textarea { width: 100%; box-sizing: border-box; padding: 10px; background: #1d1d1d; color: #fff; border: 1px solid #444; border-radius: 6px; }
    textarea { min-height: 68px; resize: vertical; }
    button { margin-top: 10px; padding: 9px 12px; background: #2f6fed; color: white; border: 0; border-radius: 6px; cursor: pointer; }
    button.secondary { background: #555; }
    button.danger { background: #c24141; }
    button.warn { background: #b7791f; }
    .row { display: grid; grid-template-columns: 1fr 92px; gap: 8px; margin-bottom: 8px; }
    pre { white-space: pre-wrap; word-break: break-word; background: #191919; padding: 10px; border-radius: 6px; max-height: 42vh; overflow: auto; }
    img, video { max-height: 92vh; max-width: 100%; border: 1px solid #333; background: #000; }
    video { display: none; }
    .muted { color: #aaa; font-size: 12px; }
    #phoneSurface { position: relative; display: grid; place-items: center; }
    #takeoverBadge { position: absolute; top: 12px; left: 12px; padding: 6px 10px; border-radius: 6px; background: rgba(194,65,65,.92); color: #fff; display: none; font-size: 12px; }
  </style>
</head>
<body>
  <aside>
    <h1>Mobile Agent</h1>
    <div class="muted">ADB observation stream, stage-1 fallback.</div>
    <form id="taskForm">
      <div class="row">
        <input id="userId" placeholder="user_id" value="default" autocomplete="off">
        <select id="priority">
          <option value="8">P8</option>
          <option value="5" selected>P5</option>
          <option value="2">P2</option>
        </select>
      </div>
      <input id="goal" placeholder="输入任务，例如：打开 X 搜 OpenAI" autocomplete="off">
      <button type="submit">Run Task</button>
    </form>
    <h1 style="margin-top:20px">Human Control</h1>
    <div class="muted">人工点击画面会中止 AI 后续动作，并进入接管状态。</div>
    <button type="button" id="pauseAi" class="warn">Pause / Take Over</button>
    <button type="button" id="resumeAi" class="secondary">Resume AI</button>
    <button type="button" id="interruptAi" class="danger">Interrupt AI</button>
    <h1 style="margin-top:20px">Brain I/O</h1>
    <div class="muted">外部大脑 agent 可通过这些请求提供下一句文本或下一段策略。</div>
    <button type="button" id="requestBrain">Request Next Text</button>
    <textarea id="brainText" placeholder="模拟大脑 agent 回复的一句话"></textarea>
    <button type="button" id="answerBrain" class="secondary">Submit Brain Text</button>
    <h1 style="margin-top:20px">Mirror</h1>
    <div>
      <button type="button" id="startMirror">Start Live Mirror</button>
      <button type="button" id="stopMirror" class="secondary">Stop Mirror</button>
    </div>
    <h1 style="margin-top:20px">WebRTC</h1>
    <div class="muted">Start this after the companion app is running and polling this server.</div>
    <button type="button" id="startWebrtc">Start Browser Video</button>
    <button type="button" id="resetWebrtc" class="secondary">Reset WebRTC</button>
    <button type="button" id="startVision">Start Vision Feed</button>
    <button type="button" id="stopVision" class="secondary">Stop Vision Feed</button>
    <h1 style="margin-top:20px">Status</h1>
    <pre id="status">loading...</pre>
  </aside>
  <main>
    <div id="phoneSurface">
      <div id="takeoverBadge">Human takeover active</div>
      <video id="rtcVideo" autoplay playsinline muted></video>
      <img src="/stream.mjpg" alt="phone stream">
    </div>
  </main>
  <script>
    const statusEl = document.getElementById('status');
    const rtcVideo = document.getElementById('rtcVideo');
    const takeoverBadge = document.getElementById('takeoverBadge');
    let pc = null;
    let visionTimer = null;
    let latestBrainRequestId = null;
    const visionCanvas = document.createElement('canvas');
    async function refresh() {
      const userId = document.getElementById('userId').value.trim() || 'default';
      const [device, video, mirror, tasks, brainTasks, brainInputs, control, webrtc, vision] = await Promise.all([
        fetch('/api/device').then(r => r.json()),
        fetch('/api/video').then(r => r.json()),
        fetch('/api/mirror').then(r => r.json()),
        fetch('/api/tasks').then(r => r.json()),
        fetch('/api/brain/tasks?user_id=' + encodeURIComponent(userId)).then(r => r.json()),
        fetch('/api/brain/inputs?user_id=' + encodeURIComponent(userId)).then(r => r.json()),
        fetch('/api/control').then(r => r.json()),
        fetch('/api/webrtc/status').then(r => r.json()),
        fetch('/api/vision/status').then(r => r.json())
      ]);
      takeoverBadge.style.display = control.human_override ? 'block' : 'none';
      statusEl.textContent = JSON.stringify({device, video, mirror, control, webrtc, vision, tasks, brainTasks, brainInputs}, null, 2);
    }
    document.getElementById('taskForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const goal = document.getElementById('goal').value.trim();
      if (!goal) return;
      await fetch('/api/tasks', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({
          goal,
          user_id: document.getElementById('userId').value.trim() || 'default',
          priority: Number(document.getElementById('priority').value || 5)
        })
      });
      document.getElementById('goal').value = '';
      refresh();
    });
    async function postControl(path, payload) {
      await fetch(path, {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify(payload)
      });
      refresh();
    }
    document.getElementById('pauseAi').addEventListener('click', () => {
      postControl('/api/control', {human_override: true, source: 'browser_button', reason: 'manual takeover'});
    });
    document.getElementById('resumeAi').addEventListener('click', () => {
      postControl('/api/control', {human_override: false, source: 'browser_button', reason: 'resume ai'});
    });
    document.getElementById('interruptAi').addEventListener('click', () => {
      postControl('/api/control/interrupt', {source: 'browser_button', reason: 'manual interrupt', takeover: true});
    });
    document.getElementById('phoneSurface').addEventListener('pointerdown', () => {
      postControl('/api/control/human-event', {source: 'phone_surface_pointer', reason: 'human touched the live control surface', takeover: true});
    });
    document.getElementById('requestBrain').addEventListener('click', async () => {
      const userId = document.getElementById('userId').value.trim() || 'default';
      const res = await fetch('/api/brain/input/request', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({
          user_id: userId,
          purpose: 'next_utterance',
          context: {screen: 'chat_box_or_social_app', note: 'Return the exact text the phone agent should type or send.'}
        })
      }).then(r => r.json());
      latestBrainRequestId = res.id;
      refresh();
    });
    document.getElementById('answerBrain').addEventListener('click', async () => {
      if (!latestBrainRequestId) return;
      const responseText = document.getElementById('brainText').value.trim();
      if (!responseText) return;
      await fetch('/api/brain/input/respond', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({request_id: latestBrainRequestId, response_text: responseText})
      });
      document.getElementById('brainText').value = '';
      refresh();
    });
    document.getElementById('startMirror').addEventListener('click', async () => {
      await fetch('/api/mirror/start', {method: 'POST'});
      refresh();
    });
    document.getElementById('stopMirror').addEventListener('click', async () => {
      await fetch('/api/mirror/stop', {method: 'POST'});
      refresh();
    });
    async function waitIceComplete(peer) {
      if (peer.iceGatheringState === 'complete') return;
      await new Promise(resolve => {
        const check = () => {
          if (peer.iceGatheringState === 'complete') {
            peer.removeEventListener('icegatheringstatechange', check);
            resolve();
          }
        };
        peer.addEventListener('icegatheringstatechange', check);
        setTimeout(resolve, 2500);
      });
    }
    async function pollAnswer() {
      for (let i = 0; i < 80; i++) {
        const payload = await fetch('/api/webrtc/answer').then(r => r.json());
        if (payload.answer) return payload.answer;
        await new Promise(r => setTimeout(r, 1000));
      }
      throw new Error('Timed out waiting for companion answer');
    }
    async function sendVisionFrame() {
      if (!rtcVideo.videoWidth || !rtcVideo.videoHeight || rtcVideo.readyState < 2) return;
      const maxWidth = 360;
      const scale = Math.min(1, maxWidth / rtcVideo.videoWidth);
      visionCanvas.width = Math.round(rtcVideo.videoWidth * scale);
      visionCanvas.height = Math.round(rtcVideo.videoHeight * scale);
      const ctx = visionCanvas.getContext('2d', {alpha: false});
      ctx.drawImage(rtcVideo, 0, 0, visionCanvas.width, visionCanvas.height);
      const image = visionCanvas.toDataURL('image/jpeg', 0.55);
      await fetch('/api/vision/frame', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({
          source: 'browser_webrtc',
          width: visionCanvas.width,
          height: visionCanvas.height,
          image
        })
      });
    }
    function startVisionFeed() {
      if (visionTimer) return;
      sendVisionFrame().catch(() => {});
      visionTimer = setInterval(() => sendVisionFrame().catch(() => {}), 200);
    }
    function stopVisionFeed() {
      if (!visionTimer) return;
      clearInterval(visionTimer);
      visionTimer = null;
    }
    document.getElementById('startVision').addEventListener('click', startVisionFeed);
    document.getElementById('stopVision').addEventListener('click', stopVisionFeed);
    async function startBrowserVideo() {
      if (pc && pc.connectionState !== 'closed') return;
      if (pc) pc.close();
      await fetch('/api/webrtc/reset', {method: 'POST'});
      pc = new RTCPeerConnection({iceServers: [{urls: 'stun:stun.l.google.com:19302'}]});
      pc.ontrack = (event) => {
        rtcVideo.srcObject = event.streams[0];
        rtcVideo.style.display = 'block';
        startVisionFeed();
      };
      pc.addTransceiver('video', {direction: 'recvonly'});
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await waitIceComplete(pc);
      await fetch('/api/webrtc/offer', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify(pc.localDescription)
      });
      const answer = await pollAnswer();
      await pc.setRemoteDescription(answer);
      refresh();
    }
    document.getElementById('startWebrtc').addEventListener('click', () => {
      startBrowserVideo().catch(err => console.error(err));
    });
    document.getElementById('resetWebrtc').addEventListener('click', async () => {
      if (pc) pc.close();
      pc = null;
      rtcVideo.srcObject = null;
      rtcVideo.style.display = 'none';
      stopVisionFeed();
      await fetch('/api/webrtc/reset', {method: 'POST'});
      refresh();
    });
    setInterval(refresh, 1500);
    refresh();
    setTimeout(() => startBrowserVideo().catch(err => console.error(err)), 500);
  </script>
</body>
</html>
"""


class AgentRuntime:
    """Runtime state shared by HTTP request handlers."""

    def __init__(
        self,
        adb: AdbController,
        fps: float,
        max_width: int,
        jpeg_quality: int,
        focus_interval: float,
    ):
        self.adb = adb
        self.router = ActionRouter()
        self.human_override = threading.Event()
        self.interrupt_event = threading.Event()
        self.control_events: list[dict[str, Any]] = []
        self.brain = BrainCoordinator()
        self.manager = TaskManager(
            adb=adb,
            router=self.router,
            pause_event=self.human_override,
            interrupt_event=self.interrupt_event,
            brain=self.brain,
        )
        self.mirror = ScrcpyManager(adb_path=adb.adb_path, device_id=adb.device_id)
        self.webrtc = WebRtcSignalStore()
        self.vision = VisionFrameStore()
        self.observation = ObservationStore(
            adb=adb,
            fps=fps,
            max_width=max_width,
            jpeg_quality=jpeg_quality,
            focus_interval=focus_interval,
        )
        self.observation.start()

    def submit_task(self, goal: str, *, user_id: str = "default", priority: int = 5) -> Task:
        plan = self.router.parse_and_route(goal)
        self.brain.add_task(
            user_id=user_id,
            goal=goal,
            priority=priority,
            source="user",
            eta_seconds=plan.eta_seconds,
        )
        task = self.manager.submit(goal, priority=priority, user_id=user_id)
        task.priority = priority
        thread = threading.Thread(
            target=self.manager.run_task,
            args=(task,),
            name=f"task-{task.id}",
            daemon=True,
        )
        thread.start()
        return task

    def control_state(self) -> dict[str, Any]:
        return {
            "human_override": self.human_override.is_set(),
            "interrupt_requested": self.interrupt_event.is_set(),
            "events": self.control_events[-20:],
        }

    def set_human_override(self, enabled: bool, *, source: str, reason: str = "") -> dict[str, Any]:
        if enabled:
            self.human_override.set()
        else:
            self.human_override.clear()
            self.interrupt_event.clear()
        self._record_control_event("human_override", source=source, reason=reason, enabled=enabled)
        return self.control_state()

    def interrupt_ai(self, *, source: str, reason: str = "") -> dict[str, Any]:
        self.interrupt_event.set()
        self._record_control_event("interrupt", source=source, reason=reason, enabled=True)
        return self.control_state()

    def _record_control_event(self, kind: str, *, source: str, reason: str, enabled: bool) -> None:
        self.control_events.append(
            {
                "kind": kind,
                "source": source,
                "reason": reason,
                "enabled": enabled,
                "timestamp": time.time(),
            }
        )


def task_to_dict(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "goal": task.goal,
        "user_id": task.user_id,
        "status": task.status.value,
        "priority": task.priority,
        "eta_seconds": task.eta_seconds,
        "intent": {
            "name": task.intent.name,
            "params": task.intent.params,
            "risk": task.intent.risk.value,
        }
        if task.intent
        else None,
        "current_step": task.current_step,
        "result": task.result,
        "error": task.error,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def app_to_dict(app: LaunchableApp) -> dict[str, Any]:
    return {
        "label": app.label,
        "package": app.package,
        "activity": app.activity,
        "third_party": app.third_party,
    }


def node_to_dict(node: UiNode) -> dict[str, Any]:
    return {
        "text": node.text,
        "content_desc": node.content_desc,
        "resource_id": node.resource_id,
        "class_name": node.class_name,
        "bounds": node.bounds,
        "center": node.center,
    }


def package_from_focus(focus: str) -> str:
    for token in focus.replace("}", " ").replace("{", " ").split():
        if "/" in token and "." in token:
            return token.split("/", 1)[0]
    return ""


def brain_state(
    runtime: AgentRuntime,
    *,
    goal: str = "",
    include_ui: bool = True,
    include_apps: bool = True,
    include_tasks: bool = True,
) -> dict[str, Any]:
    snap = runtime.observation.latest()
    apps = [app_to_dict(app) for app in runtime.adb.launchable_apps()]
    ui_nodes: list[dict[str, Any]] = []
    ui_error = None
    if include_ui:
        try:
            nodes = runtime.adb.dump_ui()
            ui_nodes = [
                node_to_dict(node)
                for node in nodes
                if node.text or node.content_desc or node.resource_id
            ][:80]
        except Exception as exc:  # noqa: BLE001
            ui_error = str(exc)

    state: dict[str, Any] = {
        "timestamp": time.time(),
        "device": {
            "devices": runtime.adb.devices(),
            "focus": snap.focus,
            "focused_package": package_from_focus(snap.focus),
        },
        "recognized_state": recognize_state(focus=snap.focus, vision_store=runtime.vision),
        "apps": {
            "count": len(apps),
            "third_party_count": sum(1 for app in apps if app["third_party"]),
            "launchable": apps if include_apps else [],
        },
        "screen": {
            "adb_frame": {
                "frame_at": snap.frame_at,
                "frame_seq": snap.frame_seq,
                "content_type": snap.content_type,
                "errors": snap.errors,
            },
            "vision": runtime.vision.status(),
        },
        "ui": {
            "nodes": ui_nodes,
            "error": ui_error,
        },
        "tasks": [task_to_dict(task) for task in runtime.manager.tasks] if include_tasks else [],
        "brain": runtime.brain.public_state(),
        "control": runtime.control_state(),
        "safety": {
            "confirmation_required_only_for": ["delete_content"],
        },
    }
    if goal:
        plan = runtime.router.parse_and_route(goal)
        state["plan"] = {
            "intent": {
                "name": plan.intent.name,
                "params": plan.intent.params,
                "risk": plan.intent.risk.value,
            },
            "eta_seconds": plan.eta_seconds,
            "actions": [action.__dict__ for action in plan.actions],
        }
    return state


def action_from_payload(payload: dict[str, Any]) -> Action:
    return Action(
        kind=str(payload["kind"]),
        params=dict(payload.get("params", {})),
        layer=str(payload.get("layer", "L0_ADB")),
        description=str(payload.get("description", "")),
        requires_foreground_lock=bool(payload.get("requires_foreground_lock", True)),
    )


def batch_verification(runtime: AgentRuntime, verify: dict[str, Any], *, after: float | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    out: dict[str, Any] = {"ok": True, "checks": {}, "latency_ms": 0}

    focus_contains = verify.get("focus_contains")
    if focus_contains:
        focus = runtime.adb.current_focus()
        needles = focus_contains if isinstance(focus_contains, list) else [focus_contains]
        passed = any(str(needle) in focus for needle in needles)
        out["checks"]["focus"] = {
            "ok": passed,
            "focus": focus,
            "contains": needles,
        }
        out["ok"] = out["ok"] and passed

    probes = verify.get("vision_probes")
    if probes:
        try:
            if after is not None:
                timeout = float(verify.get("vision_timeout", 0.8))
                runtime.vision.wait_for_frame_after(after, timeout=timeout)
            probe_result = runtime.vision.probe_latest(list(probes))
            out["checks"]["vision_probes"] = probe_result
        except Exception as exc:  # noqa: BLE001
            out["checks"]["vision_probes"] = {"error": str(exc)}
            out["ok"] = False

    out["latency_ms"] = int((time.perf_counter() - started) * 1000)
    return out


def make_handler(runtime: AgentRuntime):
    class AgentHandler(BaseHTTPRequestHandler):
        server_version = "MobileAgent/0.1"

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send_bytes(INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
                return
            if parsed.path == "/api/device":
                snap = runtime.observation.latest()
                self._send_json(
                    {
                        "devices": runtime.adb.devices(),
                        "focus": snap.focus,
                        "frame_at": snap.frame_at,
                        "frame_seq": snap.frame_seq,
                        "content_type": snap.content_type,
                        "stream_fps": runtime.observation.fps,
                        "errors": snap.errors,
                    }
                )
                return
            if parsed.path == "/api/tasks":
                self._send_json([task_to_dict(task) for task in runtime.manager.tasks])
                return
            if parsed.path == "/api/control":
                self._send_json(runtime.control_state())
                return
            if parsed.path == "/api/brain/users":
                self._send_json([user.public_dict() for user in runtime.brain.users.values()])
                return
            if parsed.path == "/api/brain/tasks":
                query = parse_qs(parsed.query)
                user_id = query.get("user_id", [""])[0] or None
                self._send_json([task.public_dict() for task in runtime.brain.sorted_tasks(user_id)])
                return
            if parsed.path == "/api/brain/inputs":
                query = parse_qs(parsed.query)
                user_id = query.get("user_id", [""])[0] or None
                self._send_json(runtime.brain.public_state(user_id)["input_requests"])
                return
            if parsed.path == "/api/apps":
                self._send_json([app_to_dict(app) for app in runtime.adb.launchable_apps()])
                return
            if parsed.path == "/api/mirror":
                self._send_json(runtime.mirror.status())
                return
            if parsed.path == "/api/video":
                self._send_json(video_status(runtime.mirror, runtime.observation))
                return
            if parsed.path == "/api/webrtc/status":
                self._send_json(runtime.webrtc.status())
                return
            if parsed.path == "/api/webrtc/offer":
                self._send_json(runtime.webrtc.get_browser_offer())
                return
            if parsed.path == "/api/webrtc/answer":
                self._send_json(runtime.webrtc.get_companion_answer())
                return
            if parsed.path == "/api/vision/status":
                self._send_json(runtime.vision.status())
                return
            if parsed.path == "/api/vision/frame":
                frame = runtime.vision.latest()
                if frame is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self._send_bytes(frame.data, frame.content_type)
                return
            if parsed.path == "/api/brain/state":
                query = parse_qs(parsed.query)
                goal = query.get("goal", [""])[0]
                compact = query.get("compact", ["0"])[0] == "1"
                include_ui = query.get("ui", ["0" if compact else "1"])[0] != "0"
                include_apps = query.get("apps", ["0" if compact else "1"])[0] != "0"
                include_tasks = query.get("tasks", ["0" if compact else "1"])[0] != "0"
                self._send_json(
                    brain_state(
                        runtime,
                        goal=goal,
                        include_ui=include_ui,
                        include_apps=include_apps,
                        include_tasks=include_tasks,
                    )
                )
                return
            if parsed.path == "/api/state/recognize":
                snap = runtime.observation.latest()
                focus = snap.focus or runtime.adb.current_focus()
                self._send_json(recognize_state(focus=focus, vision_store=runtime.vision))
                return
            if parsed.path == "/api/plan":
                query = parse_qs(parsed.query)
                goal = query.get("goal", [""])[0]
                plan = runtime.router.parse_and_route(goal)
                self._send_json(
                    {
                        "intent": {
                            "name": plan.intent.name,
                            "params": plan.intent.params,
                            "risk": plan.intent.risk.value,
                        },
                        "eta_seconds": plan.eta_seconds,
                        "actions": [action.__dict__ for action in plan.actions],
                    }
                )
                return
            if parsed.path == "/stream.mjpg":
                self._stream_mjpeg()
                return
            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            parsed = urlparse(self.path)
            if parsed.path == "/api/control":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    enabled = bool(payload.get("human_override", False))
                    source = str(payload.get("source", "api"))
                    reason = str(payload.get("reason", ""))
                    self._send_json(runtime.set_human_override(enabled, source=source, reason=reason))
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path in ("/api/control/interrupt", "/api/control/human-event"):
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    source = str(payload.get("source", "api"))
                    reason = str(payload.get("reason", "human requested interrupt"))
                    state = runtime.interrupt_ai(source=source, reason=reason)
                    if bool(payload.get("takeover", True)):
                        state = runtime.set_human_override(True, source=source, reason=reason)
                    self._send_json(state, HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/brain/users":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    user = runtime.brain.ensure_user(
                        str(payload.get("user_id", "default")),
                        str(payload.get("label", "")) or None,
                    )
                    self._send_json(user.public_dict(), HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/brain/tasks":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    goal = str(payload.get("goal", "")).strip()
                    if not goal:
                        self._send_json({"error": "goal is required"}, HTTPStatus.BAD_REQUEST)
                        return
                    user_id = clean_user_id(str(payload.get("user_id", "default")))
                    priority = int(payload.get("priority", 5))
                    plan = runtime.router.parse_and_route(goal)
                    task = runtime.brain.add_task(
                        user_id=user_id,
                        goal=goal,
                        priority=priority,
                        source=str(payload.get("source", "brain")),
                        eta_seconds=plan.eta_seconds,
                        assigned_agent=str(payload.get("assigned_agent", "phone_operator")),
                    )
                    self._send_json(task.public_dict(), HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/brain/input/request":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    req = runtime.brain.request_input(
                        user_id=str(payload.get("user_id", "default")),
                        purpose=str(payload.get("purpose", "next_utterance")),
                        task_id=str(payload.get("task_id", "")) or None,
                        context=dict(payload.get("context", {})),
                    )
                    self._send_json(req.public_dict(), HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/brain/input/respond":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    req = runtime.brain.respond_input(
                        str(payload.get("request_id", "")),
                        str(payload.get("response_text", "")),
                    )
                    if req is None:
                        self._send_json({"error": "input request not found"}, HTTPStatus.NOT_FOUND)
                        return
                    self._send_json(req.public_dict(), HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/mirror/start":
                self._send_json(runtime.mirror.start(), HTTPStatus.ACCEPTED)
                return
            if parsed.path == "/api/mirror/stop":
                self._send_json(runtime.mirror.stop())
                return
            if parsed.path == "/api/webrtc/reset":
                self._send_json(runtime.webrtc.reset())
                return
            if parsed.path in ("/api/webrtc/offer", "/api/webrtc/answer"):
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    if parsed.path.endswith("/offer"):
                        self._send_json(runtime.webrtc.set_browser_offer(payload), HTTPStatus.ACCEPTED)
                    else:
                        self._send_json(runtime.webrtc.set_companion_answer(payload), HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if parsed.path == "/api/vision/frame":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    if length > 8 * 1024 * 1024:
                        self._send_json({"error": "frame payload too large"}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                        return
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    frame = runtime.vision.ingest_data_url(
                        str(payload.get("image", "")),
                        source=str(payload.get("source", "browser_webrtc")),
                        width=int(payload.get("width", 0) or 0),
                        height=int(payload.get("height", 0) or 0),
                    )
                    self._send_json(frame.public_dict(), HTTPStatus.ACCEPTED)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/vision/analyze":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    prompt = str(
                        payload.get(
                            "prompt",
                            "Describe the current phone screen for a GUI automation agent. Include visible app, key UI elements, and likely next actionable controls.",
                        )
                    )
                    analysis = runtime.vision.analyze_latest(prompt)
                    status = HTTPStatus.OK if analysis.error is None else HTTPStatus.BAD_GATEWAY
                    self._send_json(analysis.public_dict(), status)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/vision/probe":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    probes = payload.get("probes", [])
                    if not isinstance(probes, list) or not probes:
                        self._send_json({"error": "probes must be a non-empty list"}, HTTPStatus.BAD_REQUEST)
                        return
                    self._send_json(runtime.vision.probe_latest(probes))
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/actions/batch":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    raw_actions = payload.get("actions", [])
                    if not isinstance(raw_actions, list) or not raw_actions:
                        self._send_json({"error": "actions must be a non-empty list"}, HTTPStatus.BAD_REQUEST)
                        return
                    actions = [action_from_payload(item) for item in raw_actions]
                    user_id = clean_user_id(str(payload.get("user_id", "default")))
                    started = time.perf_counter()
                    results = runtime.manager.run_actions(actions, user_id=user_id)
                    verify_after = time.time()
                    verify = payload.get("verify", {})
                    verification = (
                        batch_verification(runtime, verify, after=verify_after)
                        if isinstance(verify, dict) and verify
                        else None
                    )
                    self._send_json(
                        {
                            "ok": all(result["ok"] for result in results)
                            and (verification is None or verification["ok"]),
                            "elapsed_ms": int((time.perf_counter() - started) * 1000),
                            "results": results,
                            "verification": verification,
                        },
                        HTTPStatus.ACCEPTED,
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path == "/api/brain/step":
                try:
                    length = int(self.headers.get("content-length", "0"))
                    payload = json.loads(self.rfile.read(length) or b"{}")
                    goal = str(payload.get("goal", "")).strip()
                    if not goal:
                        self._send_json({"error": "goal is required"}, HTTPStatus.BAD_REQUEST)
                        return
                    execute = bool(payload.get("execute", False))
                    sync = bool(payload.get("sync", False))
                    include_ui = bool(payload.get("include_ui", False))
                    include_apps = bool(payload.get("include_apps", False))
                    include_tasks = bool(payload.get("include_tasks", True))
                    user_id = clean_user_id(str(payload.get("user_id", "default")))
                    priority = int(payload.get("priority", 5))
                    state = brain_state(
                        runtime,
                        goal=goal,
                        include_ui=include_ui,
                        include_apps=include_apps,
                        include_tasks=include_tasks,
                    )
                    if execute and sync:
                        plan = runtime.router.parse_and_route(goal)
                        started = time.perf_counter()
                        results = runtime.manager.run_actions(plan.actions, user_id=user_id)
                        verify = payload.get("verify", {})
                        verification = (
                            batch_verification(runtime, verify, after=time.time())
                            if isinstance(verify, dict) and verify
                            else None
                        )
                        state["sync_execution"] = {
                            "ok": all(result["ok"] for result in results)
                            and (verification is None or verification["ok"]),
                            "elapsed_ms": int((time.perf_counter() - started) * 1000),
                            "results": results,
                            "verification": verification,
                        }
                    elif execute:
                        task = runtime.submit_task(goal, user_id=user_id, priority=priority)
                        state["submitted_task"] = task_to_dict(task)
                    self._send_json(state, HTTPStatus.ACCEPTED if execute else HTTPStatus.OK)
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if parsed.path != "/api/tasks":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("content-length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                goal = str(payload.get("goal", "")).strip()
                if not goal:
                    self._send_json({"error": "goal is required"}, HTTPStatus.BAD_REQUEST)
                    return
                task = runtime.submit_task(
                    goal,
                    user_id=clean_user_id(str(payload.get("user_id", "default"))),
                    priority=int(payload.get("priority", 5)),
                )
                self._send_json(task_to_dict(task), HTTPStatus.ACCEPTED)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def log_message(self, fmt: str, *args: Any) -> None:
            quiet_paths = (
                "/api/device",
                "/api/mirror",
                "/api/tasks",
                "/api/video",
                "/api/vision/status",
                "/api/vision/frame",
                "/api/webrtc/status",
            )
            if any(path in self.path for path in quiet_paths):
                return
            print(f"[agent-server] {self.address_string()} {fmt % args}")

        def _send_json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status)

        def _send_bytes(
            self,
            body: bytes,
            content_type: str,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            self.send_response(status)
            self.send_header("content-type", content_type)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _stream_mjpeg(self) -> None:
            boundary = "mobile-agent-frame"
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.send_response(HTTPStatus.OK)
            self.send_header("content-type", f"multipart/x-mixed-replace; boundary={boundary}")
            self.send_header("cache-control", "no-cache")
            self.send_header("pragma", "no-cache")
            self.send_header("expires", "0")
            self.send_header("x-accel-buffering", "no")
            self.end_headers()
            last_seq = -1
            try:
                while True:
                    snap = runtime.observation.latest()
                    frame = snap.frame
                    if not frame:
                        runtime.observation.refresh_once()
                        snap = runtime.observation.latest()
                        frame = snap.frame
                    if frame and snap.frame_seq != last_seq:
                        last_seq = snap.frame_seq
                        self.wfile.write(f"--{boundary}\r\n".encode("ascii"))
                        self.wfile.write(f"Content-Type: {snap.content_type}\r\n".encode("ascii"))
                        self.wfile.write(b"Cache-Control: no-cache\r\n")
                        self.wfile.write(f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii"))
                        self.wfile.write(frame)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    time.sleep(0.03)
            except (BrokenPipeError, ConnectionResetError):
                return

    return AgentHandler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the local mobile agent server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--fps", type=float, default=3.0)
    parser.add_argument("--max-width", type=int, default=720)
    parser.add_argument("--jpeg-quality", type=int, default=55)
    parser.add_argument("--focus-interval", type=float, default=10.0)
    parser.add_argument("--device-id", "-d")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    adb = AdbController(device_id=args.device_id)
    runtime = AgentRuntime(
        adb=adb,
        fps=args.fps,
        max_width=args.max_width,
        jpeg_quality=args.jpeg_quality,
        focus_interval=args.focus_interval,
    )
    server = ThreadingHTTPServer((args.host, args.port), make_handler(runtime))
    print(f"Mobile Agent server listening on http://{args.host}:{args.port}")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.observation.stop()
        server.server_close()


if __name__ == "__main__":
    main()

# Mobile Agent Prototype

This package is the new layered phone-control agent prototype.

## Current Stage

Stage 1 is implemented as a local developer server plus an optional scrcpy live
mirror:

- always-on ADB observation loop
- low-bandwidth MJPEG browser preview at `/stream.mjpg`
- high-frame-rate scrcpy mirror window for live viewing
- `/api/mirror` endpoints to start, stop, and inspect scrcpy
- task submission API
- background task execution
- task ETA/status reporting
- delete-content confirmation policy
- deterministic routes for Settings search, Home, vibration, and delete blocking

The browser observation layer currently uses `adb exec-out screencap -p` as a
fallback, then downsizes and encodes frames as JPEG to reduce browser buffering.
On the Pixel 3 XL test device, raw ADB screencap takes about 6 seconds per
frame, so the browser stream should be treated as a status snapshot rather than
the primary live channel.

For high-frame-rate viewing, run scrcpy with zero display buffer. The server/API
shape is designed so the primary observation channel can later be replaced with
scrcpy or WebRTC without changing task management.

## High-FPS Mirror

The web UI can start/stop this mirror, or you can run it manually:

```bash
PATH="$PWD/tools/platform-tools:$PATH" tools/scrcpy/scrcpy \
  --max-size=720 \
  --max-fps=30 \
  --video-buffer=0 \
  --no-audio \
  --window-title "Mobile Agent Live"
```

Mirror API:

```bash
curl http://127.0.0.1:8787/api/mirror
curl -X POST http://127.0.0.1:8787/api/mirror/start
curl -X POST http://127.0.0.1:8787/api/mirror/stop
```

Video backend status:

```bash
curl http://127.0.0.1:8787/api/video
```

Current backend split:

- `scrcpy_window`: primary high-FPS live view, managed by the server.
- `webrtc_companion_app`: browser-embedded live video from the Android companion app.
- `browser_webrtc_frame_feed`: browser-side frame extraction from the WebRTC
  `video` element back into the agent server.
- `adb_snapshot_mjpeg`: slow browser fallback status snapshots at `/stream.mjpg`.

The remaining lower-level browser backend option is:

- `scrcpy_protocol_webcodecs`: connect to the scrcpy protocol sockets and decode
  H.264 in the browser via WebCodecs.

## Run

```bash
PATH="$PWD/tools/platform-tools:$PATH" .venv/bin/python -m mobile_agent.server \
  --host 127.0.0.1 \
  --port 8787 \
  --fps 0.2 \
  --max-width 720 \
  --jpeg-quality 55 \
  --focus-interval 10
```

Open:

```text
http://127.0.0.1:8787
```

For a phone-side companion app on the same Wi-Fi, bind to all interfaces:

```bash
PATH="$PWD/tools/platform-tools:$PATH" .venv/bin/python -m mobile_agent.server \
  --host 0.0.0.0 \
  --port 8787 \
  --fps 0.2 \
  --max-width 720 \
  --jpeg-quality 55 \
  --focus-interval 10
```

## API

Submit a task:

```bash
curl -X POST http://127.0.0.1:8787/api/tasks \
  -H 'content-type: application/json' \
  -d '{"goal":"打开系统设置，搜索 Wi-Fi"}'
```

Inspect a deterministic plan:

```bash
curl 'http://127.0.0.1:8787/api/plan?goal=打开淘宝搜无线耳机'
```

Realtime vision frame status:

```bash
curl http://127.0.0.1:8787/api/vision/status
```

Latest browser-fed WebRTC frame:

```bash
curl http://127.0.0.1:8787/api/vision/frame > latest.jpg
```

Optional VLM analysis of the latest frame:

```bash
curl -X POST http://127.0.0.1:8787/api/vision/analyze \
  -H 'content-type: application/json' \
  -d '{"prompt":"Describe the current phone screen for a GUI automation agent."}'
```

OpenAI-compatible vision providers can be configured with environment variables:

```bash
export MOBILE_AGENT_VISION_PROVIDER=doubao
export MOBILE_AGENT_VISION_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
export MOBILE_AGENT_VISION_API_KEY="$ARK_API_KEY"
export MOBILE_AGENT_VISION_MODEL="your-doubao-vision-model"
```

Launchable app inventory:

```bash
curl http://127.0.0.1:8787/api/apps
```

Brain-agent compact state, optionally with a goal-specific plan:

```bash
curl 'http://127.0.0.1:8787/api/brain/state?compact=1&goal=打开Chrome'
```

Brain-agent one-step planning without execution:

```bash
curl -X POST http://127.0.0.1:8787/api/brain/step \
  -H 'content-type: application/json' \
  -d '{"goal":"打开Chrome","execute":false}'
```

Brain-agent one-step planning and execution:

```bash
curl -X POST http://127.0.0.1:8787/api/brain/step \
  -H 'content-type: application/json' \
  -d '{"goal":"打开Chrome","execute":true,"include_ui":false,"include_apps":false}'
```

`/api/brain/step` is the smoothest integration point for an external planning
agent: it returns current device focus, realtime vision-frame status, safety
policy, an intent/action plan, and optionally submits the task. Full app and UI
trees are opt-in so short control loops stay fast.

For the lowest-latency path, run the planned actions synchronously and verify
with cheap signals instead of VLM:

```bash
curl -X POST http://127.0.0.1:8787/api/brain/step \
  -H 'content-type: application/json' \
  -d '{
    "goal": "打开Chrome",
    "execute": true,
    "sync": true,
    "include_ui": false,
    "include_apps": false,
    "include_tasks": false,
    "verify": {
      "focus_contains": "com.android.chrome",
      "vision_timeout": 1.0,
      "vision_probes": [
        {"name": "top_bar", "rect": [0, 0, 1, 0.08]},
        {"name": "center", "rect": [0.25, 0.35, 0.5, 0.3]}
      ]
    }
  }'
```

Raw batched actions are also supported when the brain agent already knows the
exact low-level operations:

```bash
curl -X POST http://127.0.0.1:8787/api/actions/batch \
  -H 'content-type: application/json' \
  -d '{
    "actions": [
      {"kind": "keyevent", "params": {"key": "KEYCODE_HOME"}},
      {"kind": "launch_package", "params": {"package": "com.android.chrome"}}
    ],
    "verify": {
      "focus_contains": "com.android.chrome",
      "vision_probes": [{"name": "center", "rect": [0.25, 0.35, 0.5, 0.3]}]
    }
  }'
```

Region probes sample the latest WebRTC frame without screenshotting the phone:

```bash
curl -X POST http://127.0.0.1:8787/api/vision/probe \
  -H 'content-type: application/json' \
  -d '{"probes":[{"name":"center","rect":[0.25,0.35,0.5,0.3]}]}'
```

The browser sends lightweight 360px-wide JPEG frames at 5fps for these probes.
This is intended for fast checks such as loading-state changes, dominant color,
known button regions, or perceptual-hash differences. Use VLM only when these
cheap signals and UIAutomator cannot decide.

List tasks:

```bash
curl http://127.0.0.1:8787/api/tasks
```

Plan without executing:

```bash
curl 'http://127.0.0.1:8787/api/plan?goal=删除相册里的照片'
```

## Safety Policy

Only delete-like actions require confirmation. Other actions are allowed to run
autonomously by default.

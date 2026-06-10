# Chat-App Mobile Agent Architecture

This document focuses on business workflows that happen inside chat boxes or
social-app input surfaces: X, Instagram, TikTok, Xiaohongshu, Xianyu, Amazon,
WhatsApp, Snapchat, and similar apps.

## Best Layered Path

| Layer | Use first when | Concrete operations | Expected time | Cost | Technical path |
| --- | --- | --- | --- | --- | --- |
| L0 Direct ADB | The action is app-agnostic and deterministic | keyevent, tap, swipe, type via ADB Keyboard, back/home, clipboard paste | 20-800 ms/action | Free local CPU/ADB | `adb shell input`, `adb shell am broadcast ADB_INPUT_B64`, `Executor` |
| L1 Intent / Deep Link | App exposes URL schemes, Android intents, search URLs, profile URLs, chat URLs | open app, open search result, open chat thread, open product page | 0.5-3 s per jump | Free local CPU/ADB | `am start -a VIEW -d <url>`, package launch, app-specific URI registry |
| L2 Cached UI Map | Same app/version/language, known nodes | tap known input box, send button, like/comment/search tabs, parse UI text | 0.2-1.5 s | Free but UIAutomator can spike | UIAutomator XML, cached resource-id/bounds, focus + visual hash verification |
| L3 OCR / CV Probe | Input box or button is visually stable but UI tree is incomplete | locate known color/icon/region, detect keyboard/input field state, compare loading/posted states | 50-300 ms for probes, 0.5-1.2 s OCR | Low local CPU/GPU | WebRTC frame region probes, template matching, OCR on cropped areas |
| L4 VLM / AutoGLM | Page structure is unknown, modal appears, visual semantics matter | ask VLM to identify current page and next control | 1.5-8 s | Paid/expensive model call | latest WebRTC frame + compact UI tree + goal prompt |
| L5 Human Takeover | Risky, stuck, account-sensitive, unexpected page | pause AI, user operates, resume from refreshed state | Human time | Human attention | `/api/control`, pointer interrupt, resume after state recognition |

The default policy should be: choose the highest deterministic layer that can
complete the current subtask, then verify with the cheapest signal available.
Do not call VLM for every frame.

## Chat-Box Workflow

The phone agent does not invent conversation text. When execution reaches a
chat box, comment box, reply box, DM composer, or any other text-entry surface
where user-facing language is needed, it must request text from the external
brain/speaking agent. Outside of text-entry moments, the phone agent continues
to consume the user-scoped task queue and executes by the six-layer path:

1. Direct ADB.
2. Intent/deep link.
3. Cached UI map.
4. OCR/CV probe.
5. VLM/AutoGLM fallback.
6. Human takeover.

1. Classify task:
   - Read-only browse/search.
   - Draft text in a chat/comment box.
   - Send/post/message.
   - Account-affecting action: like, follow, buy, pay, delete.
2. Select target app route:
   - Prefer deep link to search/chat/product/profile.
   - Fallback to package launch and cached UI route.
   - Fallback to UIAutomator/OCR/VLM only when structure is unknown.
3. Acquire text from the brain agent:
   - Phone agent requests `purpose=next_utterance`.
   - Brain agent returns exact text to type.
   - Phone agent only types/sends that returned text.
   - Implementation rule: a `type_text` action with `source=brain`, empty
     `text`, `__brain__`, or `{brain}` creates a brain input request and waits
     for the answer before typing.
4. Locate input surface:
   - Preferred: resource-id or accessibility label.
   - Next: cached bounds per app state.
   - Next: OCR/template detection of input region.
   - Last: VLM describes the page and target control.
5. Type draft:
   - Use ADB Keyboard base64 input for multilingual text.
   - For apps that block IME broadcast, use clipboard paste or accessibility input.
6. Pre-send verification:
   - Read input field if UI tree exposes it.
   - Otherwise compare input area hash/OCR.
   - For public posting/commenting, require policy gate if configured.
7. Send:
   - Tap send button by resource-id/bounds.
   - Verify message bubble/post/comment appears by UI text/OCR/hash.
8. Record task result:
   - Update user-scoped task library.
   - Persist app, route, timing, verification, and failure reason.

## App-Specific Shortcuts

| App | Fast route examples | Chat/input notes |
| --- | --- | --- |
| X | `https://x.com/search?q=<q>&src=typed_query`, package `com.twitter.android` | Search works well via deep link. Reply/like nodes expose `inline_reply`, `inline_like`; avoid side-effect actions without explicit task policy. |
| Instagram | Profile/reel URLs, package `com.instagram.android` | Many nodes are custom views; use cached bounds + OCR/VLM fallback for composer. |
| TikTok | Video/profile/share URLs, package usually `com.zhiliaoapp.musically` | Fast browse via gestures; comments often need OCR/CV because UI tree is partial. |
| Xiaohongshu | Search/product/profile deep links if available, package `com.xingin.xhs` | Chinese OCR and cached search/input bounds matter. |
| Xianyu | Product/search deep links, package often `com.taobao.idlefish` | Buying/payment requires strong safety gates; chat box should be separated from purchase actions. |
| Amazon | `https://www.amazon.com/s?k=<q>` or app links | Search/product page deterministic; purchase/payment must require confirmation. |
| WhatsApp | `whatsapp://send?phone=<phone>&text=<text>` or Android share intent | Message draft can be prefilled; sending should be explicit per business policy. |
| Snapchat | Package launch + cached UI | UI tree may be weak; high need for visual state machine and human takeover. |

## Time And Cost Optimization

| Operation | Slow naive path | Optimized path | Typical saving |
| --- | --- | --- | --- |
| Open app search | 4-8 steps with screenshots/VLM | 1 deep link + focus verification | 5-20 s saved |
| Type multilingual text | per-character `adb input text` | ADB Keyboard base64 broadcast | 2-30 s saved |
| Verify page changed | screenshot + VLM | WebRTC region hash/brightness/focus | 1-6 s saved |
| Find known button | VLM describe screen | cached resource-id/bounds | 1-5 s saved |
| Recover from stuck UI | repeated autonomous guesses | human interrupt + takeover | avoids cascading errors |
| Multi-task waiting | one blocking foreground queue | user-scoped task library + background waiting states | better throughput, same one-device foreground limit |

Model cost should be concentrated in planning, unknown-page diagnosis, and text
generation. Routine movement and verification should stay local.

## Current Project Architecture

```mermaid
flowchart LR
  Browser["Browser UI :8787"] --> Server["mobile_agent.server"]
  Companion["Android Companion App"] --> Server
  Server --> ADB["AdbController"]
  Server --> Brain["BrainCoordinator"]
  Server --> Tasks["TaskManager"]
  Server --> Vision["VisionFrameStore"]
  Server --> WebRTC["WebRtcSignalStore"]
  Tasks --> Router["ActionRouter"]
  Tasks --> Safety["SafetyGuard"]
  Tasks --> Executor["Executor"]
  Executor --> ADB
  ADB --> Phone["Android Phone"]
  Companion --> Phone
  Phone --> Companion
```

### Components

- `server.py`: HTTP API and browser console. Owns runtime state, WebRTC
  signaling, task submission, human control, and API endpoints.
- `brain.py`: user-separated brain-agent coordination: users, task library,
  input requests, and brain responses.
- `task_manager.py`: foreground scheduler. One device means one foreground
  action sequence at a time; planning/waiting can be parallel.
- `router.py`: natural language to structured intent and deterministic actions.
- `executor.py`: executes actions such as package launch, activity start, tap,
  swipe, keyevent, typing, vibration.
- `adb_controller.py`: low-level ADB wrapper, UI tree parsing, screenshots,
  app list, current focus.
- `vision.py`: stores browser WebRTC frames, region probes, optional VLM
  analysis.
- `state_recognizer.py`: fast state classification from focus and cheap visual
  probes.
- `companion_app`: Android WebRTC screen sender. It captures the screen and
  answers browser offers via the local server.

## Control And User Separation

The prototype now has:

- `human_override`: pauses future AI actions.
- `interrupt_event`: stops the next action boundary.
- Browser live-surface pointer interrupt: human touch on the displayed phone
  surface requests interrupt and takeover.
- User-scoped brain task library: tasks are sorted by priority and creation
  time per `user_id`.
- Brain input request flow:
  - `POST /api/brain/input/request`
  - external brain agent answers via `POST /api/brain/input/respond`
  - phone agent treats answered text as the only text it should type/send.

The next production step is to persist this state in SQLite/Postgres and attach
durable execution logs, because the current registry is in-memory.

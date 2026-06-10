# Mobile Agent Companion App

This is the Android-side prototype for:

```text
Companion App -> WebRTC -> Browser video
```

The app uses:

- `MediaProjection` for screen capture.
- WebRTC for low-latency browser video.
- HTTP polling signaling against the local Agent Server.

## Current Host

The Mac currently reports this LAN IP:

```text
192.168.50.20
```

Run the server so the phone can reach it:

```bash
PATH="$PWD/tools/platform-tools:$PATH" .venv/bin/python -m mobile_agent.server \
  --host 0.0.0.0 \
  --port 8787 \
  --fps 0.2 \
  --max-width 720 \
  --jpeg-quality 55 \
  --focus-interval 10
```

Then open the browser page on the Mac:

```text
http://127.0.0.1:8787
```

In the Android app:

1. Set server URL to `http://192.168.50.20:8787`.
2. Tap `Grant Screen Capture`.
3. On the web page, tap `Start Browser Video`.
4. In the Android app, tap `Start WebRTC Publisher`.

## Build

This workspace has a local JDK, Gradle, and Android SDK under `tools/`.
Build the debug APK from the repository root with:

```bash
ROOT=/Users/gualing/Desktop/AutoGLM
JAVA_HOME="$ROOT/tools/jdk/Contents/Home" \
ANDROID_HOME="$ROOT/tools/android-sdk" \
PATH="$ROOT/tools/jdk/Contents/Home/bin:$ROOT/tools/android-sdk/platform-tools:$PATH" \
"$ROOT/tools/gradle/gradle-8.10.2/bin/gradle" -p "$ROOT/companion_app" :app:assembleDebug
```

Install and launch:

```bash
PATH="$PWD/tools/platform-tools:$PATH" adb install -r companion_app/app/build/outputs/apk/debug/app-debug.apk
PATH="$PWD/tools/platform-tools:$PATH" adb shell am start -n com.autoglm.mobileagent/.MainActivity
```

The WebRTC dependency uses GetStream's maintained Android WebRTC artifact:

```gradle
implementation "io.getstream:stream-webrtc-android:1.3.10"
```

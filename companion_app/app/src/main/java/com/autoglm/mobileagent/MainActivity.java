package com.autoglm.mobileagent;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;
import org.webrtc.DataChannel;
import org.webrtc.DefaultVideoDecoderFactory;
import org.webrtc.DefaultVideoEncoderFactory;
import org.webrtc.EglBase;
import org.webrtc.IceCandidate;
import org.webrtc.MediaConstraints;
import org.webrtc.MediaStream;
import org.webrtc.PeerConnection;
import org.webrtc.PeerConnectionFactory;
import org.webrtc.RtpReceiver;
import org.webrtc.RtpTransceiver;
import org.webrtc.ScreenCapturerAndroid;
import org.webrtc.SessionDescription;
import org.webrtc.SdpObserver;
import org.webrtc.SurfaceTextureHelper;
import org.webrtc.VideoCapturer;
import org.webrtc.VideoSource;
import org.webrtc.VideoTrack;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final String TAG = "MobileAgentCompanion";
    private static final int REQ_MEDIA_PROJECTION = 42;

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final ExecutorService signalingIo = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private EditText serverUrl;
    private TextView status;

    private MediaProjectionManager projectionManager;
    private Intent projectionData;
    private PeerConnectionFactory factory;
    private PeerConnection peerConnection;
    private VideoCapturer screenCapturer;
    private EglBase eglBase;
    private volatile boolean polling;
    private volatile boolean answerPosted;
    private volatile String activeSessionId = "";
    private boolean projectionRequestShown;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        projectionManager = (MediaProjectionManager) getSystemService(Context.MEDIA_PROJECTION_SERVICE);
        buildUi();
        initWebRtcFactory();
        main.postDelayed(() -> {
            if (projectionData == null && !projectionRequestShown) {
                requestScreenCapture();
            }
        }, 700);
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(32, 48, 32, 32);

        serverUrl = new EditText(this);
        serverUrl.setSingleLine(true);
        serverUrl.setText("http://192.168.50.20:8787");
        root.addView(serverUrl);

        Button permission = new Button(this);
        permission.setText("授权屏幕采集");
        permission.setOnClickListener(v -> requestScreenCapture());
        root.addView(permission);

        Button start = new Button(this);
        start.setText("启动实时视频");
        start.setOnClickListener(v -> startPolling());
        root.addView(start);

        Button stop = new Button(this);
        stop.setText("Stop");
        stop.setOnClickListener(v -> stopAll());
        root.addView(stop);

        status = new TextView(this);
        status.setText("Idle");
        status.setPadding(0, 24, 0, 0);
        root.addView(status);

        setContentView(root);
    }

    private void initWebRtcFactory() {
        eglBase = EglBase.create();
        PeerConnectionFactory.initialize(
                PeerConnectionFactory.InitializationOptions.builder(this).createInitializationOptions()
        );
        PeerConnectionFactory.Options options = new PeerConnectionFactory.Options();
        factory = PeerConnectionFactory.builder()
                .setOptions(options)
                .setVideoEncoderFactory(new DefaultVideoEncoderFactory(
                        eglBase.getEglBaseContext(),
                        true,
                        true
                ))
                .setVideoDecoderFactory(new DefaultVideoDecoderFactory(eglBase.getEglBaseContext()))
                .createPeerConnectionFactory();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_MEDIA_PROJECTION && resultCode == RESULT_OK && data != null) {
            projectionData = data;
            startForegroundService(new Intent(this, ProjectionForegroundService.class));
            setStatus("已授权屏幕采集，正在等待浏览器连接...");
            main.postDelayed(this::startPolling, 500);
        } else if (requestCode == REQ_MEDIA_PROJECTION) {
            projectionRequestShown = false;
            setStatus("需要授权屏幕采集后才能发送实时画面。");
        }
    }

    private void requestScreenCapture() {
        projectionRequestShown = true;
        startActivityForResult(
                projectionManager.createScreenCaptureIntent(),
                REQ_MEDIA_PROJECTION
        );
    }

    private void startPolling() {
        if (projectionData == null) {
            setStatus("需要先授权屏幕采集。");
            requestScreenCapture();
            return;
        }
        if (polling) {
            setStatus("正在保持连接，等待浏览器 offer...");
            return;
        }
        polling = true;
        io.execute(() -> {
            setStatus("正在等待浏览器 offer...");
            while (polling) {
                try {
                    JSONObject offerEnvelope = getJson("/api/webrtc/offer");
                    String sessionId = offerEnvelope.optString("session_id", "");
                    JSONObject offer = offerEnvelope.optJSONObject("offer");
                    if (offer != null && (!sessionId.equals(activeSessionId) || peerConnection == null)) {
                        activeSessionId = sessionId;
                        setStatus("收到 offer，正在发布屏幕...");
                        publishAnswer(offer);
                    }
                    Thread.sleep(1000);
                } catch (Exception e) {
                    Log.e(TAG, "Polling failed", e);
                    setStatus("轮询错误: " + e.getMessage());
                    sleepQuietly(1500);
                }
            }
        });
    }

    private void publishAnswer(JSONObject offer) throws Exception {
        closePeer();
        sleepQuietly(250);
        answerPosted = false;
        peerConnection = factory.createPeerConnection(rtcConfig(), peerObserver());
        if (peerConnection == null) {
            throw new IllegalStateException("Failed to create PeerConnection");
        }

        addScreenTrack(peerConnection);

        SessionDescription remoteOffer = new SessionDescription(
                SessionDescription.Type.OFFER,
                offer.getString("sdp")
        );
        peerConnection.setRemoteDescription(new SimpleSdpObserver("setRemote") {
            @Override
            public void onSetSuccess() {
                peerConnection.createAnswer(new SimpleSdpObserver("createAnswer") {
                    @Override
                    public void onCreateSuccess(SessionDescription answer) {
                        peerConnection.setLocalDescription(new SimpleSdpObserver("setLocalAnswer") {
                            @Override
                            public void onSetSuccess() {
                                scheduleAnswerPost(1500);
                            }
                        }, answer);
                    }
                }, new MediaConstraints());
            }
        }, remoteOffer);
    }

    private void scheduleAnswerPost(long delayMs) {
        main.postDelayed(() -> {
            PeerConnection pc = peerConnection;
            if (pc == null || answerPosted) {
                return;
            }
            SessionDescription local = pc.getLocalDescription();
            if (local != null) {
                postLocalAnswer(local);
            }
        }, delayMs);
    }

    private void postCurrentAnswer() {
        PeerConnection pc = peerConnection;
        if (pc == null || answerPosted) {
            return;
        }
        SessionDescription local = pc.getLocalDescription();
        if (local != null) {
            postLocalAnswer(local);
        }
    }

    private void addScreenTrack(PeerConnection pc) {
        screenCapturer = new ScreenCapturerAndroid(
                projectionData,
                new MediaProjection.Callback() {
                    @Override
                    public void onStop() {
                        setStatus("Screen capture stopped.");
                    }
                }
        );
        SurfaceTextureHelper textureHelper = SurfaceTextureHelper.create(
                "ScreenCaptureThread",
                eglBase.getEglBaseContext()
        );
        VideoSource videoSource = factory.createVideoSource(false);
        screenCapturer.initialize(textureHelper, getApplicationContext(), videoSource.getCapturerObserver());
        try {
            screenCapturer.startCapture(720, 1480, 30);
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
        VideoTrack videoTrack = factory.createVideoTrack("screen0", videoSource);
        pc.addTrack(videoTrack, Collections.singletonList("screen"));
    }

    private PeerConnection.RTCConfiguration rtcConfig() {
        List<PeerConnection.IceServer> servers = new ArrayList<>();
        servers.add(PeerConnection.IceServer.builder("stun:stun.l.google.com:19302").createIceServer());
        PeerConnection.RTCConfiguration config = new PeerConnection.RTCConfiguration(servers);
        config.sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN;
        return config;
    }

    private PeerConnection.Observer peerObserver() {
        return new PeerConnection.Observer() {
            @Override public void onSignalingChange(PeerConnection.SignalingState state) {}
            @Override public void onIceConnectionChange(PeerConnection.IceConnectionState state) {
                setStatus("ICE: " + state);
                if (state == PeerConnection.IceConnectionState.FAILED
                        || state == PeerConnection.IceConnectionState.DISCONNECTED
                        || state == PeerConnection.IceConnectionState.CLOSED) {
                    setStatus("ICE: " + state + "，等待浏览器新会话...");
                }
            }
            @Override public void onIceConnectionReceivingChange(boolean receiving) {}
            @Override public void onIceGatheringChange(PeerConnection.IceGatheringState state) {
                if (state == PeerConnection.IceGatheringState.COMPLETE && peerConnection != null) {
                    postCurrentAnswer();
                }
            }
            @Override public void onIceCandidate(IceCandidate candidate) {
                scheduleAnswerPost(300);
            }
            @Override public void onIceCandidatesRemoved(IceCandidate[] candidates) {}
            @Override public void onAddStream(MediaStream stream) {}
            @Override public void onRemoveStream(MediaStream stream) {}
            @Override public void onDataChannel(DataChannel channel) {}
            @Override public void onRenegotiationNeeded() {}
            @Override public void onAddTrack(RtpReceiver receiver, MediaStream[] streams) {}
            @Override public void onTrack(RtpTransceiver transceiver) {}
        };
    }

    private void postLocalAnswer(SessionDescription answer) {
        if (answerPosted) {
            return;
        }
        answerPosted = true;
        signalingIo.execute(() -> {
            try {
                JSONObject json = new JSONObject();
                json.put("type", "answer");
                json.put("sdp", answer.description);
                postJson("/api/webrtc/answer", json);
                setStatus("已连接浏览器，正在发送实时画面。");
            } catch (Exception e) {
                answerPosted = false;
                Log.e(TAG, "Failed to post answer", e);
                setStatus("Answer 回传失败: " + e.getMessage());
            }
        });
    }

    private JSONObject getJson(String path) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl() + path).openConnection();
        conn.setConnectTimeout(3000);
        conn.setReadTimeout(5000);
        conn.setRequestMethod("GET");
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(conn.getInputStream()))) {
            StringBuilder out = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                out.append(line);
            }
            return new JSONObject(out.toString());
        }
    }

    private void postJson(String path, JSONObject json) throws Exception {
        byte[] body = json.toString().getBytes("UTF-8");
        HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl() + path).openConnection();
        conn.setConnectTimeout(3000);
        conn.setReadTimeout(5000);
        conn.setRequestMethod("POST");
        conn.setRequestProperty("content-type", "application/json");
        conn.setDoOutput(true);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(body);
        }
        int code = conn.getResponseCode();
        if (code < 200 || code >= 300) {
            throw new IllegalStateException("HTTP " + code);
        }
    }

    private String baseUrl() {
        String raw = serverUrl.getText().toString().trim();
        while (raw.endsWith("/")) {
            raw = raw.substring(0, raw.length() - 1);
        }
        return raw;
    }

    private void stopAll() {
        polling = false;
        activeSessionId = "";
        closePeer();
        stopService(new Intent(this, ProjectionForegroundService.class));
        setStatus("Stopped.");
    }

    private void closePeer() {
        if (screenCapturer != null) {
            try {
                screenCapturer.stopCapture();
            } catch (Exception ignored) {
            }
            screenCapturer.dispose();
            screenCapturer = null;
        }
        if (peerConnection != null) {
            peerConnection.close();
            peerConnection.dispose();
            peerConnection = null;
        }
    }

    private void setStatus(String text) {
        main.post(() -> status.setText(text));
    }

    private void sleepQuietly(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
        }
    }

    private static class SimpleSdpObserver implements SdpObserver {
        private final String name;

        SimpleSdpObserver(String name) {
            this.name = name;
        }

        @Override public void onCreateSuccess(SessionDescription sessionDescription) {}
        @Override public void onSetSuccess() {}
        @Override public void onCreateFailure(String error) {
            Log.e(TAG, name + " create failed: " + error);
        }
        @Override public void onSetFailure(String error) {
            Log.e(TAG, name + " set failed: " + error);
        }
    }
}

package org.lightning.app;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import java.util.ArrayList;

/** Runs one user-initiated dictation on the main thread. Audio stays in the device recognizer. */
final class ExpenseSpeech {
    static final int PERMISSION = 73;
    private final MainActivity activity;
    private SpeechRecognizer recognizer;
    private String request;
    private String language;
    private boolean processing;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable timeout = () -> {
        if (request != null) finish(request, "", "timeout");
    };

    ExpenseSpeech(MainActivity activity) { this.activity = activity; }

    static void deliver(android.webkit.WebView web, String id, String text, String reason) {
        String args = org.json.JSONObject.quote(id) + "," + org.json.JSONObject.quote(text) + "," + org.json.JSONObject.quote(reason);
        web.evaluateJavascript("window.lightningVoiceResult?.(" + args + ")", null);
    }

    boolean available() {
        try {
            return Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(activity);
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    void start(String id, String lang) {
        if (id == null || !id.matches("[a-zA-Z0-9-]{1,64}")) return;
        cancel();
        request = id;
        processing = false;
        handler.postDelayed(timeout, 30_000);
        activity.voiceState(id, "starting");
        language = "ar-EG".equals(lang) ? lang : "en-US";
        if (!available()) { finish(id, "", "unavailable"); return; }
        try {
            if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, PERMISSION);
            } else permission(true);
        } catch (RuntimeException refused) {
            finish(id, "", "permission");
        }
    }

    void permission(boolean granted) {
        if (request == null || recognizer != null) return;
        if (!granted || Build.VERSION.SDK_INT < 31) { finish(request, "", "permission"); return; }
        final String id = request;
        try {
            recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(activity);
            recognizer.setRecognitionListener(new RecognitionListener() {
                private boolean listening;

                private void ready() {
                    if (!id.equals(request) || processing || listening) return;
                    listening = true;
                    handler.removeCallbacks(timeout);
                    handler.postDelayed(timeout, 30_000);
                    activity.voiceState(id, "listening");
                }
                public void onReadyForSpeech(Bundle b) { ready(); }
                public void onBeginningOfSpeech() { ready(); }
                public void onRmsChanged(float f) {}
                public void onBufferReceived(byte[] bytes) {}
                public void onEndOfSpeech() {
                    beginProcessing(id);
                }
                public void onPartialResults(Bundle b) {}
                public void onEvent(int type, Bundle b) {}
                public void onError(int code) {
                    String reason = "retry";
                    if (code == SpeechRecognizer.ERROR_AUDIO) reason = "audio";
                    if (code == SpeechRecognizer.ERROR_RECOGNIZER_BUSY) reason = "busy";
                    if (code == SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED
                            || code == SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE) reason = "language";
                    if (code == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) reason = "permission";
                    finish(id, "", reason);
                }
                public void onResults(Bundle b) {
                    ArrayList<String> words = b == null ? null : b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    String best = words == null || words.isEmpty() ? null : words.get(0);
                    finish(id, best == null ? "" : best.trim(), "");
                }
            });
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, language);
            intent.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true);
            // A stalled service must not leave the mic looking busy for the whole recording window.
            handler.removeCallbacks(timeout);
            handler.postDelayed(timeout, 8_000);
            recognizer.startListening(intent);
        } catch (SecurityException denied) {
            finish(id, "", "permission");
        } catch (RuntimeException unavailable) {
            finish(id, "", "unavailable");
        }
    }

    private boolean beginProcessing(String id) {
        if (id == null || !id.equals(request) || recognizer == null || processing) return false;
        processing = true;
        handler.removeCallbacks(timeout);
        handler.postDelayed(timeout, 8_000);
        activity.voiceState(id, "processing");
        return true;
    }

    void finishListening(String id) {
        if (!beginProcessing(id)) return;
        try {
            // Keep the listener alive for the final transcript.
            recognizer.stopListening();
        } catch (RuntimeException unavailable) {
            finish(id, "", "retry");
        }
    }

    void cancel(String id) {
        if (id != null && id.equals(request)) cancel();
    }

    void cancel() { if (request != null) finish(request, "", "retry"); }

    private void finish(String id, String text, String reason) {
        if (!id.equals(request)) return;
        handler.removeCallbacks(timeout);
        request = null;
        if (recognizer != null) {
            try {
                recognizer.destroy();
            } catch (RuntimeException gone) {
                // r64, 11AH: some phones' recognizer service is already gone ("Service not registered")
            }
            recognizer = null;
        }
        activity.voiceResult(id, text, reason);
    }
}

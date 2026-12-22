package org.lightning.app;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.ModelDownloadListener;
import android.speech.RecognitionListener;
import android.speech.RecognitionSupport;
import android.speech.RecognitionSupportCallback;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import java.util.ArrayList;
import java.util.List;

/** Runs one user-initiated dictation on the main thread. Audio stays in the device recognizer. */
final class ExpenseSpeech {
    static final int PERMISSION = 73;
    private final MainActivity activity;
    private SpeechRecognizer recognizer;
    private String request;
    private String language;
    private boolean processing;
    private boolean listening;
    private boolean started;    // the recognizer was asked to listen (the support check comes first)
    private boolean retried;    // one quiet second try when the speech service is not ready yet
    private String heard = "";  // the newest partial words: some recognizers finish with an empty result
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable timeout = () -> {
        if (request != null) finish(request, heard, heard.isEmpty() ? "timeout" : "");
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
        processing = listening = started = retried = false;
        heard = "";
        handler.postDelayed(timeout, 30_000);
        activity.voiceState(id, "starting");
        language = wanted(lang);
        if (!available()) { finish(id, "", "unavailable"); return; }
        try {
            if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, PERMISSION);
            } else permission(true);
        } catch (RuntimeException refused) {
            finish(id, "", "permission");
        }
    }

    private static String wanted(String lang) { return "ar-EG".equals(lang) ? lang : "en-US"; }

    void permission(boolean granted) {
        if (request == null || recognizer != null) return;
        if (!granted || Build.VERSION.SDK_INT < 31) { finish(request, "", "permission"); return; }
        final String id = request;
        // A stalled service must not leave the mic looking busy for the whole recording window.
        handler.removeCallbacks(timeout);
        handler.postDelayed(timeout, 8_000);
        try {
            recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(activity);
            if (Build.VERSION.SDK_INT >= 33) checkLanguage(id);
            else listen(id);
        } catch (SecurityException denied) {
            finish(id, "", "permission");
        } catch (RuntimeException unavailable) {
            finish(id, "", "unavailable");
        }
    }

    private Intent intent(String lang) {
        return new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang)
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true);
    }

    /** The language as this phone names it: the exact one, else another country's of the same language, else null. */
    static String match(String lang, List<String> offered) {
        String same = null;
        for (String tag : offered) {
            String plain = tag.replace('_', '-');
            if (plain.equalsIgnoreCase(lang)) return tag;
            if (same == null && plain.split("-")[0].equalsIgnoreCase(lang.split("-")[0])) same = tag;
        }
        return same;
    }

    /** Android 13+: ask whether the language is on the phone before listening, so a missing one is offered as a
     *  download instead of failing. A recognizer that cannot answer is simply tried. */
    @android.annotation.TargetApi(33)
    private void checkLanguage(String id) {
        final Runnable tryAnyway = () -> { if (id.equals(request) && !started) listen(id); };
        handler.postDelayed(tryAnyway, 2_000);
        recognizer.checkRecognitionSupport(intent(language), activity.getMainExecutor(), new RecognitionSupportCallback() {
            @Override public void onSupportResult(RecognitionSupport support) {
                handler.removeCallbacks(tryAnyway);
                if (!id.equals(request) || started) return;
                String installed = match(language, support.getInstalledOnDeviceLanguages());
                if (installed != null) {
                    language = installed;
                    listen(id);
                } else if (match(language, support.getPendingOnDeviceLanguages()) != null) {
                    finish(id, "", "downloading");
                } else if (match(language, support.getSupportedOnDeviceLanguages()) != null) {
                    finish(id, "", "download");
                } else if (support.getInstalledOnDeviceLanguages().isEmpty()
                        && support.getSupportedOnDeviceLanguages().isEmpty()) {
                    listen(id);  // it names no language at all: let the recognizer say
                } else {
                    finish(id, "", "language");
                }
            }
            @Override public void onError(int code) {
                handler.removeCallbacks(tryAnyway);
                tryAnyway.run();
            }
        });
    }

    /** Android 13+, on the person's tap: Android fetches the language itself; Lightning sends and receives nothing. */
    void download(String id, String lang) {
        if (id == null || !id.matches("[a-zA-Z0-9-]{1,64}")) return;
        if (Build.VERSION.SDK_INT < 33 || !available()) { activity.voiceState(id, "download-failed"); return; }
        final String wanted = wanted(lang);
        try {
            final SpeechRecognizer fetcher = SpeechRecognizer.createOnDeviceSpeechRecognizer(activity);
            if (Build.VERSION.SDK_INT < 34) {
                fetcher.triggerModelDownload(intent(wanted));
                activity.voiceState(id, "download-started");
                handler.postDelayed(() -> release(fetcher), 10_000);  // it needs a moment to hand the request over
                return;
            }
            fetcher.triggerModelDownload(intent(wanted), activity.getMainExecutor(), new ModelDownloadListener() {
                @Override public void onProgress(int percent) {}
                @Override public void onSuccess() { done("download-ready"); }
                @Override public void onScheduled() { done("download-started"); }
                @Override public void onError(int error) { done("download-failed"); }
                private void done(String state) {
                    activity.voiceState(id, state);
                    release(fetcher);
                }
            });
            activity.voiceState(id, "download-started");
        } catch (RuntimeException refused) {
            activity.voiceState(id, "download-failed");
        }
    }

    private void listen(String id) {
        if (!id.equals(request) || recognizer == null) return;
        started = true;
        try {
            recognizer.setRecognitionListener(new RecognitionListener() {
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
                public void onEndOfSpeech() { beginProcessing(id); }
                public void onPartialResults(Bundle b) {
                    String words = best(b);
                    if (id.equals(request) && !words.isEmpty()) heard = words;
                }
                public void onEvent(int type, Bundle b) {}
                public void onError(int code) {
                    if (!id.equals(request)) return;
                    if (!heard.isEmpty() && code != SpeechRecognizer.ERROR_AUDIO) { finish(id, heard, ""); return; }
                    if (!listening && !retried && notReady(code)) { again(id); return; }
                    finish(id, "", reason(code));
                }
                public void onResults(Bundle b) {
                    if (!id.equals(request)) return;
                    String words = best(b).isEmpty() ? heard : best(b);
                    finish(id, words, words.isEmpty() ? "silence" : "");
                }
            });
            recognizer.startListening(intent(language));
        } catch (SecurityException denied) {
            finish(id, "", "permission");
        } catch (RuntimeException unavailable) {
            finish(id, "", "unavailable");
        }
    }

    private static String best(Bundle b) {
        ArrayList<String> words = b == null ? null : b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        String first = words == null || words.isEmpty() ? null : words.get(0);
        return first == null ? "" : first.trim();
    }

    private static boolean notReady(int code) {
        return code == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || code == SpeechRecognizer.ERROR_CLIENT
                || code == SpeechRecognizer.ERROR_SERVER_DISCONNECTED;
    }

    static String reason(int code) {
        switch (code) {
            case SpeechRecognizer.ERROR_AUDIO: return "audio";
            case SpeechRecognizer.ERROR_RECOGNIZER_BUSY:
            case SpeechRecognizer.ERROR_TOO_MANY_REQUESTS: return "busy";
            case SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE: return Build.VERSION.SDK_INT >= 33 ? "download" : "language";
            case SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED: return "language";
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS: return "permission";
            case SpeechRecognizer.ERROR_NO_MATCH:
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT: return "silence";
            default: return "service";
        }
    }

    /** The speech service was still closing the last recording: a new recognizer, once, after a moment. */
    @android.annotation.TargetApi(31)
    private void again(String id) {
        retried = true;
        release(recognizer);
        recognizer = null;
        handler.postDelayed(() -> {
            if (!id.equals(request)) return;
            try {
                recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(activity);
                listen(id);
            } catch (RuntimeException unavailable) {
                finish(id, "", "unavailable");
            }
        }, 400);
    }

    private static void release(SpeechRecognizer used) {
        try {
            used.destroy();
        } catch (RuntimeException gone) {
            // r64, 11AH: some phones' recognizer service is already gone ("Service not registered")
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
        if (recognizer != null) release(recognizer);
        recognizer = null;
        activity.voiceResult(id, text, reason);
    }
}

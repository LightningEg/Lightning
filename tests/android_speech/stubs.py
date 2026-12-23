"""The few Android classes ExpenseSpeech.java touches, small enough to run on a plain JVM (tests/test_android_speech.py).
The clock only moves when the scenario says so; the recognizer does what the scenario scripts."""
FILES = {
"android/Manifest.java": "package android; public class Manifest { public static class permission { public static final String RECORD_AUDIO = \"mic\"; } }",
"android/annotation/TargetApi.java": "package android.annotation; public @interface TargetApi { int value(); }",
"android/content/pm/PackageManager.java": "package android.content.pm; public class PackageManager { public static final int PERMISSION_GRANTED = 0; }",
"android/content/Context.java": "package android.content; public class Context {}",
"android/content/Intent.java": """package android.content; public class Intent { public java.util.Map<String,Object> extras = new java.util.HashMap<>();
  public Intent(String a) {} public Intent putExtra(String k, String v) { extras.put(k, v); return this; }
  public Intent putExtra(String k, boolean v) { extras.put(k, v); return this; }
  public Intent putExtra(String k, int v) { extras.put(k, v); return this; }
  public Intent putStringArrayListExtra(String k, java.util.ArrayList<String> v) { extras.put(k, v); return this; } }""",
"android/os/SystemClock.java": "package android.os; public class SystemClock { public static long uptimeMillis() { return Handler.now; } }",
"android/os/Build.java": "package android.os; public class Build { public static class VERSION { public static int SDK_INT = 34; } }",
"android/os/Looper.java": "package android.os; public class Looper { public static Looper getMainLooper() { return null; } }",
"android/os/Bundle.java": """package android.os; public class Bundle { java.util.ArrayList<String> words; public Bundle(String... w) {
  words = new java.util.ArrayList<>(java.util.Arrays.asList(w)); }
  public java.util.ArrayList<String> getStringArrayList(String k) { return words; } }""",
"android/os/Handler.java": """package android.os; import java.util.*; public class Handler { static long now; static List<Object[]> queue = new ArrayList<>();
  public Handler(Looper l) {} public boolean postDelayed(Runnable r, long ms) { queue.add(new Object[]{now + ms, r}); return true; }
  public void removeCallbacks(Runnable r) { queue.removeIf(q -> q[1] == r); }
  public static void pass(long ms) { long end = now + ms; while (true) { Object[] next = null;
    for (Object[] q : queue) if ((long) q[0] <= end && (next == null || (long) q[0] < (long) next[0])) next = q;
    if (next == null) break; queue.remove(next); now = (long) next[0]; ((Runnable) next[1]).run(); } now = end; } }""",
"android/webkit/WebView.java": "package android.webkit; public class WebView { public void evaluateJavascript(String s, Object o) {} }",
"org/json/JSONObject.java": "package org.json; public class JSONObject { public static String quote(String s) { return s; } }",
"android/speech/RecognizerIntent.java": """package android.speech; public class RecognizerIntent { public static final String ACTION_RECOGNIZE_SPEECH = "a",
  EXTRA_LANGUAGE_MODEL = "model", LANGUAGE_MODEL_FREE_FORM = "free", EXTRA_LANGUAGE = "lang", EXTRA_PARTIAL_RESULTS = "partial",
  EXTRA_PREFER_OFFLINE = "offline", EXTRA_MAX_RESULTS = "max", EXTRA_BIASING_STRINGS = "names",
  EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS = "pause", EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS = "maybe"; }""",
"android/speech/RecognitionListener.java": """package android.speech; import android.os.Bundle; public interface RecognitionListener { void onReadyForSpeech(Bundle b);
  void onBeginningOfSpeech(); void onRmsChanged(float f); void onBufferReceived(byte[] b); void onEndOfSpeech(); void onPartialResults(Bundle b);
  void onEvent(int t, Bundle b); void onError(int c); void onResults(Bundle b); }""",
"android/speech/RecognitionSupport.java": """package android.speech; import java.util.*; public class RecognitionSupport { public List<String> installed = List.of(),
  supported = List.of(), pending = List.of(); public List<String> getInstalledOnDeviceLanguages() { return installed; }
  public List<String> getSupportedOnDeviceLanguages() { return supported; } public List<String> getPendingOnDeviceLanguages() { return pending; } }""",
"android/speech/RecognitionSupportCallback.java": "package android.speech; public interface RecognitionSupportCallback { void onSupportResult(RecognitionSupport s); void onError(int e); }",
"android/speech/ModelDownloadListener.java": "package android.speech; public interface ModelDownloadListener { void onProgress(int p); void onSuccess(); void onScheduled(); void onError(int e); }",
"android/speech/SpeechRecognizer.java": """package android.speech; import android.content.*; import java.util.*; import java.util.concurrent.Executor;
public class SpeechRecognizer { public static final int ERROR_AUDIO = 3, ERROR_CLIENT = 5, ERROR_SPEECH_TIMEOUT = 6, ERROR_NO_MATCH = 7,
  ERROR_RECOGNIZER_BUSY = 8, ERROR_INSUFFICIENT_PERMISSIONS = 9, ERROR_TOO_MANY_REQUESTS = 10, ERROR_SERVER_DISCONNECTED = 11,
  ERROR_LANGUAGE_NOT_SUPPORTED = 12, ERROR_LANGUAGE_UNAVAILABLE = 13; public static final String RESULTS_RECOGNITION = "r";
  public static RecognitionSupport support = new RecognitionSupport(); public static boolean answers = true; public static int made, open;
  public static SpeechRecognizer last; public RecognitionListener listener; public Intent asked, fetched; public boolean stopped; public static int starts;
  public ModelDownloadListener fetching; boolean gone;
  public static boolean isOnDeviceRecognitionAvailable(Context c) { return true; }
  public static SpeechRecognizer createOnDeviceSpeechRecognizer(Context c) { made++; open++; return last = new SpeechRecognizer(); }
  public void setRecognitionListener(RecognitionListener l) { listener = l; } public void startListening(Intent i) { asked = i; starts++; }
  public void stopListening() { stopped = true; } public void destroy() { if (!gone) open--; gone = true; }
  public void checkRecognitionSupport(Intent i, Executor e, RecognitionSupportCallback c) { if (answers) c.onSupportResult(support); }
  public void triggerModelDownload(Intent i) { fetched = i; }
  public void triggerModelDownload(Intent i, Executor e, ModelDownloadListener l) { fetched = i; fetching = l; } }""",
"org/lightning/app/MainActivity.java": """package org.lightning.app; import java.util.*; public class MainActivity extends android.content.Context { List<String> said = new ArrayList<>();
  int permission = 0; void voiceState(String id, String s) { said.add(s); } void voiceResult(String id, String t, String r) { said.add("=" + t + "|" + r); }
  void voiceHeard(String id, String w, boolean done) { if (heard) said.add((done ? "~" : "-") + w.replace(' ', '_')); } boolean heard;
  void voiceLevel(String id, float level) { said.add("level" + Math.round(level)); }
  int checkSelfPermission(String p) { return permission; } void requestPermissions(String[] p, int c) { said.add("asks"); }
  java.util.concurrent.Executor getMainExecutor() { return Runnable::run; } }""",
"org/lightning/app/Scenarios.java": """package org.lightning.app; import android.os.*; import android.speech.*; import java.util.*;
public class Scenarios {
  static MainActivity a; static ExpenseSpeech s;
  static void fresh(String... installed) { a = new MainActivity(); s = new ExpenseSpeech(a); SpeechRecognizer.support = new RecognitionSupport();
    SpeechRecognizer.support.installed = List.of(installed); SpeechRecognizer.support.supported = List.of("en-US", "ar-EG"); SpeechRecognizer.answers = true;
    SpeechRecognizer.open = SpeechRecognizer.made = SpeechRecognizer.starts = 0; Build.VERSION.SDK_INT = 34; }
  static SpeechRecognizer r() { return SpeechRecognizer.last; }
  static void print(String name) { System.out.println(name + ": " + String.join(" ", a.said) + " open=" + SpeechRecognizer.open); }
  public static void main(String[] x) {
    fresh("ar-EG"); s.start("1", "ar-EG", ""); r().listener.onReadyForSpeech(null); r().listener.onPartialResults(new Bundle("150"));
      s.finishListening("1"); r().listener.onResults(new Bundle("150 بنزين")); print("spoken");
    fresh("ar-EG"); s.start("1", "ar-EG", ""); r().listener.onReadyForSpeech(null); r().listener.onPartialResults(new Bundle("150 fuel"));
      r().listener.onEndOfSpeech(); r().listener.onResults(new Bundle("")); Handler.pass(5000); print("empty-final");
    fresh("ar-EG"); s.start("1", "ar-EG", ""); r().listener.onReadyForSpeech(null); r().listener.onPartialResults(new Bundle("150 fuel"));
      r().listener.onEndOfSpeech(); Handler.pass(9000); print("stalled-final");
    fresh("ar-EG"); s.start("1", "ar-EG", ""); r().listener.onReadyForSpeech(null); r().listener.onError(7); print("silence");
    fresh("en-US"); s.start("1", "ar-EG", ""); print("not-downloaded");
    fresh("en-US"); SpeechRecognizer.support.pending = List.of("ar-EG"); s.start("1", "ar-EG", ""); print("downloading");
    fresh("en-US"); SpeechRecognizer.support.supported = List.of("en-US"); s.start("1", "ar-EG", ""); print("unsupported");
    fresh("ar-SA"); s.start("1", "ar-EG", ""); a.said.add((String) r().asked.extras.get("lang")); s.cancel("1"); print("other-arabic");
    fresh("ar-EG"); SpeechRecognizer.answers = false; s.start("1", "ar-EG", ""); Handler.pass(2100); r().listener.onReadyForSpeech(null); s.cancel("1"); print("no-answer");
    fresh("ar-EG"); s.start("1", "ar-EG", ""); r().listener.onError(8); Handler.pass(500); r().listener.onReadyForSpeech(null);
      r().listener.onResults(new Bundle("70 taxi")); s.finishListening("1"); print("busy-once made=" + SpeechRecognizer.made);
    fresh("ar-EG"); s.start("1", "ar-EG", ""); r().listener.onError(8); Handler.pass(500); r().listener.onError(8); print("busy-twice");
    fresh("ar-EG"); s.start("1", "ar-EG", ""); Handler.pass(9000); print("dead-service");
    fresh("ar-EG"); a.permission = -1; s.start("1", "ar-EG", ""); s.permission(false); print("refused");
    fresh("ar-EG"); a.permission = -1; s.start("1", "ar-EG", ""); s.permission(true); r().listener.onReadyForSpeech(null); s.cancel("1"); print("allowed");
    fresh("en-US"); s.download("2", "ar-EG"); a.said.add((String) r().fetched.extras.get("lang")); r().fetching.onSuccess(); print("fetched");
    fresh("en-US"); s.download("2", "ar-EG"); r().fetching.onError(1); print("fetch-failed");
    fresh("en-US"); Build.VERSION.SDK_INT = 33; s.download("2", "ar-EG"); Handler.pass(11000); print("fetch-13");
    fresh("en-US"); Build.VERSION.SDK_INT = 31; s.start("1", "ar-EG", ""); r().listener.onError(13); print("android-12");
    // The phone ends at a pause; the person goes on. Both parts arrive as one sentence, and the mic never looks off.
    fresh("en-US"); a.heard = true; s.start("1", "en-US", ""); r().listener.onReadyForSpeech(null); r().listener.onBeginningOfSpeech();
      r().listener.onPartialResults(new Bundle("150")); r().listener.onEndOfSpeech(); r().listener.onResults(new Bundle("150 fuel"));
      Handler.pass(300); r().listener.onReadyForSpeech(null); Handler.pass(1900); r().listener.onBeginningOfSpeech(); Handler.pass(3000);
      r().listener.onPartialResults(new Bundle("2 days ago")); r().listener.onEndOfSpeech(); r().listener.onResults(new Bundle("2 days ago"));
      r().listener.onReadyForSpeech(null); Handler.pass(2100); print("two-parts starts=" + SpeechRecognizer.starts);
    // The second part ends without a word, or the service gives up on it: what was said still counts, once.
    fresh("en-US"); s.start("1", "en-US", ""); r().listener.onReadyForSpeech(null); r().listener.onResults(new Bundle("150 fuel"));
      r().listener.onReadyForSpeech(null); r().listener.onError(7); print("nothing-more");
    fresh("en-US"); s.start("1", "en-US", ""); r().listener.onReadyForSpeech(null); r().listener.onResults(new Bundle("150 fuel"));
      r().listener.onError(8); Handler.pass(500); r().listener.onReadyForSpeech(null); r().listener.onPartialResults(new Bundle("yesterday"));
      s.finishListening("1"); r().listener.onResults(new Bundle("yesterday")); print("busy-between");
    fresh("en-US"); s.start("1", "en-US", ""); r().listener.onReadyForSpeech(null); r().listener.onResults(new Bundle("150 fuel"));
      s.finishListening("1"); Handler.pass(60000); print("stop-between");
    fresh("en-US"); s.start("1", "en-US", ""); r().listener.onReadyForSpeech(null); r().listener.onResults(new Bundle("150 fuel"));
      Handler.pass(60000); print("never-ready-again");
    // Names the person uses are offered to the recognizer; its less likely reading wins only with the same figures.
    fresh("en-US"); s.start("1", "en-US", "Talabat|Fuel"); a.said.add(r().asked.extras.get("names").toString()); r().listener.onReadyForSpeech(null);
      r().listener.onResults(new Bundle("150 the lab at", "115 Talabat", "150 talabat")); s.finishListening("1"); print("names");
    fresh("en-US"); s.start("1", "en-US", ""); r().listener.onRmsChanged(4f); r().listener.onReadyForSpeech(null); Handler.pass(100);
      r().listener.onRmsChanged(5f); r().listener.onRmsChanged(6f); s.cancel("1"); r().listener.onRmsChanged(7f); print("level");
  }
}""",
}

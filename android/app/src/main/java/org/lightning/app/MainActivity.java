package org.lightning.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.content.res.ColorStateList;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import com.chaquo.python.Python;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.util.concurrent.atomic.AtomicBoolean;

/** Lightning on the phone: the shared pages in a WebView locked to this phone's own server (task 04c rules). */
public final class MainActivity extends Activity {
    static volatile Uri reminderOrigin;
    static volatile String reminderCookie;
    static volatile boolean reminderEnabled;
    static volatile Activity current;  // the open window, for bridges that show system sheets (Play Billing, NF-11B3)
    static volatile boolean inFront;  // a window is on screen: the data-sync service is not needed (BT-11AE)
    private boolean forgetHistory;  // r64, 11AH: Home was opened in place of a form's page; clear Back once it shows
    private static final AtomicBoolean journalSyncRunning = new AtomicBoolean();
    private WebView web;
    private final ExpenseSpeech speech = new ExpenseSpeech(this);
    private FrameLayout root;
    private SystemBars systemBars;
    private StartScene opening;  // the loading screen, until the first page is drawn
    private View trouble;  // our own "starting again" screen, in place of Android's "Web page not available"
    private boolean failedNow;  // the page about to finish is the one that failed
    private Uri origin;
    private volatile boolean serverReady;
    private boolean openSms;  // a message was shared in before the pages were ready
    private String pendingReminderHref;
    private ValueCallback<Uri[]> pendingFiles;  // a file field waiting for the system's file picker (2F)
    private static final int REQUEST_FILES = 5;  // 4 is BackupFolderBridge.REQUEST_FOLDER: each result to its own caller
    private int rebuilds;  // pages rebuilt after Android stopped their renderer, in the minute from rebuildsSince
    private long rebuildsSince;
    private final Handler reminderHandler = new Handler(Looper.getMainLooper());
    private final Handler backHandler = new Handler(Looper.getMainLooper());
    private boolean askingBack;  // Back was pressed and the page has not answered yet (goBack)
    private int backTurn;
    private final Handler journalSyncHandler = new Handler(Looper.getMainLooper());
    private final Runnable foregroundJournalSync = new Runnable() {
        @Override public void run() {
            if (serverReady) requestJournalSync();
            journalSyncHandler.postDelayed(this, 15 * 60 * 1000L);
        }
    };
    private final Runnable reminderPoll = new Runnable() {
        @Override public void run() {
            checkReminders();
            reminderHandler.postDelayed(this, 60_000);
        }
    };

    static void fitSystemBars(View view) {
        fitSystemBars(view, null);
    }

    /** Pads the view clear of the bars; with strips, tells them the bars' heights so they paint exactly there (BV-11Q). */
    static void fitSystemBars(View view, SystemBars strips) {
        if (Build.VERSION.SDK_INT >= 30) {
            view.setOnApplyWindowInsetsListener((v, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                        | WindowInsets.Type.displayCutout());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                if (strips != null) strips.insets(bars.top, bars.bottom);
                return WindowInsets.CONSUMED;
            });
        } else {
            view.setFitsSystemWindows(true);
        }
    }

    /** The bars follow the page's colours (BV-11Q): read now, and again once theme-runtime.js has re-tinted the tag. */
    private void readBarColours(WebView view) {
        if (systemBars == null) return;
        view.evaluateJavascript(SystemBars.READ, systemBars::fromPage);
        readBarColoursSoon();
    }

    private final Runnable barColours = () -> {
        if (web == null || systemBars == null || web.getUrl() == null || !ours(Uri.parse(web.getUrl()))) return;
        web.evaluateJavascript(SystemBars.READ, systemBars::fromPage);
    };

    /** A sheet, a tab or a theme changes the screen's foot without loading a page: read once it has settled. */
    private void readBarColoursSoon() {
        if (web == null) return;
        web.removeCallbacks(barColours);
        web.postDelayed(barColours, 300);
    }

    @Override
    public boolean dispatchTouchEvent(android.view.MotionEvent event) {
        if (event.getActionMasked() == android.view.MotionEvent.ACTION_UP) readBarColoursSoon();
        return super.dispatchTouchEvent(event);
    }

    private boolean ours(Uri uri) {
        return origin != null && "http".equals(uri.getScheme()) && origin.getHost().equals(uri.getHost())
                && origin.getPort() == uri.getPort();
    }

    /** A web page the app may hand to the phone's browser: https only, no user name in it. The WebView itself still
     *  loads nothing but this phone's server. The store links (lightningeg.com/marketplace.html and
     *  /ar/marketplace.html, lightning/ui/entitlements.py MARKETPLACE_PATHS) are the ones the app writes itself. */
    private boolean outsideLink(Uri uri) {
        return "https".equals(uri.getScheme()) && uri.getHost() != null && uri.getUserInfo() == null;
    }

    void voiceState(String id, String state) {
        if (web == null || web.getUrl() == null || !ours(Uri.parse(web.getUrl()))) return;
        web.evaluateJavascript("window.lightningVoiceState?.(" + org.json.JSONObject.quote(id)
                + "," + org.json.JSONObject.quote(state) + ")", null);
    }

    /** The words so far; done says the person paused after them. */
    void voiceHeard(String id, String words, boolean done) {
        if (web == null || web.getUrl() == null || !ours(Uri.parse(web.getUrl()))) return;
        web.evaluateJavascript("window.lightningVoiceHeard?.(" + org.json.JSONObject.quote(id)
                + "," + org.json.JSONObject.quote(words) + "," + done + ")", null);
    }

    void voiceLevel(String id, float level) {
        if (web == null || web.getUrl() == null || !ours(Uri.parse(web.getUrl())) || Float.isNaN(level)) return;
        web.evaluateJavascript("window.lightningVoiceLevel?.(" + org.json.JSONObject.quote(id)
                + "," + Math.round(level) + ")", null);
    }

    void voiceResult(String id, String text, String reason) {
        if (web == null || web.getUrl() == null || !ours(Uri.parse(web.getUrl()))) return;
        ExpenseSpeech.deliver(web, id, text, reason);
    }

    private void openOutside(Uri target) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, target).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (android.content.ActivityNotFoundException ignored) {
            android.widget.Toast.makeText(this, "No browser found to open this link.", android.widget.Toast.LENGTH_LONG).show();
        }
    }

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
                && getIntent().getBooleanExtra("pairing_probe", false)) {
            // By name: ProbeActivity exists only in debug builds (src/debug, NF-11B1).
            startActivity(new Intent().setClassName(this, "org.lightning.app.ProbeActivity")
                    .putExtra("pairing_probe", true));
            finish();
            return;
        }
        try {
            JournalSyncScheduler.schedule(this);
        } catch (RuntimeException e) {  // r64, 11AH: the window opens without it rather than not at all
            Log.w("Lightning", "Could not set up the periodic journal job", e);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            // Predictive Back (enableOnBackInvokedCallback in the manifest): onBackPressed is not called on API 33+.
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        SmsBridge.activity = this;
        RecentsBridge.activity = this;
        try {
            RecentsBridge.apply(this);  // Hide in recent apps, on by default (NF-11B6)
        } catch (RuntimeException e) {  // r64, 11AH: the window opens without it rather than not at all
            Log.w("Lightning", "Could not set up Hide in recent apps", e);
        }
        current = this;
        BiometricBridge.activity = this;
        FileBridge.activity = this;
        BackupFolderBridge.activity = this;
        GoogleBackupBridge.app = getApplicationContext();
        takeShare(getIntent());
        queueReminder(getIntent());
        addShortcuts();
        try {
            WebView.setWebContentsDebuggingEnabled(false);
        } catch (RuntimeException missing) {
            // no WebView right now (updating or turned off): show() says so instead of closing the app
        }
        FrameLayout frame = new FrameLayout(this);
        systemBars = new SystemBars(this);
        fitSystemBars(frame, systemBars);
        frame.setBackground(systemBars.background());  // the app's own background, so the start looks like the app
        opening = new StartScene(this);  // the loading screen: the boat sails in while Python starts
        frame.addView(opening, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(frame);
        // The bars wear the scene's sky and water (BV-11Q), once the window has its view: before setContentView, Android
        // 16 closed the app here at every start (BT-11AE, r63: the crash Play rejected 1344 for).
        systemBars.apply(opening.topColour(), opening.bottomColour());
        CrashLog.offer(this);  // BT-11AE: if the app closed by itself last time, offer to send where it stopped
        // Notifications are asked for when the person first turns a reminder on (askForNotifications), not here.
        String files = getFilesDir().getAbsolutePath();
        start(frame, opening, files);
    }

    /** Python on its own thread, over the start screen; if it cannot start, StartProblem's page and its "Try again". */
    private void start(FrameLayout frame, StartScene splash, String files) {
        new Thread(() -> {
            try {
                String url = Python.getInstance().getModule("lightning_android").callAttr("start", files).toString();
                runOnUiThread(() -> show(frame, url));
            } catch (Throwable error) {
                Log.e("Lightning", "Python could not start", error);
                String details = CrashLog.details(Thread.currentThread(), error, "Lightning could not start");
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) return;
                    frame.removeView(splash);
                    systemBars.apply(SystemBars.START, SystemBars.START);
                    View[] problem = new View[1];
                    problem[0] = StartProblem.view(this, details, () -> {
                        frame.removeView(problem[0]);
                        frame.addView(splash);
                        systemBars.apply(splash.topColour(), splash.bottomColour());
                        start(frame, splash, files);
                    });
                    frame.addView(problem[0], new FrameLayout.LayoutParams(
                            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
                });
            }
        }, "lightning-start").start();
    }

    private void show(FrameLayout frame, String url) {
        if (isFinishing() || isDestroyed()) return;  // the window closed while Python started: the next one shows
        serverReady = true;
        Uri launch = Uri.parse(url);
        origin = launch.buildUpon().encodedPath("/").clearQuery().fragment(null).build();
        reminderOrigin = origin;
        try {
            web = new WebView(this);
            CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        } catch (RuntimeException missing) {
            // BT-11AE: Android System WebView is updating, turned off or missing; say so rather than close the app
            web = null;
            noWebView(frame);
            return;
        }
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setSupportMultipleWindows(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setGeolocationEnabled(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                try {
                    return route(view, request);
                } catch (RuntimeException e) {
                    caught("shouldOverrideUrlLoading", e);
                    return true;  // nothing opened
                }
            }

            private boolean voiceCommand(Uri uri) {
                return ours(uri) && uri.getPath() != null && uri.getPath().startsWith("/_voice/");
            }

            private boolean route(WebView view, WebResourceRequest request) {
                Uri target = request.getUrl();
                if (voiceCommand(target)) {
                    if (view == web && request.isForMainFrame() && view.getUrl() != null
                            && ours(Uri.parse(view.getUrl()))) {
                        String id = target.getQueryParameter("id");
                        // Closing the sheet can stop its own request. Starting always requires a fresh tap.
                        if ("/_voice/cancel".equals(target.getPath())) speech.cancel(id);
                        else if ("/_voice/finish".equals(target.getPath())) speech.finishListening(id);
                        else if ("/_voice/download".equals(target.getPath()) && request.hasGesture()) {
                            speech.download(id, target.getQueryParameter("lang"));
                        } else if ("/_voice/record".equals(target.getPath())) {
                            if (request.hasGesture()) speech.start(id, target.getQueryParameter("lang"),
                                    target.getQueryParameter("names"));
                            else voiceResult(id, "", "tap");
                        }
                    }
                    return true;
                }
                if (ours(target)) return false;
                if (outsideLink(target)) openOutside(target);  // a web page: the phone's browser, never this window
                return true;  // a file, an app link or anything else: never opened
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                // If WebView skipped navigation handling, keep the form and let its acknowledgement timer expire.
                if (voiceCommand(request.getUrl())) {
                    return new WebResourceResponse("text/plain", "utf-8", 204, "No Content", null, null);
                }
                if (ours(request.getUrl())) return null;
                return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", null,
                        new ByteArrayInputStream(new byte[0]));
            }

            /** The page is drawn: the loading screen over it goes, whatever page it is. */
            @Override
            public void onPageCommitVisible(WebView view, String visibleUrl) {
                letOpeningGo();
            }

            /** Back closes a sheet or returns to a page without a tap or a load. */
            @Override
            public void doUpdateVisitedHistory(WebView view, String visitedUrl, boolean isReload) {
                readBarColoursSoon();
            }

            @Override
            public void onPageFinished(WebView view, String finishedUrl) {
                try {
                    finished(view, finishedUrl);
                } catch (RuntimeException e) {
                    caught("onPageFinished", e);
                }
            }

            private void finished(WebView view, String finishedUrl) {
                if (forgetHistory && !failedNow && ours(Uri.parse(finishedUrl))) {  // Home, or where it led
                    forgetHistory = false;
                    view.clearHistory();  // Home after a form's page: Back now leaves, as from Home (C03.4)
                }
                if (ours(Uri.parse(finishedUrl))) {
                    checkReminders();
                    letOpeningGo();
                    StartScene.remember(MainActivity.this, inArabic());
                    readBarColours(view);
                    if (speech.available()) view.evaluateJavascript(
                            "window.lightningVoiceAvailable=true;window.dispatchEvent(new Event('voiceavailable'))", null);
                }
                if (failedNow) failedNow = false;  // the failed load finishing: our screen stays
                else if (ours(Uri.parse(finishedUrl))) hideTrouble();  // a page loaded: back to the app
            }

            /** BT-11AE: Android may stop the page's renderer (low memory, or a renderer crash). Unhandled, that closes
             *  the whole app; handled, the page opens again where it was. */
            @Override
            @android.annotation.TargetApi(26)  // Android calls it from 8.0, where RenderProcessGoneDetail exists
            public boolean onRenderProcessGone(WebView view, android.webkit.RenderProcessGoneDetail detail) {
                Log.w("Lightning", "The page's renderer stopped (" + (detail.didCrash() ? "crashed" : "closed by Android")
                        + "): opening the page again");
                try {
                    rebuild(view);
                } catch (RuntimeException e) {
                    caught("onRenderProcessGone", e);
                }
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                try {
                    if (!request.isForMainFrame() || !ours(request.getUrl())) return;
                    failedNow = true;
                    view.stopLoading();
                    if (formAnswer(error)) {
                        // r64, 11AH: Back reached a page that answered a form (a new profile's recovery key, a wrong
                        // password); Android keeps no copy of it and will not send the form again. The server is
                        // fine, so the "starting again" screen would wait for ever: Home instead.
                        forgetHistory = true;  // else Back from Home would land on that page again
                        home();
                        return;
                    }
                    showTrouble();
                    checkServer("page did not load");
                } catch (RuntimeException e) {
                    caught("onReceivedError", e);
                }
            }
        });
        root = frame;
        web.setWebChromeClient(new WebChromeClient() {
            /** A file field (CSV statement, market.zip, a profile backup): the system's picker, never a path (2F). */
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (pendingFiles != null) pendingFiles.onReceiveValue(null);
                pendingFiles = callback;
                try {
                    startActivityForResult(params.createIntent(), REQUEST_FILES);
                } catch (RuntimeException none) {  // no picker on this phone, or it refused: the field stays empty
                    pendingFiles = null;
                    callback.onReceiveValue(null);
                    return false;
                }
                return true;
            }
        });
        for (int i = frame.getChildCount() - 1; i >= 0; i--) {
            if (frame.getChildAt(i) != opening) frame.removeViewAt(i);
        }
        frame.addView(web, 0);  // under the loading screen, which goes once the page is drawn (onPageCommitVisible)
        web.loadUrl(url);
        requestJournalSync();
        if (pendingReminderHref != null) {
            String href = pendingReminderHref;
            pendingReminderHref = null;
            web.postDelayed(() -> openReminder(href), 1000);
        }
        if (openSms) {
            openSms = false;
            web.postDelayed(() -> web.loadUrl(origin.buildUpon().path("/sms").build().toString()), 1500);
        }
    }

    private void letOpeningGo() {
        if (opening != null) opening.letGo();
        opening = null;
    }

    /** SafetyNet: after an error on the screen's thread, the open window goes back to Home (BT-11AE). */
    /** Chrome's own code calls the WebView callbacks, so an error there would end the app where the safety net cannot
     *  catch it (r64, 11AH): it is recorded like one the net caught, and the page goes Home. */
    private void caught(String where, RuntimeException error) {
        Log.e("Lightning", "Recovered in " + where, error);
        CrashLog.record(this, Thread.currentThread(), error, "Recovered: " + where);
        if (root != null) root.post(this::home);
    }

    /** A main-frame load Android refused because the page answered a form: net::ERR_CACHE_MISS. */
    static boolean formAnswer(WebResourceError error) {
        CharSequence what = Build.VERSION.SDK_INT >= 23 ? error.getDescription() : null;
        return what != null && what.toString().contains("ERR_CACHE_MISS");
    }

    /** The language the pages are in, from the cookie they keep it in. */
    private boolean inArabic() {
        String cookies = origin == null ? null : CookieManager.getInstance().getCookie(origin.toString());
        return cookies != null && cookies.contains("lightning_ui_locale=ar");
    }

    static void backHome() {
        if (current instanceof MainActivity) ((MainActivity) current).home();
    }

    private void home() {
        if (isFinishing() || isDestroyed() || root == null || origin == null) return;
        hideTrouble();
        if (web != null) web.loadUrl(origin.toString());
        else show(root, origin.toString());
    }

    /** A new WebView in place of one whose renderer stopped, on the page it showed. Three times in a minute at most;
     *  after that, the "starting again" screen, whose Try again builds it once more. */
    private void rebuild(WebView gone) {
        String was = gone.getUrl();
        if (root != null) root.removeView(gone);
        gone.destroy();
        if (web == gone) web = null;
        speech.cancel();
        if (root == null || origin == null || isFinishing() || isDestroyed()) return;
        long now = android.os.SystemClock.elapsedRealtime();
        if (now - rebuildsSince > 60_000) {
            rebuildsSince = now;
            rebuilds = 0;
        }
        hideTrouble();
        if (++rebuilds > 3) {
            showTrouble();
            return;
        }
        show(root, was != null && ours(Uri.parse(was)) ? was : origin.toString());
    }

    /** No WebView on this phone right now: one plain line, in place of the app closing (BT-11AE). */
    private void noWebView(FrameLayout frame) {
        boolean arabic = "ar".equals(getResources().getConfiguration().getLocales().get(0).getLanguage());
        TextView line = new TextView(this);
        line.setPadding(48, 48, 48, 48);
        line.setTextColor(0xFF0D2233);  // Ink
        line.setTextSize(16);
        line.setGravity(android.view.Gravity.CENTER);
        line.setText(arabic
                ? "لايتنينج محتاج «Android System WebView» عشان يفتح، وهو بيتحدّث أو مقفول دلوقتي. حدّثه أو شغّله من Google Play، وبعدين افتح لايتنينج تاني."
                : "Lightning needs Android System WebView to open, and it is updating or turned off right now. Update or turn it on in Google Play, then open Lightning again.");
        frame.removeAllViews();
        opening = null;
        systemBars.apply(SystemBars.START, SystemBars.START);
        frame.addView(line, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
    }

    /** "Share" from the SMS app: the text waits for the Python side, and From SMS opens to read it. */
    private void takeShare(Intent intent) {
        if (intent == null || !Intent.ACTION_SEND.equals(intent.getAction())) return;
        CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if (text == null) return;
        SmsBridge.share(text.toString());
        if (web != null && origin != null) web.loadUrl(origin.buildUpon().path("/sms").build().toString());
        else openSms = true;
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        takeShare(intent);
        String href = intent.getStringExtra("reminder_href");
        if (href != null) openReminder(href);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == ExpenseSpeech.PERMISSION) speech.permission(results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED);
        if (code == SmsBridge.REQUEST_SMS && SmsBridge.activity == this && !isFinishing() && web != null && origin != null) {
            web.loadUrl(origin.buildUpon().path("/sms").build().toString());  // read right away, or say why not
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == REQUEST_FILES) {
            ValueCallback<Uri[]> callback = pendingFiles;
            pendingFiles = null;
            if (callback != null) callback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
        } else if (code == FileBridge.REQUEST_SAVE) {
            FileBridge.finish(this, result == RESULT_OK && data != null ? data.getData() : null, inArabic());
        } else if (code == BackupFolderBridge.REQUEST_FOLDER) {
            // BT-2AI3: remember the chosen folder, then show Settings again: the first copy is written as it loads.
            BackupFolderBridge.chosen(this, result == RESULT_OK && data != null ? data.getData() : null);
            if (web != null) web.reload();
        }
    }

    /** Before API 33 only; from 33 the callback registered in onCreate calls goBack. */
    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        goBack();
    }

    /** Back: the page is asked first (window.lightningBack, phone-nav.js), as only it knows what is open over it and what
     *  is still coming: "stay", it dealt with it; "back", the page before; "leave", out from Home. No answer in a
     *  second (a busy or closed page, or one without the script) takes the step from the address alone, so Back always works. */
    private void goBack() {
        if (web == null || trouble != null || web.getUrl() == null || !ours(Uri.parse(web.getUrl()))) {
            step("");
            return;
        }
        if (askingBack) return;  // the press before is being answered
        askingBack = true;
        final int turn = ++backTurn;
        final Runnable late = () -> answered(turn, "");
        backHandler.postDelayed(late, 1000);
        web.evaluateJavascript("window.lightningBack ? window.lightningBack(" + System.currentTimeMillis() + ") : ''", answer -> {
            backHandler.removeCallbacks(late);
            answered(turn, answer == null ? "" : answer.replace("\"", ""));
        });
    }

    private void answered(int turn, String answer) {
        if (!askingBack || turn != backTurn) return;  // too late: that press has had its step
        askingBack = false;
        step(answer);
    }

    /** The page before, then Home (C03.4: Overview, then leave), then out without closing. */
    private void step(String answer) {
        if (isFinishing() || isDestroyed() || "stay".equals(answer)) return;
        boolean leave = "leave".equals(answer);
        // The page has seen the entry under it; canGoBack() skips one that was added without a touch.
        if ("back".equals(answer) && web != null && web.canGoBackOrForward(-1)) web.goBackOrForward(-1);
        else if (!leave && web != null && web.canGoBack()) web.goBack();
        else if (!leave && web != null && origin != null && web.getUrl() != null && ours(Uri.parse(web.getUrl()))
                && !"/".equals(Uri.parse(web.getUrl()).getPath())) web.loadUrl(origin.toString());  // C03.4: Overview, then leave
        else moveTaskToBack(true);  // keep the server and an open lend reachable
    }

    /** The app's own server must take a connection; when it does not ("Web page not available ... CONNECTION_TIMED_OUT",
     *  owner 2026-11-01), the app starts again in a fresh process. Only a refused or timed-out connection counts: a
     *  server busy with a long page still takes connections and is never restarted. A kept profile (StayBridge)
     *  opens by itself after the restart. */
    private void checkServer(String why) {
        Uri current = origin;
        if (current == null) return;
        new Thread(() -> {
            if (!answers(current)) runOnUiThread(() -> restartApp(why));
        }, "lightning-server-check").start();
    }

    /** Lightning's own screen when a page cannot load: the lockup, one calm line, a moving bar and Try again. Drawn
     *  by the app, not the server, so it shows even when the server is down. Arabic when the app is in Arabic. */
    private void showTrouble() {
        if (root == null || trouble != null) return;
        letOpeningGo();
        boolean arabic = inArabic();
        float dp = getResources().getDisplayMetrics().density;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(android.view.Gravity.CENTER);
        box.setBackgroundColor(0xFFF5F8F7);
        box.setPadding((int) (32 * dp), 0, (int) (32 * dp), 0);
        box.setClickable(true);  // nothing behind it takes a tap
        ImageView lockup = new ImageView(this);
        lockup.setImageResource(R.drawable.lightning_lockup);
        lockup.setContentDescription("Lightning");
        box.addView(lockup, new LinearLayout.LayoutParams((int) (226 * dp), (int) (56 * dp)));
        TextView title = new TextView(this);
        title.setText(arabic ? "Lightning بيفتح من جديد" : "Lightning is starting again");
        title.setTextColor(0xFF0D2233);  // Ink
        title.setTextSize(20);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        title.setGravity(android.view.Gravity.CENTER);
        LinearLayout.LayoutParams titleAt = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        titleAt.topMargin = (int) (32 * dp);
        box.addView(title, titleAt);
        TextView line = new TextView(this);
        line.setText(arabic ? "فلوسك وبياناتك في أمان على الموبايل ده. ثواني وهيرجع."
                : "Your money and data are safe on this phone. It will be back in a moment.");
        line.setTextColor(0xFF304A5C);  // Ink 2
        line.setTextSize(15);
        line.setGravity(android.view.Gravity.CENTER);
        LinearLayout.LayoutParams lineAt = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lineAt.topMargin = (int) (8 * dp);
        box.addView(line, lineAt);
        ProgressBar moving = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        moving.setIndeterminate(true);
        moving.setIndeterminateTintList(ColorStateList.valueOf(0xFF0A2442));  // Nile
        moving.setProgressBackgroundTintList(ColorStateList.valueOf(0xFFE6EFEC));  // Track
        LinearLayout.LayoutParams barAt = new LinearLayout.LayoutParams((int) (120 * dp), (int) (4 * dp));
        barAt.topMargin = (int) (28 * dp);
        box.addView(moving, barAt);
        android.widget.Button again = new android.widget.Button(this);
        again.setText(arabic ? "حاول تاني" : "Try again");
        again.setAllCaps(false);
        again.setTextColor(0xFFFFFFFF);
        again.setTextSize(16);
        android.graphics.drawable.GradientDrawable pill = new android.graphics.drawable.GradientDrawable();
        pill.setColor(0xFF0A2442);  // Primary: Nile
        pill.setCornerRadius(24 * dp);
        again.setBackground(pill);
        again.setOnClickListener(tap -> {
            hideTrouble();
            if (web != null && origin != null) web.loadUrl(origin.toString());
            else if (root != null && origin != null) {  // the page was taken down after its renderer stopped
                rebuilds = 0;
                show(root, origin.toString());
            }
        });
        LinearLayout.LayoutParams againAt = new LinearLayout.LayoutParams((int) (200 * dp), (int) (48 * dp));
        againAt.topMargin = (int) (32 * dp);
        box.addView(again, againAt);
        trouble = box;
        root.addView(box, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
    }

    private void hideTrouble() {
        if (root != null && trouble != null) root.removeView(trouble);
        trouble = null;
    }

    private static boolean answers(Uri origin) {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress("127.0.0.1", origin.getPort()), 3000);
            return true;
        } catch (IOException refused) {
            return false;
        }
    }

    private void restartApp(String why) {
        android.content.SharedPreferences prefs = getSharedPreferences("lightning-recovery", MODE_PRIVATE);
        long now = System.currentTimeMillis();
        if (now - prefs.getLong("restarted_at", 0) < 60_000) return;  // once a minute at most: never a loop
        prefs.edit().putLong("restarted_at", now).commit();
        Log.w("Lightning", "The app's server did not answer (" + why + "): starting again");
        Intent again = getPackageManager().getLaunchIntentForPackage(getPackageName());
        if (again == null) return;
        again.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(again);
        finishAffinity();
        Runtime.getRuntime().exit(0);
    }

    @Override
    protected void onStart() {
        super.onStart();
        inFront = true;
        readBarColoursSoon();  // the phone may have turned to night while Lightning was behind
        if (serverReady) checkServer("back in front");
        SyncService.stop(this);  // BT-11AE: a stop the service runs after its own start, never stopService's race
        ReminderJobService.cancel(this);  // the window polls reminders itself while it is open
        if (serverReady) requestJournalSync();
        journalSyncHandler.removeCallbacks(foregroundJournalSync);
        journalSyncHandler.postDelayed(foregroundJournalSync, 15 * 60 * 1000L);
        reminderHandler.removeCallbacks(reminderPoll);
        reminderHandler.postDelayed(reminderPoll, 5_000);
    }

    /** Let an already-unlocked phone catch up when it returns to the foreground. */
    private void requestJournalSync() {
        if (!journalSyncRunning.compareAndSet(false, true)) return;
        String files = getFilesDir().getAbsolutePath();
        new Thread(() -> {
            try {
                String result = Python.getInstance().getModule("lightning_android")
                        .callAttr("sync_journal", files).toString();
                Log.i("LightningJournalSync", "Foreground catch-up: " + result);
            } catch (Throwable error) {
                Log.w("LightningJournalSync", "Foreground catch-up deferred", error);
            } finally {
                journalSyncRunning.set(false);
            }
        }, "lightning-journal-foreground").start();
    }

    @Override
    protected void onStop() {
        askingBack = false;  // a press not answered before the window went away is forgotten
        reminderHandler.removeCallbacks(reminderPoll);
        journalSyncHandler.removeCallbacks(foregroundJournalSync);
        speech.cancel();
        super.onStop();
        inFront = false;
        new Thread(() -> {
            try {
                String cookie = reminderCookie;
                if (reminderEnabled && cookie != null && !cookie.isEmpty()) ReminderJobService.schedule(this);  // IT-11J
                String note = Python.getInstance().getModule("lightning_android").callAttr("background_note").toString();
                // The dataSync service only for moving data: a pairing or a lent ledger (Play's policy, IT-11J).
                if (!note.isEmpty() && !inFront) {  // back in front already: nothing to keep listening for
                    Intent intent = new Intent(this, SyncService.class).putExtra("note", note);
                    if (Build.VERSION.SDK_INT >= 26) startForegroundService(intent);
                    else startService(intent);
                }
            } catch (Throwable ignored) {
                // Without the service the PC hands back the next time Lightning is open here.
            }
        }, "lightning-background").start();
    }

    /** The window's WebView goes with it (a new window makes its own), so no page keeps running unseen. */
    @Override
    protected void onDestroy() {
        if (SmsBridge.activity == this) SmsBridge.activity = null;
        reminderHandler.removeCallbacksAndMessages(null);
        journalSyncHandler.removeCallbacksAndMessages(null);
        if (web != null) {
            if (root != null) root.removeView(web);
            web.destroy();
            web = null;
        }
        speech.cancel();
        super.onDestroy();
    }

    private void checkReminders() {
        if (web == null || origin == null || !ours(Uri.parse(web.getUrl() == null ? "" : web.getUrl()))) return;
        String cookie = CookieManager.getInstance().getCookie(origin.toString());
        reminderCookie = cookie;
        if (cookie == null || cookie.isEmpty()) return;
        Uri currentOrigin = origin;
        new Thread(() -> {
            ReminderNotifications.PollResult result = ReminderNotifications.check(this, currentOrigin, cookie);
            reminderEnabled = result.enabled;
            // NF-3AU4: the daily closed-app job follows the reminder preference the open profile reports.
            if (result.enabled) ClosedReminderJobService.schedule(this);
            else if (result.sessionAvailable) ClosedReminderJobService.cancel(this);
            // r64, 11AG: the notification that says the phone is listening for the PC needs this permission too,
            // so it is asked when a pairing is open or the ledger is lent, while the person is here doing it.
            String listening = "";
            try {
                listening = Python.getInstance().getModule("lightning_android").callAttr("background_note").toString();
            } catch (Throwable ignored) {
                // not known now: the next poll asks again
            }
            if (result.enabled || !listening.isEmpty()) runOnUiThread(this::askForNotifications);
        }, "lightning-reminders").start();
    }

    /** NF-11B6: Android's notification question in context, once: the first time a reminder is on, or a pairing or a
     *  lent ledger needs the listening notification (r64, 11AG). */
    private void askForNotifications() {
        if (Build.VERSION.SDK_INT < 33
                || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        android.content.SharedPreferences prefs = getSharedPreferences("lightning-privacy", MODE_PRIVATE);
        if (prefs.getBoolean("asked_notifications", false)) return;
        prefs.edit().putBoolean("asked_notifications", true).apply();
        requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
    }

    /** Long-press the app icon (phone roadmap M8): Add expense and Bank SMS open straight away, through the same
     *  safe in-app link path as a reminder (reminder_href, checked by safeHrefForActivity). */
    private void addShortcuts() {
        if (Build.VERSION.SDK_INT < 25) return;
        try {
            android.content.pm.ShortcutManager manager = getSystemService(android.content.pm.ShortcutManager.class);
            if (manager == null) return;
            java.util.List<android.content.pm.ShortcutInfo> list = new java.util.ArrayList<>();
            String[][] items = {{"add", "Add expense", "/accounts/add-transaction"}, {"sms", "Bank SMS", "/sms"}};
            for (String[] item : items) {
                Intent open = new Intent(this, MainActivity.class).setAction("org.lightning.app.OPEN_REMINDER")
                        .putExtra("reminder_href", item[2]).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP);
                list.add(new android.content.pm.ShortcutInfo.Builder(this, item[0]).setShortLabel(item[1])
                        .setIcon(android.graphics.drawable.Icon.createWithResource(this, R.drawable.ic_lightning))
                        .setIntent(open).build());
            }
            manager.setDynamicShortcuts(list);
        } catch (RuntimeException ignored) {
            // a launcher without shortcuts: nothing to add
        }
    }

    /** Opens one of the app's own pages (a bridge's way back into the app, e.g. after Play's purchase sheet). */
    void openPath(String path) {
        runOnUiThread(() -> {
            if (web == null || origin == null || path == null || !path.startsWith("/") || path.startsWith("//")) return;
            Uri target = Uri.parse(origin.toString() + path.substring(1));
            if (ours(target)) web.loadUrl(target.toString());
        });
    }

    private void queueReminder(Intent intent) {
        if (intent == null) return;
        String href = intent.getStringExtra("reminder_href");
        if (href != null) pendingReminderHref = href;
    }

    private void openReminder(String href) {
        Uri target = ReminderNotifications.safeHrefForActivity(href);
        if (target == null) return;
        if (web == null || origin == null) {
            pendingReminderHref = href;
            return;
        }
        Uri full = origin.buildUpon().encodedPath(target.getEncodedPath())
                .encodedQuery(target.getEncodedQuery()).fragment(null).build();
        if (ours(full)) web.loadUrl(full.toString());
    }
}

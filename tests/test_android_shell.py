"""The Android shell (BT-2F): outside links and Back are wired, without a device.

The Java cannot run here, so these tests read it: each handler the WebView needs is present and keeps the locks
of task 04c (only this phone's server is loaded, no file or content access).
"""
from pathlib import Path

JAVA = Path(__file__).resolve().parents[1] / 'android/app/src/main/java/org/lightning/app'
MAIN = (JAVA / 'MainActivity.java').read_text()


def test_outside_links_open_in_the_browser_over_https_only():
    assert 'Intent.ACTION_VIEW' in MAIN and '"https".equals(uri.getScheme())' in MAIN
    assert 'getUserInfo() == null' in MAIN


def test_back_goes_to_overview_before_leaving():
    back = MAIN[MAIN.index('private void goBack'):]
    assert back.index('canGoBack') < back.index('"/".equals') < back.index('moveTaskToBack')


def test_back_uses_the_predictive_back_callback_from_api_33():
    """NF-11B1: target 36 means onBackPressed is never called on API 33+; the callback carries the same steps."""
    manifest = (JAVA.parents[3] / 'AndroidManifest.xml').read_text()
    assert 'android:enableOnBackInvokedCallback="true"' in manifest
    assert 'registerOnBackInvokedCallback' in MAIN and 'this::goBack' in MAIN
    pressed = MAIN[MAIN.index('public void onBackPressed'):]
    assert pressed.index('goBack();') < pressed.index('}')


def test_back_asks_the_page_first_and_never_waits_for_it():
    """The owner, 2026-12-31: Back sometimes did nothing, or left the app while a page was coming. Only the page knows what is
    open and what is on its way; a page that does not answer never holds Back."""
    ask = MAIN[MAIN.index('private void goBack'):MAIN.index('private void step(')]
    assert 'window.lightningBack(" + System.currentTimeMillis() + ")' in ask and 'backHandler.postDelayed(late, 1000)' in ask and 'step("")' in ask
    step = MAIN[MAIN.index('private void step('):][:1200]
    assert step.index('"stay".equals(answer)') < step.index('"leave".equals(answer)') < step.index('goBackOrForward(-1)')
    assert 'askingBack = false' in MAIN[MAIN.index('protected void onStop()'):][:200]
    nav = (Path(__file__).resolve().parents[1] / 'lightning/ui/static/phone-nav.js').read_text(encoding='utf-8')
    assert 'window.lightningBack = ' in nav and all(f'"{word}"' in nav for word in ('stay', 'back', 'leave'))


def test_probe_screen_is_debug_only():
    main = JAVA.parents[3]
    assert 'ProbeActivity' not in (main / 'AndroidManifest.xml').read_text().split('-->')[-1]
    assert not (JAVA / 'ProbeActivity.java').exists()
    assert (main.parent / 'debug/java/org/lightning/app/ProbeActivity.java').exists()
    assert '.ProbeActivity' in (main.parent / 'debug/AndroidManifest.xml').read_text()


class _Recents:
    def __init__(self):
        self.on = True

    def hidden(self):
        return self.on

    def set_hidden(self, hide):
        self.on = hide


def test_settings_offers_hide_in_recent_apps_on_by_default(tmp_path):
    """NF-11B6: This phone has a "Hide in recent apps" switch, on by default, that the phone keeps by itself."""
    import re
    from fastapi.testclient import TestClient
    from lightning.runtime.app import profile_app
    from lightning.runtime.devices import Devices
    from lightning.runtime.http import Credentials
    from test_profile_app import create
    recents = _Recents()
    cfg = Credentials("http://127.0.0.1:9852")
    app = profile_app(cfg, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True, recents=recents)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as phone:
        phone.get("/__launch", params={"code": cfg.launch_code})
        create(phone)
        page = phone.get("/profiles").text  # Password, with fingerprint (owner, 2026-12-28)
        assert 'action="/profiles/recents"' in page and "Hide in recent apps" in page
        assert re.search(r'id="recents-hidden"[^>]*checked', page)
        csrf = re.search(r'action="/profiles/recents".*?name="csrf" value="([^"]+)"', page, re.S).group(1)
        phone.post("/profiles/recents", data={"csrf": csrf, "on": "0"})
        assert recents.on is False
        assert not re.search(r'id="recents-hidden"[^>]*checked', phone.get("/profiles").text)
        phone.post("/profiles/recents", content=f"csrf={csrf}&on=0&on=1",  # the hidden 0, then the ticked box
                   headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert recents.on is True


def test_recents_are_blank_and_notifications_are_asked_in_context():
    bridge = (JAVA / 'RecentsBridge.java').read_text()
    assert 'setRecentsScreenshotEnabled(!hide)' in bridge and 'FLAG_SECURE' in bridge
    # on by default from Android 13; before it FLAG_SECURE blacks out screenshots and recordings (owner, r64)
    assert 'getBoolean(KEY, ON_BY_DEFAULT)' in bridge and 'ON_BY_DEFAULT = Build.VERSION.SDK_INT >= 33;' in bridge
    assert 'RecentsBridge.apply(this)' in MAIN
    create = MAIN[MAIN.index('public void onCreate'):MAIN.index('private void show(')]
    assert 'POST_NOTIFICATIONS' not in create  # never at first start
    assert 'if (result.enabled || !listening.isEmpty()) runOnUiThread(this::askForNotifications)' in MAIN


def test_reminders_never_start_the_data_sync_service():
    """IT-11J: Play allows the dataSync foreground service only for moving data (a pairing or a lent ledger);
    reminders in the background are a periodic job that reads the due list with the in-memory session."""
    stop = MAIN[MAIN.index('protected void onStop'):MAIN.index('private void checkReminders')]
    assert 'Checking enabled reminders' not in MAIN
    assert 'if (!note.isEmpty() && !inFront) {' in stop
    assert stop.index('if (!note.isEmpty() && !inFront) {') < stop.index('SyncService.class')
    assert 'ReminderJobService.schedule(this)' in stop
    start = MAIN[MAIN.index('protected void onStart'):MAIN.index('private void requestJournalSync')]
    assert 'ReminderJobService.cancel(this)' in start
    sync = (JAVA / 'SyncService.java').read_text()
    assert 'ReminderNotifications' not in sync and 'Reminders are on' not in sync
    job = (JAVA / 'ReminderJobService.java').read_text()
    assert 'ReminderNotifications.check(' in job and 'MainActivity.reminderCookie' in job
    assert 'setRequiredNetworkType' not in job, 'the server is on this phone'
    manifest = (JAVA.parents[3] / 'AndroidManifest.xml').read_text()
    assert '<service android:name=".ReminderJobService" android:exported="false"' in manifest
    assert 'android.permission.BIND_JOB_SERVICE' in manifest.split('.ReminderJobService')[1].split('/>')[0]


def test_the_closed_app_reminder_job_reads_only_the_schedule_file():
    """NF-3AU4: a daily job posts today's scheduled reminders with Lightning closed. It reads files/reminder-schedule.json
    (days, kinds, opaque ids), never the server or a session; its words come from the kind; the open app's poll schedules
    and cancels it; the Python side writes the schedule where the job reads it."""
    job = (JAVA / 'ClosedReminderJobService.java').read_text()
    assert 'reminder-schedule.json' in job and 'getFilesDir()' in job
    assert '/reminders/due.json' not in job and 'Cookie' not in job and 'reminderCookie' not in job and 'HttpURLConnection' not in job
    assert 'textFor(item.optString("kind"' in job and '"A payment is due tomorrow."' in job
    assert 'setRequiredNetworkType' not in job and 'java.nio.file' not in job   # a file on the phone; API 24
    assert 'ReminderNotifications.announce(' in job
    manifest = (JAVA.parents[3] / 'AndroidManifest.xml').read_text()
    assert '<service android:name=".ClosedReminderJobService" android:exported="false"' in manifest
    assert 'android.permission.BIND_JOB_SERVICE' in manifest.split('.ClosedReminderJobService')[1].split('/>')[0]
    assert 'ClosedReminderJobService.schedule(this)' in MAIN and 'ClosedReminderJobService.cancel(this)' in MAIN
    android_py = (JAVA.parents[3] / 'python' / 'lightning_android.py').read_text()
    assert 'LIGHTNING_REMINDER_SCHEDULE' in android_py and 'reminder-schedule.json' in android_py


def test_the_status_and_navigation_bars_wear_the_page_colours():
    """BV-11Q: from target 35 the app is drawn behind the bars; their strips take the app bar's and tab bar's colours,
    and the icons are dark on a light strip and light on a dark one, so the clock and battery stay readable."""
    bars = (JAVA / 'SystemBars.java').read_text()
    assert "meta[name=theme-color]" in bars and '.phone-tabbar' in bars
    assert 'APPEARANCE_LIGHT_STATUS_BARS' in bars and 'APPEARANCE_LIGHT_NAVIGATION_BARS' in bars
    assert 'SYSTEM_UI_FLAG_LIGHT_STATUS_BAR' in bars  # API 24-29
    assert 'setStatusBarColor' in bars and 'SDK_INT < 35' in bars
    assert 'fitSystemBars(frame, systemBars)' in MAIN and 'frame.setBackground(systemBars.background())' in MAIN
    finished = MAIN[MAIN.index('public void onPageFinished'):]
    assert finished.index('readBarColours(view)') < finished.index('hideTrouble')
    assert 'evaluateJavascript(SystemBars.READ' in MAIN
    # Owner, 2026-12-29: with three buttons Android veiled the strip in blue. And a sheet changes the foot with no load.
    assert 'SDK_INT >= 29) window.setNavigationBarContrastEnforced(false)' in bars
    for reader in ('public boolean dispatchTouchEvent', 'public void doUpdateVisitedHistory', 'protected void onStart()'):
        assert 'readBarColoursSoon()' in MAIN[MAIN.index(reader):][:400], reader


def test_the_app_does_not_close_when_android_takes_its_parts_away():
    """BT-11AE (Play rejected 1344, "opens, but keeps crashing"): each way Android can take a part of the app away
    is handled in place, never by closing the whole app."""
    # The page's renderer stopped (low memory or a renderer crash): unhandled, Android closes the app.
    gone = MAIN[MAIN.index('public boolean onRenderProcessGone'):MAIN.index('public void onReceivedError')]
    assert 'rebuild(view);' in gone and 'return true;' in gone
    rebuild = MAIN[MAIN.index('private void rebuild(WebView gone)'):MAIN.index('private void noWebView')]
    assert 'gone.destroy();' in rebuild and '++rebuilds > 3' in rebuild, 'rebuilt a few times a minute, never a loop'
    # No WebView (updating or turned off): a plain line, not a crash.
    show = MAIN[MAIN.index('private void show(FrameLayout frame'):MAIN.index('settings.setJavaScriptEnabled')]
    assert 'catch (RuntimeException missing)' in show and 'noWebView(frame);' in show
    assert 'isFinishing() || isDestroyed()' in show, 'a window closed while Python started is not built on'
    # The data-sync service: stopped by a command after its own start, never by stopService's race.
    start = MAIN[MAIN.index('protected void onStart'):MAIN.index('private void requestJournalSync')]
    assert 'stopService(' not in MAIN and 'SyncService.stop(this);' in start
    sync = (JAVA / 'SyncService.java').read_text()
    command = sync[sync.index('public int onStartCommand'):sync.index('/** Every minute')]
    assert command.index('STOP.equals(intent.getAction())') < command.index('startForeground(')
    assert 'catch (RuntimeException refused)' in command and 'stopSelfResult(startId);' in command
    assert 'MainActivity.inFront' in sync, 'a start that arrives after the window is back stops itself'
    # The window's WebView goes with it.
    destroy = MAIN[MAIN.index('protected void onDestroy'):MAIN.index('private void checkReminders')]
    assert 'web.destroy();' in destroy


def test_each_result_returns_to_its_own_caller():
    """BT-11AE: two request codes were both 4, so a folder chosen for outside copies went to the file field."""
    import re
    codes = {}
    for source in JAVA.glob('*.java'):
        for name, value in re.findall(r'static final int (REQUEST_\w+|PERMISSION) = (\d+);', source.read_text()):
            codes.setdefault(value, []).append(f'{source.stem}.{name}')
    assert codes and all(len(names) == 1 for names in codes.values()), codes


def test_a_crash_leaves_a_trace_the_person_can_send():
    """BT-11AE: the app class installs the crash log before any window or service; the next start offers it."""
    manifest = (JAVA.parents[3] / 'AndroidManifest.xml').read_text()
    assert 'android:name=".LightningApplication"' in manifest
    app = (JAVA / 'LightningApplication.java').read_text()
    assert 'extends PyApplication' in app and app.index('CrashLog.install(this)') < app.index('super.onCreate()')
    crash = (JAVA / 'CrashLog.java').read_text()
    assert 'getFilesDir()' in crash and 'previous.uncaughtException' in crash, 'kept privately, then Android closes'
    assert 'CrashLog.offer(this);' in MAIN
    assert 'java.nio.file' not in crash, 'minSdk 24: java.nio.file is API 26'
    # r64: the file the person may email holds where it stopped, never an error's message (it can carry their data)
    assert 'getStackTraceString' not in crash and '+ where(error) +' in crash and 'getMessage()' in crash
    assert crash.count('getMessage()') == 1 and 'split(":", 2)[0]' in crash, 'only a Python error kind is kept'


def test_a_resized_or_restyled_window_is_not_rebuilt():
    """BT-11AE: a tablet, Chromebook or foldable resize, a font size or a language change keeps the window, so no
    second start races the first."""
    manifest = (JAVA.parents[3] / 'AndroidManifest.xml').read_text()
    changes = manifest.split('android:configChanges="')[1].split('"')[0].split('|')
    for change in ('orientation', 'screenSize', 'smallestScreenSize', 'screenLayout', 'density', 'fontScale',
                   'locale', 'layoutDirection', 'uiMode', 'keyboardHidden'):
        assert change in changes, change


def test_an_error_on_the_screens_thread_goes_back_home_twice_a_minute_at_most():
    """BT-11AE (owner, 2026-12-11: "reload Home, limited"): the screen's thread runs inside a loop that catches what
    escapes a task, logs it and reloads Home; a third error in a minute, an error while Android builds a window or a
    service, or running out of memory is rethrown, so Android closes the app as before instead of freezing it."""
    net = (JAVA / 'SafetyNet.java').read_text()
    assert 'Looper.loop();' in net and 'MainActivity.backHome();' in net and 'CrashLog.record(' in net
    assert 'if (!take(error)) throw rethrown(error);' in net
    assert 'MOST = 2;' in net and 'WINDOW = 60_000;' in net
    assert 'OutOfMemoryError' in net and '"android.app.ActivityThread".equals(type)' in net
    app = (JAVA / 'LightningApplication.java').read_text()
    assert app.index('super.onCreate();') < app.index('SafetyNet.install(this);')
    home = MAIN[MAIN.index('static void backHome()'):MAIN.index('private void rebuild(WebView gone)')]
    assert 'web.loadUrl(origin.toString())' in home and 'isFinishing() || isDestroyed()' in home
    crash = (JAVA / 'CrashLog.java').read_text()
    handler = crash[crash.index('setDefaultUncaughtExceptionHandler'):crash.index('/** Adds one trace')]
    assert 'thread.getName().startsWith("lightning-")' in handler and 'SafetyNet.take(error)' in handler
    assert handler.index('return;') < handler.index('previous.uncaughtException'), 'only our own threads are survived'


def test_the_bars_are_coloured_only_once_the_window_has_its_view():
    """BT-11AE, r63: the crash Play rejected 1344 for. On Android 16 `Window.getInsetsController()` before
    `setContentView` dereferenced a decor view that did not exist, so the app closed at every start (the emulator
    run's log: NullPointerException ... DecorView.getWindowInsetsController()). Android 14 tolerated it."""
    create = MAIN[MAIN.index('public void onCreate(Bundle state)'):MAIN.index('private void show(FrameLayout frame')]
    assert create.index('setContentView(frame);') < create.index('systemBars.apply(opening.topColour(), opening.bottomColour());')
    bars = (JAVA / 'SystemBars.java').read_text()
    paint = bars[bars.index('private void paintBars'):bars.index('/** "rgb(1, 2, 3)"')]
    assert paint.index('window.getDecorView();') < paint.index('window.getInsetsController()')
    apply = bars[bars.index('void apply(int top, int bottom)'):bars.index('private void paintBars')]
    assert 'catch (RuntimeException styling)' in apply, 'the bars are cosmetic: never a reason to close the app'


def test_back_to_a_form_answer_opens_home_instead_of_waiting():
    """r64, 11AH: Back onto a page that answered a form (a new profile's recovery key) fails with ERR_CACHE_MISS; the
    server is fine, so Home opens and Back's history is cleared, instead of "starting again" spinning for ever."""
    assert 'what.toString().contains("ERR_CACHE_MISS")' in MAIN
    error = MAIN[MAIN.index('public void onReceivedError('):MAIN.index('public void onReceivedError(') + 1400]
    assert error.index('if (formAnswer(error))') < error.index('showTrouble();') and 'home();' in error
    assert 'forgetHistory = true;' in error and 'view.clearHistory();' in MAIN


def test_the_webviews_callbacks_never_end_the_app():
    """r64, 11AH: Chrome calls these from its own code, where the safety net cannot catch; each records and goes Home."""
    for callback in ('shouldOverrideUrlLoading(', 'onPageFinished(', 'onReceivedError(', 'onRenderProcessGone('):
        body = MAIN[MAIN.index('public ' + ('boolean ' if 'Url' in callback or 'Render' in callback else 'void ')
                               + callback):][:1500]
        assert 'catch (RuntimeException e)' in body and 'caught("' in body, callback
    assert 'CrashLog.record(this, Thread.currentThread(), error, "Recovered: " + where)' in MAIN
    files = (JAVA / 'FileBridge.java').read_text()
    assert '"lightning-file-save"' in files and 'IOException | RuntimeException' in files, 'copied off the screen thread'
    assert 'catch (RuntimeException gone)' in (JAVA / 'ExpenseSpeech.java').read_text()


def test_the_sync_service_stops_only_for_its_newest_start_and_after_its_minutes():
    """r64, 11AG: a stop never ends a service whose newer start still has to call startForeground; the listener says
    how long it has run, and background_note ends it."""
    sync = (JAVA / 'SyncService.java').read_text()
    assert 'stopSelfResult(lastStart)' in sync and 'lastStart = startId;' in sync
    assert 'callAttr("background_note", minutes)' in sync and 'SystemClock.elapsedRealtime()' in sync
    assert '!listening.isEmpty()) runOnUiThread(this::askForNotifications)' in MAIN, 'its notification is asked for'


def test_android_stops_asking_for_sms_so_app_info_opens():
    """r64, 11AI: refused twice, Android answers at once without asking; the button then opens Lightning's App info."""
    sms = (JAVA / 'SmsBridge.java').read_text()
    assert 'shouldShowRequestPermissionRationale(Manifest.permission.READ_SMS)' in sms
    assert 'ACTION_APPLICATION_DETAILS_SETTINGS' in sms and 'return "settings";' in sms


def test_the_phone_carries_no_windows_updater():
    """r64: Play's device and network abuse policy: the Play build holds no self-updating code, and nothing else in
    Lightning imports the desktop package it leaves out."""
    gradle = (JAVA.parents[5] / 'build.gradle.kts').read_text()
    assert 'exclude("**/__pycache__/**", "desktop/**")' in gradle
    lightning = JAVA.parents[7] / 'lightning'
    for path in lightning.rglob('*.py'):
        if 'desktop' not in path.relative_to(lightning).parts:
            text = path.read_text(encoding='utf-8')
            assert 'lightning.desktop' not in text and 'from .desktop' not in text and 'from ..desktop' not in text, path


def test_sms_permission_stays_with_the_current_window():
    bridge = (JAVA / "SmsBridge.java").read_text()
    activity = (JAVA / "MainActivity.java").read_text()
    assert "if (SmsBridge.activity == this) SmsBridge.activity = null;" in activity
    assert "current == activity && !current.isFinishing() && !current.isDestroyed()" in bridge
    assert "if (!active(current)) return;" in bridge
    assert 'active(current) && "granted".equals(permission()) ? out.toString() : "[]"' in bridge


def test_dictation_requires_a_local_tap_and_releases_the_recognizer():
    voice = (JAVA / "ExpenseSpeech.java").read_text()
    route = MAIN[MAIN.index("private boolean voiceCommand"):MAIN.index('if (ours(target))')]
    assert "view == web && request.isForMainFrame()" in route and "ours(Uri.parse(view.getUrl()))" in route
    assert 'ours(uri) && uri.getPath() != null && uri.getPath().startsWith("/_voice/")' in route
    assert '"/_voice/record".equals(target.getPath())' in route
    assert 'if (request.hasGesture()) speech.start(' in route
    assert 'else voiceResult(id, "", "tap")' in route
    assert "speech.finishListening(id)" in route and "recognizer.stopListening()" in voice
    assert "speech.cancel(id)" in route and "id.equals(request)" in voice
    assert "createOnDeviceSpeechRecognizer" in voice and "createSpeechRecognizer(" not in voice
    assert "handler.postDelayed(timeout," in voice and "handler.removeCallbacks(timeout)" in voice
    assert "used.destroy()" in voice and "release(recognizer)" in voice
    assert '"/_voice/download".equals(target.getPath()) && request.hasGesture()' in route
    assert 'activity.voiceState(id, "listening")' in voice
    assert 'activity.voiceState(id, "processing")' in voice


def test_a_failed_start_offers_try_again_and_keeps_the_details_behind_the_mark():
    """IV-11AT: no stack trace on the page: "Could not start", "Try again" (starts Python again over the same splash)
    and a "!" whose sheet holds where it stopped, never an error's message (CrashLog.where), to send or copy."""
    problem = (JAVA / "StartProblem.java").read_text(encoding="utf-8")
    start = MAIN[MAIN.index("private void start(FrameLayout frame"):MAIN.index("private void show(FrameLayout frame")]
    assert "StartProblem.view(this, details" in start and start.count("start(frame, splash, files);") == 1
    assert "CrashLog.details(Thread.currentThread(), error" in start and "getStackTraceString" not in MAIN
    assert "isFinishing() || isDestroyed()" in start, "a closed window shows nothing"
    for words in ("Could not start", "Try again", "What went wrong", "Send it to us", "Copy",
                  "لايتنينج مفتحش", "جرّب تاني", "إيه اللي حصل", "ابعتهولنا", "انسخ"):
        assert f'"{words}"' in problem, words
    assert "CrashLog.send(activity, details)" in problem


def test_a_shared_file_can_be_read_only_by_the_app_the_person_picked():
    """Ask AI's file: a private provider that serves the one file under a random address, read only."""
    manifest = (JAVA.parents[3] / 'AndroidManifest.xml').read_text()
    provider = manifest.split('<provider', 1)[1].split('/>', 1)[0]
    assert 'android:name=".ShareFiles"' in provider and 'android:exported="false"' in provider
    assert 'android:grantUriPermissions="true"' in provider and manifest.count('<provider') == 1
    shared = (JAVA / 'ShareFiles.java').read_text()
    assert 'new SecureRandom()' in shared and 'MODE_READ_ONLY' in shared and '!"r".equals(mode)' in shared
    files = (JAVA / 'FileBridge.java').read_text()
    share = files[files.index('public static boolean share('):files.index('/** Only a file Lightning')]
    assert '!outgoing(current, file)' in share and 'FLAG_GRANT_READ_URI_PERMISSION' in share and 'WRITE' not in share

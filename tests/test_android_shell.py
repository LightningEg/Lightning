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
        page = phone.get("/settings").text
        assert 'action="/profiles/recents"' in page and "Hide in recent apps" in page
        assert re.search(r'id="recents-hidden"[^>]*checked', page)
        csrf = re.search(r'action="/profiles/recents".*?name="csrf" value="([^"]+)"', page, re.S).group(1)
        phone.post("/profiles/recents", data={"csrf": csrf, "on": "0"})
        assert recents.on is False
        assert not re.search(r'id="recents-hidden"[^>]*checked', phone.get("/settings").text)
        phone.post("/profiles/recents", content=f"csrf={csrf}&on=0&on=1",  # the hidden 0, then the ticked box
                   headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert recents.on is True


def test_recents_are_blank_and_notifications_are_asked_in_context():
    bridge = (JAVA / 'RecentsBridge.java').read_text()
    assert 'setRecentsScreenshotEnabled(!hide)' in bridge and 'FLAG_SECURE' in bridge
    assert 'getBoolean(KEY, true)' in bridge  # on by default
    assert 'RecentsBridge.apply(this)' in MAIN
    create = MAIN[MAIN.index('public void onCreate'):MAIN.index('private void show(')]
    assert 'POST_NOTIFICATIONS' not in create  # never at first start
    assert 'if (result.enabled) runOnUiThread(this::askForNotifications)' in MAIN


def test_reminders_never_start_the_data_sync_service():
    """IT-11J: Play allows the dataSync foreground service only for moving data (a pairing or a lent ledger);
    reminders in the background are a periodic job that reads the due list with the in-memory session."""
    stop = MAIN[MAIN.index('protected void onStop'):MAIN.index('private void checkReminders')]
    assert 'Checking enabled reminders' not in MAIN
    assert 'if (!note.isEmpty()) {' in stop and stop.index('if (!note.isEmpty()) {') < stop.index('SyncService.class')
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

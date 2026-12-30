"""The phone app's Python side: the shared profile app on 127.0.0.1 for the WebView, and the PC listener.

Profiles live in app-private storage (`files/Lightning`), sync records beside them (`files/appdata`, where the
optional fingerprint slots also sit, in `biometric/`, and the stay-signed-in slots in `stay/`, outside every profile
folder); none of
these is in Google backup or device transfer, which take only `files/google-backup` (res/xml/data_extraction_rules.xml). The server keeps running
while the process lives, so reopening the app does not ask for a new launch link."""
import os
import secrets
import threading
import time
from pathlib import Path

_host = None
_devices = None
_start_lock = threading.Lock()  # BT-11AE: a window rebuilt while Python starts must not start a second server


def configure_device_credentials():
    """Install the native adapter before any pairing identity is opened."""
    try:
        from java import jclass
    except ImportError:
        return False  # Desktop probe only; Android platform detection still fails closed.
    from lightning.security.device_credentials import configure_android_credentials
    configure_android_credentials(jclass("org.lightning.app.DeviceCredentialBridge"))
    return True


def start(files_dir):
    """The URL the WebView opens: the single-use launch link until a window has used it, the app itself afterwards.

    MainActivity calls this on a thread for every new window; the lock makes the first call build the one server and
    every later call reuse it."""
    with _start_lock:
        return _start(files_dir)


def _start(files_dir):
    global _host, _devices
    if _host is None:
        configure_device_credentials()
        from lightning.runtime.app import profile_app
        from lightning.runtime.devices import Devices
        from lightning.runtime.http import Host

        from lightning.security.biometric import FingerprintUnlock
        from lightning.ui import compiled_pages
        from lightning.ui.web import build_version, templates

        files = Path(files_dir)
        compiled_pages.keep(templates.env, files / "compiled-pages", build_version())
        compiled_pages.warm_behind(templates.env)
        # NF-3AU4: the closed-app schedule lives in the app's files dir, where ClosedReminderJobService reads it.
        os.environ.setdefault("LIGHTNING_REMINDER_SCHEDULE", str(files / "reminder-schedule.json"))
        _devices = Devices(files / "appdata")
        fingerprint = FingerprintUnlock(files / "appdata" / "biometric", AndroidBiometric.create())
        stay = FingerprintUnlock(files / "appdata" / "stay", AndroidBiometric.create("StayBridge"))
        saver = AndroidFiles.create(files / "outgoing")
        folder = AndroidBackupFolder.create()
        from lightning.runtime.outside_copy import OutsideCopy
        outside = None if folder is None else OutsideCopy(folder, files / "outside-copy",
                                                          files / "appdata" / "outside-copy.json")
        google = AndroidGoogleBackup.create()
        if google is not None:
            from lightning.runtime.google_copy import GoogleCopy
            from lightning.security.four_numbers import HiddenKeys
            google = GoogleCopy(google, files / "google-backup", files / "google-copy", files / "appdata" / "google-copy.json")
            google.bring_back(files / "Lightning", HiddenKeys(files / "appdata" / "recovery"))
        # BT-11AE: a minute for the first answer, as a low-end phone's first start can be slow.
        _host = Host(lambda credentials: profile_app(credentials, files / "Lightning", devices=_devices, phone=True,
                                                     sms=AndroidSms.create(), biometric=fingerprint,
                                                     stay=stay, files=saver,
                                                     recents=AndroidRecents.create(), outside=outside, google=google,
                                                     billing=AndroidBilling.create())).start(timeout=60)
    return _entry_url(_host)


def _entry_url(host):
    """BT-11AE: a window can close before it opens the launch link (rotated or resized while Python started). The next
    window then gets the link again, or a fresh one if it expired unused, never a page that refuses it."""
    credentials = host.credentials
    if credentials.used:
        return host.origin + "/"
    if time.monotonic() >= credentials.expires:
        credentials.launch_code = secrets.token_urlsafe(32)
        credentials.expires = time.monotonic() + 120
    return host.launch_url


class AndroidSms:
    """`lightning.sms_imports.SmsSource` over the Java `SmsBridge`."""

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def create(cls):
        """None off the phone (the probe's tests run this module on a PC)."""
        try:
            from java import jclass
        except ImportError:
            return None
        return cls(jclass("org.lightning.app.SmsBridge"))

    def permission(self):
        return str(self.bridge.permission())

    def request(self):
        """"asked" (the phone's question) or "settings" (Android no longer asks: its App info opened instead)."""
        return str(self.bridge.request())

    def since(self, after_ms):
        import json
        from lightning.sms_imports import FINANCIAL_SENDERS
        return [(str(sender), str(body), int(received)) for sender, body, received in
                json.loads(str(self.bridge.since(int(after_ms), list(FINANCIAL_SENDERS))))]

    def take_shared(self):
        import json
        return [str(text) for text in json.loads(str(self.bridge.takeShared()))]


class AndroidRecents:
    """Settings › This phone › Hide in recent apps over the Java `RecentsBridge` (NF-11B6)."""

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def create(cls):
        try:
            from java import jclass
        except ImportError:
            return None
        return cls(jclass("org.lightning.app.RecentsBridge"))

    def hidden(self):
        return bool(self.bridge.hidden())

    def set_hidden(self, hide):
        self.bridge.setHidden(bool(hide))


class AndroidBilling:
    """`lightning.ui.play_store.PlayBilling` over the Java `BillingBridge` (NF-11B3), which only the Play build carries:
    the GitHub APK and the PC get None, and keep the website's codes."""

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def create(cls):
        try:
            from java import jclass
            return cls(jclass("org.lightning.app.BillingBridge"))
        except Exception:  # off the phone, or the GitHub build: no BillingBridge class
            return None

    def prices(self, ids):
        import json
        return {str(k): str(v) for k, v in json.loads(str(self.bridge.prices(json.dumps(list(ids))))).items()}

    def buy(self, product, profile_id):
        return bool(self.bridge.buy(str(product), str(profile_id)))

    def purchases(self):
        import json
        return [{"product": str(p["product"]), "token": str(p["token"]), "state": str(p["state"])}
                for p in json.loads(str(self.bridge.purchases()))]

    def problem(self):
        return str(self.bridge.problem())

    def take_result(self):
        return str(self.bridge.takeResult())


class AndroidFiles:
    """`lightning.runtime.phone_files.FileSaver` over the Java `FileBridge` (2F). The file waits in the app's own
    `outgoing/` folder, which no other app can read; Java copies it where the person chooses, then deletes it.
    Only a path, a name and a type cross to Java, as strings."""

    def __init__(self, bridge, folder):
        import shutil
        self.bridge, self.folder = bridge, Path(folder)
        shutil.rmtree(self.folder, ignore_errors=True)  # anything left by a closed app is never offered again
        self.folder.mkdir(parents=True, exist_ok=True)

    @classmethod
    def create(cls, folder):
        """None off the phone (the probe's tests run this module on a PC)."""
        try:
            from java import jclass
        except ImportError:
            return None
        return cls(jclass("org.lightning.app.FileBridge"), folder)

    def offer(self, name, media_type, data):
        return self._hand_over(data, lambda path: self.bridge.offer(path, str(name), str(media_type)))

    def share(self, name, media_type, data, text):
        """Android's share screen for the file and one line of text; Java keeps the file until the next share."""
        return self._hand_over(data, lambda path: self.bridge.share(path, str(name), str(media_type), str(text)))

    def _hand_over(self, data, give):
        import secrets
        path = self.folder / secrets.token_hex(16)
        path.write_bytes(data)
        if bool(give(str(path))):
            return True
        path.unlink(missing_ok=True)
        return False


class AndroidBackupFolder:
    """`lightning.runtime.outside_copy.FolderBridge` over the Java `BackupFolderBridge` (BT-2AI3): the folder the
    person chose for copies outside the app. Strings and JSON only cross to Java."""

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def create(cls):
        """None off the phone (the probe's tests run this module on a PC)."""
        try:
            from java import jclass
        except ImportError:
            return None
        return cls(jclass("org.lightning.app.BackupFolderBridge"))

    def state(self):
        import json
        answer = json.loads(str(self.bridge.state()))
        return str(answer.get("state", "none")), str(answer.get("name", ""))

    def choose(self):
        self.bridge.choose()

    def forget(self):
        self.bridge.forget()

    def write(self, path, name):
        return str(self.bridge.write(str(path), str(name)))

    def names(self):
        import json
        return [str(name) for name in json.loads(str(self.bridge.names()))]

    def delete(self, name):
        return bool(self.bridge.delete(str(name)))


class AndroidGoogleBackup:
    """`lightning.runtime.google_copy.GoogleBridge` over the Java `GoogleBackupBridge`: what the nightly backup noted."""

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def create(cls):
        """None off the phone, and on Android 8 or older, whose backup is not end-to-end encrypted."""
        try:
            from java import jclass
        except ImportError:
            return None
        bridge = jclass("org.lightning.app.GoogleBackupBridge")
        return cls(bridge) if bool(bridge.available()) else None

    def last(self):
        from datetime import datetime
        at = int(self.bridge.last())
        if not at:
            return "", ""
        taken = datetime.fromtimestamp(at / 1000)
        return f"{taken:%Y-%m-%d}", f"{taken:%H:%M}"

    def too_big(self):
        return bool(self.bridge.tooBig())


class AndroidBiometric:
    """`lightning.security.biometric.BiometricBridge` over a Java bridge: `BiometricBridge` (fingerprint unlock) or
    `StayBridge` (stay signed in: the same calls, no prompt). Strings in and out (base64 and JSON), so nothing
    depends on how Chaquopy converts byte arrays."""

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def create(cls, name="BiometricBridge"):
        """None off the phone, so a PC (and the probe's tests) never offer fingerprint unlock or staying signed in."""
        try:
            from java import jclass
        except ImportError:
            return None
        return cls(jclass(f"org.lightning.app.{name}"))

    def available(self):
        return bool(self.bridge.available())

    @staticmethod
    def _result(reply):
        import base64
        import json
        from lightning.security.biometric import BridgeResult, Outcome

        document = json.loads(str(reply))
        try:
            outcome = Outcome(document.get("status"))
        except ValueError:
            outcome = Outcome.UNAVAILABLE
        if outcome is not Outcome.OK:
            return BridgeResult(outcome)
        return BridgeResult(outcome, base64.b64decode(document.get("iv", "")), base64.b64decode(document.get("data", "")))

    def encrypt(self, profile_id, plaintext, aad):
        import base64
        return self._result(self.bridge.encrypt(profile_id, base64.b64encode(plaintext).decode("ascii"),
                                                base64.b64encode(aad).decode("ascii")))

    def decrypt(self, profile_id, iv, ciphertext, aad):
        import base64
        return self._result(self.bridge.decrypt(profile_id, base64.b64encode(iv).decode("ascii"),
                                                base64.b64encode(ciphertext).decode("ascii"),
                                                base64.b64encode(aad).decode("ascii")))

    def delete_key(self, profile_id):
        self.bridge.deleteKey(profile_id)


LISTEN_MINUTES = 10      # r64, 11AG: after leaving the app, the PC has this long to pair or hand the ledger back
HAND_BACK_MINUTES = 30   # a hand-back that has arrived keeps the listener while it is checked, then it ends too


def background_note(minutes=0):
    """What the notification says while the phone must keep listening (pairing, or the ledger is away), or ""
    when it may sleep. `minutes` is how long the listener has run: Play's dataSync type is for a transfer the person
    is waiting on, so after LISTEN_MINUTES only an arriving hand-back keeps it, and nothing past HAND_BACK_MINUTES.
    A copy that needs repair has nothing to move. The PC hands back the next time Lightning is open here."""
    from lightning.runtime.devices import home_state_line
    from lightning.sync.state import HomeState

    if _devices is None or _devices.server is None or minutes >= HAND_BACK_MINUTES:
        return ""
    desk = _devices.desk
    if minutes < LISTEN_MINUTES and desk is not None and desk.pending is not None and not desk.pending.paired_name:
        return "Waiting for your PC to pair"
    for node in _devices.home_nodes():
        try:
            state = node.model.state
            if state is HomeState.NEEDS_REPAIR or (minutes >= LISTEN_MINUTES and state is not HomeState.RETURN_RECEIVED):
                continue
            line = home_state_line(node)
        except Exception:  # noqa: BLE001 - an unreadable record still needs the listener, for a while
            line = "Checking where your ledger is" if minutes < LISTEN_MINUTES else ""
        if line:
            return line
    return ""


def sync_journal(files_dir):
    """Android background entry point. Only an unlocked, registered phone session can synchronize."""
    import asyncio
    from lightning.runtime.journal_android import sync_once

    try:
        return asyncio.run(sync_once(files_dir))
    except Exception:  # noqa: BLE001 - leave the journal pending for a later scheduler opportunity
        return "offline"

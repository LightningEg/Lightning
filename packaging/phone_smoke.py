"""Run the Play build on an Android emulator the way a reviewer and a rough week would (BT-11AE).

    python packaging/phone_smoke.py APK --out DIR [--package com.lightningeg]

Google Play rejected version 1344 for "opens, but keeps crashing" (r63). Before each Play upload (owner, 2026-12-11)
the release workflow installs the Play build on emulators and puts it through what Android does to an app: the first
start, Home and back, rotation, a tablet's screen, display size, font size, language and dark mode, the SMS
permission given and taken away, a bank SMS arriving, a message shared in, a shortcut, memory pressure, the page's
renderer killed, the process killed in the background, and minutes of random taps.

It fails (exit 1) on a crash, a native crash, a freeze (ANR), a SafetyNet catch (an error the app survived is still a
bug) or the "could not start" screen. It ends with exit 2, a warning and not a failure, when the emulator itself
cannot run the app (it would not install or never booted). The release workflow requires successful execution.

The pages themselves are tested in Python on every pull request (tests/test_phone_every_page.py); this tests the
Android shell around them. The device log, screen dumps and screenshots go to DIR.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ACTIVITY = "org.lightning.app.MainActivity"
BANK_SMS = ("تم خصم 147.87 EGP من بطاقة الخصم المباشر رقم 2093 عند Uber يوم 03/10/26 الساعه 11:13 "
            "المتاح 3512.40EGP للمزيد إتصل ب ١٩٦٢٣")  # dummy, the shape NBE sends
MONKEY_EVENTS = 10_000
MONKEY_ATTEMPTS = 3
CRASH = re.compile(r"FATAL EXCEPTION|Fatal signal|ANR in |An error on the screen's thread|A background job stopped")


class CannotRun(Exception):
    """The emulator, not the app: no boot, no install."""


def adb(*args: str, check: bool = False, timeout: float = 120) -> str:
    # Any app may log bytes that are not UTF-8: keep the rest of the line readable, so the log is always searched.
    done = subprocess.run(["adb", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and done.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)}: {done.stdout}{done.stderr}")
    return done.stdout + done.stderr


def shell(command: str, timeout: float = 120) -> str:
    return adb("shell", command, timeout=timeout)


def problems(log: str, package: str) -> list[str]:
    """Lines of the device log that say the app crashed, froze or survived an error (the crash buffer included)."""
    found = []
    lines = log.splitlines()
    for n, line in enumerate(lines):
        if not CRASH.search(line):
            continue
        if "FATAL EXCEPTION" in line:  # the next line of the same process names it: "Process: <package>, PID: n"
            ours = any(f"Process: {package}," in after for after in lines[n + 1:n + 3])
        else:  # an ANR or a native crash names the package on its own line; SafetyNet logs under the Lightning tag
            ours = package in line or " Lightning:" in line or " Lightning :" in line
        if ours:
            found.append("\n".join(lines[n:n + 3]))
    return found


class Run:
    def __init__(self, package: str, out: Path):
        self.package, self.out, self.step = package, out, 0

    def note(self, what: str) -> None:
        self.step += 1
        print(f"[{self.step:02d}] {what}", flush=True)

    def pid(self) -> str:
        return shell(f"pidof {self.package}").strip()

    def screen(self, name: str) -> str:
        """The top window's views (dumpsys needs no idle screen, unlike uiautomator) and a screenshot."""
        text = shell("dumpsys activity top", timeout=60)
        (self.out / f"{self.step:02d}-{name}.txt").write_text(text, encoding="utf-8")
        shot = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True, timeout=60).stdout
        (self.out / f"{self.step:02d}-{name}.png").write_bytes(shot)
        return text

    def open(self, *extra: str) -> None:
        shell(" ".join(["am", "start", "-W", "-n", f"{self.package}/{ACTIVITY}", *extra]))

    def ready(self, name: str, seconds: float = 240) -> None:
        """The window is up and shows the app's pages (a WebView): not the start screen, not its error."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            text = self.screen(name) if self.pid() else ""
            if f"ACTIVITY {self.package}/{ACTIVITY}" in text and "android.webkit.WebView{" in text \
                    and ".StartScene{" not in text:  # the loading screen lies over the first page until it is drawn
                return
            time.sleep(5)
        raise AssertionError(f"{name}: no page after {seconds:.0f} s (still starting, the could-not-start screen, "
                             "or the app closed); see the screenshot")

    def settle(self, seconds: float = 4) -> None:
        time.sleep(seconds)


STOPPED = re.compile(r"^// (?:CRASH|NOT RESPONDING): (\S+)", re.MULTILINE)


def stopped_by(output: str) -> list[str]:
    """The processes monkey says crashed or froze. It watches the whole phone, so they may be other apps."""
    return STOPPED.findall(output)


def check_monkey(output: str, events: int) -> None:
    if "// CRASH" in output or "// NOT RESPONDING" in output:
        at = min(n for n in (output.find("// CRASH"), output.find("// NOT RESPONDING")) if n >= 0)
        who = ", ".join(stopped_by(output)) or "an app"
        raise AssertionError(f"monkey: {who} crashed or froze\n{output[at:at + 3000]}")
    if not re.search(rf"^Events injected: {events}\s*$", output, re.MULTILINE):
        raise AssertionError("monkey did not complete the requested events\n" + output[-3000:])


def random_taps(package: str, out: Path) -> None:
    for attempt in range(1, MONKEY_ATTEMPTS + 1):
        monkey = shell(f"monkey -p {package} -s {1343 + attempt} --throttle 150 --pct-syskeys 0 --pct-appswitch 2 "
                       f"--pct-anyevent 0 -v {MONKEY_EVENTS}", timeout=2700)
        (out / f"monkey-{attempt}.txt").write_text(monkey, encoding="utf-8")
        others = stopped_by(monkey)
        if not others or any(name.split(":")[0] == package for name in others):
            break  # finished, or Lightning itself stopped: check_monkey decides
        # Another app of the emulator stopped and monkey gave up with it: Lightning still owes all its events.
        print(f"     attempt {attempt}: {', '.join(others)} stopped, not {package}", flush=True)
    check_monkey(monkey, MONKEY_EVENTS)


def run(apk: Path, package: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    if shell("getprop sys.boot_completed").strip() != "1":
        raise CannotRun("the emulator has not booted")
    installed = adb("install", "-r", str(apk), timeout=600)
    if "Success" not in installed:
        raise CannotRun(f"the APK did not install: {installed.strip()}")
    adb("logcat", "-b", "all", "-c")
    adb("root")  # google_apis images: needed to stop the page's renderer like Android does
    time.sleep(3)
    r = Run(package, out)

    r.note("First start: Python unpacks and the server starts (slow under ARM translation)")
    r.open()
    r.screen("loading")
    r.ready("first-start", 420)

    r.note("Home and back, five times")
    for _ in range(5):
        shell("input keyevent KEYCODE_HOME")
        r.settle(2)
        r.open()
        r.settle(2)
    r.ready("after-home")

    r.note("Rotation, both ways, twice")
    shell("settings put system accelerometer_rotation 0")
    for rotation in (1, 0, 3, 0):
        shell(f"settings put system user_rotation {rotation}")
        r.settle(3)
    r.ready("after-rotation")

    r.note("A tablet's screen, a larger display size, a larger font, then back")
    shell("wm size 1600x2560")
    r.settle()
    shell("wm density 400")
    r.settle()
    shell("settings put system font_scale 1.3")
    r.settle()
    r.ready("tablet-large")
    shell("wm size reset")
    shell("wm density reset")
    shell("settings put system font_scale 1.0")
    r.settle()

    r.note("Arabic and back, dark mode and back")
    shell(f"cmd locale set-app-locales {package} --locales ar-EG")
    r.settle(5)
    shell("cmd uimode night yes")
    r.settle(5)
    r.ready("arabic-dark")
    shell(f"cmd locale set-app-locales {package} --locales en-US")
    shell("cmd uimode night no")
    r.settle(5)

    r.note("A bank SMS arrives; the SMS permission is given, then taken away (Android ends the process: not a crash)")
    adb("emu", "sms", "send", "19623", BANK_SMS)
    shell(f"pm grant {package} android.permission.READ_SMS")
    r.open("-a", "org.lightning.app.OPEN_REMINDER", "--es", "reminder_href", "/sms")
    r.settle(6)
    r.ready("sms-granted")
    shell(f"pm revoke {package} android.permission.READ_SMS")
    r.settle(3)
    r.open()
    r.ready("sms-revoked")

    r.note("A bank message shared in from another app, and the Add expense shortcut")
    r.open("-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", f"'{BANK_SMS}'")
    r.settle(6)
    r.open("-a", "org.lightning.app.OPEN_REMINDER", "--es", "reminder_href", "/accounts/add-transaction")
    r.settle(6)
    r.ready("shared-and-shortcut")

    r.note("Memory pressure, then the page's renderer stopped as Android does under low memory")
    shell(f"am send-trim-memory {package} RUNNING_CRITICAL")
    r.settle(3)
    renderers = [line.split()[1] for line in shell("ps -A").splitlines()
                 if "sandboxed_process" in line and "webview" in line.lower()]
    if not renderers:
        raise CannotRun("no WebView renderer found to stop")
    for pid in renderers:
        shell(f"kill -9 {pid}")
    print(f"     stopped {len(renderers)} renderer process(es)", flush=True)
    r.settle(8)
    if not r.pid():
        raise AssertionError("the app closed when its page's renderer stopped")
    r.ready("after-renderer")

    r.note("In the background, Android ends the process; the app opens again")
    shell("input keyevent KEYCODE_HOME")
    r.settle(3)
    shell(f"am kill {package}")
    r.settle(3)
    r.open()
    r.ready("after-process-death", 300)

    r.note("Start offline after Android ends the process")
    adb("shell", "cmd", "connectivity", "airplane-mode", "enable", check=True)
    try:
        if shell("settings get global airplane_mode_on").strip() != "1":
            raise CannotRun("airplane mode did not turn on")
        adb("shell", "svc", "wifi", "disable", check=True)
        adb("shell", "am", "force-stop", package, check=True)
        r.open()
        r.ready("offline-start", 300)
    finally:
        adb("shell", "cmd", "connectivity", "airplane-mode", "disable", check=True)
        adb("shell", "svc", "wifi", "enable", check=True)

    r.note(f"Random taps, swipes and keys inside Lightning (monkey, {MONKEY_EVENTS:,} events)")
    random_taps(package, out)
    r.open()
    r.ready("end", 300)

    log = adb("logcat", "-b", "all", "-d", "-v", "threadtime", timeout=300)
    (out / "logcat.txt").write_text(log, encoding="utf-8")
    found = problems(log, package)
    if found:
        print("The device log shows a crash, a freeze or a SafetyNet catch:\n\n" + "\n\n".join(found[:10]), flush=True)
        return 1
    print("No crash, freeze or SafetyNet catch in the device log.", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("apk", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--package", default="com.lightningeg")
    args = parser.parse_args(argv)
    try:
        return run(args.apk, args.package, args.out)
    except CannotRun as why:
        print(f"::warning::The emulator could not run the app ({why}); this says nothing about the app.", flush=True)
        return 2
    except AssertionError as why:
        log = adb("logcat", "-b", "all", "-d", "-v", "threadtime", timeout=300)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "logcat.txt").write_text(log, encoding="utf-8")
        print(f"::error::{why}", flush=True)
        for found in problems(log, args.package)[:10]:
            print(found, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())

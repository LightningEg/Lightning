"""The emulator run of the Play build (BT-11AE): what it counts as a failure, and that releases run it.

The run itself needs an Android emulator (`.github/workflows/android-app.yml` › smoke); these tests read the parts
that decide pass or fail.
"""
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("phone_smoke", ROOT / "packaging" / "phone_smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)

LOG = """\
12-11 10:00:01.000  1234  1234 E AndroidRuntime: FATAL EXCEPTION: main
12-11 10:00:01.000  1234  1234 E AndroidRuntime: Process: com.lightningeg, PID: 1234
12-11 10:00:01.000  1234  1234 E AndroidRuntime: java.lang.IllegalStateException: boom
12-11 10:00:02.000   900   900 E AndroidRuntime: FATAL EXCEPTION: main
12-11 10:00:02.000   900   900 E AndroidRuntime: Process: com.android.systemui, PID: 900
12-11 10:00:03.000   500   520 E ActivityManager: ANR in com.lightningeg (com.lightningeg/org.lightning.app.MainActivity)
12-11 10:00:04.000  1234  1240 F libc    : Fatal signal 11 (SIGSEGV), code 1 in tid 1240 (lightning-start), pid 1234 (com.lightningeg)
12-11 10:00:05.000  1234  1234 E Lightning: An error on the screen's thread: back to Home
12-11 10:00:06.000  1234  1234 W Lightning: The data-sync service could not start
"""


def test_crashes_freezes_and_safety_net_catches_of_lightning_fail_the_run():
    found = smoke.problems(LOG, "com.lightningeg")
    assert len(found) == 4, found
    assert not any("systemui" in line.splitlines()[0] for line in found), "another app's crash is not ours"
    assert not any("could not start" in line.splitlines()[0] for line in found), "a refused service start is handled"


def test_a_clean_log_passes():
    assert smoke.problems("12-11 10:00:00.000 1 1 I ActivityManager: Start proc com.lightningeg\n", "com.lightningeg") == []


def test_the_matched_builds_run_the_play_build_on_emulators_before_any_upload():
    """Owner, 2026-12-11: before each Play upload. The matched builds call android-app.yml with bundle: true, so the
    smoke job runs there, and a failure fails the call that the bundle and release jobs need."""
    android = (ROOT / ".github" / "workflows" / "android-app.yml").read_text(encoding="utf-8")
    job = android[android.index("\n  smoke:"):android.index("\n  sign:")]
    assert "if: inputs.bundle || inputs.smoke" in job and "needs: apk" in job
    assert "name: play-bundle-unsigned" in job and "build-apks --mode=universal" in job
    assert "sha256sum --check --strict" in job and "secrets." not in job, "a pinned bundletool, a throwaway key"
    assert "packaging/phone_smoke.py" in job and "api: [34, 36]" in job
    probe = (ROOT / ".github" / "workflows" / "desktop-probe.yml").read_text(encoding="utf-8")
    bundle_job = probe[probe.index("\n  bundle:"):probe.index("\n  release:")]
    assert "needs.phone.result == 'success'" in bundle_job


def test_monkey_requires_all_events_and_reports_a_crash_or_freeze():
    smoke.check_monkey("Events injected: 10000\n", smoke.MONKEY_EVENTS)
    with pytest.raises(AssertionError, match="did not complete"):
        smoke.check_monkey("Events injected: 9999\n", smoke.MONKEY_EVENTS)
    with pytest.raises(AssertionError, match="crashed or froze"):
        smoke.check_monkey("// NOT RESPONDING\nEvents injected: 10000\n", smoke.MONKEY_EVENTS)


@pytest.mark.skipif(os.name == "nt", reason="the emulator run and this stand-in for adb are Linux only")
def test_a_device_log_with_broken_bytes_is_still_searched(tmp_path, monkeypatch):
    """The v3.4.0 run on Android 34 stopped at a log byte that is not UTF-8, before it looked for crashes."""
    fake = tmp_path / "adb"
    fake.write_bytes(b"#!/bin/sh\nprintf 'noise \\300\\n E AndroidRuntime: FATAL EXCEPTION: main\\n"
                     b" E AndroidRuntime: Process: com.lightningeg, PID: 7\\n'\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    log = smoke.adb("logcat")
    assert smoke.problems(log, "com.lightningeg")


def test_monkey_names_the_app_that_stopped():
    """The run before v3.5.0 said only that "the app" froze; the device log had nothing from Lightning."""
    other = "// NOT RESPONDING: com.android.systemui (pid 900)\n// CRASH: com.lightningeg:sync (pid 7)\n"
    assert smoke.stopped_by(other) == ["com.android.systemui", "com.lightningeg:sync"]
    with pytest.raises(AssertionError, match="com.android.systemui, com.lightningeg:sync crashed or froze"):
        smoke.check_monkey(other, smoke.MONKEY_EVENTS)


@pytest.mark.parametrize("stopped, tries", [("com.android.systemui", 3), ("com.lightningeg", 1)])
def test_only_another_apps_stop_gives_monkey_another_try(monkeypatch, tmp_path, stopped, tries):
    """Every try that another app cut short is still a failure unless a later one completes all the events."""
    ran = []

    def shell(command, timeout=120):
        if command.startswith("monkey"):
            ran.append(command)
            return f"// NOT RESPONDING: {stopped} (pid 9)\n"
        return "1"

    monkeypatch.setattr(smoke, "shell", shell)
    with pytest.raises(AssertionError, match=f"{stopped} crashed or froze"):
        smoke.random_taps("com.lightningeg", tmp_path)
    assert len(ran) == tries

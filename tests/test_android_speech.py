"""The phone's dictation, run: ExpenseSpeech.java itself against a scripted recognizer on a plain JVM. The text checks in
test_android_shell.py say what must be written; this says what happens when a phone answers badly."""
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.android_speech.stubs import FILES

SOURCE = Path(__file__).resolve().parents[1] / "android/app/src/main/java/org/lightning/app/ExpenseSpeech.java"
EXPECTED = {
    "spoken": "starting listening processing =150 بنزين| open=0",
    # Some on-device recognizers finish with nothing although the words were already heard.
    "empty-final": "starting listening =150 fuel| open=0",
    "stalled-final": "starting listening =150 fuel| open=0",
    "silence": "starting listening =|silence open=0",
    # The language is offered as a download, waited for, or named as missing; never "couldn't hear you".
    "not-downloaded": "starting =|download open=0",
    "downloading": "starting =|downloading open=0",
    "unsupported": "starting =|language open=0",
    "other-arabic": "starting ar-SA =|retry open=0",
    "no-answer": "starting listening =|retry open=0",
    # A service still closing the last recording is tried once more, quietly.
    "busy-once made=2": "starting listening =70 taxi| open=0",
    "busy-twice": "starting =|busy open=0",
    "dead-service": "starting =|timeout open=0",
    "refused": "starting asks =|permission open=0",
    "allowed": "starting asks listening =|retry open=0",
    "fetched": "download-started ar-EG download-ready open=0",
    "fetch-failed": "download-started download-failed open=0",
    "fetch-13": "download-started open=0",
    "android-12": "starting =|language open=0",
    "two-parts starts=3": "starting listening -150 ~150_fuel -150_fuel_2_days_ago ~150_fuel_2_days_ago =150 fuel 2 days ago| open=0",
    "nothing-more": "starting listening =150 fuel| open=0",
    "busy-between": "starting listening processing =150 fuel yesterday| open=0",
    "stop-between": "starting listening =150 fuel| open=0",
    "never-ready-again": "starting listening =150 fuel| open=0",
    "names": "starting [Talabat, Fuel] listening =150 talabat| open=0",
    "level": "starting listening level5 =|retry open=0",
}


def test_dictation_answers_every_way_a_phone_can_fail(tmp_path):
    javac, java = shutil.which("javac"), shutil.which("java")
    if not javac or not java:
        pytest.skip("A JDK is needed to run the phone's dictation code")
    files = [SOURCE]
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        files.append(path)
    built = subprocess.run([javac, "-encoding", "UTF-8", "-d", str(tmp_path / "out"), *map(str, files)],
                           capture_output=True, text=True, encoding="utf-8")
    assert built.returncode == 0, built.stderr
    ran = subprocess.run([java, "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-cp", str(tmp_path / "out"),
                          "org.lightning.app.Scenarios"], capture_output=True, text=True, encoding="utf-8")
    assert ran.returncode == 0, ran.stderr
    assert dict(line.split(": ", 1) for line in ran.stdout.splitlines()) == EXPECTED

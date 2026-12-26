"""The Android loading screen is Home's own river, made by tools/start_scene.py, and it opens into the login page without
a jump: the same hours, sizes and places in StartScene.java as in gate.css and river.css (owner's pick, 2026-12-25)."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import start_scene  # noqa: E402

from lightning.ui.phone.screens.home import greeting_at  # noqa: E402

JAVA = ROOT / "android/app/src/main/java/org/lightning/app"
SCENE = (JAVA / "StartScene.java").read_text("utf-8")
MAIN = (JAVA / "MainActivity.java").read_text("utf-8")
GATE = (ROOT / "lightning/ui/static/gate.css").read_text("utf-8")
RIVER = (ROOT / "lightning/ui/static/river.css").read_text("utf-8")


def test_the_drawings_are_the_pages_own():
    stale = [path.name for path, text in start_scene.files().items() if path.read_text("utf-8") != text]
    assert not stale, "run python tools/start_scene.py"


def test_the_first_colour_android_shows_is_the_day_sky():
    styles = (ROOT / "android/app/src/main/res/values/styles.xml").read_text("utf-8")
    assert start_scene.skies()["day"]["t0"][1:] in styles
    assert 'android:theme="@style/Start"' in (ROOT / "android/app/src/main/AndroidManifest.xml").read_text("utf-8")


def test_the_same_hours_are_evening():
    assert "return hour < 4 || hour >= 17;" in SCENE
    assert [greeting_at(h) == "Good evening" for h in range(24)] == [h < 4 or h >= 17 for h in range(24)]


def test_the_river_stands_where_the_login_page_puts_it():
    sheet, tuck = (int(re.search(pattern, GATE)[1]) for pattern in
                   (r"\.phone \.gate-sheet \{ min-height:(\d+)px", r"min-height:\d+px; margin-top:-(\d+)px"))
    assert f"FOOT = {sheet - tuck};" in SCENE
    assert ".gate-art .rv-scene { position:relative; flex:none; width:138%; }" in GATE and "WIDTH = 1.38f;" in SCENE
    shore = re.search(r"--shore:([\d.]+)vw", GATE)[1]
    assert f"SHORE = {float(shore) / 100:g}f;" in SCENE
    sky = GATE[GATE.index(".gate-art::before"):]
    rises = [-int(sign + size) for sign, size in re.findall(r"var\(--shore\) ([-+]) (\d+)px", sky[:sky.index("}")])]
    assert "RISE = {" + ", ".join(map(str, rises)) + "};" in SCENE
    assert "LOGO_TOP = " + re.search(r"\.gate-logo \{[^}]*top:(\d+)px", GATE)[1] + ";" in SCENE
    assert re.search(r"translate:0 (\d+)px", RIVER)[1] == str(start_scene.EVENING_SUN)


def test_the_loading_screen_goes_as_soon_as_a_page_shows_or_cannot():
    """Its motion is never waited for: no timer holds it, and every road out of the start takes it away."""
    visible = MAIN[MAIN.index("public void onPageCommitVisible("):][:200]
    assert "letOpeningGo();" in visible
    assert "letOpeningGo();" in MAIN[MAIN.index("private void showTrouble()"):][:200]
    assert "letOpeningGo();" in MAIN[MAIN.index("private void finished("):][:900]
    failed = MAIN[MAIN.index("Python could not start"):MAIN.index("private void show(FrameLayout frame")]
    assert "frame.removeView(splash);" in failed and "systemBars.apply(SystemBars.START, SystemBars.START);" in failed
    assert "postDelayed" not in SCENE

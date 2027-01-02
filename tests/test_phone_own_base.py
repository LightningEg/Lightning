"""3AY4: the phone is its own shell. Its base template never extends or includes the PC base; one cached stylesheet holds
its parts in cascade order; a PC-only page opens "This is on your PC" instead of PC markup; the status bar takes the
app bar's colour."""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui import web
from lightning.ui.phone import router as phone_router
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium

TEMPLATES = Path(web.__file__).parent / "templates"


def test_the_phone_base_never_extends_or_includes_the_pc_base():
    text = (TEMPLATES / "phone" / "base.html").read_text()
    assert not re.search(r'\{%\s*(extends|include)\s+"(base|partials/layout)[^"]*"', text)
    assert 'extends "base.html"' not in text


def test_every_new_phone_screen_extends_a_base_that_hands_over_to_the_phone_frame():
    for name in ("home", "activity_home", "budget_flexible", "money", "money_accounts", "money_bills", "money_report",
                 "add_bills", "on_pc"):
        text = (TEMPLATES / "phone" / f"{name}.html").read_text()
        assert re.search(r'\{%\s*extends\s+"(phone/)?base\.html"', text), name


def test_the_phone_stylesheet_is_one_cached_bundle_in_cascade_order():
    parts = [p.replace("{rtl}", "") for p in web.PHONE_CSS]
    assert "style.css" not in parts   # 3AY4: the phone's bundle no longer carries the whole PC stylesheet
    assert parts.index("phone-base.css") < parts.index("phone.css") < parts.index("themes.generated.css")


def test_phone_base_is_current():
    """3AY4: phone-base.css holds the style.css rules that can match what reaches the phone. It is generated
    (tools/build_phone_base_css.py) and must be rebuilt when style.css changes or a phone page starts to use a PC class."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_phone_base_css", TEMPLATES.parents[2] / "tools" / "build_phone_base_css.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    current = (TEMPLATES.parent / "static" / "phone-base.css").read_text(encoding="utf-8")
    assert current == tool.render(), "phone-base.css is stale: run python tools/build_phone_base_css.py, then tools/build_rtl_css.js"


def test_a_pc_only_page_opens_this_is_on_your_pc(c, monkeypatch):
    monkeypatch.setattr(phone_router, "BEST_ON_PC", ("/checks",))
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    page = client.get("/checks")
    assert page.status_code == 200 and "This is on your PC" in page.text and "On your PC, open Settings, then choose Data checks." in page.text
    assert 'href="/money"' in page.text and "<table" not in page.text
    assert "Check that your recent edits are on the PC" in page.text
    prices = client.get("/pc", params={"for": "/investments/prices/markets?date=2026-11-27"})
    assert "On your PC, open Investments, choose Prices, then open Price files." in prices.text
    direct = client.get("/pc?return_to=/activity")
    assert 'class="phone-back" href="/activity"' in direct.text and "Open Lightning on your PC to continue." in direct.text
    assert 'class="phone-back" href="/money"' in client.get("/pc?return_to=//evil.example").text   # never an outside address


def test_no_page_is_pc_only_until_the_owner_says_so():
    assert phone_router.BEST_ON_PC == ()


@pytest.fixture
def phone_page(c):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-own-base-session", csrf="test-own-base-csrf")
    app = create_app(c)
    mount_phone(app)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    gate = SessionGate(app, session)
    gate.phone = True
    host = Host(lambda cfg: Guard(gate, cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
                page = browser.new_page(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True)
                page.goto(host.launch_url)
                page.goto(host.origin + "/money")
                yield page
    finally:
        host.stop()


def test_the_status_bar_takes_the_app_bars_colour_and_follows_a_theme_change(phone_page):
    page = phone_page
    first = page.evaluate("() => document.querySelector('meta[name=theme-color]')?.content")
    assert first and first.startswith("rgb(")
    page.evaluate("""() => { document.querySelector('.phone-appbar').style.background = 'rgb(10, 20, 30)';
        window.dispatchEvent(new CustomEvent('lightning:themechange', {detail: {id: 'x'}})); }""")
    page.wait_for_function("() => document.querySelector('meta[name=theme-color]').content === 'rgb(10, 20, 30)'")
    # A theme that mixes its colours (Cotton, Papyrus) computes to color(srgb 0.8 0.4 0.2): read as 0-255 it was black.
    page.evaluate("""() => { document.querySelector('.phone-appbar').style.background = 'color(srgb 0.8 0.4 0.2)';
        window.dispatchEvent(new CustomEvent('lightning:themechange', {detail: {id: 'x'}})); }""")
    page.wait_for_function("() => document.querySelector('meta[name=theme-color]').content === 'rgb(204, 102, 51)'")


def test_the_status_bar_follows_a_tab_swapped_in_without_a_reload(phone_page):
    """Owner's phone, 2026-12-29: Home's navy stayed above Spending. A tab's page is swapped in, so its colour is read again."""
    page = phone_page
    page.evaluate("window.stillHere = true")
    page.locator('.phone-tabbar a[href="/birdview/expenses"]').click()
    page.wait_for_function("() => document.title.startsWith('Spending')")   # the address changes at the tap, the page after it
    tag = "() => document.querySelector('meta[name=theme-color]').content"
    page.wait_for_function("""() => document.querySelector('meta[name=theme-color]').content
        === getComputedStyle(document.querySelector('.phone-appbar')).backgroundColor""", timeout=5000)
    assert page.evaluate("window.stillHere") is True, 'the tab must be swapped in, not loaded'
    swapped = page.evaluate(tag)
    page.reload()
    assert page.evaluate(tag) == swapped




def test_androids_own_strip_wears_what_stands_at_the_screens_foot(phone_page):
    """Owner, 2026-12-29: the strip under the tab bar was blue. What SystemBars.java asks the page for is the colour drawn
    on the page's last row: the tab bar in a light theme and a dark one, and a sheet's own foot where the tab bar is hidden."""
    import base64
    import json

    java = (Path(__file__).resolve().parents[1] / 'android/app/src/main/java/org/lightning/app/SystemBars.java').read_text()
    source = java[java.index('static final String READ = ') + 27:java.index('return (m?m.content')]
    read = ''.join(json.loads(part) for part in re.findall(r'"(?:[^"\\]|\\.)*"', source)) + "return foot||page;})()"
    page = phone_page

    def same(where):
        said = [int(n) for n in re.findall(r'\d+', page.evaluate(read))]
        shot = base64.b64encode(page.screenshot()).decode()
        drawn = page.evaluate("""async shot => {
            const bytes = Uint8Array.from(atob(shot), c => c.charCodeAt(0));
            const image = await createImageBitmap(new Blob([bytes], {type: 'image/png'}));
            const pen = new OffscreenCanvas(image.width, image.height).getContext('2d');
            pen.drawImage(image, 0, 0);
            return [...pen.getImageData(image.width >> 1, image.height - 2, 1, 1).data].slice(0, 3);
        }""", shot)
        assert len(said) == 3 and all(abs(a - b) <= 3 for a, b in zip(said, drawn)), (where, said, drawn)
        return said

    page.emulate_media(reduced_motion='reduce')
    assert same('tab bar') == [255, 255, 255]
    turned = "white => (getComputedStyle(document.querySelector('.phone-tabbar')).backgroundColor === 'rgb(255, 255, 255)') === white"
    page.evaluate("LightningTheme.set('nile')")
    page.wait_for_function(turned, arg=False)  # with reduced motion the colour turns a frame late, long on a busy machine
    assert max(same('tab bar in a dark theme')) < 80
    page.evaluate("LightningTheme.set('lightning-default')")
    page.wait_for_function(turned, arg=True)
    page.locator('.phone-tabbar .phone-add').click()
    page.wait_for_selector('dialog[open] .add-sea')
    page.wait_for_function("""() => !document.getAnimations().some(a => a.playState === 'running'
        && a.effect?.getComputedTiming().iterations !== Infinity)""")  # the sheet has risen
    assert same('the Add sheet') != [255, 255, 255]

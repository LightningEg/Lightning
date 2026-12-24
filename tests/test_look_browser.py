"""What the owner disliked on 2026-12-23 cannot come back: words or charts outside their tile, something to press that looks
like plain text, and gray or pale blue fields, strips and buttons. The measures are tools/look_check.py's; this walks the
main pages, and the tool alone walks every page (skills nothing-out-of-bounds, no-bare-text, no-gray-no-pale-blue)."""
import pytest

from tests.browser_support import require_chromium
from tools.look_check import PC_PAGES, open_sample, walk
from tools.phone_check import PAGES

MORE = ("/investments/holding/11?account=4", "/settings?section=budget", "/transactions?tag=eid&preset=all_time", "/plan/items/new?kind=BILL",
        "/accounts/add-transaction", "/explain/free-cash")


@pytest.mark.parametrize("phone, half", [(True, 0), (True, 1), (False, 0), (False, 1)])
def test_nothing_spills_nothing_is_bare_nothing_is_gray(c, monkeypatch, phone, half):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-22")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    host = open_sample(c, phone=phone)
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": 360 if phone else 1366, "height": 800}, is_mobile=phone, has_touch=phone)
            page.goto(host.launch_url)
            found, opened = walk(page, host.origin, "all", seeds=((PAGES if phone else PC_PAGES) + MORE)[half::2], follow=False)
    finally:
        host.stop()
    assert opened >= 12
    assert not found, found


FORMS = ("/accounts/1/convert", "/accounts/new", "/plan/purchases/new", "/plan/items/new?kind=BILL", "/budget/fill", "/investments/gold/new",
         "/accounts/1/transaction/new", "/settings?section=budget", "/no-such-page")


def test_a_form_opened_as_a_page_keeps_its_words(c, monkeypatch):
    """A pop-up's form also opens as a page (a link, a save that failed). It stands on a sheet, never on the bare deep sky,
    whose words are white: in the day theme its labels, titles and notes stay dark (found by eye, 2026-12-24)."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-22")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    host = open_sample(c, phone=True)
    pale = """() => [...document.querySelectorAll('.phone-content :is(label, legend, h2, .phone-note, .adrift h1, .adrift p)')]
      .filter(e => e.checkVisibility() && !e.closest('.phone-header, .btn, .rv-deep, .phone-txn-hero, .is-chosen, .phone-wells')
        && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))
      .filter(e => { const [r, g, b] = getComputedStyle(e).color.match(/[\\d.]+/g).map(Number); return r + g + b > 600; })
      .map(e => e.textContent.trim().slice(0, 40))"""
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True)
            page.goto(host.launch_url)
            lost = {}
            for path in FORMS:
                page.goto(host.origin + path)
                if words := page.evaluate(pale):
                    lost[path] = words
    finally:
        host.stop()
    assert not lost, lost


def test_chips_columns_and_colours_found_by_eye(c, monkeypatch):
    """Found by eye on every page before V2 shipped (2026-12-24): Buy's chips keep the page's side gap, a form's first sheet
    has no white strip above it, and the pages The month opens wear Spending's colour and go back to it. The day after payday,
    so the salary card shows."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    host = open_sample(c, phone=True)
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True)
            page.goto(host.launch_url)
            page.goto(host.origin + "/investments/new?kind=buy")
            assert page.locator(".phone-cat-chips a").first.bounding_box()["x"] >= 20
            page.goto(host.origin + "/plan/purchases/new")
            form, sheet = page.locator(".form-cards").bounding_box(), page.locator(".form-cards .phone-section").first.bounding_box()
            assert abs(form["y"] - sheet["y"]) < 1
            page.goto(host.origin + "/budget")   # the salary card's corner cut the S of its own title
            assert page.locator(".budget-payday").evaluate("e => getComputedStyle(e).overflow") == "visible"
            page.goto(host.origin + "/accounts/currencies")   # one of Investments' tabs, as on the PC
            assert page.locator(".phone-back").get_attribute("href") == "/investments"
            for path in ("/accounts/currencies", "/deposits/5", "/settings?section=targets", "/investments/prices"):
                page.goto(host.origin + path)
                assert "rv-sky-inv" in page.locator("body").get_attribute("class"), path
            for path in ("/spending/compare", "/spending/calendar", "/reports"):
                page.goto(host.origin + path)
                assert "rv-sky-spend" in page.locator("body").get_attribute("class"), path
                assert page.locator(".phone-back").get_attribute("href") == "/birdview/expenses/month", path
    finally:
        host.stop()


@pytest.mark.parametrize("width", [1100, 1366])
def test_a_bills_type_fits_its_column_on_the_pc(c, monkeypatch, width):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-22")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    host = open_sample(c, phone=False)
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": width, "height": 800})
            page.goto(host.launch_url)
            page.goto(host.origin + "/plan/items/new?kind=BILL")
            strip = page.locator(".plan-form .planner-mode-seg").first
            assert strip.evaluate("e => e.getBoundingClientRect().right <= e.closest('.field').getBoundingClientRect().right + 1")
    finally:
        host.stop()


@pytest.mark.parametrize("phone", [True, False])
def test_quiet_messages_and_sheets_wear_the_new_look(c, monkeypatch, phone):
    """#946's messages and sheets on V2 (found by eye, 2026-12-24): the message is round and inside the window, a sheet fills
    the phone's width and stands on its bottom edge, and its words read in the day theme and in Obsidian & Gold, whose dark
    tab ink had hidden every pop-up's title. On the PC a pop-up over an inner page keeps its title too."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    host = open_sample(c, phone=phone)
    width, height = (390, 844) if phone else (1280, 800)
    contrast = """(e) => {
      const n = (s) => { const k = document.createElement('canvas').getContext('2d', {willReadFrequently: true}); k.fillStyle = s; k.fillRect(0, 0, 1, 1);
        return [...k.getImageData(0, 0, 1, 1).data].slice(0, 3).map((v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); };
      const l = (s) => { const [r, g, b] = n(s); return .2126 * r + .7152 * g + .0722 * b; };
      let back = e; while (back && /rgba\\(.*, 0\\)|transparent/.test(getComputedStyle(back).backgroundColor)) back = back.parentElement;
      const [a, b] = [l(getComputedStyle(e).color), l(getComputedStyle(back || document.body).backgroundColor)].sort((x, y) => y - x);
      return (a + .05) / (b + .05); }"""
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=phone, has_touch=phone, reduced_motion="reduce")
            page.goto(host.launch_url)
            for theme in ("lightning-default", "royal-obsidian-gold"):
                page.goto(host.origin + "/")
                page.evaluate("t => document.documentElement.dataset.theme = t", theme)
                page.goto(host.origin + "/?msg=Saved.+Open+the+row+to+see+its+details.")
                message = page.locator(".flash:visible").first
                box = message.bounding_box()
                assert box["x"] >= (0 if phone else 240) and box["x"] + box["width"] <= width
                assert float(message.evaluate("e => parseFloat(getComputedStyle(e).borderTopLeftRadius)")) >= 20
                page.goto(host.origin + "/settings")
                page.evaluate("t => document.documentElement.dataset.theme = t", theme)
                page.locator("[data-sheet-open=delete-sheet]").click()
                page.locator("#delete-sheet .quiet-more > summary").click()
                box = page.locator("#delete-sheet").bounding_box()
                if phone:
                    assert box["x"] == 0 and box["width"] == width and abs(box["y"] + box["height"] - height) <= 1
                for words in page.locator("#delete-sheet :is(h2, p, label, button.btn, summary)").all():
                    assert words.evaluate(contrast) >= 4.5, (theme, words.inner_text())
            if not phone:
                page.goto(host.origin + "/accounts")
                page.locator("a[data-popup-open]:visible").first.click()
                title = page.locator(".popup-main h1")
                title.wait_for()
                assert title.evaluate("e => getComputedStyle(e).color") != "rgb(255, 255, 255)"
    finally:
        host.stop()

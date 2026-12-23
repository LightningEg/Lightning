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

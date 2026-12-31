"""A switch that saves by itself does so by a tap, on whichever page draws it: the account's ⋯ menu had no script of its
own, so its two switches flipped and nothing was saved (2026-12-31)."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright

from lightning.runtime.http import Host
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


def test_a_tap_on_a_switch_saves_it_once(c):
    executable = require_chromium()
    broker = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-09-01", "20000").id
    app = create_app(c)

    async def phone_app(scope, receive, send):
        scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)

    host = Host(lambda _: phone_app).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable)
            page = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True).new_page()
            posts = []
            page.on("request", lambda r: posts.append(r.url.removeprefix(host.origin)) if r.method == "POST" else None)

            def tap(path, switch, action, menu=""):
                page.goto(host.origin + path)
                if menu:
                    page.locator(menu).click()
                was = page.locator(switch).is_checked()
                with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith(action)):
                    page.locator(switch).click()
                page.wait_for_load_state()
                assert posts.count(action) == 1, posts
                page.goto(host.origin + path)
                assert page.locator(switch).is_checked() is not was

            account, more = f"/accounts/{broker}", "summary[aria-label='More actions']"
            tap(account, "#count-cash", f"{account}/spendable", more)
            tap(account, "#oldest-first", f"{account}/cost-method", more)
            assert c.accounts.get(broker).spendable is True and c.accounts.get(broker).cost_method == "fifo"
            tap("/settings", "#zakat-on", "/zakat/enabled")   # the page that had its own script still saves once
            browser.close()
    finally:
        host.stop()

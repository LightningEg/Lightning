"""One top bar on every phone page (owner, 2026-12-30; guideline C03.2): Search, Hide amounts and Settings, in that order
and the same place; Settings goes back to the page it was opened from, and that page's own settings lead it."""
import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app

PAGES = ("/home", "/birdview/expenses", "/plan", "/money", "/investments", "/budget", "/zakat", "/financial-health",
         "/activity", "/reimbursements", "/todo", "/search", "/accounts/1", "/accounts/add-transaction", "/categories",
         "/settings", "/settings/glossary")


@pytest.fixture
def phone(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-18")
    load_mohab_2026(c)
    from lightning.ui.phone.router import mount_phone
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def use_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)
    return TestClient(app)


def _bar(page):
    return page.split('<header class="phone-appbar">', 1)[1].split("</header>", 1)[0]


def _gear(page):
    return unescape(re.search(r'class="phone-icon" href="(/settings[^"]*)"', _bar(page)).group(1))


def _back(page):
    return unescape(re.search(r'class="phone-back" href="([^"]*)"', _bar(page)).group(1))


def test_every_page_ends_with_the_same_three_tools_and_has_a_name(phone):
    for path in PAGES:
        bar = _bar(phone.get(path).text)
        tools = re.findall(r'class="phone-icon"[^>]*aria-label="([^"]*)"', bar)
        assert tools[-3:] == ["Search", "Hide amounts", "Settings"], (path, tools)
        assert tools[:-3] in ([], ["Ask AI about this page"]), (path, tools)
        assert re.search(r'class="phone-appbar-title"[^>]*>\s*[^<\s]', bar), f"{path} has no name"


def test_settings_goes_back_to_the_page_it_was_opened_from(phone):
    for path, slot in (("/home", "/"), ("/birdview/expenses?month=2026-11", "/birdview/expenses"), ("/plan", "/plan"),
                       ("/activity", "/money")):
        page = phone.get(_gear(phone.get(path).text)).text
        assert _back(page) == path
        assert f'class="phone-tab is-chosen" href="{slot}"' in page, path
        inner = phone.get("/categories?return_to=%2Fsettings").text   # a page inside Settings, then ‹ to it
        assert _back(inner) == "/settings" and _gear(inner) == "/settings"
        assert f'class="phone-tab is-chosen" href="{slot}"' in inner, path
        assert _back(phone.get("/settings").text) == path


def test_a_page_opened_from_another_keeps_its_way_back_through_settings(phone):
    opened = phone.get("/transactions/10", headers={"referer": "http://testserver/budget"}).text
    assert _back(opened) == "/budget"
    again = _back(phone.get(_gear(opened)).text)
    assert _back(phone.get(again, headers={"referer": "http://testserver/settings"}).text) == "/budget"


def test_the_pages_own_settings_lead_settings(phone):
    for path, own in (("/budget", "/settings?section=budget"), ("/investments", "/investments/assets"),
                      ("/investments/prices", "/investments/prices/markets")):
        page = unescape(phone.get(_gear(phone.get(path).text)).text)
        assert f'href="{own}"' in page.split("phone-profile-card", 1)[1].split("everyday-heading", 1)[0], path
    page = phone.get(_gear(phone.get("/home").text)).text
    assert "phone-section" not in page.split("phone-profile-card", 1)[1].split("everyday-heading", 1)[0].rsplit("<section", 1)[0]


def test_settings_never_goes_back_outside_the_app(phone):
    assert _back(phone.get("/settings?return_to=https://example.com/x").text) == "/money"

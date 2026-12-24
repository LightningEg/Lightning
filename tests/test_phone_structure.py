"""IV-11AJ1: one phone structure. A tab row only on a section's own tab pages (C03.3), the page's name in the
app bar with ‹ on every page below a slot's top (C03.2, C03.4), never a second visible title under it, and
form amounts that start whole (A16)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.web import _phone_back, _prefill, create_app
from conftest import *  # noqa: F401,F403  (fixtures)

# Forms and details reached from Plan, Money, Settings, Budget and Investments: none of them is a tab page.
INNER = ("/plan/items/4/edit", "/plan/purchases/new", "/payday", "/accounts/1/convert", "/accounts/new",
         "/accounts/1/edit", "/accounts/1/reconcile", "/rules/new", "/transactions/10", "/investments/new?kind=buy",
         "/investments/assets/new", "/budget/fill", "/settings/licences", "/exports/all", "/catch-up",
         "/reimbursements", "/analysis/category/11")
# A section's own tab pages keep their row.
TAB_PAGES = ("/plan/recurring", "/plan/loans", "/plan/reserves", "/investments/planner",
             "/investments/prices", "/accounts/currencies", "/spending/calendar", "/reports")
# V2 (owner's mockup, 2026-12-23): a main page opens on its answer, with no tab row and no way back; its tabs are pages below.
MAIN_PAGES = ("/home", "/birdview/expenses", "/plan", "/money", "/investments")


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


def _bar(page: str) -> str:
    return page.split('<header class="phone-appbar">', 1)[1].split("</header>", 1)[0]


def test_inner_pages_have_back_their_name_and_no_tab_row(phone):
    for path in INNER:
        response = phone.get(path)
        assert response.status_code == 200, path
        page = response.text
        assert "section-tabs" not in page, f"{path} shows a tab row"
        bar = _bar(page)
        assert 'class="phone-back"' in bar, f"{path} has no ‹"
        title = re.search(r'class="phone-appbar-title"[^>]*>([^<]*)<', bar)
        assert title and title.group(1).strip(), f"{path} has no name in its app bar"


def test_a_sections_own_tab_pages_keep_their_row(phone):
    for path in TAB_PAGES:
        page = phone.get(path).text
        assert "section-tabs" in page, f"{path} lost its tab row"
        assert 'class="phone-back"' in _bar(page), f"{path} has no ‹"
    for path in MAIN_PAGES:
        page = phone.get(path).text
        assert "section-tabs" not in page and 'class="rv-head' in page, path
        assert ('class="phone-back"' in _bar(page)) == (path == "/investments"), path   # Investments opens from Money


def test_the_page_name_moves_from_the_header_to_the_app_bar(phone):
    page = phone.get("/plan/items/4/edit").text
    assert ">Edit WE Internet<" in _bar(page)
    page = phone.get("/rules/new").text
    assert 'class="phone-back"' in _bar(page) and ">Add a rule<" in _bar(page)


def test_a_transaction_is_named_by_its_kind_with_local_time_and_whole_amounts(phone):
    page = phone.get("/transactions/10").text
    bar = _bar(page)
    assert "OUT-" not in bar and ">Activity<" in bar
    assert "UTC" not in page.split("<main", 1)[1].split("</dl>", 1)[0]


def test_back_goes_to_the_page_above():
    class R:
        def __init__(self, path):
            self.url = type("U", (), {"path": path})()
            self.query_params = {}
            self.app = type("A", (), {"state": type("S", (), {})()})()
    assert _phone_back(R("/plan")) == "" and _phone_back(R("/home")) == ""
    assert _phone_back(R("/transactions/10")) == "/activity"
    assert _phone_back(R("/spending/calendar")) == "/birdview/expenses/month"  # V2: The month opens it, as Compare and Reports


def test_prefill_drops_only_a_trailing_zero_fraction():
    assert _prefill("650.00") == "650" and _prefill("50,000.00") == "50,000"
    assert _prefill("22.50") == "22.50" and _prefill(None) == "" and _prefill("") == ""

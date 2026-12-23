"""IV-11AK (owner, 2026-12-19): small elements are styled, not typed. A phone line marks its own latest and lowest
points instead of a sentence above it, and a fact with a figure is a soft-well row, not a footnote."""
import re

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials
from lightning.ui import charts

from test_profile_app import create, token


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    folder = tmp_path_factory.mktemp("small_elements")
    cfg = Credentials("http://127.0.0.1:9864")
    app = profile_app(cfg, folder / "docs", devices=Devices(folder / "app", port=0), phone=True)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as browser:
        browser.get("/__launch", params={"code": cfg.launch_code})
        create(browser)
        page = browser.get("/")
        browser.post("/sample/mohab-2026", data={"__session": token(page.text, "__session")})
        yield browser


def test_the_sparkline_knows_its_lowest_point():
    sp = charts.sparkline([10, 4, 7, 12])
    assert sp["low"] == (4 + 92 / 3, 90.0) and sp["last"][1] == 10.0


def test_the_savings_line_marks_its_latest_and_lowest_month(phone):
    html = phone.get("/financial-health").text
    card = html[html.index('id="health-over-time-heading"'):]
    card = card[:card.index("</section>")]
    assert ">Savings rate</h2>" in card and "over time" not in card.split("</h2>")[0]
    assert card.count('class="spark-dot is-latest"') == 1 and card.count('class="spark-dot is-low"') == 1
    assert re.search(r'Latest · \w+ \d{4}</span><span><i class="is-low"', card)
    assert "<summary>Show the months</summary>" in card and 'class="phone-note"' not in card  # no sentence above


def test_held_for_others_is_a_fact_row_that_opens_its_page(phone):
    html = phone.get("/money").text
    row = re.search(r'<a class="rv-other[^"]*"[^>]*href="/money-from-others\?return_to=/money"[^>]*>.*?</a>', html, re.S)
    assert row and "Held for others" in row.group(0) and re.search(r'<bdi class="fig">[\d,]+</bdi>', row.group(0))
    assert "Includes" not in row.group(0) and "rv-go" in row.group(0)


def test_the_transaction_sheet_names_the_category_alone(phone):
    html = phone.get("/transactions/7/sheet").text
    body = html[html.index("<small>Category</small>"):]
    assert body.split("</b>")[0].endswith("<b>Food &amp; groceries")  # A16: no "L1 › L2"


@pytest.fixture(scope="module")
def pc(tmp_path_factory):
    folder = tmp_path_factory.mktemp("small_elements_pc")
    cfg = Credentials("http://127.0.0.1:9865")
    app = profile_app(cfg, folder / "docs", devices=Devices(folder / "app", port=0))
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as browser:
        browser.get("/__launch", params={"code": cfg.launch_code})
        create(browser)
        page = browser.get("/")
        browser.post("/sample/mohab-2026", data={"__session": token(page.text, "__session")})
        yield browser


def test_a_sheet_opened_by_its_address_gets_the_page_frame(pc):
    direct = pc.get("/budget/category/5/sheet", params={"month": "2026-12"}).text
    head = direct[direct.index('<div class="topbar'):direct.index('<div class="topbar-main">') + 300]
    assert 'href="/budget?month=2026-12"' in head and "<h1>Food &amp; groceries</h1>" in head
    assert 'id="app-popup-title"' not in direct  # one title, in the header
    popup = pc.get("/budget/category/5/sheet", params={"month": "2026-12"}, headers={"X-Lightning-Popup": "1"}).text
    assert 'id="app-popup-title">Food &amp; groceries</h2>' in popup and "<h1>Food" not in popup
    assert 'class="btn page-back"' not in popup


def test_a_bill_sheet_opened_by_its_address_goes_back_to_recurring(pc):
    page = pc.get("/plan/recurring").text
    href = re.search(r'href="(/plan/items/\d+/sheet)[^"]*"', page).group(1)
    direct = pc.get(href).text
    assert 'class="btn page-back" href="/plan/recurring"' in direct and 'id="app-popup-title"' not in direct

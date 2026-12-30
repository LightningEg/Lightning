"""Searching investments (Mohamed, 2026-12-30): Add's Invest list, New investment and the top search find one by its ticker, its
name in English or Arabic, part of a word, its words in any order, or misspelt, also typed on a keyboard that composes its text."""
from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from lightning.assets.catalog import arabic_names, instruments
from lightning.runtime.http import Host
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import add_invest
from lightning.ui.search_index import matches
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture
def owned(c):
    broker = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-05-01", "90000", institution="THNDR")
    ids = {}
    for name, kind, symbol in (("Commercial International Bank - Egypt", "STOCK", "COMI"), ("Fawry For Banking Technology", "STOCK", "FWRY"),
                               ("Eastern Company", "STOCK", "EAST"), ("Edita Food Industries", "STOCK", "EFID"), ("Juhayna", "STOCK", "JUFO"),
                               ("Talaat Moustafa Group", "STOCK", "TMGH"), ("Azimut Gold", "FUND.GOLD", "AZG"),
                               ("Cloud Travel", "FUND.CLOUD", "CLOUD-TRAVEL"), ("Cloud Emergency", "FUND.CLOUD", "CLOUD-EMERGENCY")):
        asset = c.assets.create_investment(name, kind, symbol)
        c.investments.buy_total("2026-05-05", broker.id, asset.id, "10", "1000")
        ids[name] = asset.id
    return ids


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def use_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)
    return app


def _owned(c, typed):
    names = {r["key"]: r["short"] for r in add_invest.holdings(c)}
    return [names[key] for key in add_invest.find(c, typed)["owned"]]


@pytest.mark.parametrize("typed, short", [
    ("comi", "COMI"), ("COMI", "COMI"), ("international bank", "COMI"), ("bank commercial", "COMI"), ("comercial", "COMI"),
    ("التجاري الدولي", "COMI"), ("تجاري", "COMI"), ("فوري", "FWRY"), ("طلعت مصطفي", "TMGH"), ("juhay", "JUFO"), ("دهب", "AZG"),
    ("Cloud T", "Cloud Travel"), ("cloudtravel", "Cloud Travel"), ("travel", "Cloud Travel"), ("cash", "THNDR"), ("كاش", "THNDR")])
def test_what_you_own_is_found(c, owned, typed, short):
    assert _owned(c, typed) == [short]


def _clouds(c, *kept):
    broker = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-05-01", "90000", institution="THNDR")
    for name, kind, symbol in kept:
        c.investments.buy_total("2026-05-05", broker.id, c.assets.create_investment(name, kind, symbol).id, "10", "1000")


@pytest.mark.parametrize("typed", ("thndr cloud", "thndr clour", "Cloud THNDR", "ثاندر كلاود"))
def test_a_cloud_is_found_by_its_broker_and_type_whatever_its_name(c, typed):
    _clouds(c, ("Travel", "FUND.CLOUD", "TRAVEL"), ("THNDR Cloud M", "FUND.CLOUD", "THNDRM"), ("Savings", "FUND.CLOUD", "CLOUD"),
            ("Fawry", "STOCK", "FWRY"), ("Azimut Gold", "FUND.GOLD", "AZG"))
    assert set(_owned(c, typed)) == {"Travel", "THNDR Cloud M", "Savings"}


@pytest.mark.parametrize("typed", ("thndr cloud", "thndr clour", "clour", "كلاود"))
def test_with_no_cloud_yet_the_search_leads_to_making_one(c, typed):
    _clouds(c, ("Fawry", "STOCK", "FWRY"))
    answer = add_invest.find(c, typed)
    assert answer["owned"] == [] and answer["new"]["name"] == typed
    form = TestClient(create_app(c)).get(answer["new"]["href"]).text
    assert f'value="{typed}"' in form and re.search(r'value="FUND.CLOUD" selected', form)


def test_what_you_do_not_own_is_found_in_either_language(c, owned):
    for typed in ("etel", "Telecom Egypt", "egypt telecom", "telcom egypt", "المصرية للاتصالات"):
        assert add_invest.find(c, typed)["found"][0]["short"] == "ETEL", typed
    assert add_invest.find(c, "zzzqq") == {"owned": [], "found": [], "new": {"name": "zzzqq", "href": "/investments/assets/new?name=zzzqq&then=buy"}}


def test_the_top_search_opens_the_investment_itself(c, owned):
    for typed in ("COMI", "bank commercial", "التجاري الدولي"):
        row = next(r for r in matches(c, typed) if r["kind"] == "Investment")
        assert row["href"].startswith(f"/investments/holding/{owned['Commercial International Bank - Egypt']}?account="), typed


def test_the_new_investment_field_knows_the_arabic_name(c):
    client = TestClient(create_app(c))
    choices = [{"id": i["ticker"], "label": i["name"], "code": i["ticker"], "context": ""} for i in instruments() if i["mic"] == "XCAI"]
    session = re.search(r'name="lightning-session" content="([^"]*)"', client.get("/").text)
    for typed in ("فوري", "fawry", "Fwry"):
        ids = client.post("/search/picker", data={"q": typed, "kind": "Investment", "choices": json.dumps(choices),
                                                  "__session": session.group(1) if session else ""}).json()["ids"]
        assert ids[0] == "FWRY", typed


def test_every_arabic_name_is_of_a_listed_ticker():
    assert set(arabic_names()) <= {i["ticker"].upper() for i in instruments()}


def test_the_list_filters_as_an_android_keyboard_composes(c, owned):
    """Android's keyboard sends a composition, never a key press: the list has to follow the text itself."""
    pytest.importorskip("playwright")  # the release run has no browser; the pull request checks do
    from playwright.sync_api import sync_playwright

    host = Host(lambda _: _phone(c)).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=require_chromium(), args=["--no-sandbox"])
            context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            page = context.new_page()
            page.goto(host.origin + "/add/invest")
            keyboard = context.new_cdp_session(page)
            box = page.locator('[data-pane="own"] [data-find]')
            shown = "() => [...document.querySelectorAll('[data-own-list] > :is([data-holding], p)')].filter((e) => e.offsetParent)" \
                    ".map((e) => (e.querySelector('span:not(.add-face)') || e).firstChild.textContent)"
            for typed, expected in (("juhay", ["JUFO"]), ("فوري", ["FWRY"]), ("bank commercial", ["COMI"]), ("Cloud T", ["Cloud Travel"]),
                                    ("comercial inter", ["COMI"]), ("zzzqq", ["Nothing matches."])):
                box.fill("")
                box.focus()
                for end in range(1, len(typed) + 1):
                    keyboard.send("Input.imeSetComposition", {"text": typed[:end], "selectionStart": end, "selectionEnd": end})
                page.wait_for_function(f"([want]) => JSON.stringify(({shown})().slice(0, want.length)) === JSON.stringify(want)", arg=[expected], timeout=5000)
                keyboard.send("Input.insertText", {"text": typed})
            page.get_by_text("Add “zzzqq”").tap()
            page.wait_for_selector("input[name=name]")
            assert page.input_value("input[name=name]") == "zzzqq"
            page.fill("#instrument-search", "my cloud")
            page.locator("#instrument-results button").tap()
            assert (page.input_value("input[name=name]"), page.input_value("#class_code")) == ("my cloud", "FUND.CLOUD")
            browser.close()
    finally:
        host.stop()

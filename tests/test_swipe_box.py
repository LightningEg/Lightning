"""The swipe box and the balance on Home (owner, 2026-12-24; guideline C07.4, C11.1): charts that answer one kind of
question share one box on the phone, turned by a swipe or a tap on a name, and stay sheets side by side on the PC."""
from __future__ import annotations

import html as html_module
import json
import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.pc import mount_pc
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium
from tests.test_fewer_taps import _as_phone
from tests.payees import own_payee

DAY = "2026-10-04"


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        patch.setenv("LIGHTNING_TODAY", DAY)
        c = build(tmp_path_factory.mktemp("swipe") / "t.db")
        load_mohab_2026(c)
        clients = {}
        for name, mount in (("phone", mount_phone), ("pc", mount_pc)):
            app = create_app(c)
            mount(app)
            clients[name] = TestClient(_as_phone(app) if name == "phone" else app)
        yield c, clients
        c.db.close()


def _text(part: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|[⁦⁩]", " ", part))


def _cards(page: str) -> list[tuple[str, str]]:
    """Each box's names in order: (the heading it goes to, its words)."""
    return re.findall(r'data-card="([^"]+)"[^>]*>([^<]+)<', page)


# ---------------------------------------------------------------- Home
@pytest.mark.parametrize("surface", ["phone", "pc"])
def test_home_says_what_is_in_your_accounts_beside_safe_to_spend(sample, surface):
    from datetime import date

    from lightning.ui.phone.screens import home
    c, clients = sample
    screen = home.build(c, date.fromisoformat(DAY))
    page = clients[surface].get("/").text
    card = page.split('class="rv-pills has-safe has-cash"', 1)[1].split("Can I afford it?", 1)[0]
    assert f"Cash and banks {screen.accounts_total:,.0f}" in _text(card) and 'href="/money/accounts"' in card
    assert f"Safe to spend {screen.safe:,.0f}" in _text(card)


def test_until_payday_and_coming_up_share_a_box_on_the_phone_only(sample):
    phone, pc = (sample[1][name].get("/").text for name in ("phone", "pc"))
    assert _cards(phone) == [("until-heading", "Until payday"), ("ahead-heading", "Coming up")]
    box = phone.split("rv-swipe", 1)[1]
    assert box.count('class="rv-card ') == 2 and all(f'id="{key}"' in box for key, _ in _cards(phone))
    assert "rv-swipe" not in pc and "rv-card " not in pc and "phone-charts.js" not in pc
    assert pc.index('id="until-heading"') < pc.index('id="ahead-heading"') < pc.index('id="latest-heading"')


def test_a_day_read_off_the_line_adds_up(sample):
    """What a finger reads is the server's own: each day so far, what was spent by then and what it left."""
    from datetime import date

    from lightning.ui import river
    c, clients = sample
    everyday = c.forecaster.everyday(DAY[:7], date.fromisoformat(DAY))
    days = river.burn(everyday)["days"]
    assert [d["date"] for d in days] == [f"{DAY[:7]}-{n:02d}" for n in range(1, everyday.day + 1)]
    assert days[-1]["left"] == everyday.everyday_left
    assert len({d["left"] + d["spent"] for d in days}) == 1
    points = json.loads(html_module.unescape(re.search(r'data-read="([^"]+)"', clients["phone"].get("/").text)[1]))
    assert len(points) == len(days) and _text(points[-1][4]).strip() == f"{everyday.everyday_left:,.0f}"


def test_latest_marks_what_a_bank_message_recorded(c, setup):
    accounts, _ = setup
    own_payee(c, "Uber", c.categories.get_by_code("EXP.PERSONAL.TRANSPORT").id)
    c.sms_imports.assign("2093", accounts["cib"].id)
    message = ("تم خصم 147.87 EGP من بطاقة الخصم المباشر رقم 2093 عند Uber                  Dow يوم 03/10/26 "
               "الساعه 11:13 المتاح 3512.40")
    assert c.sms_imports.read([("NBE", message, datetime(2026, 10, 3, 11, 13))])["saved"] == 1
    saved = c.transactions.get_by_ref(c.sms_imports.saved()[0]["ref"])
    others = [row.txn_id for row in c.reporting.register_page(None, "1900-01-01", "9999-12-31", 1, 30)[0]]
    assert c.linked.from_sms(others) == {saved.id}
    assert c.linked.from_sms(()) == frozenset()


# ---------------------------------------------------------------- Spending
SPENT = "/birdview/expenses?period=month&month=2026-10"
NAMES = [("where-heading", "Where"), ("against-heading", "Pace"), ("days-heading", "Days"), ("who-heading", "Who"), ("months-heading", "Months")]


def _card(page: str, heading: str) -> str:
    return page.split(f'id="{heading}"', 1)[1].split('class="rv-card ', 1)[0]


def test_the_months_charts_share_one_box_on_the_phone(sample):
    """Five charts, one screen: where it went first, and Left in limits, which is never behind a swipe, under the box."""
    phone, pc = (sample[1][name].get(SPENT).text for name in ("phone", "pc"))
    assert _cards(phone) == NAMES
    assert phone.count('class="rv-card ') == 5 and phone.index("rv-swipe") < phone.index('id="limits-heading"')
    assert "rv-swipe" not in pc and "rv-card " not in pc
    september = sample[1]["phone"].get(SPENT.replace("2026-10", "2026-09")).text
    assert _cards(september) == NAMES and pc.index('id="limits-heading"') < pc.index('id="where-heading"') < pc.index('id="against-heading"')
    for heading, way in (("where-heading", "/birdview/expenses/month?"), ("against-heading", "/birdview/expenses/categories?"),
                         ("days-heading", "/spending/calendar?"), ("who-heading", "/birdview/expenses/payees?"), ("months-heading", "/spending/compare?")):
        assert way in _card(september, heading), heading
    whole_year = sample[1]["phone"].get("/birdview/expenses?period=ytd").text
    assert "rv-swipe" not in whole_year and 'id="where-heading"' in whole_year


def test_the_box_says_what_the_pages_behind_it_say(sample):
    """Each month is its own page's Spent, the movers and the rest add up to the difference, and the names to what was spent."""
    from lightning.reporting.spending import against, months_spent
    from lightning.core.dates import parse_month
    from lightning.core.money import fmt
    c, clients = sample
    months = months_spent(c.reporting, "2026-10")
    assert [r["month"] for r in months["rows"]][-1] == "2026-10" and len(months["rows"]) > 2
    for row in months["rows"]:
        assert row["value"] == c.reporting.cash_flow(*parse_month(row["month"])).spent, row["month"]
    before = [c.reporting.cash_flow(*parse_month(f"2026-{n:02d}")).spent for n in range(4, 10)]
    assert months["usual"] == sum(before) / 6
    assert f"{fmt(months['usual'], 0)} in a usual month" in _text(_card(clients["phone"].get(SPENT).text, "months-heading"))
    first, last = parse_month("2026-09")
    versus = against(c.reporting, first, last, top=2)
    assert len(versus["changes"]) == 2 and sum(r["diff"] for r in versus["changes"]) + versus["rest"] == versus["diff"]


def test_a_day_read_off_the_pace_line_names_both_months(sample):
    from lightning.core.dates import parse_month
    from lightning.core.money import fmt
    from lightning.reporting.spending import against
    from lightning.reporting.spending_parts import split
    c, clients = sample
    everyday = split(c.reporting, c.schedules.view().bill_payments())["everyday"]     # rent and the bills are apart (owner, 2026-12-28)
    versus = against(everyday, *parse_month("2026-09"))
    page = clients["phone"].get("/birdview/expenses?period=month&month=2026-09").text
    points = json.loads(html_module.unescape(re.search(r'data-read="([^"]+)"', _card(page, "against-heading"))[1]))
    assert len(points) == 30 and _text(points[9][2]).strip().startswith("10 Sep")
    assert _text(points[9][3]).strip() == f"August by then: {fmt(versus['then'][9], 0)}" and _text(points[9][4]).strip() == fmt(versus["now"][9], 0)
    usual = clients["phone"].get("/birdview/expenses?period=month&month=2026-09&against=usual").text
    assert "Your usual by then:" in html_module.unescape(_card(usual, "against-heading"))


def test_a_categorys_own_page_has_no_who(sample):
    """A payee's figure is all they got, not the category's part of it, so the box leaves it out there."""
    c, clients = sample
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    page = clients["phone"].get(f"{SPENT}&category_id={food.id}").text
    assert "who-heading" not in page and ("months-heading", "Months") in _cards(page)


# ---------------------------------------------------------------- under a finger
def _touch(page, session, start, end, y, hold=0, lift=True):
    send = lambda kind, points: session.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})  # noqa: E731
    send("touchStart", [{"x": start, "y": y}])
    page.wait_for_timeout(hold)
    for step in range(1, 11):
        if start != end:
            send("touchMove", [{"x": start + (end - start) * step / 10, "y": y}])
            page.wait_for_timeout(16)
    if lift:
        send("touchEnd", [])


NAMED = """name => { const box = document.querySelector('.rv-swipe'), strip = box.querySelector('.rv-cards');
  return box.querySelector('[aria-current]').dataset.card === name
    && Math.abs(Math.abs(strip.scrollLeft) - strip.clientWidth * [...box.querySelectorAll('[data-card]')].findIndex(b => b.dataset.card === name)) < 2; }"""


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_a_swipe_turns_the_box_and_a_hold_reads_the_line(tmp_path, monkeypatch, locale):
    executable = require_chromium()
    from playwright.sync_api import sync_playwright

    from tools.look_check import open_sample
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", DAY)
    c = build(tmp_path / "swipe.db")
    host = open_sample(c, phone=True)
    c.settings.set("locale", locale)
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=executable) as browser:
            context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            context.new_page().goto(host.launch_url)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(host.origin + "/")
            page.evaluate("document.querySelector('.rv-swipe').scrollIntoView({block: 'center'})")
            session = context.new_cdp_session(page)
            title = page.locator("#until-heading")
            named, plot = title.inner_text(), page.locator(".rv-card .rv-plot").first.bounding_box()
            y, onward = plot["y"] + 50, (300, 60) if locale == "en" else (60, 300)
            _touch(page, session, plot["x"] + 4, plot["x"] + 8, y, hold=420, lift=False)
            assert title.inner_text() != named and page.locator(".rv-read").count() == 1
            session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_function("name => document.querySelector('#until-heading').innerText === name", arg=named)
            assert page.evaluate(NAMED, "until-heading") and page.locator(".rv-read").count() == 0
            _touch(page, session, *reversed(onward), y)              # past the first card: not the browser's "back"
            page.wait_for_timeout(400)
            assert page.url == host.origin + "/" and page.evaluate(NAMED, "until-heading")
            _touch(page, session, *onward, y)                       # a plain slide is the swipe, even on a chart
            page.wait_for_function(NAMED, arg="ahead-heading")
            assert "rv-p" in page.locator(".rv-swipe").get_attribute("class").split()
            page.locator("[data-card=until-heading]").tap()          # and a name does the same without one
            page.wait_for_function(NAMED, arg="until-heading")
            page.locator("[data-card=ahead-heading]").tap()
            page.wait_for_function(NAMED, arg="ahead-heading")
            page.locator(".rv-card .rv-other").tap()
            page.wait_for_url("**/plan")
            page.locator(".rv-swipe").wait_for(state="detached")
            page.go_back()
            page.locator(".rv-swipe [aria-current]").wait_for()
            page.wait_for_function(NAMED, arg="ahead-heading")       # coming back opens the card that was open
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.goto(host.origin + SPENT)                           # Spending: the switch keeps the chart, a new visit does not
            page.locator("[data-card=against-heading]").tap()
            page.wait_for_function(NAMED, arg="against-heading")
            page.locator(".rv-card a[href*='against=usual']").tap()
            page.wait_for_url("**against=usual**")
            page.wait_for_function(NAMED, arg="against-heading")
            gaps = page.evaluate("""() => [...document.querySelectorAll('.rv-card')].map(card => {
                const way = card.lastElementChild, above = way.previousElementSibling;
                return way.getBoundingClientRect().top - above.getBoundingClientRect().bottom; })""")
            assert len(gaps) == 5 and max(gaps) < 170, gaps      # every chart grows to the box: no half-empty card (owner, 2026-12-28)
            strip = page.locator(".rv-swipe > .rv-seg")
            assert strip.evaluate("e => [...e.children].every(b => b.scrollWidth <= b.clientWidth) && e.scrollWidth <= e.clientWidth")
            page.goto(host.origin + "/")
            page.goto(host.origin + SPENT)
            page.wait_for_function(NAMED, arg="where-heading")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not errors
    finally:
        host.stop()
        c.db.close()

"""The Investments tab on a phone (V2, owner 2026-12-23: "look at investment again"): Worth today and the period's result
lead, one small line for the savings and investing rates, then Your mix against its targets, What you gained, What you
hold (the biggest few, every one behind it by kind or by place) and the brokers. The figures are the PC's."""
import calendar
import html as html_lib
import re
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials
from lightning.core.dates import today
from lightning.ui.phone.presenters.investments import _phone_verdict, _signed_percent
from lightning.ui.periods import Period
from lightning.ui.phone.screens import invest
from lightning.investments.views import whole_shares

from test_profile_app import create, token
from tests.screens import said


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    folder = tmp_path_factory.mktemp("phone_invest")
    cfg = Credentials("http://127.0.0.1:9863")
    app = profile_app(cfg, folder / "docs", devices=Devices(folder / "app", port=0), phone=True)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as browser:
        browser.get("/__launch", params={"code": cfg.launch_code})
        create(browser)
        page = browser.get("/")
        browser.post("/demo", data={"__session": token(page.text, "__session")})
        yield browser


def _months_ago(n: int) -> tuple[str, str]:
    """(yyyy-mm, its last day) of the month n months before this one."""
    now = today()
    index = now.year * 12 + now.month - 1 - n
    year, month = divmod(index, 12)
    return f"{year}-{month + 1:02d}", f"{year}-{month + 1:02d}-{calendar.monthrange(year, month + 1)[1]:02d}"


def test_the_answer_leads_and_the_four_questions_follow_in_order(phone):
    html = phone.get("/investments").text
    marks = ['data-fig="invested"', 'class="rv-pills"', 'id="mix-heading"', 'id="gained-heading"', 'id="holdings-heading"']
    assert [html.index(m) for m in marks] == sorted(html.index(m) for m in marks)
    head = html.split('class="rv-head"', 1)[1].split("</header>", 1)[0]
    assert "Worth today" in head and re.search(r'class="rv-say"><b>[+−][\d,]+ this month', head)
    assert 'href="/investments/planner"' in head and 'href="/investments/prices"' in head
    assert 'data-popup-open href="/investments/add"' in html or 'href="/investments/add" data-popup-open' in html  # IV-11AL2: every kind, not only a buy
    assert "<table" not in html


def test_what_came_in_is_one_bar_that_adds_up_to_100(phone):
    """Owner, 2026-12-29: two rates of different bases side by side confused; one bar shares what came in."""
    for path in ("/investments", "/birdview/expenses/month"):
        for params in ({}, {"period": "ytd"}):
            head = phone.get(path, params=params).text.split('class="rv-head', 1)[1].split("</header>", 1)[0]
            assert "Invested of that" not in head and 'data-fig="savings_rate"' not in head
            if 'class="rv-went"' not in head:   # nothing kept in the period: no bar, never a 0%
                continue
            words = head.split('class="rv-went"', 1)[1].split("</ul>", 1)[0]
            assert sum(int(n) for n in re.findall(r'<b class="fig">(\d+)%', words)) == 100
            assert "Of what came in so far" in words


@pytest.mark.parametrize("period, when", [("ytd", "this year"), ("all", "since your first record")])
def test_the_other_ranges_read_in_words(phone, period, when):
    html = phone.get("/investments", params={"period": period}).text
    assert re.search(r'class="rv-say"><b>[+−][\d,]+ ' + when, html)
    # IV-11M8 (mockup v2.0): the period is chosen in the stepper's sheet now, not under the chart
    assert re.search(r'class="phone-row is-chosen"[^>]*name="period" value="' + period + '"', html)


def test_a_past_month_names_the_month_and_the_day_it_is_valued(phone):
    month, last_day = _months_ago(1)
    html = phone.get("/investments", params={"period": "month", "month": month}).text
    assert re.search(r'class="rv-say"><b>[+−][\d,]+ in ' + said(month).split()[0], html) and "Worth on" in html and "Worth today" not in html


def test_what_you_hold_lists_the_biggest_then_the_rest_as_one_figure(phone):
    section = lambda html: html.split('id="holdings-heading"')[1].split("</section>")[0]  # noqa: E731
    row = r'<a class="rv-row[^"]*"[^>]*href="(/investments/holding/[^"]+|/accounts/[^"]+)"'
    short = section(phone.get("/investments").text)
    assert 1 <= len(re.findall(row, short)) <= invest.SHOWN
    assert re.search(r'<small class="is-(good|bad)"><bdi>[+−][\d,]+</bdi> · <bdi dir="ltr">[+−][\d.]+%</bdi></small>', short)  # what it gained since you bought, under its value
    more = re.search(r'<a class="rv-other[^"]*"[^>]*href="(/investments\?[^"]*holdings=all)"', short)
    assert more and "more" in short
    full = phone.get(html_lib.unescape(more.group(1))).text
    listed = full.split('class="rv-stack"', 1)[1].split('<nav class="phone-tabbar"', 1)[0]
    count = int(re.search(r"(\d+) holdings", full).group(1))
    assert len(re.findall(row, listed)) == count > invest.SHOWN
    assert ">By kind<" in full and ">By place<" in full
    shares = [int(n) for n in re.findall(r"<small>(\d+)% of total", listed)]
    assert len(shares) == listed.count('class="rv-h"') and sum(shares) == 100   # every group says its share (owner, 2026-12-29)
    by_place = phone.get("/investments", params={"holdings": "all", "view": "account"}).text
    assert len(re.findall(row, by_place.split('class="rv-stack"', 1)[1])) == count


def test_shares_of_the_total_always_add_up_to_100():
    d = lambda *values: [Decimal(v) for v in values]  # noqa: E731
    assert whole_shares(d(1, 1, 1)) == [34, 33, 33]
    assert whole_shares(d(99900, 60, 40)) == [100, 0, 0]
    assert whole_shares(d(300, -50, 100)) == [75, None, 25]   # a circle you still owe has no share
    assert whole_shares([]) == [] and whole_shares(d(0, 0)) == [None, None]


def test_its_other_pages_are_one_tap_away(phone):
    html = html_lib.unescape(phone.get("/investments", params={"period": "month", "month": _months_ago(0)[0]}).text)
    for path in ("/investments/planner", "/investments/prices", "/investments/targets", "/investments/add", "/investments/changed"):
        assert f'href="{path}' in html, path
        assert phone.get(path).status_code == 200, path
    assert "What changed this month?" in html   # the period's result in its parts, on its own page


def test_a_month_before_any_holding_keeps_its_stepper(phone):
    html = phone.get("/investments", params={"period": "month", "month": _months_ago(20)[0]}).text
    assert 'href="/investments/add"' in html and ('class="phone-period"' in html or 'id="start-heading"' in html)


def test_the_sentence_is_built_in_python():
    month = Period("month", "Monthly", date(2026, 10, 1), date(2026, 10, 22))
    past = Period("month", "Monthly", date(2026, 9, 1), date(2026, 9, 30))
    assert _phone_verdict(Decimal("7956"), Decimal("1.94"), month, True, "en") == {"text": "+7,956 this month (+1.9%).", "tone": "good"}
    down = _phone_verdict(Decimal("-1200"), Decimal("-0.44"), past, False, "en")
    assert down["tone"] == "bad" and down["text"].startswith("−1,200 in September") and down["text"].endswith("(−0.4%).")
    year = Period("ytd", "This year", date(2026, 1, 1), date(2026, 10, 22))
    assert _phone_verdict(Decimal("500"), None, year, True, "en")["text"] == "+500 this year."   # no rate: no percent
    assert _phone_verdict(None, None, month, True, "en") is None and _phone_verdict(Decimal(0), None, month, True, "en") is None
    assert _signed_percent(Decimal("0.02")) == "0.0%" and _signed_percent(Decimal("-3.26")) == "−3.3%"


def test_each_main_page_carries_its_own_drawing_once(phone):
    """IV-11AJ5 (C04.1), V2: the section's drawing stands behind the answer, once per page."""
    for path in ("/investments", "/birdview/expenses", "/money"):
        html = phone.get(path, params={"period": "month", "month": _months_ago(0)[0]} if path != "/money" else {}).text
        assert html.count('class="rv-ground"') == 1, path

"""Money (V2, owner's mockup 2026-12-23): Net worth, then what it is made of (Cash and banks, Invested, Also yours, You
owe), each a sheet whose rows add up to it; how it grew; the pages behind. Bills is still its own page (3AY10)."""
from __future__ import annotations

import html as html_lib
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import ahead, money as screen
from lightning.ui.web import create_app


@pytest.fixture
def mohab(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    load_mohab_2026(c)
    return c


def test_net_worth_is_the_positions_and_every_part_adds_up_to_it(mohab):
    day = date(2026, 10, 4)
    s = screen.build(mohab, day)
    now = mohab.position.at(day)
    assert s.net_worth == now.net_worth and s.owe.total == now.what_you_owe
    assert s.cash.total + s.invested.total + s.also.total == now.what_you_own
    assert s.cash.total + s.invested.total + s.also.total - s.owe.total == s.net_worth
    for part in (s.cash, s.invested, s.also, s.owe):
        assert sum(r.value for r in part.rows) + part.more_total == part.total
        assert part.more_total == sum(r.value for r in part.more)
        # A16: four, then Other; the biggest first, and one name alone is never an Other
        assert len(part.rows) <= screen.SHOWN + 1 and len(part.more) != 1
        values = [r.value for r in (*part.rows, *part.more)]
        assert values == sorted(values, reverse=True)


def test_every_row_opens_its_own_page_and_the_gear_is_there(mohab):
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    page = html_lib.unescape(client.get("/money").text)
    s = screen.build(mohab, date(2026, 10, 4))
    for part in (s.cash, s.invested, s.also, s.owe):
        for row in part.rows:
            assert row.href and f'href="{row.href}"' in page, row.name
            assert client.get(row.href).status_code == 200, row.href
    assert 'class="phone-icon" href="/settings?return_to=%2Fmoney"' in page


def test_the_accounts_page_lists_every_balance_and_money_links_to_it(mohab):
    day = date(2026, 10, 4)
    page = screen.accounts_page(mohab, day)
    assert len(page.rows) >= len(screen.build(mohab, day).cash.rows)
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    html = client.get("/money/accounts").text
    assert all((f'href="/gameya/{a.id}?return_to=%2Fmoney%2Faccounts"' if a.type == "GAMEYA" else f'href="/accounts/{a.id}"') in html
               for a in page.rows)  # IV-11Z (r57): a gam'eya row opens the circle
    assert 'href="/money/accounts"' in client.get("/money").text   # Cash and banks' own heading


def test_the_bills_page_groups_the_one_bill_state_and_agrees_with_coming_up(mohab):
    day = date(2026, 10, 25)
    bills, coming = screen.bills_page(mohab, day), ahead.build(mohab, day)
    upcoming = {(b.payment.item.id, b.due_date) for b in (*bills.week, *bills.before_payday, *bills.after_payday)}
    listed = {(b.payment.item.name, b.due_date) for b in (*bills.late, *bills.week, *bills.before_payday, *bills.after_payday)}
    assert {(r.name, r.date) for r in coming.rows if not r.circle} <= listed               # Coming up is a slice of Bills
    assert not {(b.payment.item.id, b.due_date) for b in bills.late} & upcoming             # a bill sits in one group only
    app = create_app(mohab)
    mount_phone(app)
    page = TestClient(app).get("/money/bills")
    assert page.status_code == 200 and ".00" not in page.text.split("<main", 1)[1]   # whole EGP, A16


def test_money_s_rows_carry_figures_and_settings_leave_for_the_gear(mohab):
    """IV-11H, V2: every row is a figure or opens one place; the settings rows are on the gear, not here."""
    import re
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    page = client.get("/money").text
    body = page.split('class="rv-stack"', 1)[1].split('<nav class="phone-tabbar"', 1)[0]   # below the answer
    rows = re.findall(r'<a class="rv-(?:row|other)[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', body, re.S)
    assert 0 < len(rows) <= 20
    for href, inner in rows:
        assert href.startswith("/") and ("rv-go" in inner or "fig" in inner), href
    for gone in ("/categories", "/counterparties", "/rules", "/profiles/devices", "/checks", "/money/reviews"):
        assert f'href="{gone}"' not in body, gone
    assert 'class="phone-icon" href="/settings?return_to=%2Fmoney"' in page                      # the gear
    assert all(f'href="{h}"' in body for h in ("/money/report", "/activity", "/investments", "/plan/loans?return_to=/money"))
    assert client.get("/money/reviews", follow_redirects=False).headers["location"] == "/money"   # the old page of links


def test_net_worth_s_line_ends_at_the_hero_and_says_what_it_grew(mohab):
    """IV-11D4, V2: the line's last point is today's net worth (the hero), and its sheet's figure is the distance from
    its first point; the working and the two units sit one tap behind it."""
    from lightning.core.money import fmt
    from lightning.ui.visuals import month_ends
    day = date(2026, 10, 4)
    s = screen.build(mohab, day)
    ends = month_ends(day, screen.TREND_MONTHS, mohab.reporting.first_activity_date())
    values = [mohab.position.net_worth_at(end).net_worth for _, end in ends]
    assert values[-1] == s.net_worth and s.grown == values[-1] - values[0] and s.trend_start == ends[0][0]
    assert [w.sum for w in s.workings] == [mohab.position.at(day).what_you_own, s.net_worth] and [u["unit"] for u in s.units] == ["US dollars", "grams of 21K gold"]
    app = create_app(mohab)
    mount_phone(app)
    sheet = TestClient(app).get("/money").text.split('id="trend-heading"', 1)[1].split("</section>", 1)[0]
    assert f'<bdi class="fig">{fmt(s.grown, 0, signed=True)}</bdi>' in sheet and 'class="rv-plot"' in sheet


@pytest.mark.parametrize("day", [date(2026, 10, 1), date(2026, 10, 4)])
def test_change_this_month_is_the_overviews_figure_even_when_pay_lands_on_the_first(mohab, day):
    """BT-11K/BV-12U: include payday even on day one, then the spending that follows it."""
    expected, _ = mohab.position.change_in_net_worth(date(2026, 10, 1), day)
    assert screen.build(mohab, day).since_start == expected
    assert expected == mohab.position.at(day).net_worth - mohab.position.at(date(2026, 9, 30)).net_worth
    assert expected is not None and expected > 0


def test_coming_up_includes_the_next_bill_before_payday_beyond_nine_days(c, setup, monkeypatch):
    """BV-11L4: a bill shown in Bills must not disappear from Coming up (V2: Plan's own list)."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-01")
    accounts, cats = setup
    bill = c.planning.create(kind="BILL", name="Internet before payday", amount="450", frequency="ONCE",
                             start_date="2026-12-15", account_id=accounts["cib"].id,
                             category_id=cats["EXP.PERSONAL.FOOD"].id)
    c.planning.create(kind="INCOME", name="Payday", amount="2000", frequency="ONCE",
                      start_date="2026-12-25", account_id=accounts["cib"].id,
                      category_id=cats["EXP.WORK.SALARY"].id)
    day = date(2026, 12, 1)
    assert any(b.payment.item.id == bill for b in screen.bills_page(c, day).before_payday)
    assert ahead.build(c, day).rows[0].name == "Internet before payday"
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    for path in ("/money/bills", "/plan"):
        page = client.get(path).text
        assert "Internet before payday" in page, path
        assert "Nothing is due soon." not in page


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_empty_money_has_one_first_step_instead_of_zero_figures(c, locale):
    """BV-11L4: first-run Money offers an account, without a zero hero or summaries."""
    c.settings.set("locale", locale)
    app = create_app(c)
    mount_phone(app)
    page = TestClient(app).get("/money").text
    assert not screen.build(c, date(2026, 10, 4)).has_accounts
    assert ('No accounts yet.' if locale == "en" else 'لسه مفيش حسابات.') in page
    assert 'href="/accounts/new" data-popup-open' in page
    assert ('Add an account' if locale == "en" else 'ضيف حساب') in page
    assert 'class="rv-hero"' not in page and 'class="rv-plot"' not in page
    assert 'id="cash-heading"' not in page and 'id="trend-heading"' not in page
    assert "this month" not in page.split("<main", 1)[1].split("</main>", 1)[0]


def test_each_place_on_money_carries_the_figure_its_page_leads_with(mohab):
    """IV-11R (r50 P1), V2: a sheet's figure is the one the page behind it leads with."""
    day = date(2026, 10, 4)
    s = screen.build(mohab, day)
    loans = sum(r.value for r in (*s.owe.rows, *s.owe.more) if r.href.startswith("/plan/loans"))
    assert loans == mohab.planning.what_you_owe(day).loans_still_to_pay
    assert s.invested.total == mohab.position.at(day).invested
    from lightning.core.money import fmt
    from test_phone_cash_planning import _phone
    head = _phone(mohab).get("/investments").text.split('data-fig="invested"', 1)[1].split("</header>", 1)[0]
    assert fmt(s.invested.total, 0) in head



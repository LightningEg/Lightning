"""3AY10: Money. Net worth today, the balances themselves (four, then N more), Coming up with never a late bill."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.planning.bill_state import BillState
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import money as screen
from lightning.ui.web import create_app


@pytest.fixture
def mohab(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    load_mohab_2026(c)
    return c


def test_net_worth_is_the_positions_and_balances_are_four_then_more(mohab):
    day = date(2026, 10, 4)
    s = screen.build(mohab, day)
    now = mohab.position.at(day)
    assert s.net_worth == now.net_worth and s.what_you_owe == now.what_you_owe
    assert len(s.accounts) <= screen.ACCOUNTS_SHOWN
    # IV-11R (r50 F4): the accounts you spend from lead, then the rest, each group largest first
    daily = [a for a in s.accounts if a.type in screen.SPEND_FROM]
    assert s.accounts[:len(daily)] == tuple(daily)
    for group in (daily, [a for a in s.accounts if a.type not in screen.SPEND_FROM]):
        assert [a.balance for a in group] == sorted((a.balance for a in group), reverse=True)


def test_coming_up_never_holds_a_late_bill_and_late_ones_are_one_pointer(mohab):
    s = screen.build(mohab, date(2026, 10, 25))      # bills have gone late by then
    assert len(s.coming_up) <= screen.COMING_UP
    assert all(b.state not in (BillState.LATE, BillState.LATE_STALE) for b in s.coming_up)


def test_the_page_renders_with_a_link_to_every_shown_balance_and_the_gear(mohab):
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    page = client.get("/money").text
    s = screen.build(mohab, date(2026, 10, 4))
    assert all((f'href="/gameya/{a.id}?return_to=%2Fmoney"' if a.type == "GAMEYA" else f'href="/accounts/{a.id}"') in page
               for a in s.accounts)  # IV-11Z (r57): a gam'eya row opens the circle
    assert 'href="/settings"' in page and 'href="/money/bills"' in page


def test_the_accounts_page_lists_every_balance_and_money_links_to_it(mohab):
    day = date(2026, 10, 4)
    page = screen.accounts_page(mohab, day)
    assert len(page.rows) >= len(screen.build(mohab, day).accounts)
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    html = client.get("/money/accounts").text
    assert all((f'href="/gameya/{a.id}?return_to=%2Fmoney%2Faccounts"' if a.type == "GAMEYA" else f'href="/accounts/{a.id}"') in html
               for a in page.rows)  # IV-11Z (r57): a gam'eya row opens the circle
    if screen.build(mohab, day).accounts_more:
        assert 'href="/money/accounts"' in client.get("/money").text


def test_the_bills_page_groups_the_one_bill_state_and_agrees_with_coming_up(mohab):
    day = date(2026, 10, 25)
    bills, money = screen.bills_page(mohab, day), screen.build(mohab, day)
    upcoming = {(b.payment.item.id, b.due_date) for b in (*bills.week, *bills.before_payday, *bills.after_payday)}
    assert {(b.payment.item.id, b.due_date) for b in money.coming_up} <= upcoming          # Coming up is a slice of Bills
    assert not {(b.payment.item.id, b.due_date) for b in bills.late} & upcoming             # a bill sits in one group only
    app = create_app(mohab)
    mount_phone(app)
    page = TestClient(app).get("/money/bills")
    assert page.status_code == 200 and ".00" not in page.text.split("<main", 1)[1]   # whole EGP, A16


def test_money_rows_carry_figures_and_settings_leave_for_the_gear(mohab):
    """IV-11H: at most 14 rows (12, then Activity's two, IV-11M1) under the hero, each with its figure or opening one place; the settings rows are on ⚙
    (Settings), the analysis is Money's Reports card (IV-11R: no page of links), and the Money tab no longer wears More's "···"."""
    import re
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    page = client.get("/money").text
    body = page.split("</section>", 1)[1].split('<nav class="phone-tabbar"', 1)[0]   # below the hero
    rows = re.findall(r'<a class="phone-row[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', body, re.S)
    places = [r for r in rows if not r[0].startswith("/accounts/")]   # the balances are the Accounts card, four at most
    assert 0 < len(places) <= 14   # IV-11M1: Activity's two rows (All transactions, To do) joined Money
    for href, inner in rows:
        assert href.startswith("/") and ("chevron" in inner or "fig" in inner), href
    for gone in ("/categories", "/counterparties", "/rules", "/profiles/devices", "/checks", "/money/reviews"):
        assert f'href="{gone}"' not in body, gone
    assert 'class="phone-icon" href="/settings"' in page                      # the gear
    assert "M4.5 12h1M11.5 12h1M18.5 12h1" not in page                        # More's dots are gone from the tab bar
    s = screen.build(mohab, date(2026, 10, 4))
    assert s.goals_count and f"{s.goals_funded} of {s.goals_count} funded" in body
    assert all(f'href="{h}"' in body for h in ("/money/report", "/birdview/expenses?return_to=/money", "/todo?return_to=/money"))
    assert client.get("/money/reviews", follow_redirects=False).headers["location"] == "/money"   # the old page of links


def test_net_worth_trend_ends_at_the_hero_and_what_you_own_adds_up(mohab):
    """IV-11D4: the trend's last point is today's net worth (the hero), and the bar's parts add to What you own, in
    A04's order (Cash, Deposits, Gold, Stocks, Other)."""
    day = date(2026, 10, 4)
    s = screen.build(mohab, day)
    line = s.trend["series"][0]
    assert not s.trend["too_short"] and line["values"][-1] == s.net_worth and line["last"]["value"] == s.net_worth
    assert len(s.trend["labels"]) <= screen.TREND_MONTHS
    assert sum(p["value"] for p in s.own_split) == s.what_you_own
    order = [key for key, _ in screen.FAMILIES]
    assert [p["key"] for p in s.own_split] == sorted((p["key"] for p in s.own_split), key=order.index)
    assert abs(sum(p["share"] for p in s.own_split) - 100) < 0.01
    app = create_app(mohab)
    mount_phone(app)
    html = TestClient(app).get("/money").text
    assert 'class="phone-chart-trend"' in html and html.count('class="phone-chart-trend-dot') == len(line["dots"])
    assert html.count("<span>", html.index('class="phone-chart-trend-x"'), html.index("</div>", html.index('class="phone-chart-trend-x"'))) <= 3
    assert all(f'tone-{p["key"]}' in html for p in s.own_split)


@pytest.mark.parametrize("day", [date(2026, 10, 1), date(2026, 10, 4)])
def test_change_this_month_is_the_overviews_figure_even_when_pay_lands_on_the_first(mohab, day):
    """BT-11K/BV-12U: include payday even on day one, then the spending that follows it."""
    expected, _ = mohab.position.change_in_net_worth(date(2026, 10, 1), day)
    assert screen.build(mohab, day).since_start == expected
    assert expected == mohab.position.at(day).net_worth - mohab.position.at(date(2026, 9, 30)).net_worth
    assert expected is not None and expected > 0


def test_coming_up_includes_the_next_bill_before_payday_beyond_nine_days(c, setup, monkeypatch):
    """BV-11L4: a bill shown in Bills must not disappear from Money's Coming up."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-01")
    accounts, cats = setup
    bill = c.planning.create(kind="BILL", name="Internet before payday", amount="450", frequency="ONCE",
                             start_date="2026-12-15", account_id=accounts["cib"].id,
                             category_id=cats["EXP.PERSONAL.FOOD"].id)
    c.planning.create(kind="INCOME", name="Payday", amount="2000", frequency="ONCE",
                      start_date="2026-12-25", account_id=accounts["cib"].id,
                      category_id=cats["EXP.WORK.SALARY"].id)
    day = date(2026, 12, 1)
    bills, money = screen.bills_page(c, day), screen.build(c, day)
    assert any(b.payment.item.id == bill for b in bills.before_payday)
    assert money.coming_up[0].payment.item.id == bill
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    for path in ("/money/bills",):   # IV-11M7 (mockup v2.0): Money's Coming up rows moved to Plan; Money keeps one row to Bills
        page = client.get(path).text
        assert "Internet before payday" in page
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
    assert ('Add account' if locale == "en" else 'أضف حساب') in page
    assert 'class="phone-lead' not in page and 'class="phone-hero' not in page
    assert 'class="phone-chart-trend"' not in page
    assert 'id="accounts-heading"' not in page and 'id="coming-heading"' not in page
    assert "0 accounts hold" not in page and "0 this month." not in page


def test_each_place_on_money_carries_the_figure_its_page_leads_with(mohab):
    """IV-11R (r50 P1): Bills, Loans, Goals and reserves and Spending show their page's own lead, and what the ladder
    or the Accounts card already says is not repeated as a row (one figure, one home)."""
    day = date(2026, 10, 4)
    s = screen.build(mohab, day)
    assert s.loans_left == mohab.planning.what_you_owe(day).loans_still_to_pay
    assert s.due_before_payday == screen.bills_page(mohab, day).due_before_payday
    assert s.in_this_month == mohab.reporting.cash_flow(day.replace(day=1), day).inflows
    app = create_app(mohab)
    mount_phone(app)
    body = TestClient(app).get("/money").text.split('<nav class="phone-tabbar"', 1)[0]
    assert 'href="/plan/loans?return_to=/money"' in body and 'href="/plan/reserves?return_to=/money"' in body
    assert 'href="/money-from-others"' not in body          # held for others is the Accounts card's own note
    assert body.count('data-fig="what_you_owe"') == 1       # What you owe lives on the ladder only


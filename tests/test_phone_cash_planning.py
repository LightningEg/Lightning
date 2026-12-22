"""Cash planning on the phone (phone overhaul 2026-10-22): "What leaves before payday, and am I covered?"

The Due before payday hero is the Safe to spend working's own row, its sentences say how many payments, whether free
cash covers them and whether any are late, and Coming up lists late payments first, then what is due before payday,
ending with payday itself. Free cash and Reserves are two tiles. Safe to spend and its working stay on the page."""
from __future__ import annotations

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.core.figures import label
from lightning.ui.i18n import translate
from lightning.ui.web import create_app

DAY = date(2026, 10, 6)


def _phone(c):
    """The phone app: every request renders in the phone frame, as profile_app(phone=True) does."""
    app = create_app(c)

    async def wrapped(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)

    return TestClient(wrapped, base_url="http://127.0.0.1")


def _plan(c, **items):
    for name, kind, amount, start, extra in items.values():
        c.planning.create(kind=kind, name=name, amount=amount, frequency="MONTHLY", start_date=start, **extra)


def _hero(html: str) -> str:
    return re.search(r'(?s)<section class="phone-hero phone-plan-hero".*?</section>', html).group(0)


def _due(html: str) -> str:
    """Due before payday and its coverage sentences, at the top of Coming up (IV-12P: Safe to spend is the hero)."""
    return re.search(r'(?s)<p class="phone-note" id="plan-due">.*?</p>', html).group(0)


def _coming(html: str) -> str:
    return re.search(r'(?s)<section class="phone-section[^"]*phone-plan-coming".*?</section>', html).group(0)


def _text(html: str) -> str:
    return re.sub(r"\s+([.,])", r"\1", " ".join(re.sub(r"<[^>]+>", " ", html).split()))


@pytest.fixture
def week(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    accounts, _ = setup
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-10-25", {}),
          rent=("Landlord", "BILL", "12000", "2026-10-10", {}),
          stream=("Streaming", "SUBSCRIPTION", "120", "2026-10-12", {}),
          internet=("Internet", "BILL", "650", "2026-09-20", {"account_id": str(accounts["cib"].id)}),
          later=("Gym", "BILL", "300", "2026-10-28", {}))
    return _phone(c)


def test_the_hero_is_due_before_payday_and_before_payday_lists_its_bills(c, week):
    """IV-11M6 (owner mockup v2.0, 2026-11-14): Coming up leads with Due before payday, its verdict and a timeline;
    Safe to spend's home is Home's card (one figure, one home). One window, before payday: no 30-day tiles (IV-11T)."""
    html = week.get("/plan").text
    forecast = c.forecaster.forecast(DAY)
    due = forecast.due_before_payday   # BT-12AZ: Internet's late 650 is in it, as it is in the list
    assert due == 13420 and due - 650 == -dict(forecast.safe_to_spend_parts)[label("bills_and_loans_before_payday")]
    hero = _hero(html)
    assert "Due before payday" in hero and f"{due:,.0f} <small>EGP</small>" in hero and "Covered." in hero
    assert "30 days" not in hero and 'class="phone-timeline"' in hero
    line = _due(html)
    assert line in _coming(html) and f"{due:,.0f}" in _coming(html)   # Landlord 12,000 + Streaming 120 + Internet's 650, twice: September's is late
    # Owner, 2026-12-02: Before payday says only what the hero and its header do not: no figure, count or "All covered".
    text = _text(line)
    assert text == "1 payment is already late.", text
    # The hero sits above the worded tabs, which sit right above Before payday.
    assert html.index('class="phone-hero phone-plan-hero"') < html.index('class="section-bar"') < html.index('class="phone-section is-rose phone-plan-coming"')
    assert html.count('class="phone-hero ') == 1


def test_coming_up_lists_late_first_then_what_is_due_and_ends_with_payday(c, week):
    page = week.get("/plan").text
    pattern = r'class="phone-row phone-plan-row[^"]*"[^>]*href="[^"]+">(?:<span class="phone-txn-av[^>]*>.*?</span>)?<span>([^<]+)<small>'
    names = re.findall(pattern, page, re.S)
    # Late Internet, then by date; payday starts After payday, then Gym.
    assert names == ["Internet", "Landlord", "Streaming", "Internet", "ACME Egypt", "Gym"], names
    html = _coming(page)
    assert "Late · 16 days" in html[html.index("Internet"):html.index("Landlord")]
    assert html.count("plan-status-late") == 1 and "12,000" in html and "120" in html and "in 4 days" in html and "2026-10-10" in html
    after = page.split('id="after-section"')[1]
    assert "Payday" in after and "+45,000" in after and "Gym" in after and "Gym" not in html


def test_every_row_keeps_its_pay_sheet_link_with_the_name_first(c, week):
    html = week.get("/plan").text
    for name in ("Landlord", "Streaming", "Internet", "ACME Egypt", "Gym"):
        assert re.search(r'href="/plan/items/\d+/pay\?[^"]+"[^>]*>(?:<span class="phone-txn-av.*?</span>)?<span>' + name, html, re.S), name


def test_the_deeper_sections_stay_and_safe_to_spend_lives_on_home(c, week):
    html = week.get("/plan").text
    for marker in ('id="plan-forecast"', 'id="plan-next"', 'id="ahead-section"', "Can I afford it?"):
        assert marker in html, marker
    # IV-11T (r52 P4): one Ahead card; What you owe lives on Money, the purchase question on the what-if page.
    assert "What is promised" not in html and "What if?" not in html and 'id="afford-h"' not in html
    assert 'id="plan-build"' not in html and 'class="phone-kpis"' not in html   # IV-11M6: Home's card holds Safe to spend's working


def test_short_free_cash_says_by_how_much(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-10-25", {}),
          laptop=("Laptop", "BILL", "90000", "2026-10-12", {}))
    html = _phone(c).get("/plan").text
    free = c.forecaster.forecast(DAY).free_cash
    assert f"Free cash is {90000 - free:,.0f} short of what is due." in _text(_hero(html))
    assert "Short." in _hero(html)   # IV-11M6: the hero's verdict
    assert 'id="plan-due"' not in html   # the short hero already lists every sentence (owner, 2026-12-02)


def test_no_income_date_reads_the_next_three_months_and_nothing_planned_asks_for_bills(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    empty = _phone(c).get("/plan").text
    assert "Nothing is due in the next 3 months." in _text(_due(empty))
    assert "Add your bills, subscriptions, income and loans on Recurring" in _coming(empty)
    _plan(c, rent=("Landlord", "BILL", "12000", "2026-10-10", {}))
    html = _phone(c).get("/plan").text
    assert "payment" in _coming(html).split("</header>")[0] and 'id="plan-due"' not in html   # the count is the header's (owner, 2026-12-02)
    assert 'class="phone-row phone-plan-row' in _coming(html) and "Payday" not in _coming(html)


def test_nothing_before_payday_names_the_next_payment_after_it(c, setup, monkeypatch):
    """Audit 10, F15: "0 due before payday" with bills two days after it reads as nothing to pay; the hero names the
    next one."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-29")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-11-01", {}),
          rent=("Landlord", "BILL", "12000", "2026-11-03", {}),
          gym=("Gym", "BILL", "300", "2026-11-09", {}))
    text = _text(_due(_phone(c).get("/plan").text))
    assert "Nothing is due before 1 Nov. Next: Landlord, 12,000 on 3 Nov." in text


def test_bills_after_payday_are_never_listed_under_before_payday(c, setup, monkeypatch):
    """r40: with nothing due before payday, the salary and the later bills sat under "Before payday" with Pay buttons,
    so bills due after payday read as due now. They get the After payday section, which keeps the page's anchor."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-29")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-11-01", {}),
          rent=("Landlord", "BILL", "12000", "2026-11-03", {}))
    page = _phone(c).get("/plan").text
    coming = _coming(page)
    assert 'id="plan-next"' in coming and 'id="after-section"' in coming
    assert translate("Before payday", "en") not in _text(coming)
    rows = _text(coming.split('class="phone-rows"')[1])
    assert rows.index("ACME Egypt") < rows.index("Landlord")
    assert page.count('id="after-section"') == 1

@pytest.mark.parametrize("locale", ["en", "ar"])
def test_an_empty_profile_shows_no_zero_tiles(c, monkeypatch, locale):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    c.settings.set("locale", locale)
    html = _phone(c).get("/plan").text

    assert html.count(translate("No accounts yet.", locale)) == 1
    assert 'id="plan-build"' not in html
    assert 'id="safe-section"' not in html
    assert 'href="/accounts/new" data-popup-open' in html
    leads = re.findall(r'(?s)<div class="phone-lead[^\"]*"[^>]*>(.*?)</div>', html)
    assert not any(re.match(r"0(?:\s|$)", _text(lead)) for lead in leads)
    actions = re.findall(r'<a class="btn primary phone-save" href="([^"]+)"', html)
    assert actions == ["/accounts/new"]
    for section in ("plan-next", "plan-forecast", "ahead-section"):
        assert f'id="{section}"' not in html


@pytest.mark.parametrize("planned", ["bill", "reserve"])
def test_planned_obligations_without_accounts_keep_the_planning_sections(c, monkeypatch, planned):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    if planned == "bill":
        _plan(c, rent=("Landlord", "BILL", "12000", "2026-10-10", {}))
    else:
        c.reserves.create("Next year's fees", "1000", due_date="2026-12-01")
    html = _phone(c).get("/plan").text
    for section in ("plan-next", "plan-forecast", "ahead-section"):
        assert f'id="{section}"' in html
    if planned == "bill":
        assert "Landlord" in _text(_coming(html))


def test_side_income_is_before_the_salary_and_only_bills_are_counted(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    _plan(c, salary=("Payroll", "INCOME", "30000", "2026-10-25", {"category_id": salary}),
          side=("Tutoring", "INCOME", "500", "2026-10-12", {}),
          bill=("Internet", "BILL", "120", "2026-10-10", {}))
    page = _phone(c).get("/plan").text
    before, after = page.split('id="after-section"')
    assert "Tutoring" in _coming(page) and "Payroll" not in _coming(page)
    assert "Payroll" in after and "Tutoring" not in after
    assert "1 payment" in _hero(before) and "2 payments" not in _hero(before)


def test_cash_after_bills_uses_only_the_unfunded_part_of_a_bill(c, setup, monkeypatch):
    from tests.test_reserve_bills import prepared
    from lightning.ui.phone.presenters.cash_planning import _phone_cash

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-01")
    prepared(c, setup)
    day = date(2026, 12, 1)
    _plan(c, salary=("Payroll", "INCOME", "30000", "2026-12-25", {}))
    f = c.forecaster.forecast(day)
    view = _phone_cash(c, f, f.upcoming, [], c.position.at(day), day)
    assert view["due"] == 1000
    assert view["keep"] == f.free_cash - 200


def test_due_counts_what_is_left_of_a_partly_paid_loan(c, setup, monkeypatch):
    """IV-11T (r52 P2): the 30-day tiles went; the hero's one window counts the 600 left of a partly paid loan."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    bank = setup[0]["cib"].id
    c.planning.create(kind="INCOME", name="Old bonus", amount="800", frequency="ONCE", start_date="2026-09-01")
    loan = c.planning.create(kind="LOAN", name="Phone", amount="1000", frequency="MONTHLY",
                             start_date="2026-10-10", payment_count="2")
    c.planning.record_payment(loan, "2026-10-10", "2026-10-05", "400", bank)
    html = _phone(c).get("/plan").text
    hero = _text(_hero(html))
    assert "Due before payday 1,600 EGP" in hero and "30 days" not in hero  # 600 left of October's, then November's 1,000


def test_nothing_due_leads_with_all_covered_and_afford_opens_on_its_answer(c, setup, monkeypatch):
    """Owner, 2026-11-25: with nothing due before payday Plan leads with its verdict, not a big zero; Can I afford this?
    is one row that opens its sheet, and after Check the sheet opens again on the answer."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-10-25", {}), later=("Gym", "BILL", "300", "2026-10-28", {}))
    phone = _phone(c)
    hero = _hero(phone.get("/plan").text)
    assert "All covered" in hero and "Nothing is due before payday." in hero and hero.count("Due before payday") == 1
    closed = phone.get("/plan").text  # IV-11T (r52 P4): asked on the Ahead card, answered on the what-if page
    assert 'id="afford-h"' not in closed and 'href="/plan/scenarios?what=purchase&amp;return_to=%2Fplan"' in closed
    answered = phone.get("/plan?afford=100&afford_date=2026-10-20").text
    assert re.search(r'<details class="phone-sheet-row" open>\s*<summary[^>]*>.*?id="afford-h"', answered, re.S)
    assert 'role="status"' in answered.split('id="afford-h"', 1)[1]


def test_overdue_payment_is_actionable_even_when_no_future_bill_is_due(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    c.planning.create(kind="BILL", name="Internet", frequency="ONCE", amount="120.25",
                      start_date="2026-10-05", account_id=setup[0]["cib"].id)
    hero = _hero(_phone(c).get("/plan").text)
    assert "Payment overdue" in hero and "Internet · 120.25" in hero
    assert "/pay?due=2026-10-05" in hero and "All covered" not in hero


def test_plan_shortfall_links_to_budget_when_bills_are_covered(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    c.budgets.save_month("2026-10", {setup[1]["EXP.PERSONAL.FOOD"].id: "100000"}, schedule=c.schedules.view())
    hero = _hero(_phone(c).get("/plan").text)
    assert "Plan shortfall" in hero and 'href="/budget"' in hero and "All covered" not in hero

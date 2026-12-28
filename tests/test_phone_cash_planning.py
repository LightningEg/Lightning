"""Plan on the phone (V2, owner's mockup 2026-12-23): "What leaves before payday, and am I covered?"

Due before payday is the Safe to spend working's own row; one sentence says how many, whether free cash covers them and
whether any are late. Coming up is the next month of payments, late first; then Cash ahead and Set aside."""
from __future__ import annotations

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.core.figures import label
from lightning.ui.i18n import translate
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import ahead
from lightning.ui.web import create_app

DAY = date(2026, 10, 6)


def _phone(c):
    """The phone app: every request renders in the phone frame, as profile_app(phone=True) does."""
    app = create_app(c)
    mount_phone(app)

    async def wrapped(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)

    return TestClient(wrapped, base_url="http://127.0.0.1")


def _plan(c, **items):
    for name, kind, amount, start, extra in items.values():
        c.planning.create(kind=kind, name=name, amount=amount, frequency="MONTHLY", start_date=start, **extra)


def _hero(html: str) -> str:
    return html.split('<header class="rv-head', 1)[1].split("</header>", 1)[0]


def _coming(html: str) -> str:
    return html.split('id="plan-next"', 1)[1].split("</section>", 1)[0]


def _rows(html: str) -> list[str]:
    return [_text(r) for r in re.findall(r'(?s)<a class="rv-row.*?</a>', _coming(html))]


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


def test_the_hero_is_due_before_payday_and_says_what_is_late(c, week):
    """IV-11M6: Plan leads with Due before payday and its verdict; Safe to spend's home is Home (one figure, one home)."""
    html = week.get("/plan").text
    forecast = c.forecaster.forecast(DAY)
    due = forecast.due_before_payday   # BT-12AZ: Internet's late 650 is in it, as it is in the list
    assert due == 13420 and due - 650 == -dict(forecast.safe_to_spend_parts)[label("bills_and_loans_before_payday")]
    hero = _text(_hero(html))
    assert f"Due before payday {due:,.0f} EGP 4 payments. They are covered. 650 late." in hero   # Landlord, Streaming, Internet twice
    assert "30 days" not in hero and "Safe to spend" not in hero
    assert html.count('class="rv-hero"') == 1


def test_coming_up_lists_late_first_then_what_is_due_and_marks_payday(c, week):
    page = week.get("/plan").text
    rows = _rows(page)
    assert [r.split(" ")[0] for r in rows] == ["Internet", "Landlord", "Streaming"], rows   # then the rest is one figure
    assert "16 days late" in rows[0].lower() and "Pay 650" in rows[0] and 'class="is-bad"' in _coming(page)
    assert "10 Oct" in rows[1] and "12,000" in rows[1] and "in 4 days" in rows[1]
    coming = ahead.build(c, DAY)
    assert [r.name for r in coming.rows] == ["Internet", "Landlord", "Streaming", "Internet", "Gym"]
    more = _text(re.search(r'(?s)<a class="rv-other[^"]*" href="/money/bills\?return_to=/plan">.*?</a>', _coming(page)).group(0))
    assert more.startswith("2 more") and "950" in more   # Internet's next 650 and Gym's 300
    assert "Payday" in _text(_coming(page))              # where the salary lands among them


def test_every_row_keeps_its_pay_sheet_link(c, week):
    html = week.get("/plan").text
    for name in ("Landlord", "Streaming", "Internet"):
        assert re.search(r'(?s)<a class="rv-row[^"]*" href="/plan/items/\d+/pay\?[^"]+" data-popup-open>(?:(?!</a>).)*<bdi>' + name, html), name
    behind = week.get("/money/bills?return_to=/plan").text   # every payment, and its way back
    assert "Gym" in behind and 'class="phone-back" href="/plan"' in behind and 'href="/plan/upcoming' in behind and 'href="/plan/recurring"' in behind


def test_the_deeper_sections_stay_and_safe_to_spend_lives_on_home(c, week):
    html = week.get("/plan").text
    for marker in ('id="plan-forecast"', 'id="plan-next"', 'id="aside-heading"', "Can I afford it?", "What if?", 'id="budget-heading"'):
        assert marker in html, marker
    assert html.index('id="plan-next"') < html.index('id="budget-heading"') < html.index('id="plan-forecast"') < html.index('id="aside-heading"')
    # What you owe lives on Money, the purchase question on the what-if page.
    assert "What is promised" not in html and 'id="afford-h"' not in html


def test_short_free_cash_says_by_how_much(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-10-25", {}),
          laptop=("Laptop", "BILL", "90000", "2026-10-12", {}))
    html = _phone(c).get("/plan").text
    free = c.forecaster.forecast(DAY).free_cash
    assert f"{90000 - free:,.0f} short. Your free cash does not cover them." in _text(_hero(html))


def test_no_income_date_reads_the_next_three_months_and_nothing_planned_asks_for_bills(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    empty = _phone(c).get("/plan").text
    assert "Nothing planned" in _text(_hero(empty)) and "Add your salary and bills" in _text(_hero(empty))
    assert "No bills yet." in _coming(empty)
    _plan(c, rent=("Landlord", "BILL", "12000", "2026-10-10", {}))
    html = _phone(c).get("/plan").text
    assert "Due in the next 3 months" in _hero(html) and "Add your salary" in _hero(html)
    assert _rows(html)[0].startswith("Landlord") and "Payday" not in _coming(html)


def test_nothing_before_payday_names_the_next_payment_after_it(c, setup, monkeypatch):
    """Audit 10, F15: "0 due before payday" with bills two days after it reads as nothing to pay; the hero names the
    next one."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-29")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-11-01", {}),
          rent=("Landlord", "BILL", "12000", "2026-11-03", {}),
          gym=("Gym", "BILL", "300", "2026-11-09", {}))
    text = _text(_hero(_phone(c).get("/plan").text))
    assert "Nothing before payday Next: Landlord, 3 Nov." in text


def test_bills_after_payday_say_so_by_where_payday_falls(c, setup, monkeypatch):
    """r40: bills due after payday read as due now. V2 draws payday on the line of payments, before them."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-29")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-11-01", {}),
          rent=("Landlord", "BILL", "12000", "2026-11-03", {}))
    from lightning.ui.phone.screens import plan
    day = date(2026, 10, 29)
    view = plan.build(c, day, c.forecaster.forecast(day), c.position.at(day))
    assert view["payday"] == "2026-11-01" and [r.name for r in view["rows"]] == ["Landlord"]
    assert 0 < view["flag"] < float(view["dots"][0]["x"])
    assert "Nothing before payday" in _hero(_phone(c).get("/plan").text)


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_an_empty_profile_shows_no_zero_tiles(c, monkeypatch, locale):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    c.settings.set("locale", locale)
    html = _phone(c).get("/plan").text

    assert html.count(translate("Add an account first, then your salary and bills.", locale)) == 1
    assert 'href="/accounts/new" data-popup-open' in html
    assert 'class="rv-hero"' not in html   # no zero answer
    assert re.findall(r'<a class="rv-btn[^"]*is-main[^"]*"[^>]*href="([^"]+)"', html) == ["/accounts/new"]
    for section in ("plan-next", "plan-forecast", "aside-heading"):
        assert f'id="{section}"' not in html


@pytest.mark.parametrize("planned", ["bill", "reserve"])
def test_planned_obligations_without_accounts_keep_the_planning_sections(c, monkeypatch, planned):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    if planned == "bill":
        _plan(c, rent=("Landlord", "BILL", "12000", "2026-10-10", {}))
    else:
        c.reserves.create("Next year's fees", "1000", due_date="2026-12-01")
    html = _phone(c).get("/plan").text
    for section in ("plan-next", "aside-heading"):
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
    assert c.forecaster.forecast(DAY).next_income_date == "2026-10-25"   # payday is the salary's day, not the side income's
    assert "1 payment. It is covered." in _text(_hero(page))
    assert [r.split(" ")[0] for r in _rows(page)] == ["Internet"]        # income is never a payment


def test_cash_after_bills_uses_only_the_unfunded_part_of_a_bill(c, setup, monkeypatch):
    from tests.test_reserve_bills import prepared
    from lightning.ui.phone.presenters.cash_planning import _phone_cash

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-01")
    prepared(c, setup)
    day = date(2026, 12, 1)
    _plan(c, salary=("Payroll", "INCOME", "30000", "2026-12-25", {}))
    f = c.forecaster.forecast(day)
    view = _phone_cash(c, f, f.upcoming, day)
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
    assert "Due in the next 3 months 1,600 EGP" in hero and "30 days" not in hero  # 600 left of October's, then November's 1,000


def test_nothing_due_leads_with_all_covered_and_afford_opens_on_its_answer(c, setup, monkeypatch):
    """Owner, 2026-11-25: with nothing due before payday Plan leads with its verdict, not a big zero; Can I afford this?
    is one row that opens its sheet, and after Check the sheet opens again on the answer."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    _plan(c, salary=("ACME Egypt", "INCOME", "45000", "2026-10-25", {}), later=("Gym", "BILL", "300", "2026-10-28", {}))
    phone = _phone(c)
    hero = _hero(phone.get("/plan").text)
    assert "Nothing before payday" in hero and "Next: Gym" in hero and hero.count("Due before payday") == 1
    closed = phone.get("/plan").text  # IV-11T (r52 P4): asked on the Ahead card, answered on the what-if page
    assert 'id="afford-h"' not in closed and 'href="/plan/afford"' in closed
    answered = phone.get("/plan?afford=100&afford_date=2026-10-20").text
    assert answered.index('id="afford-h"') < answered.index('id="plan-next"')   # the answer leads the sheets
    assert 'role="status"' in answered.split('id="afford-h"', 1)[1]


def test_overdue_payment_is_actionable_even_when_no_future_bill_is_due(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    c.planning.create(kind="BILL", name="Internet", frequency="ONCE", amount="120.25",
                      start_date="2026-10-05", account_id=setup[0]["cib"].id)
    page = _phone(c).get("/plan").text
    assert "120 late." in _text(_hero(page)) and "Nothing" not in _text(_hero(page))
    assert "/pay?due=2026-10-05" in _coming(page) and "Internet" in _rows(page)[0] and "1 day late" in _rows(page)[0].lower()


def test_plan_shortfall_links_to_budget_when_bills_are_covered(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    c.budgets.save_month("2026-10", {setup[1]["EXP.PERSONAL.FOOD"].id: "100000"}, schedule=c.schedules.view())
    hero = _hero(_phone(c).get("/plan").text)
    assert "short of your plan." in _text(hero) and 'href="/budget"' in hero and "covered" not in hero

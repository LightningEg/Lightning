"""NF-3AZ6: Can I afford this? on the chosen account and date: plan fit and account balance side by side, named basis."""
from __future__ import annotations

from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.planning.afford import account_check
from lightning.ui.web import create_app

SERIES = (("2026-11-01", ((1, D(5000)),)), ("2026-11-10", ((1, D(1000)),)), ("2026-11-25", ((1, D(9000)),)))


def test_balance_is_the_last_point_on_or_before_the_date():
    answer = account_check(SERIES, 1, "2026-11-05", D(2000), "CIB")
    assert answer.balance_on == D(5000) and answer.after == D(3000)
    assert answer.enough is False and answer.short_on == "2026-11-10"       # rent day takes it below zero later
    assert answer.lowest_after == D(-1000)


def test_a_later_date_after_payday_is_enough():
    answer = account_check(SERIES, 1, "2026-11-25", D(2000), "CIB")
    assert answer.balance_on == D(9000) and answer.enough and answer.short_on is None


def test_an_account_with_nothing_recorded_is_unknown_not_zero():
    assert account_check(SERIES, 2, "2026-11-05", D(10), "Wallet").balance_on is None


def test_the_page_names_the_account_the_date_and_the_basis(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-01")
    accounts, cats = setup
    cib = accounts["cib"]
    c.planning.create(kind="BILL", name="Rent", amount="3000", frequency="ONCE", start_date="2026-11-10",
                      account_id=cib.id, category_id=cats["EXP.PERSONAL.FOOD"].id)
    count = c.db.scalar("SELECT count(*) FROM transactions")
    page = TestClient(create_app(c)).get(f"/plan?afford=2000&afford_account={cib.id}&afford_date=2026-11-12")
    assert "Fits your plan" in page.text and cib.name in page.text and "2026-11-12" in page.text
    assert "Basis: posted cash plus bills" in page.text and "Nothing is recorded until you save it" in page.text
    assert "Record this purchase" not in page.text and "Plan this purchase" in page.text
    today = TestClient(create_app(c)).get(f"/plan?afford=2000&afford_account={cib.id}")
    assert f"/accounts/{cib.id}/transaction/new?" in today.text
    short = TestClient(create_app(c)).get("/plan", params={"afford": "999999", "afford_account": cib.id})
    assert "Fits your plan" not in short.text and "short of free cash" in short.text
    assert c.db.scalar("SELECT count(*) FROM transactions") == count        # asking records nothing


def test_first_account_gap_is_distinct_from_the_largest_later_gap():
    series = (("2026-11-01", ((1, D(4000)),)), ("2026-11-10", ((1, D(1000)),)),
              ("2026-11-15", ((1, D(500)),)))
    answer = account_check(series, 1, "2026-11-01", D(1200), "Bank")
    assert (answer.after, answer.short_on, answer.first_shortfall) == (2800, "2026-11-10", 200)
    assert answer.lowest_after == -700


def test_purchase_explains_existing_and_total_plan_shortfalls_in_both_languages():
    from lightning.planning.afford import can_afford
    from lightning.ui.i18n import translate
    for until in (None, "2026-11-25"):
        answer = can_afford(D(1200), D(-1000), D(4000), until)
        assert answer.headline.startswith("Your plan is already short by EGP 1,000. After this purchase, the total gap is EGP 2,200")
        assert "إجمالي العجز" in translate(answer.headline, "ar")
        positive = can_afford(D(1200), D(1000), D(4000), until)
        assert positive.headline.startswith("After this purchase, your plan is short by EGP 200")
        assert "خطتك هينقصها" in translate(positive.headline, "ar")


def test_small_cash_shortfall_stays_visible_in_the_purchase_answer():
    from lightning.planning.afford import can_afford
    answer = can_afford(D("1000.25"), D(1000), D(1000), None)
    assert "0.25 short of free cash" in answer.headline


def test_an_unavailable_selected_account_requires_a_new_choice(c, setup):
    page = TestClient(create_app(c)).get("/plan?afford=100&afford_account=999999")
    assert "Choose an available payment account." in page.text
    assert "Plan this purchase" not in page.text


@pytest.mark.parametrize("phone", [False, True])
def test_budgeted_purchase_and_savings_alternative_use_the_forecast(c, monkeypatch, phone):
    from tests.test_budget_exclusions_ui import client_for
    from tests.screens import visible_text

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-14")
    bank = c.account_flows.open_account("Bank", "BANK", "2026-12-01", "1200")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.budgets.save_month("2026-12", {food: "1000"}, schedule=c.schedules.view())
    c.planning.create(kind="INCOME", name="Salary", amount="1000", frequency="MONTHLY",
                      start_date="2026-12-15", account_id=bank.id,
                      category_id=c.categories.get_by_code("EXP.WORK.SALARY").id)
    client = client_for(c, phone, "en")
    page = visible_text(client.get("/plan?afford=300").text)
    assert "extra purchase, this exceeds your plan by 300 EGP" in page
    assert "leaves 700 EGP in this month’s spending budget" in page
    dated = visible_text(client.get("/plan", params={"afford": "300", "afford_date": "١٤/١٢/٢٠٢٦"}).text)
    assert "leaves 700 EGP in this month’s spending budget" in dated
    assert "saving 300 EGP less" not in page  # only 200 is earmarked for savings
    smaller = visible_text(client.get("/plan?afford=150").text)
    assert "saving 150 EGP less toward your savings target" in smaller


@pytest.mark.parametrize("phone", [False, True])
def test_household_surplus_names_bill_on_first_account_shortfall_day(c, setup, monkeypatch, phone):
    from tests.test_budget_exclusions_ui import client_for
    from tests.screens import visible_text

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-14")
    wallet = setup[0]["wallet"]
    rent = c.planning.create(kind="BILL", name="Rent", amount="1000", frequency="ONCE",
                             start_date="2026-12-16", account_id=wallet.id,
                             category_id=setup[1]["EXP.PERSONAL.FOOD"].id)
    client = client_for(c, phone, "en")
    page = client.get(f"/plan?afford=300&afford_account={wallet.id}").text
    text = visible_text(page)
    assert "selected account runs short" in text
    assert "100 EGP short on" in text and "Scheduled payments included that day" in text
    assert f"/plan/items/{rent}/pay?due=2026-12-16" in page


def test_purchase_that_would_use_bill_money_names_the_uncovered_amount(c, monkeypatch):
    from tests.test_budget_exclusions_ui import client_for
    from tests.screens import visible_text

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-14")
    bank = c.account_flows.open_account("Bank", "BANK", "2026-12-01", "1000")
    c.planning.create(kind="BILL", name="Rent", amount="900", frequency="ONCE",
                      start_date="2026-12-16", account_id=bank.id)
    client = client_for(c, False, "en")
    page = visible_text(client.get("/plan?afford=300").text)
    assert "scheduled payments would still need 200 EGP" in page
    assert "less toward your savings target" not in page

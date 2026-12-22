"""Owner decisions of 2026-12-22: a bill its own kept-apart account pays never lowers Free cash or Safe to spend; moving
your own money is no spending category for a new entry; property is Real estate from the day it is added; the phone's
Recurring leads with what is really paid."""
import re
from datetime import date
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.accounts.valuations import kind_from_name
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

DAY = date(2026, 12, 22)


@pytest.fixture
def money(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    bank = c.account_flows.open_account("Main bank", "BANK", "2026-01-01", "100000")
    apart = c.account_flows.open_account("Travel money", "BANK", "2026-01-01", "3000")
    c.accounts.set_spendable(apart.id, False)
    c.planning.create(kind="INCOME", name="Salary", amount="20000", frequency="MONTHLY", start_date="2026-12-28")
    return bank, apart


def bill(c, account, amount="1000", due="2026-12-20", **more):
    more.setdefault("category_id", str(c.categories.get_by_code("EXP.PERSONAL.UTILITIES").id))
    return c.planning.create(kind="BILL", name=f"Bill {amount} {due}", amount=amount, frequency="ONCE", start_date=due,
                             account_id=str(account.id), **more)


def figures(c):
    f, p = c.forecaster.forecast(DAY), c.position.at(DAY)
    return p.free_cash, f.safe_to_spend, f.months[0].closing, p.if_you_sold_today


@pytest.mark.parametrize("due", ["2026-12-20", "2026-12-26"])
def test_a_bill_paid_from_money_kept_apart_leaves_safe_to_spend_alone_before_and_after(c, money, due):
    _, apart = money
    free, safe, closing, sold = figures(c)
    item = bill(c, apart, due=due)
    assert figures(c)[:3] == (free, safe, closing)
    f = c.forecaster.forecast(DAY)
    assert sum(v for _, v in f.safe_to_spend_parts) == f.expected_by_payday  # the steps still add up
    if due <= DAY.isoformat():
        assert figures(c)[3] == sold - 1000  # selling everything pays the bill once
        assert c.position.at(DAY).free_cash_working.adds_up
    c.planning.record_payment(item, due, DAY.isoformat(), "1000", apart.id)
    assert figures(c) == (free, safe, closing, sold - 1000)


def test_only_what_the_account_holds_is_left_out_and_once(c, money):
    _, apart = money
    free, safe, *_ = figures(c)
    bill(c, apart, "2500", "2026-12-20")
    bill(c, apart, "2500", "2026-12-21")  # 5,000 of bills on an account holding 3,000
    assert figures(c)[0] == free - 2000 and figures(c)[1] == safe - 2000


def test_a_bill_from_a_spendable_account_still_counts(c, money):
    bank, _ = money
    free, *_ = figures(c)
    bill(c, bank)
    assert figures(c)[0] == free - 1000 and c.position.at(DAY).kept_apart_bills == 0


def test_a_budgeted_bill_does_not_come_back_as_room_to_spend(c, money):
    """Its category's budget still holds the bill's part: paying it changes nothing."""
    _, apart = money
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.budgets.set_budget(food, "2026-12", "4000", schedule=c.schedules.view())
    safe = figures(c)[1]
    item = bill(c, apart, category_id=str(food))
    assert figures(c)[1] == safe + 1000  # 1,000 of the 4,000 plan will not come from Free cash
    c.planning.record_payment(item, "2026-12-20", DAY.isoformat(), "1000", apart.id)
    assert figures(c)[1] == safe + 1000


def test_moving_your_own_money_is_not_offered_as_spending(c, own_entry):
    account, moved, old = own_entry
    offered = {cat.code for cat in c.categories.pickable()}
    assert "EXP.PERSONAL.FOOD" in offered and not offered & {"EXP.SYSTEM.TRANSFERS", "EXP.SYSTEM.CAPITAL"}
    client = TestClient(create_app(c), base_url="http://127.0.0.1")
    edit = client.get(f"/transactions/{old.id}/edit-popup").text
    assert re.search(rf'value="{moved.id}"[^>]*selected', edit)  # the old entry keeps it
    assert c.categories.find_by_text("Internal transfers").id == moved.id  # and so does a file that names it


@pytest.fixture
def own_entry(c):
    account = c.account_flows.open_account("Main bank", "BANK", "2026-01-01", "100000")
    moved = c.categories.get_by_code("EXP.SYSTEM.TRANSFERS")
    return account, moved, c.transactions.record_outflow("2026-10-02", account.id, "50", moved.id)


@pytest.mark.parametrize("name,kind", [("Family flat (my share)", "flat"), ("شقة أكتوبر", "flat"), ("الأرض", "land"),
                                       ("Villa in Sokhna", "house"), ("My car", "car"), ("Loan to Karim", None),
                                       ("Carpet shop share", None), ("", None)])
def test_an_assets_name_says_what_it_is(name, kind):
    assert kind_from_name(name) == kind


def test_a_flat_is_real_estate_with_its_own_colour_and_the_same_portfolio(c):
    c.account_flows.open_account("Family flat", "OTHER_ASSET", "2026-01-01", "400000")
    c.account_flows.open_account("Shop share", "OTHER_ASSET", "2026-01-01", "1000")
    position = c.position.at(DAY)
    assert {k.code: k.value for k in position.classes if k.value} == {"REAL_ESTATE": D(400000), "OTHER": D(1000)}
    assert position.portfolio_value == 401000
    from lightning.ui.charts import class_tone
    assert class_tone("REAL_ESTATE") == "property" != class_tone("OTHER")


def test_the_phones_recurring_leads_with_what_is_paid(c, money):
    bank, _ = money
    c.planning.create(kind="BILL", name="English course", amount="7800", frequency="YEARLY", start_date="2027-11-15",
                      account_id=str(bank.id))
    c.planning.create(kind="BILL", name="Rent", amount="5000", frequency="MONTHLY", start_date="2027-01-02",
                      account_id=str(bank.id))
    app = create_app(c)
    mount_phone(app)

    async def on_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)

    client = TestClient(on_phone, base_url="http://127.0.0.1")
    page = client.get("/plan/recurring").text
    assert "phone-recurring-side" in page
    sides = {name: re.sub(r"<[^>]+>", " ", side).split() for name, side in re.findall(
        r"<b>(English course|Rent)</b>.*?phone-recurring-side\">(.*?)</span></div>", page, re.S)}
    assert sides["English course"] == ["7,800", "650", "a", "month"] and sides["Rent"] == ["5,000"]

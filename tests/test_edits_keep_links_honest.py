"""What an edit says about its links is what it did (review of the second bug hunt, 2026-12-23)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.database.currencies import CurrencyRegistry
from lightning.ui.web import create_app


@pytest.mark.parametrize("frequency,moved,kept", [
    ("YEARLY", "2026-01-20", True), ("YEARLY", "2026-06-20", False), ("ONCE", "2026-02-01", True), ("ONCE", "2026-09-05", False)])
def test_a_paid_bill_moved_months_away_is_due_again(c, setup, frequency, moved, kept):
    """A January payment marked June's insurance paid, though linking it there by hand is refused as too far."""
    bank, food = setup[0]["cib"].id, setup[1]["EXP.PERSONAL.FOOD"].id
    account = c.account_flows.open_account("Old bank", "BANK", "2026-01-01", "50000").id
    bill = c.planning.create(kind="BILL", name="Insurance", amount="12000", frequency=frequency, start_date="2026-01-05",
                             category_id=food, account_id=account)
    c.planning.record_payment(bill, "2026-01-05", "2026-01-05", "12000", account)
    item = c.planning.get(bill)
    c.planning.update(bill, kind="BILL", name="Insurance", amount="12000", frequency=frequency, start_date=moved,
                      category_id=food, account_id=account)
    payments = c.planning.payments(c.planning.get(bill), moved, date(2026, 6, 30))
    assert item.start_date == "2026-01-05" and bank
    assert ("PAID" in str(payments[-1].status)) is kept


def test_a_new_rate_shrinks_the_last_reserve_link_without_saying_it_is_gone(c, setup):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    c.fx.save("USD", "2026-09-10", "45")
    dollars = c.account_flows.open_account("Dollars", "BANK", "2026-09-01", "1000", currency="USD").id
    food = setup[1]["EXP.PERSONAL.FOOD"].id
    spent = c.transactions.record_outflow("2026-09-02", dollars, "10", food).id
    for name, amount in (("A", "300"), ("B", "200")):
        reserve = c.reserves.create(name, "500")["id"]
        c.reserves.allocate(reserve, "500")
        c.reserves.set_expense_link(reserve, spent, amount)
    answer = TestClient(create_app(c), base_url="http://127.0.0.1").post(
        f"/transactions/{spent}/edit-popup", follow_redirects=False,
        data=dict(kind="out", date="2026-09-10", amount="10", category_id=food, account_id=dollars,
                  revision=c.transactions.revision(spent)))
    assert answer.status_code == 303 and "no+longer" not in answer.headers["location"] and "no%20longer" not in answer.headers["location"]
    assert [(link["name"], link["amount"]) for link in c.reserves.links_for_transaction(spent)] == [("A", 300), ("B", 150)]


@pytest.mark.parametrize("frequency,every,start,moved", [
    ("MONTHLY", 6, "2025-01-01", "2025-03-01"), ("QUARTERLY", 1, "2026-02-01", "2026-03-18")])
def test_a_loans_paid_instalments_stay_paid_however_far_its_day_moves(c, setup, frequency, every, start, moved):
    account = c.account_flows.open_account("Old bank", "BANK", "2025-01-01", "90000").id
    values = dict(kind="LOAN", name="Car", amount="10000", frequency=frequency, interval_count=every, payment_count=10,
                  account_id=account)
    loan = c.planning.create(**values, start_date=start)
    first = [p.due_date for p in c.planning.payments(c.planning.get(loan), "2026-12-31", date(2026, 12, 31))]
    for due in first:
        c.planning.record_payment(loan, due, due, "10000", account)
    c.planning.update(loan, **values, start_date=moved)
    after = c.planning.payments(c.planning.get(loan), "2026-12-31", date(2026, 12, 31))
    assert len(after) == len(first) == 4 and all("PAID" in str(p.status) for p in after)

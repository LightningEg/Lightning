"""NF-12AK4 (#647, owner 2026-11-13): a refund that names a reserve-funded purchase goes back to the reserve first.
#626's case: 1,000 paid from a reserve, 200 refunded next month. The reserve has used 800 and keeps 200; the refund's
month shows 0 plan spending, not -200; Cash and the account balance are unchanged."""
from datetime import date
from decimal import Decimal

import pytest

from lightning.core.dates import parse_month

D = Decimal


def _food(c):
    return c.categories.get_by_code("EXP.PERSONAL.FOOD").id


def _plan(c, month, cid):
    return c.budgets.plan_funded_spending(*parse_month(month)).get(cid, D(0))


def _reserve_case(c, accounts, refund="200"):
    food = _food(c)
    reserve = c.reserves.create("New fridge", "1000")
    c.reserves.allocate(reserve["id"], "1000")
    purchase = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, "1000", food)
    c.reserves.set_expense_link(reserve["id"], purchase.id, "1000")
    money_back = c.transactions.record_refund("2026-10-05", accounts["cib"].id, refund, food)
    return food, reserve, purchase, money_back


def test_a_refund_of_a_reserve_funded_purchase_goes_back_to_the_reserve(c, setup):
    accounts, _ = setup
    food, reserve, purchase, money_back = _reserve_case(c, accounts)
    cash_before = c.reporting.cash_flow(*parse_month("2026-10"))
    balance_before = c.reporting.account_balance(accounts["cib"].id, "2026-10-31")
    assert c.reserves.get(reserve["id"])["spent"] == D("1000")  # before the link, the refund is ordinary money back
    assert _plan(c, "2026-10", food) == D("-200")

    c.refunds.link(money_back.id, purchase.id)
    after = c.reserves.get(reserve["id"])
    assert (after["spent"], after["effective_allocated"]) == (D("800"), D("200"))
    assert _plan(c, "2026-09", food) == D("0") and _plan(c, "2026-10", food) == D("0")
    assert c.budgets.estimate_spending(*parse_month("2026-10")).get(food, D(0)) == D("0")
    assert c.budgets.estimate_spending(*parse_month("2026-09")).get(food, D(0)) == D("0")
    assert [r["name"] for r in c.reserves.refunds_back(money_back.id)] == ["New fridge"]
    assert [row["amount_e6"] for row in c.reserves.links_for_reserve(reserve["id"])] == [-200_000_000, 1_000_000_000]
    # Cash and balances never move for a link.
    cash = c.reporting.cash_flow(*parse_month("2026-10"))
    assert (cash.inflows, cash.outflows, cash.net) == (cash_before.inflows, cash_before.outflows, cash_before.net)
    assert (cash_before.spent, cash.spent) == (D("-200"), D("0"))  # it counts in the purchase's month
    assert c.reporting.account_balance(accounts["cib"].id, "2026-10-31") == balance_before

    c.refunds.unlink(money_back.id)
    assert c.reserves.get(reserve["id"])["spent"] == D("1000")
    assert _plan(c, "2026-10", food) == D("-200")


def test_only_the_reserve_funded_part_returns_to_the_reserve(c, setup):
    accounts, _ = setup
    food = _food(c)
    reserve = c.reserves.create("Holiday", "600")
    c.reserves.allocate(reserve["id"], "600")
    purchase = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, "1000", food)
    c.reserves.set_expense_link(reserve["id"], purchase.id, "600")  # 400 came from the monthly plan
    first = c.transactions.record_refund("2026-10-05", accounts["cib"].id, "500", food)
    second = c.transactions.record_refund("2026-10-20", accounts["cib"].id, "300", food)
    c.refunds.link(first.id, purchase.id)
    c.refunds.link(second.id, purchase.id)
    assert c.reserves.get(reserve["id"])["spent"] == D("0")  # 500 + 100 of the second refill the 600
    # The purchase's month paid 400 from its plan and got the last 200 back; October spent nothing.
    assert (_plan(c, "2026-09", food), _plan(c, "2026-10", food)) == (D("200"), D("0"))
    assert sum(r["amount"] for r in c.reserves.refunds_back(second.id)) == D("100")


def test_reserve_balances_without_refund_links_are_unchanged(c, setup):
    accounts, _ = setup
    food = _food(c)
    reserve = c.reserves.create("Car", "900")
    c.reserves.allocate(reserve["id"], "900")
    purchase = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, "300", food)
    c.reserves.set_expense_link(reserve["id"], purchase.id, "300")
    c.transactions.record_refund("2026-10-05", accounts["cib"].id, "100", food)  # not linked: an ordinary refund
    row = c.reserves.get(reserve["id"])
    assert (row["spent"], row["effective_allocated"]) == (D("300"), D("600"))


@pytest.mark.parametrize("claimed", ["nobody", "someone", "work"])
@pytest.mark.parametrize("funded", ["reserve", "outside the plan"])
def test_money_back_never_takes_a_purchase_off_the_plan_twice(c, setup, claimed, funded):
    """A purchase the month's plan did not pay leaves the plan as it was, whoever pays it back: with a claim on it the
    plan's Spent fell below zero (-4,000 after a 5,000 trip came back)."""
    bank, food = setup[0]["cib"].id, _food(c)
    trip = c.transactions.record_outflow("2026-09-10", bank, "5000", food).id
    c.transactions.record_outflow("2026-09-11", bank, "1000", food)
    if funded == "reserve":
        reserve = c.reserves.create("Trips", "6000")["id"]
        c.reserves.allocate(reserve, "6000")
        c.reserves.set_expense_link(reserve, trip, "5000")
    else:
        c.budgets.set_outside_plan(trip, True)
    if claimed == "someone":
        c.reimbursements.create_claim(trip, "5000")
    elif claimed == "work":
        c.reimbursements.create_work_claim(trip)
    assert _plan(c, "2026-09", food) == D("1000")
    c.paybacks.set_links(c.transactions.record_inflow("2026-10-05", bank, "5000", food).id, [trip])
    assert (_plan(c, "2026-09", food), _plan(c, "2026-10", food)) == (D("1000"), D("0"))
    assert c.budgets.estimate_spending(*parse_month("2026-09"))[food] == D("1000")


def test_what_someone_owed_you_refills_the_reserve_first_as_a_refund_does(c, setup):
    """Owner, 2026-12-23: a claim's receipt left the reserve short, so the same money read as free cash."""
    bank, food = setup[0]["cib"].id, _food(c)
    trip = c.transactions.record_outflow("2026-09-10", bank, "5000", food).id
    reserve = c.reserves.create("Trips", "3000")["id"]
    c.reserves.allocate(reserve, "3000")
    c.reserves.set_expense_link(reserve, trip, "3000")  # 2,000 came from the monthly plan
    c.reimbursements.create_claim(trip, "4000")
    for day, amount, spent, left in (("2026-10-05", "1500", "1500", "2000"), ("2026-10-20", "2500", "0", "1000")):
        c.paybacks.set_links(c.transactions.record_inflow(day, bank, amount, food).id, [trip])
        assert (c.reserves.get(reserve)["spent"], _plan(c, "2026-09", food)) == (D(spent), D(left))


@pytest.mark.parametrize("claimed", ["nobody", "someone", "work"])
def test_free_cash_is_the_same_whoever_pays_a_reserve_back(c, setup, claimed):
    bank, food = setup[0]["cib"].id, _food(c)
    reserve = c.reserves.create("Trips", "5000")["id"]
    c.reserves.allocate(reserve, "5000")
    before = c.forecaster.free_cash(date(2026, 12, 31))
    trip = c.transactions.record_outflow("2026-10-02", bank, "1000", food).id
    c.reserves.set_expense_link(reserve, trip, "1000")
    if claimed == "someone":
        c.reimbursements.create_claim(trip, "1000")
    elif claimed == "work":
        c.reimbursements.create_work_claim(trip)
    assert c.forecaster.free_cash(date(2026, 12, 31)) == before
    back = c.transactions.record_inflow("2026-10-05", bank, "1000", food).id
    c.paybacks.set_links(back, [trip])
    assert c.reserves.get(reserve)["spent"] == 0 and c.reserves.get(reserve)["effective_allocated"] == D("5000")
    assert c.forecaster.free_cash(date(2026, 12, 31)) == before
    c.transactions.void(back)
    assert c.reserves.get(reserve)["spent"] == D("1000")


@pytest.mark.parametrize("kind", ["someone", "work", "work, closed"])
def test_your_own_part_stays_in_the_plan_once_the_rest_came_back_to_the_reserve(c, setup, kind):
    """1,000 paid, 500 of it from a reserve, 600 owed: once the 600 is back the reserve is whole and 400 is the plan's."""
    bank, food = setup[0]["cib"].id, _food(c)
    reserve = c.reserves.create("Trips", "1000")["id"]
    c.reserves.allocate(reserve, "1000")
    trip = c.transactions.record_outflow("2026-09-10", bank, "1000", food).id
    c.reserves.set_expense_link(reserve, trip, "500")
    claim = (c.reimbursements.create_claim if kind == "someone" else c.reimbursements.create_work_claim)(trip, "600")
    c.paybacks.set_links(c.transactions.record_inflow("2026-10-05", bank, "600", food).id, [trip])
    if kind == "work, closed":
        c.reimbursements.close_work_claim(claim["id"], "2026-10-30")
    assert (c.reserves.get(reserve)["spent"], _plan(c, "2026-09", food), _plan(c, "2026-10", food)) == (0, 400, 0)


def test_money_received_ahead_refills_the_reserve_only_once_it_has_paid(c, setup, monkeypatch):
    bank, food = setup[0]["cib"].id, _food(c)
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-09-30")
    reserve = c.reserves.create("Trips", "1000")["id"]
    c.reserves.allocate(reserve, "1000")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-31")
    ahead = c.transactions.record_inflow("2026-10-05", bank, "1000", food).id
    trip = c.transactions.record_outflow("2026-10-20", bank, "1000", food).id
    c.reserves.set_expense_link(reserve, trip, "1000")
    claim = c.reimbursements.create_claim(trip, "1000")
    c.reimbursements.link_receipt(claim["id"], ahead, "1000")
    assert [c.reserves.allocation_at(day) for day in ("2026-10-10", "2026-10-25", "2026-12-31")] == [D("1000")] * 3


@pytest.mark.parametrize("reserve_paid,received,refunded,spent,plan", [("700", "600", "100", 0, 300), ("500", None, "400", 100, 500)])
def test_a_refund_of_works_part_leaves_your_own_part_in_the_plan(c, setup, reserve_paid, received, refunded, spent, plan):
    """The whole 1,000 was work's; work paid less than it, a shop refunded some, and the claim was closed."""
    bank, food = setup[0]["cib"].id, _food(c)
    reserve = c.reserves.create("Trips", "1000")["id"]
    c.reserves.allocate(reserve, "1000")
    trip = c.transactions.record_outflow("2026-10-10", bank, "1000", food).id
    c.reserves.set_expense_link(reserve, trip, reserve_paid)
    claim = c.reimbursements.create_work_claim(trip, "1000")["id"]
    if received:
        c.reimbursements.link_receipt(claim, c.transactions.record_inflow("2026-11-06", bank, received, food).id, received)
    c.refunds.link(c.transactions.record_inflow("2026-11-09", bank, refunded, food).id, trip, refunded)
    c.reimbursements.close_work_claim(claim, "2026-12-30")
    assert (c.reserves.get(reserve)["spent"], sum(_plan(c, month, food) for month in ("2026-10", "2026-11", "2026-12"))) == (spent, plan)

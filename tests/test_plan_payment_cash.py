"""Paying a partially reserved bill reduces bank cash without charging free cash twice."""
from datetime import date
from decimal import Decimal as D


def test_exact_payment_keeps_free_cash_and_net_worth_stable(c):
    day = date(2026, 12, 31)
    bank = c.account_flows.open_account("Bank", "BANK", day.isoformat(), "10000").id
    bill = c.planning.create(kind="BILL", name="Cover", amount="1000.01", frequency="ONCE",
                             start_date=day.isoformat(), account_id=bank,
                             category_id=c.categories.get_by_code("EXP.PERSONAL.FOOD").id)
    fund = c.reserves.create("Cover fund", "1000.01")["id"]
    c.reserves.allocate(fund, "800.02")
    c.reserves.set_planned_item(fund, bill)
    before = c.position.at(day)
    assert before.bill_reserve_coverage == D("800.02")
    assert before.free_cash == before.net_worth == D("8999.99")
    assert c.reconciliation.balance(bank, day.isoformat()) == 10000
    txn = c.planning.record_payment(bill, day.isoformat(), day.isoformat(), "1000.01", bank)
    c.reserves.fund_bill_payment(bill, txn)  # retry the link
    after = c.position.at(day)
    assert c.reconciliation.balance(bank, day.isoformat()) == D("8999.99")
    assert after.free_cash == after.net_worth == before.free_cash
    assert after.bill_reserve_coverage == after.reserves == after.bills_due == 0


def test_early_principal_and_fee_only_reduce_net_worth_by_fee(c):
    from lightning.planning.loan_actions import record_early_payment

    day = "2026-12-05"
    bank = c.account_flows.open_account("Bank", "BANK", "2026-12-01", "20000").id
    loan = c.planning.create(kind="LOAN", name="Course", amount="1000", frequency="MONTHLY",
                             start_date="2026-12-20", payment_count="10", account_id=bank,
                             category_id=c.categories.get_by_code("EXP.SYSTEM.LOANS").id)
    before = c.position.at(day)
    assert before.net_worth == 10000
    payment = record_early_payment(c.planning, loan, "5000", "99.99", day, bank, "10000")
    after = c.position.at(day)
    assert after.loans_still_to_pay == 5000
    assert after.net_worth == D("9900.01")
    assert c.reconciliation.balance(bank, day) == D("14900.01")
    c.transactions.void(payment)
    assert c.position.at(day).net_worth == before.net_worth
    assert c.reconciliation.balance(bank, day) == 20000

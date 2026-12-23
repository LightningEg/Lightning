"""Cash moves on the payment date. Linked reimbursements reduce the original spending."""
from decimal import Decimal as D


def test_partial_payback_crosses_month_boundary_without_moving_cash_backwards(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "10000").id
    trip = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    first = c.transactions.record_outflow("2026-09-29", bank, "100.01", trip).id
    second = c.transactions.record_outflow("2026-09-30", bank, "50.02", trip).id
    paid = c.transactions.record_inflow("2026-10-01", bank, "120.02", trip).id
    c.paybacks.set_links(paid, [first, second])

    assert c.reconciliation.balance(bank, "2026-09-30") == D("9849.97")
    assert c.reconciliation.balance(bank, "2026-10-01") == D("9969.99")
    for start, end, spent in [("2026-09-01", "2026-09-30", D("30.01")),
                              ("2026-10-01", "2026-10-31", D("0")),
                              ("2026-09-01", "2026-10-31", D("30.01"))]:
        assert c.reporting.cash_flow(start, end).spent == spent
        assert sum(row["value"] for row in c.reporting.spending_lines(start, end)) == spent
        assert sum(row.value for row in c.reporting.spending_by_category(start, end)) == spent


def test_linked_refund_crosses_month_end_but_cash_keeps_its_posting_day(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-11-01", "10000").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    purchase = c.transactions.record_outflow("2026-11-30", bank, "100.01", food)
    refund = c.transactions.record_refund("2026-12-01", bank, "99.99", food)
    c.refunds.link(refund.id, purchase.id)
    start, end = "2026-11-30", "2026-12-01"
    daily = c.reporting.flows_by_date(start, end)
    assert daily[start]["spent"] == D("0.02")
    assert daily[end]["spent"] == 0
    assert daily[start]["net"] == D("-100.01")
    assert daily[end]["net"] == D("99.99")
    assert c.reporting.cash_flow(start, end).spent == D("0.02")
    c.refunds.unlink(refund.id)
    assert c.reporting.flows_by_date(start, end)[end]["spent"] == D("-99.99")
    assert c.reconciliation.balance(bank, end) == D("9999.98")

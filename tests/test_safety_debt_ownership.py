"""Only owned money can cover debt, even when the bank holds more."""
from datetime import date
from decimal import Decimal as D


def test_debt_ratios_use_owned_cash_and_ignore_reserve_transfers(c):
    day = date(2026, 12, 31)
    bank = c.account_flows.open_account("Bank", "BANK", day.isoformat(), "8000").id
    c.transactions.record_inflow(day.isoformat(), bank, "2000", c.categories.get_by_code("EXP.WORK.SALARY").id,
                                 owner_id=c.counterparties.create("Someone"))
    c.planning.create(kind="LOAN", name="Car", amount="500", frequency="MONTHLY", start_date="2027-01-05",
                      payment_count="4", category_id=c.categories.get_by_code("EXP.PERSONAL.FOOD").id)
    fund = c.reserves.create("Emergency", "1000")["id"]
    for allocation in (0, 1000):
        if allocation:
            c.reserves.allocate(fund, str(allocation))
        health = c.health.at(day)
        assert health.debt_to_cash.part == health.debt_to_net_worth.part == 2000
        assert health.debt_to_cash.whole == 8000
        assert health.debt_to_cash.percent == D("25")
        assert health.debt_to_net_worth.whole == 6000
        assert c.position.at(day).free_cash == 8000 - allocation


def test_annual_foreign_bill_uses_the_dated_rate_for_monthly_cost(c):
    from lightning.database.currencies import CurrencyRegistry

    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-12-01", "48")
    c.fx.save("USD", "2026-12-31", "50")
    bank = c.account_flows.open_account("Dollar bank", "BANK", "2026-12-01", "500", currency="USD").id
    c.planning.create(kind="BILL", name="Course", amount="120", frequency="YEARLY",
                      start_date="2027-01-01", account_id=bank,
                      category_id=c.categories.get_by_code("EXP.PERSONAL.FOOD").id)
    for day, monthly in [(date(2026, 12, 30), 480), (date(2026, 12, 31), 500)]:
        health = c.health.at(day)
        assert health.bills_a_month == health.fixed_costs_to_income.part == monthly
        assert health.debt_to_cash.part == 0
        assert c.reconciliation.balance(bank, day.isoformat()) == 500

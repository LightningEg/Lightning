"""Budget consumption follows posted, personally funded spending."""
from decimal import Decimal as D


def test_budget_excludes_custody_and_tracks_void_and_restore(c):
    day = "2026-12-31"
    bank = c.account_flows.open_account("Bank", "BANK", day, "10000").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    owner = c.counterparties.create("Someone")
    c.budgets.set_budget(food, "2026-12", "500", schedule=c.schedules.view())
    c.transactions.record_inflow(day, bank, "75", salary, owner_id=owner)
    c.transactions.record_outflow(day, bank, "75", food, owner_id=owner)
    expense = c.transactions.record_outflow(day, bank, "199.99", food)

    def check(spent, left):
        view = c.budgets.month_view("2026-12", schedule=c.schedules.view())
        row = next(row for section in view.sections for row in section.lines if row.code == "EXP.PERSONAL.FOOD")
        assert row.actual == view.actual == spent
        assert row.remaining == left
        assert c.reconciliation.balance(bank, day) == 10000 - spent

    check(D("199.99"), D("300.01"))
    c.transactions.void(expense.id)
    check(0, 500)
    c.transactions.restore(expense.id)
    check(D("199.99"), D("300.01"))

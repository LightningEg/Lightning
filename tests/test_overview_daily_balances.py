"""Compare daily balances to an independent tally kept in whole piastres."""
import random
from datetime import date, timedelta
from decimal import Decimal


def test_ninety_daily_closes_reconcile_after_transfers_and_corrections(c):
    bank, wallet = [
        c.account_flows.open_account(kind, kind, "2026-08-31", "10000").id
        for kind in ("BANK", "CASH")
    ]
    other = c.counterparties.create("Someone")
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    rng = random.Random(938945)
    balances = {bank: 1_000_000, wallet: 1_000_000}
    held = income = spent = 0
    start = date(2026, 9, 1)

    for offset in range(90):
        day = (start + timedelta(days=offset)).isoformat()
        source, target = rng.sample([bank, wallet], 2)
        earned, moved, cost, entrusted = [rng.randrange(1, 10000) for _ in range(4)]
        c.transactions.record_inflow(day, source, Decimal(earned) / 100, salary)
        c.transactions.record_transfer(day, source, target, Decimal(moved) / 100)
        expense = c.transactions.record_outflow(day, target, Decimal(cost) / 100, food)
        c.transactions.record_inflow(day, bank, Decimal(entrusted) / 100, salary, owner_id=other)
        if offset % 5 == 0:
            c.transactions.void(expense.id)
            if offset % 10 == 0:
                c.transactions.restore(expense.id)
            else:
                cost = 0

        balances[source] += earned - moved
        balances[target] += moved - cost
        balances[bank] += entrusted
        held += entrusted
        income += earned
        spent += cost

        for account, expected in balances.items():
            assert c.reconciliation.balance(account, day) * 100 == expected, (day, account)
            assert c.reporting.account_balance(account, day) * 100 == expected, (day, account)
        position = c.position.at(day, match_payments=False)
        assert position.held_for_others * 100 == held, day
        assert position.net_worth * 100 == position.free_cash * 100 == 2_000_000 + income - spent, day
        flow = c.reporting.cash_flow(start, day)
        assert flow.net * 100 == income - spent, day
        assert flow.spent * 100 == spent, day

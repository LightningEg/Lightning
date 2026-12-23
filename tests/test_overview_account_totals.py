"""Verify dashboard totals against known cash movements, including money held for others."""
from decimal import Decimal as D

from fastapi.testclient import TestClient

from lightning.ui.web import create_app


def test_overview_separates_bank_balance_ownership_and_available_cash(c):
    day = "2026-12-31"
    bank = c.account_flows.open_account("Bank", "BANK", day, "10000")
    broker = c.account_flows.open_account("Broker", "BROKERAGE", day, "0")
    owner = c.counterparties.create("Someone")
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.transactions.record_inflow(day, bank.id, "2000", salary, owner_id=owner)
    c.transactions.record_transfer(day, bank.id, broker.id, "1999.99")
    c.transactions.record_outflow(day, bank.id, "0.01", food)
    with TestClient(create_app(c)) as client:
        page = client.get("/")
        assert page.status_code == 200
        position = page.context["pos"]
    assert c.reconciliation.balance(bank.id, day) == 10000
    assert position.held_for_others == 2000
    assert position.brokerage_cash == D("1999.99")
    assert position.net_worth == D("9999.99")
    assert position.free_cash == 8000


def test_moving_ownership_changes_net_worth_without_creating_spending(c):
    day = "2026-12-31"
    bank = c.account_flows.open_account("Bank", "BANK", "2026-11-30", "10000").id
    other = c.counterparties.create("Someone")
    c.transactions.change_cash_ownership("2026-12-01", bank, "2000.01", None, other)
    c.transactions.change_cash_ownership(day, bank, "0.01", other, None)
    assert c.reconciliation.balance(bank, day) == 10000
    assert c.position.at("2026-12-30").net_worth == D("7999.99")
    assert c.position.at(day).net_worth == 8000
    bridge = c.reporting.bridge("2026-12-01", day)
    assert bridge.closing == bridge.expected_closing == 8000
    assert c.reporting.cash_flow("2026-12-01", day).net == 0

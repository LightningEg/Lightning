"""Reads that every page's alerts ask stay small when the history is long (perf, measured on 6,000 extra entries)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from lightning.core.memo import request_cache


@pytest.fixture
def repaid(c, setup, monkeypatch):
    """Five years of taxi rides, one of them repaid, and one receipt in another category."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    bank = c.account_flows.open_account("Old bank", "BANK", "2021-01-01", "900000", institution="CIB")
    taxi, tools = (c.categories.get_by_code(code) for code in ("EXP.WORK.TRANSPORT", "EXP.WORK.SOFTWARE"))
    for week in range(260):
        c.transactions.record_outflow((date(2021, 1, 4) + timedelta(weeks=week)).isoformat(), bank.id, "120", taxi.id)
    ride = c.transactions.record_outflow("2026-09-08", bank.id, "120", taxi.id, counterparty="Uber")
    receipt = c.transactions.record_inflow("2026-09-21", bank.id, "120", taxi.id, counterparty="ACME")
    c.transactions.record_inflow("2026-09-22", bank.id, "75", tools.id, counterparty="ACME")
    return ride, receipt, bank, taxi


def test_only_expenses_a_receipt_can_pair_with_are_measured(c, repaid, monkeypatch):
    ride, receipt, _, _ = repaid
    asked = []
    measure = type(c.reimbursements)._expense_capacities

    def spy(self, ids=None):
        asked.append(ids)
        return measure(self, ids)
    monkeypatch.setattr(type(c.reimbursements), "_expense_capacities", spy)
    (pair,) = c.reimbursements.suggested_pairs()
    assert (pair["expense_id"], pair["receipt_id"], pair["ambiguous"]) == (ride.id, receipt.id, False)
    assert asked == [[ride.id]]


def test_the_ninety_day_limit_includes_its_last_day(c, repaid):
    _, receipt, bank, taxi = repaid
    last = c.transactions.record_outflow("2026-06-23", bank.id, "120", taxi.id)   # 90 days before the receipt
    c.transactions.record_outflow("2026-06-22", bank.id, "120", taxi.id)          # 91
    pairs = c.reimbursements.suggested_pairs()
    assert last.id in {p["expense_id"] for p in pairs} and len(pairs) == 2 and all(p["ambiguous"] for p in pairs)


def test_a_transaction_asks_only_about_itself(c, repaid):
    ride, *_ = repaid
    (found,) = c.reimbursements.eligible_expenses([ride.id])
    assert found == next(e for e in c.reimbursements.eligible_expenses() if e["transaction_id"] == ride.id)
    assert c.reimbursements.eligible_expenses([]) == []


def test_matching_a_bill_reads_its_days_not_the_whole_account(c, repaid):
    _, _, bank, taxi = repaid
    sent = []
    read = c.db.all
    c.db.all = lambda sql, params=(): sent.append((sql, params)) or read(sql, params)
    try:
        rows = c.planning.repo.candidates(False, bank.id, taxi.id, None, "2026-09-01", "2026-09-30", "EGP")
    finally:
        c.db.all = read
    assert [row["date"] for row in rows] == ["2026-09-08"]
    plan = " | ".join(row["detail"] for row in read("EXPLAIN QUERY PLAN " + sent[0][0], sent[0][1]))
    assert "ix_ledger_" not in plan, plan


def test_category_names_are_worked_out_once_a_page(c):
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    plain = c.categories.display_name(food)
    with request_cache(c.db):
        assert c.categories.display_name(food) == c.categories.display_name(food) == plain
        c.categories.repo.rename(food, "Groceries") if hasattr(c.categories.repo, "rename") else c.db.execute(
            "UPDATE categories SET name='Groceries' WHERE id=?", (food,))
        assert c.categories.display_name(food).endswith("Groceries")  # a rename in the same request shows at once

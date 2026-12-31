"""A month checked against the bank protects the money, not the words (owner, 2026-12-31): payee, notes, category and a
split of the same total can still change; the amount, the date, the account and the row itself cannot."""
from __future__ import annotations

import pytest

from lightning.core.errors import ValidationError
from lightning.undo import user_action

DAY = "2026-10-01"


@pytest.fixture
def checked(c, setup):
    accounts, cats = setup
    bank = accounts["cib"].id
    txn = c.transactions.record_outflow(DAY, bank, "20", cats["EXP.PERSONAL.FOOD"].id, counterparty="Shop", notes="old")
    c.reconciliation.close(bank, DAY, c.reconciliation.balance(bank, DAY))
    other = cats["EXP.WORK.SOFTWARE"]
    return bank, txn, cats["EXP.PERSONAL.FOOD"].id, other.id


def _still_checked(c, bank, txn_id):
    assert c.reconciliation.checked_through(bank) == DAY
    assert not c.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE transaction_id=? AND cleared=0", (txn_id,))
    with pytest.raises(ValidationError, match="Unlock it first"):
        c.transactions.void(txn_id)


def test_payee_notes_and_category_change_on_a_checked_row(c, checked):
    bank, txn, food, other = checked
    before = c.reconciliation.balance(bank, DAY)
    saved = c.transactions.update_in_account(txn.id, bank, DAY, "-20", other, counterparty="Carrefour", notes="new")
    assert (saved.id, saved.counterparty, saved.notes) == (txn.id, "Carrefour", "new")
    assert [line.category_id for line in saved.lines] == [other]
    assert c.reconciliation.balance(bank, DAY) == before
    _still_checked(c, bank, txn.id)
    assert c.transactions.set_category([txn.id], food) == ([txn.id], [])
    _still_checked(c, bank, txn.id)


def test_a_checked_expense_can_be_split_into_categories(c, checked):
    bank, txn, food, other = checked
    assert len(c.transactions.update_expense_split(txn.id, [(food, "12"), (other, "8")]).lines) == 2
    _still_checked(c, bank, txn.id)


@pytest.mark.parametrize("change", ["amount", "date", "account"])
def test_the_money_of_a_checked_row_stays_locked(c, setup, checked, change):
    bank, txn, food, _ = checked
    wallet = next(a.id for a in setup[0].values() if a.id != bank and a.currency == "EGP" and a.account_type.value in ("CASH", "BANK"))
    with pytest.raises(ValidationError, match="Unlock it first"):
        c.transactions.update_money(txn.id, "2026-10-02" if change == "date" else DAY,
                                    wallet if change == "account" else bank, "21" if change == "amount" else "20", food)
    kept = c.transactions.get(txn.id)
    assert (kept.date, kept.lines[0].account_id, kept.lines[0].quantity) == (DAY, bank, txn.lines[0].quantity)
    _still_checked(c, bank, txn.id)


def test_a_payee_with_checked_rows_can_be_renamed(c, checked):
    bank, txn, food, _ = checked
    payee = c.db.scalar("SELECT counterparty_id FROM transactions WHERE id=?", (txn.id,))
    if payee is None:
        payee = c.counterparties.create("Shop")
        payee = getattr(payee, "id", payee)
    c.counterparties.rename(int(payee), "Corner shop", food)
    assert c.transactions.get(txn.id).counterparty == "Corner shop"
    _still_checked(c, bank, txn.id)


def test_the_edit_can_be_undone_and_the_month_stays_checked(c, checked):
    bank, txn, food, other = checked
    with user_action("Change category"):
        c.transactions.set_category([txn.id], other)
    c.undo.replay(expected_id=c.undo.available()["undo"]["id"])
    assert [line.category_id for line in c.transactions.get(txn.id).lines] == [food]
    _still_checked(c, bank, txn.id)

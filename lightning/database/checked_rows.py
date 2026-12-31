"""Edits to rows inside a month checked against the bank (owner, 2026-12-31: the check protects the money, not the words)."""
from __future__ import annotations

from contextlib import contextmanager

from lightning.core.errors import ValidationError
from lightning.database.connection import CHECKED_MONTH_MESSAGE, Database


@contextmanager
def keeping_checked_money(db: Database, txn_id: int | None = None):
    """Let an edit through the checked-month triggers when it leaves the checked money as it was.

    Payee, notes, category, owner and a split of the same total may change; a date, an amount, an account or a deleted
    row in the checked part may not. ``txn_id`` is the one transaction edited; None is an edit that spans many (a payee's
    new name). The marks are lifted and put back in one database transaction, so a refusal leaves everything as it was.
    """
    with db.transaction():
        marks = db.all(
            "SELECT * FROM reconciled_through r WHERE EXISTS(SELECT 1 FROM ledger_entries le "
            "WHERE le.account_id=r.account_id AND le.date<=r.date AND (? IS NULL OR le.transaction_id=?))",
            (txn_id, txn_id))
        if not marks:
            yield
            return
        before = _money(db, marks, txn_id)
        for mark in marks:
            db.execute("DELETE FROM reconciled_through WHERE account_id=?", (mark["account_id"],))
        yield
        if _money(db, marks, txn_id) != before:
            raise ValidationError(CHECKED_MONTH_MESSAGE)
        for mark in marks:
            if txn_id is not None:  # rewritten lines stay cleared, as the check left them
                db.execute("UPDATE ledger_entries SET cleared=1 WHERE transaction_id=? AND account_id=? AND date<=? "
                           "AND cleared=0", (txn_id, mark["account_id"], mark["date"]))
            db.execute("INSERT INTO reconciled_through(account_id,date,bank_balance_e6,checked_at) VALUES(?,?,?,?)",
                       (mark["account_id"], mark["date"], mark["bank_balance_e6"], mark["checked_at"]))


def _money(db: Database, marks, txn_id: int | None) -> list[tuple]:
    """What moved in the checked accounts: each transaction's units by day and asset, and whether it counts."""
    return [tuple(row) for mark in marks for row in db.all(
        "SELECT le.transaction_id,t.status,t.date,le.account_id,le.asset_id,le.date,SUM(le.quantity_e6) "
        "FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id "
        "WHERE le.account_id=? AND (? IS NULL OR le.transaction_id=?) "
        "GROUP BY le.transaction_id,le.asset_id,le.date ORDER BY le.transaction_id,le.asset_id,le.date",
        (mark["account_id"], txn_id, txn_id))]

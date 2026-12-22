"""Catch up by ticking (IV-11AQ): the late bills the person says were paid, saved in one press. Each is settled as its
own pay page would: a payment already in the transactions is linked, else one is recorded with the planned amount, on
its due date, from its usual account. A bill that needs a choice is not tickable; its row opens the pay page."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from lightning.core.errors import ValidationError
from lightning.planning.domain import Payment


@dataclass(frozen=True)
class LateBill:
    payment: Payment
    tickable: bool   # False: no usual account or category, or several payments could be this one
    currency: str    # "" in the profile's own currency, else the bill's

    @property
    def key(self) -> str:
        return key_of(self.payment)


def key_of(payment: Payment) -> str:
    return f"{payment.item.id}:{payment.due_date}"


def _matches(planning, payment: Payment, day: date) -> list[dict]:
    linked = planning.linked_transaction_ids()
    return [row for row in planning.candidates(payment, day, any_account=True) if row["id"] not in linked]


def late_bills(planning, payments, day: date) -> list[LateBill]:
    def clear(payment):
        found = len(_matches(planning, payment, day))  # not money: how many
        return found == 1 or found == 0 and bool(payment.item.account_id and payment.item.category_id)

    def currency(payment):
        code = planning.accounts.get(payment.item.account_id).currency if payment.item.account_id else ""
        return "" if code == planning.transactions.base_currency else code
    return [LateBill(payment, clear(payment), currency(payment)) for payment in payments]


def settlement(planning, key: str, day: date) -> tuple[Payment, int | None] | None:
    """How a ticked bill is settled now: its payment, with the transaction to link or None to record one. None when it
    is already settled, so a second press changes nothing."""
    item_id, _, due = key.partition(":")
    item = planning.get(int(item_id)) if item_id.isdigit() else None
    payment = planning.scheduled_payment(item, due, day) if item else None
    if payment is None or item.is_income:
        raise ValidationError("That payment is not on the schedule.")
    if not payment.outstanding:
        return None
    found = _matches(planning, payment, day)
    if len(found) == 1:  # not money: how many
        return payment, found[0]["id"]
    if found or not (item.account_id and item.category_id):
        raise ValidationError(f"{item.name}: open it to choose how it was paid.")
    return payment, None

"""Bills that money kept apart will pay (owner, 2026-12-22).

Free cash starts without the cash kept apart (a dollar account, a broker's cash, an account you set apart), so a bill
that such an account pays must not come off it as well: Safe to spend fell by the bill until the day it was paid, then
jumped back. What the account can pay is added back; a shortfall still counts against Free cash.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from lightning.core.dates import fmt_date
from lightning.core.money import ZERO


def kept_apart_bills(planning, reporting, as_of: date, until: date) -> dict[tuple[int, str], Decimal]:
    """{(planned item, due date): what its own kept-apart account can pay of it}, in the profile currency.

    Each account's owned cash is given out once, to its earliest unpaid payments. The part a reserve already covers
    is left out, so one bill is never added back twice."""
    accounts = {item.account_id for item in planning.items() if not item.is_income and item.account_id}
    if not accounts:
        return {}
    available = {row["id"]: row["value"] for row in reporting.owned_cash_kept_apart_by_account(fmt_date(as_of))
                 if row["id"] in accounts and row["value"] > ZERO}
    if not available:
        return {}
    reserved = planning.bill_reserve_coverage(as_of, until)
    out = {}
    for payment in sorted(planning.all_payments(until, as_of), key=lambda p: (p.due_date, p.item.id)):
        item = payment.item
        left = available.get(item.account_id, ZERO)
        if item.is_income or not payment.outstanding or left <= ZERO:
            continue
        owed = (planning.amount_in_base(payment, payment.still_owed, as_of)
                - reserved.get((item.id, payment.due_date), ZERO))
        paid = min(left, owed)
        if paid > ZERO:
            out[(item.id, payment.due_date)] = paid
            available[item.account_id] = left - paid
    return out

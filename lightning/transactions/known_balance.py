"""A starting balance the person typed for a day stays true when older payments are read from bank SMS (owner, 2026-12-22)
or a statement (owner, 2026-12-23).

"15,000 today", then a 420 payment from two weeks ago: the 15,000 already had the 420 taken off. So the payment is saved
on its own day and the starting balance moves back to before it, as 15,420. What was typed, and its day, stay in the
memo of the starting balance's own line, which every paired device receives with the entry. From then on anything
saved, edited, deleted or restored before that day moves the starting balance again, never today's.
"""
from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal

from lightning.core.dates import parse_date
from lightning.core.ledger import Effect, PostingLine
from lightning.core.money import ZERO, from_e6

PLAIN = "Opening balance"
_KNOWN = re.compile(r"^Opening balance; (-?\d+(?:\.\d+)?) known on (\d{4}-\d{2}-\d{2})$")


def _older(service, account_id: int, asset_id: int, owner_id, day: str, without=()) -> tuple[Decimal, str | None]:
    """The sum of the account's posted money before ``day``, starting balance apart, and its first day. ``without`` leaves
    out the entries only now being saved."""
    marks = ",".join("?" for _ in without)
    row = service.db.one(
        "SELECT COALESCE(SUM(le.quantity_e6),0) total, MIN(le.date) first FROM ledger_entries le "
        "JOIN transactions t ON t.id=le.transaction_id WHERE t.status='POSTED' AND t.type<>'OPN' "
        "AND le.account_id=? AND le.asset_id=? AND le.owner_id IS ? AND le.date<?"
        + (f" AND t.id NOT IN ({marks})" if without else ""), (account_id, asset_id, owner_id, day, *without))
    return from_e6(row["total"]), row["first"]


def hold(service, account_id: int, *, saved: tuple[int, ...] = ()) -> None:
    """Put the starting balance where it keeps the balance that was typed. ``saved`` are entries just read from bank SMS:
    with them the balance the account showed on its starting day, before they came, is the one to keep."""
    opening_id = service.repo.opening_txn_id(account_id)
    if not opening_id:
        return  # no starting balance was given: the account is only what its payments say
    opening = service.get(opening_id)
    own = [ln for ln in opening.lines if ln.account_id == account_id]
    line, was = own[0], sum((ln.quantity for ln in own), ZERO)
    found = _KNOWN.match(line.memo or "")
    if found:
        known, day = Decimal(found.group(1)), found.group(2)
    elif saved:
        day = opening.date
        if not any(txn.date < day and any(ln.account_id == account_id for ln in txn.lines)
                   for txn in map(service.get, saved)):
            return
        known = was + _older(service, account_id, line.asset_id, line.owner_id, day, saved)[0]
    else:
        return
    older, first = _older(service, account_id, line.asset_id, line.owner_id, day)
    amount = known - older
    # Money in older than the typed balance, with the spending between them unread, would start the account below zero:
    # there the balance is put right on the day it was typed.
    when = day if first is None or amount < ZERO <= known else first
    memo = f"{PLAIN}; {known} known on {day}" if first else PLAIN
    if (was, opening.date, line.memo) == (amount, when, memo):
        return
    on = parse_date(when, "opening_date")
    # Nothing at the start is still an entry, so what was typed is not forgotten: the typed balance and its opposite.
    parts = [amount] if amount != ZERO else [known, -known]
    if not all(parts):
        return
    rate = service._fx(service.accounts.get(account_id), on)
    lines = [PostingLine.cash(account_id, line.asset_id, part, Effect.OPENING, fx_rate=rate, memo=memo, owner_id=line.owner_id)
             for part in parts]
    service._update(opening, on, lines, opening.description, "", opening.notes, moves_history=True)


def typed_on(opening) -> str:
    found = next((m for line in opening.lines if (m := _KNOWN.match(line.memo or ""))), None)
    return found.group(2) if found else opening.date


def remembers(opening) -> bool:
    return any(_KNOWN.match(line.memo or "") for line in opening.lines)


def retype(service, opening, account_id: int, amount: Decimal, day: str, lines):
    """The person typed another starting balance on an account that keeps one: it is the one kept from now on."""
    lines = [replace(line, memo=f"{PLAIN}; {amount} known on {day}") for line in lines]
    service._update(opening, parse_date(day, "opening_date"), lines, opening.description, "", opening.notes,
                    moves_history=True)
    hold(service, account_id)
    return service.get(opening.id)


def hold_all(service, lines) -> None:
    """After any change to ``lines``: every account among them whose typed balance is being kept."""
    ids = sorted({line.account_id for line in lines})
    if not ids:
        return
    marks = ",".join("?" for _ in ids)
    for row in service.db.all(
            "SELECT DISTINCT le.account_id FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id "
            f"WHERE t.type='OPN' AND t.status='POSTED' AND le.account_id IN ({marks}) "
            "AND le.memo LIKE 'Opening balance; %'", tuple(ids)):
        hold(service, int(row["account_id"]))

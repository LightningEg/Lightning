"""A bonus issue or split stays "so many new units for each old one" when what was held before it changes (NF-5E).

It is saved as the units it added or took away. A purchase, sale or move dated before it, saved, edited, deleted or
restored later, changes the units it applied to, so its own units follow in the same proportion, rounded to what the
investment allows. On the split's own day, entries saved after it came after it.
"""
from __future__ import annotations

from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal

from lightning.core.errors import ValidationError
from lightning.core.money import ZERO, from_e6
from lightning.core.refs import SPLIT_MARK, DocType

NEWEST = 1 << 62  # the place of an entry that has no id yet: after everything saved on its day


def follow(service, removed=(), added=()) -> None:
    """Call before an entry changes. ``removed`` and ``added`` hold (date, transaction id, lines) of what goes and comes."""
    changes: dict[tuple, dict[tuple, Decimal]] = {}
    for sign, entries in ((-1, removed), (1, added)):
        for day, txn_id, lines in entries:
            for line in lines:
                if line.quantity and not service.assets.get_asset(line.asset_id).is_cash:
                    at = changes.setdefault((line.account_id, line.asset_id, line.owner_id), {})
                    at[str(day), txn_id] = at.get((str(day), txn_id), ZERO) + sign * line.quantity
    touched = {txn_id for _, txn_id, _ in [*removed, *added]}
    for key, moved in changes.items():
        moved = {place: units for place, units in moved.items() if units}
        if moved:
            _rescale(service, key, moved, touched)


def _rescale(service, key, moved: dict[tuple, Decimal], touched: set[int]) -> None:
    rows = service.db.all(
        "SELECT t.id, t.date, t.type, t.description, SUM(le.quantity_e6) q FROM ledger_entries le "
        "JOIN transactions t ON t.id=le.transaction_id WHERE t.status='POSTED' AND le.account_id=? AND le.asset_id=? "
        "AND le.owner_id IS ? GROUP BY t.id ORDER BY t.date, t.id", key)
    places = service.assets.get_asset(key[1]).quantity_decimals
    held = shift = ZERO  # the units held before each row as saved, and what the splits so far added to that
    for row in rows:
        units, before = from_e6(row["q"]), held
        held += units
        if row["type"] != DocType.ADJ or row["description"] != SPLIT_MARK or row["id"] in touched or before <= ZERO:
            continue
        now = before + shift + sum((q for place, q in moved.items() if place < (row["date"], row["id"])), ZERO)
        if now == before:
            continue
        after = (now * held / before).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        if now <= ZERO or after == now:  # nothing left for it to change
            raise ValidationError("A bonus or split recorded later needs these units. Delete it first.", "quantity")
        shift += after - now - units
        _save(service, row["id"], after - now)


def _save(service, txn_id: int, units: Decimal) -> None:
    current = service.get(txn_id)
    line = current.lines[0]
    if line.quantity == units:
        return
    head = (line.memo or SPLIT_MARK).rsplit(" ", 1)[0]
    memo = f"{head} {'+' if units >= ZERO else '−'}{abs(units).normalize():f}"
    service.repo.replace_lines(txn_id, current.date, [replace(line, quantity=units, memo=memo)])
    service.audit.record("transaction", txn_id, "edit", f"Units of {current.ref} followed an earlier entry",
                         before=service._snapshot(current), after=service._snapshot(service.get(txn_id)))

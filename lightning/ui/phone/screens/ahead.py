"""Coming up (V2, owner's mockup 2026-12-23): every bill, loan payment and gam'eya instalment still to pay over the next
month, late ones first. Home shows the next few and Plan draws them all, from this one list, so the two agree."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import fmt_date, parse_date
from lightning.planning import bill_state
from lightning.planning.calendar import gameya_due
from lightning.planning.domain import OldRate

DAYS = 30


@dataclass(frozen=True)
class AheadRow:
    name: str
    date: str
    days: int                # days until it is due; 0 today or late
    late: int                # days late
    amount: Decimal          # what is still owed on it, in the profile currency
    category_id: int | None
    circle: bool             # a gam'eya instalment: paid on its circle's page
    href: str
    popup: bool
    old_rate: OldRate | None = None  # the old exchange rate its amount is worked out at


@dataclass(frozen=True)
class Ahead:
    rows: tuple[AheadRow, ...]
    total: Decimal
    until: str               # the last day it looks at


def build(c, day: date, back: str = "%2Fplan", days: int = DAYS) -> Ahead:
    until = day + timedelta(days=days)  # not money
    rows = [AheadRow(b.payment.item.name, b.due_date, b.days_until, b.late_days,
                     c.planning.still_owed_in_base([b.payment], day), b.payment.item.category_id, False,
                     f"/plan/items/{b.payment.item.id}/pay?due={b.due_date}&back={back}", True,
                     c.planning.old_rate(b.payment.item, day))
            for b in bill_state.unpaid_bills(c.planning, day, days)]
    if getattr(c, "gameya", None) is not None:
        for e in gameya_due(c.planning, c.gameya, day, until + timedelta(days=1)):  # not money: it stops the day before
            left = (parse_date(e.date) - day).days  # not money
            rows.append(AheadRow(e.name, e.date, max(left, 0), max(-left, 0), e.left, None, True,
                                 f"/gameya/{e.circle_id}?return_to={back}", False))
    rows.sort(key=lambda r: (r.date, r.name.casefold()))
    return Ahead(tuple(rows), c.reporting.balances_total([r.amount for r in rows]), fmt_date(until))

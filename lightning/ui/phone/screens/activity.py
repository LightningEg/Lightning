"""Activity (IV-3AY8, guideline C11.4): "What moved?", the month's rows with one money line. Services calculate; this
module only picks and orders. What waits is To do's, one tap away with the same count (IV-11AR)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import month_of, parse_month
from lightning.transactions.domain import DocType
from lightning.workflows import todo

ROWS = 120


@dataclass(frozen=True)
class ActivityScreen:
    month: str
    prev_month: str
    next_month: str            # "" for the current month
    rows: tuple                # register rows, newest first (All)
    money_in: Decimal
    money_out: Decimal
    todo_total: int            # To do's own count
    more_rows: bool            # the month holds more rows than are drawn
    in_share: int = 0   # bar lengths (0-100) on one scale: the larger of In and Out is 100 (11D3)
    out_share: int = 0
    ledger_empty: bool = False   # IV-11A2: nothing was ever recorded: say so once, with Add and Import


def _shift(month: str, step: int) -> str:
    first, _ = parse_month(month)
    return month_of(first + timedelta(days=32) if step > 0 else first - timedelta(days=1))  # not money


def build(c, day: date, month: str = "") -> ActivityScreen:
    this = month_of(day)
    try:
        start, end = parse_month(month or this)
    except Exception:
        start, end = parse_month(this)
    shown = month_of(start)
    page, total, _ = c.reporting.register_page(None, start, min(end, day), 1, ROWS)
    flow = c.reporting.cash_flow(start, min(end, day))
    money_in, money_out = flow.inflows, flow.outflows
    top = max(money_in, money_out)
    in_share = int(round(money_in / top * 100)) if top > 0 else 0  # not money: the bar's width
    out_share = int(round(money_out / top * 100)) if top > 0 else 0  # not money: the bar's width
    return ActivityScreen(month=shown, prev_month=_shift(shown, -1), next_month="" if shown >= this else _shift(shown, 1),
                          rows=tuple(r for r in page if r.type != DocType.VAL), money_in=money_in, money_out=money_out,
                          in_share=in_share, out_share=out_share, todo_total=todo.count(c, day), more_rows=total > ROWS,
                          ledger_empty=c.reporting.first_activity_date() is None)

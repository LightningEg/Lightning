"""Weeks that can be compared (owner, 2026-12-29): whole weeks, Saturday to Friday, that go past the end of a month, so
the last week of a month is as long as the first."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import WEEK_STARTS, fmt_date
from lightning.core.money import ZERO

USUAL_WEEKS = 8


@dataclass(frozen=True)
class Week:
    start: date
    end: date
    spent: Decimal       # everything, one-offs included
    usual: Decimal       # one-offs left out
    days: int            # days of it so far: 7 once it has ended

    @property
    def one_off(self) -> Decimal:
        return self.spent - self.usual


def week_start(day: date) -> date:
    return day - timedelta(days=(day.weekday() - WEEK_STARTS) % 7)


def first_day(first: date) -> date:
    """How far back ``weeks`` reads for a month that starts on ``first``."""
    return week_start(first) - timedelta(days=7 * USUAL_WEEKS)


def weeks(everything: dict[str, dict], usual: dict[str, dict], first: date, last: date, now: date,
          since: date | None) -> tuple[list[Week], Decimal | None]:
    """The weeks that touch ``first`` to ``last``, and the usual week: the average of the eight whole weeks before them
    (of those shown that have ended, when nothing was recorded before). ``everything`` and ``usual`` are
    ``flows_by_date``; ``since`` is the day records began."""
    def spent(flows: dict[str, dict], start: date) -> Decimal:
        return sum((flows[key]["spending"] for i in range(7) if (key := fmt_date(start + timedelta(days=i))) in flows), ZERO)

    def week(start: date) -> Week:
        return Week(start, start + timedelta(days=6), spent(everything, start), spent(usual, start),
                    max(min((now - start).days + 1, 7), 0))

    shown, start = [], week_start(first)
    while start <= min(last, now):
        shown.append(week(start))
        start += timedelta(days=7)
    before = [week(week_start(first) - timedelta(days=7 * back)) for back in range(1, USUAL_WEEKS + 1)]
    whole = lambda some: [w.usual for w in some if since and w.start >= since and w.days == 7]  # noqa: E731
    basis = whole(before) or whole(shown)
    return shown, sum(basis, ZERO) / len(basis) if basis else None


def average_day(flows: dict[str, dict], first: date, last: date) -> Decimal:
    """What a day came to between two days, the quiet ones counted."""
    return sum((flow["spending"] for flow in flows.values()), ZERO) / max((last - first).days + 1, 1)

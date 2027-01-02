"""One category's limit, and which categories are worth one (owner, 2026-12-31, mockup "C": one suggestion at a time).

Lightning suggests a limit for a category with everyday spending in each of the last three completed months. It offers
the three ways a limit can be set, each with what it comes to now: the category's average, a share of income, or a fixed
amount. Nothing is limited before the person says so. The amounts are the everyday part, bills apart, as Budget shows."""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from lightning.budgeting.one_number import WINDOW

ZERO = Decimal(0)
MOST_SUGGESTED = 5                  # as every list (owner, 2026-12-24)
SMALLEST = Decimal(100)             # EGP a month: a smaller category is not worth watching
SMALLEST_SHARE = Decimal("0.01")    # nor one under a hundredth of the income
CLOSE = Decimal("0.10")             # an average further than this from the usual holds a one-time purchase
AVERAGE, PERCENT, FIXED = "average", "percent", "own"


@dataclass(frozen=True)
class Way:
    how: str
    amount: Decimal                 # what it comes to this month
    typed: str = ""                 # what its field holds


@dataclass(frozen=True)
class MonthSpent:
    month: str
    value: Decimal
    height: Decimal                 # of the tallest, 0 to 100


@dataclass(frozen=True)
class CategoryLimit:
    category_id: int
    name: str
    ways: tuple[Way, ...]
    how: str                        # the way it is set, or the one offered
    months: tuple[MonthSpent, ...]
    times: int                      # purchases in a usual month
    one_time: Decimal               # one-time purchases the fixed amount leaves out
    own: Decimal | None             # its limit now; None while it has none
    average_months: int
    only: bool                      # its limit is for this month only


def _plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


def read(c, month: str, category_id: int, *, schedule) -> CategoryLimit:
    """A category's limit as its popup shows it, or as it would be offered."""
    one, budgets = c.budgets.one, c.budgets
    rule = budgets.rules_by_hand(month, schedule=schedule).get(category_id)
    own = one.everyday_of(month, category_id, schedule=schedule)
    bills = one.bills_in(month, category_id, schedule=schedule)
    recent = one.recent(month, category_id, schedule=schedule)
    usual = one.usual(month, schedule=schedule).get(category_id, ZERO)
    months_back = rule[2] if rule and rule[2] else WINDOW
    average = budgets.average_for(category_id, month, months_back, schedule=schedule)
    income = budgets.budgeting_income(month, schedule=schedule)
    ways = []
    if average is not None:
        ways.append(Way(AVERAGE, max(average - bills, ZERO)))
    if income:
        share = rule[3] if rule and rule[3] is not None else max(
            ((usual + bills) / income * 100).quantize(Decimal(1), ROUND_HALF_UP), Decimal(1))
        ways.append(Way(PERCENT, max((income * share / 100).quantize(Decimal("0.01")) - bills, ZERO), _plain(share)))
    set_by = None if own is None or rule is None else AVERAGE if rule[2] else PERCENT if rule[3] is not None else FIXED
    fixed = own if set_by == FIXED else one.round_limit(usual)
    ways.append(Way(FIXED, fixed, _plain(fixed) if fixed else ""))
    fits = average is not None and usual and abs(average - bills - usual) <= usual * CLOSE
    top = max((spent for _, spent, _ in recent), default=ZERO)
    return CategoryLimit(
        category_id, c.categories.get(category_id).name, tuple(ways), set_by or (AVERAGE if fits else FIXED),
        tuple(MonthSpent(m, spent, spent / top * 100 if top else ZERO) for m, spent, _ in recent),
        int((Decimal(sum(n for *_, n in recent)) / len(recent)).quantize(Decimal(1), ROUND_HALF_UP)) if recent else 0,
        sum((row["amount"] for row in one.one_time(month, schedule=schedule)
             if row["category_id"] == category_id and not row["counted"]), ZERO),
        own, months_back, bool(rule and rule[1]))


def suggested(c, month: str, *, schedule) -> tuple[CategoryLimit, ...]:
    """The categories worth a limit, largest first: spent on in each of the last three completed months, big enough to
    matter, with no limit of their own or around them, and not skipped before."""
    one = c.budgets.one
    if not one.full_window(month):
        return ()
    usual = one.usual(month, schedule=schedule)
    income = c.budgets.budgeting_income(month, schedule=schedule) or ZERO
    floor = max(SMALLEST, income * SMALLEST_SHARE)
    limited = {cid for own in c.budgets.rules_by_hand(month, schedule=schedule) for cid in one.related(own)}
    away = limited | c.budgets.one_off_ids()
    skipped = _skipped(c, month)
    found = []
    for cid, amount in sorted(usual.items(), key=lambda pair: (-pair[1], pair[0])):
        if amount < floor or cid in away or c.categories.get(cid).is_system or skipped & {str(cid), c.categories.get(cid).code}:
            continue
        if one.months_with_spending(month, cid, schedule=schedule) == WINDOW:
            found.append(cid)
    return tuple(read(c, month, cid, schedule=schedule) for cid in found[:MOST_SUGGESTED])


def _skipped(c, month: str) -> set[str]:
    """The categories the person said no to: for good, or for this month."""
    try:
        said = json.loads(c.settings.get("budget_suppressed_categories") or "{}")
    except ValueError:
        return set()
    if isinstance(said, list):
        return {str(item) for item in said}
    return {key for key, until in said.items() if until in {"never", month}}

"""What the budget that sets itself shows (owner, 2026-12-26, mockup "One number"): the three ways and what each leaves,
how the amount splits, and on the first of a month what moved. OneNumber works out the budget; this module sets it beside
the income, the bills and the gam'eya, and picks and orders for a screen."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.budgeting.one_number import FIXED, PERCENT, RECORDED_BY, USUAL, Budget
from lightning.core.dates import fmt_date, month_of, parse_month
from lightning.core.errors import ValidationError

ZERO = Decimal(0)
LISTED = 5       # five, then Other opens the rest (owner, 2026-12-24)
FRESH_DAYS = 3   # the first days of a month say what the month was set to


@dataclass(frozen=True)
class Way:
    mode: str
    total: Decimal | None      # None: cannot be worked out yet
    value: str = ""            # what its link carries


@dataclass(frozen=True)
class Part:
    category_id: int
    name: str
    amount: Decimal
    own: bool = False          # the person's own amount


@dataclass(frozen=True)
class EverydayScreen:
    month: str
    mode: str                          # the way shown
    ways: tuple[Way, ...]
    budget: Budget | None              # what it comes to; None when it needs something first
    saved: bool                        # a choice is already in force
    value: str                         # the percentage or amount shown
    less: str                          # the percentage one step down and up, "" at the ends
    more: str
    income: Decimal | None
    bills: Decimal
    left: Decimal | None               # income less bills and the budget
    fits: Decimal | None               # the amount that would fit, when it is more than the income leaves
    parts: tuple[Part, ...]
    rest: tuple[Part, ...]
    rest_total: Decimal
    ready_on: str                      # the day a usual exists, when there is none yet
    spent: Decimal                     # everyday spending so far, shown while there is no usual
    one_time: tuple[dict, ...]
    exclusions: tuple = ()             # categories outside the budget, to put back
    error: str = ""


@dataclass(frozen=True)
class Moved:
    """What a new month changed: the limits that came down, and the ones that ask."""
    falls: tuple
    rises: tuple
    total: Decimal
    before: Decimal
    fresh: bool


def _plain(value: Decimal | None) -> str:
    return "" if value is None else f"{value.normalize():f}"


def ready_day(c, day: date) -> str:
    """The first day with a whole recorded month behind it: next month's first, or the one after when this month was
    not recorded from its first week (nor could be: nothing is recorded yet and that week is over)."""
    first = parse_month(month_of(day))[1] + timedelta(days=1)
    if not c.budgets.one.ready(month_of(first)) and (day.day > RECORDED_BY or c.reporting.first_activity_date()):
        first = parse_month(month_of(first))[1] + timedelta(days=1)
    return fmt_date(first)


def build(c, day: date, mode: str = "", value: str = "", exclusions: tuple = ()) -> EverydayScreen:
    one, month, schedule = c.budgets.one, month_of(day), c.schedules.view()
    rule, offers = one.rule(month), one.offers(month, schedule=schedule)
    error = ""
    asked = mode if mode in (USUAL, PERCENT, FIXED) else ""
    shown = asked or (rule.mode if rule else USUAL)
    budget = offers.get(shown)
    if value and shown != USUAL:
        try:
            budget = one.preview(month, shown, value.replace(",", "").replace("٬", ""), schedule=schedule)
        except ValidationError as exc:
            error = exc.message
    ways = tuple(Way(m, (budget if m == shown and budget else offers[m]).total, _plain(offers[m].value)) if m in offers
                 else Way(m, None) for m in (USUAL, PERCENT, FIXED))
    income = c.budgets.budgeting_income(month, schedule=schedule)
    bills = sum(c.budgets.scheduled_payments(month, schedule=schedule).values(), ZERO)
    bills += c.gameya.installments_between(*parse_month(month), c.reporting.base_currency)
    left = income - bills - budget.total if income is not None and budget else None
    own = {} if rule is None else one.own(month, schedule=schedule)
    parts = [Part(cid, c.categories.get(cid).name, amount, cid in own)
             for cid, amount in {**(budget.shares if budget else {}), **own}.items()]
    parts.sort(key=lambda p: (-p.amount, p.name.casefold()))
    cut = LISTED if len(parts) > LISTED + 1 else LISTED + 1  # "Other" never stands for one category
    percent = budget.value if budget and shown == PERCENT else None
    ready = one.ready(month)
    first, _ = parse_month(month)
    return EverydayScreen(
        month=month, mode=shown, ways=ways, budget=budget, saved=rule is not None, value=_plain(budget.value) if budget else "",
        less=_plain(percent - 1) if percent and percent > 1 else "", more=_plain(percent + 1) if percent and percent < 100 else "",
        income=income, bills=bills, left=left,
        fits=max(income - bills, ZERO).quantize(Decimal(1)) if left is not None and left < 0 and income > bills else None,
        parts=tuple(parts[:cut]), rest=tuple(parts[cut:]), rest_total=sum((p.amount for p in parts[cut:]), ZERO),
        ready_on="" if ready else ready_day(c, day),
        spent=sum((line["amount"] for line in c.budgets.everyday_lines(first, day, schedule=schedule)), ZERO) if not ready else ZERO,
        one_time=tuple(row | {"name": c.categories.get(row["category_id"]).name}
                       for row in one.one_time(month, schedule=schedule)[:2]) if shown == USUAL and ready else (),
        exclusions=exclusions, error=error)


def moved(c, day: date) -> Moved | None:
    """What the new month changed; None when nothing did, or the change is old news."""
    one, month, schedule = c.budgets.one, month_of(day), c.schedules.view()
    rule = one.rule(month)
    if rule is None:
        return None
    name = lambda pairs: tuple((cid, c.categories.get(cid).name, share) for cid, share in pairs)  # noqa: E731
    rises = name(sorted(one.asking(month, schedule=schedule).items(), key=lambda p: p[1].amount - p[1].usual))
    fresh = day.day <= FRESH_DAYS and rule.since < month
    own = one.own(month, schedule=schedule)
    falls = name(sorted(((cid, s) for cid, s in one.moved(month, schedule=schedule).items() if s.amount < s.before and cid not in own),
                        key=lambda p: p[1].amount - p[1].before)) if fresh else ()
    if not rises and not falls:
        return None
    before = one.budget(month_of(parse_month(month)[0] - timedelta(days=1)), schedule=schedule)
    total = one.budget(month, schedule=schedule).total
    return Moved(falls[:LISTED], rises[:2], total, before.total if before else total, fresh)  # two questions at a time


def ready_card(c, day: date) -> Budget | None:
    """Spending's card: the budget Lightning can propose, while none is set. It waits for one whole month."""
    month, schedule = month_of(day), c.schedules.view()
    if c.budgets.one.rule(month) is not None or not c.budgets.one.ready(month):
        return None
    budget = c.budgets.one.preview(month, USUAL, schedule=schedule)
    return budget if budget.total else None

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
from lightning.workflows.month_bills import month_bills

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
    typed: str = ""            # what its field holds while the split is edited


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
    editing: bool = False              # the split is open to type over
    only: bool = False                 # the change is for this month only
    back_to: Decimal | None = None     # what the next month goes back to, when only
    typed: tuple[tuple[int, str], ...] = ()   # amounts typed and not saved yet
    exclusions: tuple = ()             # categories outside the budget, to put back
    changed: bool = True               # something here is not kept yet: Keep is offered
    error: str = ""


    @property
    def shown(self) -> str:
        """The value as its field shows it."""
        return f"{Decimal(self.value):,f}" if self.value else ""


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


def typed_amounts(values) -> dict[int, str]:
    """The categories typed over in the page's fields: ``a_<category>`` holds the amount, "" to go back with the rest.
    ``s_<category>`` is what a field showed before it was touched, so one left alone keeps following the budget."""
    plain = {key: str(value).strip().replace(",", "").replace("٬", "") for key, value in values.items()}
    return {int(key[2:]): value for key, value in plain.items()
            if key.startswith("a_") and key[2:].isdigit() and plain.get("s_" + key[2:]) != value}


def to_save(c, month: str, typed: dict[int, str], only: bool) -> dict[int, str | None]:
    """The typed amounts that change something: one the person already gave is left as it was saved, unless an amount
    for this month only is now meant for every month. The first budget asks nothing about that, so it moves none."""
    entries = {entry.category_id for entry in c.budgets.repo.entries_up_to(month) if entry.one_off}
    one = c.budgets.one
    own, first = one.own(month, schedule=c.schedules.view()), one.rule(month) is None
    return {cid: value or None for cid, value in typed.items()
            if not (cid in own and value == _plain(own[cid]) and (only or first or cid not in entries))}


def for_this_month(c, month: str) -> Decimal | None:
    """What the budget goes back to next month, when it was changed for this month only."""
    one = c.budgets.one
    rule = one.choice(month)
    if rule is None or not (rule.only or any(entry.one_off for entry in c.budgets.repo.entries_up_to(month))):
        return None
    return one.every_month(month, schedule=c.schedules.view()).total


def ready_day(c, day: date) -> str:
    """The first day with a whole recorded month behind it: next month's first, or the one after when this month was
    not recorded from its first week (nor could be: nothing is recorded yet and that week is over)."""
    first = parse_month(month_of(day))[1] + timedelta(days=1)
    if not c.budgets.one.ready(month_of(first)) and (day.day > RECORDED_BY or c.reporting.first_activity_date()):
        first = parse_month(month_of(first))[1] + timedelta(days=1)
    return fmt_date(first)


def build(c, day: date, mode: str = "", value: str = "", exclusions: tuple = (), typed: dict[int, str] | None = None,
          editing: bool = False, only: bool | None = None) -> EverydayScreen:
    one, month, schedule = c.budgets.one, month_of(day), c.schedules.view()
    typed = typed or {}
    rule, offers = one.choice(month), one.offers(month, schedule=schedule)
    error = ""
    asked = mode if mode in (USUAL, PERCENT, FIXED) else ""
    shown = asked or (rule.mode if rule else USUAL)
    budget = offers.get(shown)
    before = dict(budget.shares) if budget else {}
    if typed or (value and shown != USUAL):
        amount = value.replace(",", "").replace("٬", "") if value else budget.value if budget else None
        try:
            if shown == USUAL or amount is not None:
                budget = one.preview(month, shown, amount, {cid: v or None for cid, v in typed.items()}, schedule=schedule)
        except ValidationError as exc:
            error = exc.message
    ways = tuple(Way(m, (budget if m == shown and budget else offers[m]).total, _plain(offers[m].value)) if m in offers
                 else Way(m, None) for m in (USUAL, PERCENT, FIXED))
    income = c.budgets.budgeting_income(month, schedule=schedule)
    bills = month_bills(c, month, day).total
    left = income - bills - budget.total if income is not None and budget else None
    own = one.own(month, schedule=schedule)
    before |= own
    if not error:
        own = one.typed(own, {cid: v or None for cid, v in typed.items()})
    parts = [Part(cid, c.categories.get(cid).name, amount, cid in own, f"{amount.normalize():,f}")
             for cid, amount in {**(budget.shares if budget else {}), **own}.items()]
    parts.sort(key=lambda p: (-p.amount, p.name.casefold()))
    if editing:  # typing over an amount does not move its row
        parts.sort(key=lambda p: -before.get(p.category_id, ZERO))
    back_to = for_this_month(c, month)
    only = rule is not None and (back_to is not None if only is None else only)
    cut = LISTED if len(parts) > LISTED + 1 else LISTED + 1  # "Other" never stands for one category
    percent = budget.value if budget and shown == PERCENT else None
    same = rule is not None and shown == rule.mode and (shown == USUAL or budget is None or budget.value == rule.value)
    changed = not same or bool(typed) or bool(error) or back_to is not None or only != rule.only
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
        editing=editing and bool(parts), only=only, typed=tuple(typed.items()),
        back_to=one.every_month(month, schedule=schedule).total if only else None, exclusions=exclusions, changed=changed, error=error)


@dataclass(frozen=True)
class Limit:
    category_id: int
    name: str
    limit: Decimal
    spent: Decimal
    left: Decimal              # below zero when over
    share: Decimal             # of the limit spent, in percent, up to 100
    month_only: bool


def limits(c, month: str, day: date) -> tuple[tuple[Limit, ...], tuple[Limit, ...]]:
    """A month's limits, those over first, then the largest: five, and the rest behind Other."""
    hundred = Decimal(100)
    rows = [Limit(line.category_id, line.name, part.plan, part.spent, part.left,
                  min(max(part.spent / part.plan * 100, ZERO), hundred) if part.plan > 0 else hundred, line.one_off)
            for line, part in limit_lines(c, month, day, schedule=c.schedules.view())]
    rows.sort(key=lambda r: (r.left >= 0, -r.limit, r.name.casefold()))
    cut = LISTED if len(rows) > LISTED + 1 else LISTED + 1
    return tuple(rows[:cut]), tuple(rows[cut:])


@dataclass(frozen=True)
class YourLimits:
    """A month of one amount: the limits the person set, and the rest of the amount as one line (owner, 2026-12-31)."""
    own: tuple[tuple[Limit, str, str], ...]      # each limit, the way it is set and its percentage
    more: tuple[tuple[Limit, str, str], ...]     # the ones past five
    shared: Limit | None                         # everything else, with what is left of the amount for it
    rest: tuple[Limit, ...]                      # the categories that share it


def your_limits(c, month: str, day: date, everyday) -> YourLimits | None:
    """The month's own limits beside everything else. None while no limit was set by hand: the split is shown whole."""
    schedule = c.schedules.view()
    rules = c.budgets.rules_by_hand(month, schedule=schedule)
    held = c.budgets.one.own(month, schedule=schedule)
    top, rest = limits(c, month, day)
    own = [row for row in top + rest if row.category_id in held] if c.budgets.one.rule(month) else []
    if not own:
        return None
    inside = {cid for row in own for cid in c.budgets.one.related(row.category_id)}
    plan = max(everyday.everyday_plan - sum((row.limit for row in own), ZERO), ZERO)
    spent = everyday.everyday_spent - sum((row.spent for row in own), ZERO)
    share = min(max(spent / plan * 100, ZERO), Decimal(100)) if plan else Decimal(100)
    lines = tuple((row, "average" if rules[row.category_id][2] else "percent" if rules[row.category_id][3] is not None else "own",
                   _plain(rules[row.category_id][3])) for row in own)
    cut = LISTED if len(lines) > LISTED + 1 else LISTED + 1
    return YourLimits(lines[:cut], lines[cut:], Limit(0, "Everything else", plan, spent, plan - spent, share, False) if plan or spent else None,
                      tuple(row for row in top + rest if row.category_id not in inside))


def limit_lines(c, month: str, day: date, *, schedule) -> list[tuple]:
    """Each category's limit in a month as (its line, its everyday part): bills and loan payments are left apart."""
    everyday_part, seen, lines = c.forecaster.everyday_by_category(month, day), set(), []
    for section in c.budgets.month_view(month, schedule=schedule).sections:
        for line in section.lines:
            if (line.depth <= 1 or line.direct is None or line.from_loans or line.from_bills
                    or line.category_id in seen or line.available is None):
                continue
            seen.add(line.category_id)
            part = everyday_part.get(line.category_id)
            if part is None or (part.plan <= 0 and not part.spent):
                continue                                    # all bills: they are listed apart
            lines.append((line, part))
    return lines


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

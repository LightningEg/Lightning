"""Budget, flexible first (IV-3AY9, guideline C11.2): "How much is left, and on what?". The hero is the everyday money
left in the month's plan (the forecaster's EverydayBudget, the figure the PC's Everyday card shows), the list holds
flexible categories only with *left* as the figure, and every bill and loan payment is one Fixed costs row, so a
fixed cost never drags the pace or shows as "0 left". Services calculate; this module only picks and orders."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.workflows.review import ReviewInbox
from lightning.ui.answers import budget_step
from lightning.budgeting.domain import spent_alone, spent_outside
from lightning.core.dates import month_of, parse_month
from lightning.planning.domain import plan_parts
from lightning.ui.charts import ranked_donut
from lightning.ui.budget_exclusions import exclusion_context

ZERO = Decimal(0)
ATTENTION = 4          # Needs attention shows at most this many, then "and N more"
AHEAD_POINTS = 10      # a category this many points ahead of the month's pace needs attention


@dataclass(frozen=True)
class CategoryRow:
    category_id: int
    name: str
    limit: Decimal
    spent: Decimal
    left: Decimal              # negative when over
    share: float               # 0-100 for the bar
    attention: bool
    state: str = "ok"          # "over" | "ahead" (ahead of the month's pace) | "done" (spent to the plan, nothing left) | "ok"
    month_only: bool = False


@dataclass(frozen=True)
class BudgetScreen:
    month: str
    prev_month: str
    next_month: str            # "" after this month; this month leads to the read-only next month (NF-12AL4)
    state: str                 # "no_plan" | "past" | "current" | "future"
    left: Decimal | None       # everyday money left in the plan; None with no plan
    used_pct: int | None
    pace_gap: Decimal | None   # everyday spent less the pace; negative is under it (current month only)
    per_day: Decimal | None
    attention: tuple[CategoryRow, ...]
    attention_more: int
    categories: tuple[CategoryRow, ...]   # every flexible category, least left first
    fixed_planned: Decimal
    fixed_paid: Decimal
    fixed_count: int
    raise_offer: dict | None = None   # recurring pay above the plan's average, or below it from a date (kind "drop"; a current month only)
    month_bar: dict | None = None     # IV-11D2: the everyday plan as one bar: spent, left, over (amounts add to the plan)
    spend: dict | None = None         # IV-11D5: where the month went: a donut of four categories then Other, and its rows
    working: object = None            # NF-12AB4: the hero's working, for its sheet
    payday: dict | None = None        # IV-12AQ: the payday step (ui.answers.budget_step) until this month is planned
    everyday_plan: Decimal = ZERO     # IV-11M5: the hero's Planned and Spent wells
    everyday_spent: Decimal = ZERO
    days_left: int = 0
    work: tuple = ()                  # IV-11M5: other open reimbursement claims
    trend: dict | None = None         # IV-11M5 Spending: six months of spending, the usual month, daily average, biggest day
    exclusions: tuple = ()
    work_period: tuple[dict, ...] = ()
    plan_gap: Decimal = ZERO
    changes: list | None = None       # NF-12AL3: what changed this month (current month with a plan only)
    plan_left: Decimal | None = None  # IV-12AN: Left in plan, shown beside Left for everyday at equal size
    bills_to_pay: Decimal = ZERO      # IV-12AN: the equation between the two
    pace_at: float | None = None      # today's place in the month, in percent: the mark on each limit's bar


def _shift(month: str, step: int) -> str:
    first, _ = parse_month(month)
    return month_of(first + timedelta(days=32) if step > 0 else first - timedelta(days=1))  # not money


def build(c, day: date, month: str = "") -> BudgetScreen:
    this = month_of(day)
    try:
        first, last = parse_month(month or this)
    except Exception:
        first, last = parse_month(this)
    shown = month_of(first)
    work_period = tuple(c.reimbursements.work_period(first, last))
    schedule = c.schedules.view()
    prev, nxt = _shift(shown, -1), "" if shown > this else _shift(shown, 1)  # this month leads to next (NF-12AL4)
    if not c.budgets.has_plan(shown, schedule=schedule):
        return BudgetScreen(shown, prev, nxt, "no_plan", None, None, None, None, (), 0, (), ZERO, ZERO, 0,
                            exclusions=exclusion_context(c)["estimate_exclusions"], work_period=work_period)
    e = c.forecaster.everyday(shown, day)
    state = "current" if e.current else ("past" if last < day else "future")
    left = e.everyday_left
    used = int(e.everyday_used_percent) if e.everyday_used_percent is not None else None
    pace_pct = Decimal(e.day) / e.days_in_month * 100 if state == "current" and e.days_in_month else None  # not money
    rows = []
    view = c.budgets.month_view(shown, schedule=schedule)
    # BV-12AP: the Personal card lists each category's everyday part (bills sit in Fixed bills and savings), so its
    # rows add up to its header, Everyday spending of Everyday plan
    everyday_part = c.forecaster.everyday_by_category(shown, day)
    seen = set()
    for section in view.sections:
        for line in section.lines:
            if (line.depth <= 1 or line.direct is None or line.from_loans or line.from_bills
                    or line.category_id in seen or line.available is None):
                continue
            seen.add(line.category_id)
            part = everyday_part.get(line.category_id)
            if part is None or (part.plan <= 0 and not part.spent):
                continue                                    # all bills: Fixed bills and savings lists it
            limit, spent = part.plan, part.spent
            share = float(min(max(spent / limit * 100, ZERO), Decimal(100))) if limit > 0 else (100.0 if spent > 0 else 0.0)  # not money
            gap = part.left
            ahead = limit > 0 and gap > 0 and pace_pct is not None and spent / limit * 100 >= pace_pct + AHEAD_POINTS  # not money
            kind = "over" if gap < 0 else ("ahead" if ahead else ("done" if limit > 0 and gap == 0 else "ok"))
            rows.append(CategoryRow(line.category_id, line.name, limit, spent, gap, share,
                                    state != "past" and kind in ("over", "ahead"), kind, line.one_off))
    rows.sort(key=lambda r: (r.left, r.name.casefold()))
    parents = {cat.id: cat.parent_id for cat in c.categories.tree()}
    needs = [r for r in rows if r.attention]
    shown_needs = tuple(needs[:ATTENTION])
    listed = tuple(r for r in rows if r not in shown_needs)     # a category is never listed twice
    planned, paid, count = c.planning.month_fixed_costs(e.payments, shown, day)
    changes = ReviewInbox(c).changes(day) if state == "current" else None
    raise_offer = (c.health.income_change_offer(shown)
                   if changes and any(item["href"].startswith("/budget/raise") for item in changes) else None)
    return BudgetScreen(shown, prev, nxt, state, left, used,
                        e.spent_less_pace if state == "current" else None, e.per_day,
                        shown_needs, max(len(needs) - ATTENTION, 0), listed, planned, paid, count,  # not money
                        raise_offer,
                        month_bar(e.everyday_plan, e.everyday_spent), spend_donut(rows, e.everyday_spent, parents),
                        working=e.everyday_left_working("/money/bills"),
                        payday=budget_step(c, day) if state == "current" else None,
                        everyday_plan=e.everyday_plan, everyday_spent=e.everyday_spent, days_left=e.days_left,
                        trend=spending_trend(c, shown, day), work=work_claims(c),
                        exclusions=exclusion_context(c)["estimate_exclusions"], work_period=work_period,
                        plan_gap=c.health.plan_check(shown).over_by if state == "current" else ZERO,
                        changes=[item for item in changes if not item["href"].startswith("/budget/raise")]
                        if changes is not None else None,
                        plan_left=e.left, bills_to_pay=e.bills_to_pay, pace_at=float(pace_pct) if pace_pct is not None else None)


def work_claims(c) -> tuple:
    """Other reimbursement claims that still have money outstanding."""
    rows = []
    for claim in c.reimbursements.list_claims():
        if claim["paid_for_work"] or claim["outstanding"] <= ZERO:
            continue
        t = dict(claim["expense"]) if claim.get("expense") else {}
        rows.append({"id": claim["id"], "name": t.get("counterparty") or t.get("description") or "", "payer": claim.get("payer_name") or "",
                     "outstanding": claim["outstanding"]})
    return tuple(rows[:3])


def spending_trend(c, month: str, day: date) -> dict | None:
    """Six months of spending ending with ``month``, the usual month, this month's daily average and its biggest day
    (the reporting service's ``spending_pattern``); here only the bars' heights."""
    keys = []
    cursor = parse_month(month)[0]
    for _ in range(6):  # not money: six months back
        keys.insert(0, month_of(cursor))
        cursor = (cursor - timedelta(days=1)).replace(day=1)  # not money: the month before
    if parse_month(month)[0] > day:
        return None
    pattern = c.reporting.spending_pattern(keys, day)
    months, usual = pattern["months"], pattern["usual"]
    low = min(ZERO, *months.values())
    span = max(ZERO, *months.values()) - low or Decimal(1)  # not money: chart range

    def position(value):
        return float((value - low) / span * 100)  # not money: vertical position

    return {"months": [{"month": k, "spent": v, "base": position(min(v, ZERO)),
                        "share": float(abs(v) / span * 100), "current": k == month}  # not money: bar height
                       for k, v in months.items()],
            "zero": position(ZERO), "usual": usual, "usual_share": position(usual) if usual is not None else None,
            "daily": pattern["daily"], "daily_usual": pattern["daily_usual"], "biggest": pattern["biggest"]}


def month_bar(plan: Decimal, spent: Decimal) -> dict | None:
    """IV-11D2: spent, left in plan and over as one bar. ``spent + left`` is the plan; ``over`` is spending past it.
    Widths are shares of the longer of plan and spent, so an overspent bar shows where the plan ended."""
    if plan <= 0 and spent <= 0:
        return None
    part_spent, part_left, part_over = plan_parts(plan, spent)
    whole = part_spent + part_left + part_over  # not money: the bar's length, for the widths
    return {"spent": part_spent, "left": part_left, "over": part_over, "plan": plan,
            "w_spent": float(part_spent / whole * 100), "w_left": float(part_left / whole * 100),  # not money
            "w_over": float(part_over / whole * 100)}  # not money


def spend_donut(rows: list[CategoryRow], spent: Decimal, parents: dict[int, int | None]) -> dict | None:
    """IV-11D5, BV-12O: where the month went. Since BV-12AP the rows are each category's everyday part (bills sit in
    Fixed bills and savings), so the slices add up to Everyday spending, which the view names; any spending they leave
    out joins Other. A row holds its subcategories' spending, so one listed under it with a limit of its own comes out
    of its slice."""
    value = spent_alone({r.category_id: r.spent for r in rows}, parents)
    slices = [{"label": r.name, "value": value[r.category_id], "category_id": r.category_id} for r in rows]
    rest = spent_outside(spent, value.values())
    if rest > 0:
        slices.append({"label": "Other", "value": rest, "other": True})
    d = ranked_donut(slices)
    return d if d["segments"] else None


@dataclass(frozen=True)
class PlanRow:
    category_id: int
    name: str
    value: str          # what the field holds: "20%" or "1500.00", "" when the month has no limit of its own
    placeholder: str    # the limit it has from elsewhere (an average, a parent), else ""
    spent: Decimal
    month_only: bool = False


@dataclass(frozen=True)
class PlanList:
    month: str
    groups: tuple[tuple[str, tuple[PlanRow, ...]], ...]   # (group name, its categories) in the plan's order
    # No plan yet: Lightning's proposal from what was spent, (group, ((category id, name, amount), ...)), saved at once
    first: tuple = ()
    income: Decimal | None = None   # IV-11M5: the plan's income (the average, or Recurring standing in)
    planned: Decimal = ZERO         # everything the month plans: everyday, bills and loans
    left: Decimal | None = None     # Left to plan: income less what is planned; None with no income to plan from


def plan_list(c, month: str) -> PlanList:
    """Your plan for a month (3AY9): every everyday category under its group, one field each holding its limit as an
    amount or a % of income. Bills and loans are not here: they are Fixed costs, planned by Recurring."""
    shown = month_of(parse_month(month)[0])
    view = c.budgets.month_view(shown, schedule=c.schedules.view())
    first: dict[str, list] = {}
    if not c.budgets.has_plan(shown, schedule=c.schedules.view()):
        for category_id, amount in c.budgets.first_plan_suggestions(shown).items():  # round numbers (BU-3)
            parts = c.categories.display_name(category_id).split(" › ")
            first.setdefault(parts[0], []).append((category_id, " › ".join(parts[1:]) or parts[0], amount))
    groups: list[tuple[str, tuple[PlanRow, ...]]] = []
    outside = c.budgets.one_off_ids()  # not in the plan, and an empty field here would clear the limit they keep
    for section in view.sections:
        current, rows = "", []
        for line in section.lines:
            if line.depth == 1:
                if rows:
                    groups.append((current, tuple(rows)))
                current, rows = line.name, []
                continue
            if line.depth != 2 or line.from_bills or line.from_loans or line.category_id in outside:
                continue
            value = (f"{line.income_percent.normalize():f}%" if line.income_percent is not None
                     else _plain_amount(line.direct) if line.direct is not None and not line.average_months else "")
            holder = f"{line.budget:,.0f}" if line.budget is not None and not value else ""
            rows.append(PlanRow(line.category_id, line.name, value, holder, line.actual, line.one_off))
        if rows:
            groups.append((current, tuple(rows)))
    income, planned, left = c.budgets.plan_gap(shown, view, schedule=c.schedules.view())
    return PlanList(shown, tuple(groups), tuple((g, tuple(rows)) for g, rows in first.items()),
                    income=income, planned=planned, left=left)


def _plain_amount(amount) -> str:
    """What a limit field holds: whole pounds without decimals (1500), piastres only when there are some."""
    return f"{amount.to_integral_value():f}" if amount == amount.to_integral_value() else f"{amount:.2f}"

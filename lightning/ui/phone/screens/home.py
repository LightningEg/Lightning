"""Home (guideline C11 v2.0, IV-11M3; owner proposal 2026-11-25): "Am I OK today, and what do I do next?". Always today:
a greeting; the ladder Cash and banks, Free cash, Safe to spend (each step opens its own sheet: the accounts, then each
figure's working) with the payday meter under it; four quick actions in one strip; To do (three rows: name, figure,
when, one verb); Latest five. The first day shows the three steps to the number instead. The state (first run, catch-up, payday,
overspent, calm; C13) decides what leads. Services calculate; this module only picks and orders."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import month_of, now, parse_date
from lightning.core.figures import label
from lightning.core.money import quantize
from lightning.core.working import OneSum, one_sum
from lightning.ui.expected import expected_by_payday
from lightning.ui.no_job import no_job_yet
from lightning.ui import river
from lightning.ui.phone.screens import ahead
from lightning.planning import bill_state
from lightning.planning.domain import PlanKind
from lightning.transactions.domain import DocType
from lightning.workflows.review import ReviewInbox
from lightning.workflows import todo
from lightning.workflows.todo import TodoGroup, TodoRow

TODO_SHOWN = 3


def _shown(rows) -> tuple:
    """To do's three rows. After days away the Catch up row is always one of them (guideline C13): bills that fill the
    list would hide the one question that clears the long-overdue ones, so it takes the last place instead."""
    first = list(rows[:TODO_SHOWN])
    away = next((r for r in rows[TODO_SHOWN:] if r.kind == "catch_up"), None)
    if away is not None:
        first[-1] = away
    return tuple(first)
LATEST = 3
AHEAD_SHOWN = 2
STATES = ("first_run", "catch_up", "payday", "overspent", "calm")


@dataclass(frozen=True)
class PaydayMeter:
    """C06.1 meter with a tick under Safe to spend (IV-11D1): the fill is everyday money gone, the tick is where the
    pace is today; ahead (rose) when spending is past the pace, Budget's own verdict (EverydayBudget.pace_gap)."""
    spent: float    # percentage spent, including overspending
    pace: float     # percent the pace allows by today, 0 to 100
    ahead: bool


def payday_meter(everyday) -> PaydayMeter | None:
    """The meter from the same EverydayBudget the hero's line reads, so the line, the meter and Budget agree."""
    if everyday is None or not everyday.current:
        return None
    spent, pace = everyday.spent_share, everyday.pace_share
    if spent is None or pace is None:
        return None
    return PaydayMeter(round(float(spent * 100), 1), round(float(pace * 100), 1), everyday.pace_gap > 0)  # not money: the fill


@dataclass(frozen=True)
class HomeScreen:
    state: str
    safe: Decimal | None               # None until the first run is done
    until: str                         # the next income date, "" when none is planned
    per_day: Decimal | None            # Budget's everyday figure a day (EverydayBudget.per_day); None with no plan
    per_day_days: int                  # the days it is spread over, today included
    per_day_to_payday: bool            # those days run to payday: no payday before the month ends (owner, 2026-11-09)
    meter: PaydayMeter | None          # IV-11D1: under the hero; None with no plan or no everyday money planned
    working: object                            # Safe to spend's working (lightning.core.working), for its sheet
    todo: tuple[TodoRow, ...]          # at most TODO_SHOWN
    todo_total: int
    dismissed_count: int
    todo_groups: tuple[TodoGroup, ...]   # the phone's: what needs the person, by what it is about
    todo_review: int
    todo_ideas: int
    everyday_used_up: bool             # the everyday money is gone: 0 a day would answer nothing, so Safe to spend leads
    latest: tuple                      # register rows, at most LATEST
    spent: Decimal
    left_in_plan: Decimal | None       # None when the month has no plan
    month: str
    catch_up: bill_state.CatchUp
    everyday_left: Decimal | None = None  # IV-12P: Left in limits (owner, 2026-11-09); None with no plan
    accounts: tuple = ()               # Cash and banks: spendable accounts and holdings counted as cash (dicts: id, name, kind, institution, balance, share, href)
    accounts_total: Decimal = Decimal(0)
    accounts_count: int = 0
    bills_before_payday: Decimal = Decimal(0)   # the forecaster's Due before payday (what Safe to spend takes off)
    spent_today: Decimal = Decimal(0)
    greeting: str = "Good evening"
    name: str = ""                     # what Home calls you: Settings' name, else the profile's own name
    today: str = ""
    days_to_payday: int | None = None  # not money: days until the next income date; None when none is planned
    steps: tuple = ()                  # first day: (key, done) for the salary account, the payday, the first payment
    expected: dict | None = None       # Expected by payday, the secondary line under Safe to spend today (lightning.ui.expected)
    no_job: dict | None = None         # the "no job yet" nudge in Safe to spend's sheet (lightning.ui.no_job, r41)
    free_cash: Decimal | None = None   # the ladder's middle step (Position.free_cash, its one formula); None while reserves are unknown
    safe_sum: OneSum | None = None     # both workings as one sum, for the phone's sheet; None when they do not meet
    free_working: object = None        # Free cash's working, from Cash and banks (Position.free_cash_working)
    burn: dict | None = None           # V2: the everyday money line until the month ends (lightning.ui.river.burn)
    pace_gap: Decimal | None = None    # everyday spending less the pace (EverydayBudget.pace_gap), the words over that line
    ahead: object = None               # V2: Coming up (lightning.ui.phone.screens.ahead), Plan's own list
    from_sms: frozenset = frozenset()  # the payments in Latest that a bank message recorded (their ids)
    ahead_rows: tuple = ()             # the few Home shows: the next ones that To do does not already ask for


ACCOUNTS_SHOWN = 4


NAME_LONGEST = 40


def welcome_name(c, profile_name: str = "") -> str:
    """The name Home greets you by (owner, 2026-11-25): the one you chose in Settings, else the profile's own name."""
    return (c.settings.get("display_name") or "").strip()[:NAME_LONGEST] or (profile_name or "").strip()[:NAME_LONGEST]


def greeting_at(hour: int) -> str:
    return "Good morning" if 4 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 else "Good evening"


def _cash_accounts(c, position) -> tuple[tuple, Decimal, int]:
    """Cash and banks (r38; owner, 2026-11-25): where Free cash starts, Spendable cash. Every spendable account
    (reporting's own split) and each holding's share that counts as cash, largest first, three then Other. The rows
    add up to the figure, so the ladder Cash and banks, Free cash, Safe to spend adds up step by step."""
    rows = []
    for r in c.reporting.owned_spendable_cash_by_account(position.as_of):
        a = r["account"]
        rows.append({"id": a.id, "name": a.name, "kind": a.type_short, "institution": a.institution or a.name,
                     "type": "CASH_AT_HAND" if a.cash_at_hand else a.account_type.value, "balance": r["value"],
                     "in_account": r["in_account"], "held": r["held"], "href": f"/accounts/{a.id}"})
    for item in position.counted_as_cash_items:
        value = getattr(item, "cash_value", item.value)  # a share of the holding once one is chosen (IV PR 762)
        rows.append({"id": item.account_id, "name": item.asset, "kind": label("counted_as_cash"), "institution": item.asset,
                     "type": "", "balance": value, "href": "/investments"})
    rows.sort(key=lambda r: (-r["balance"], r["name"].casefold()))
    total = position.spendable_cash
    count = len(rows)
    if len(rows) > ACCOUNTS_SHOWN:
        rest = rows[ACCOUNTS_SHOWN - 1:]  # not money: the rows after the first three
        other = {"id": 0, "name": "Other", "kind": "{n} accounts", "count": len(rest), "institution": "", "type": "",
                 "balance": c.reporting.balances_total([r["balance"] for r in rest]), "href": "/money/accounts"}
        rows = rows[:ACCOUNTS_SHOWN - 1] + [other]  # not money: three rows, then Other
    positive = sum((r["balance"] for r in rows if r["balance"] > 0), Decimal(0))  # not money: the bar's whole length
    for r in rows:
        r["share"] = float(r["balance"] / positive * 100) if positive > 0 and r["balance"] > 0 else 0.0  # not money: a bar's length
    return tuple(rows), total, count


def _first_steps(c, has_payment: bool) -> tuple:
    """The first day's steps as (key, done). Without the phone's setup (IV-11N2): the salary account, the payday, the
    first payment. After it: whatever setup skipped (account, payday), then the regular bills and the first payment
    (owner, 2026-11-20); bills are done by adding one or by "I have no regular bills"."""
    account = bool(c.accounts.list())
    payday = bool(c.planning.items((PlanKind.INCOME,)))
    after_setup = c.settings.get("first_day_bills") or ""
    if not after_setup:
        return (("account", account), ("payday", payday), ("payment", has_payment))
    bills = after_setup == "none" or bool(c.planning.items((PlanKind.BILL, PlanKind.SUBSCRIPTION)))
    steps = [("account", account)] if not account else []
    steps += [("payday", payday)] if not payday else []  # not money: steps
    return tuple(steps + [("bills", bills), ("payment", has_payment)])  # not money: steps


def _first_run(c, steps: tuple) -> bool:
    if c.settings.get("first_day_bills"):
        return not all(done for _, done in steps)
    return not c.accounts.list() or not c.planning.items((PlanKind.INCOME,))


def build(c, day: date, profile_name: str = "") -> HomeScreen:
    inbox = ReviewInbox(c)
    inbox.items(day)
    forecast = inbox.forecast
    bills = bill_state.open_bills(c.planning, day, bill_state.SOON_DAYS)
    away = bill_state.catch_up(c, day, bills)
    listed = todo.build(c, day)
    rows, dismissed = listed.rows, listed.dismissed
    safe = forecast.safe_to_spend
    until = forecast.next_income_date or ""
    month = month_of(day)
    schedule = c.schedules.view()
    plan = c.budgets.plan_summary(month, schedule=schedule) if c.budgets.has_plan(month, schedule=schedule) else None
    # The hero's line is Budget's own everyday figure a day (owner, 2026-11-09: one daily allowance, BV-12A), never
    # Safe to spend divided by the days: two figures a day would answer one question twice.
    everyday = c.forecaster.everyday(month, day) if plan else None
    per_day = everyday.per_day if everyday else None
    next_month = (day.replace(day=28) + timedelta(days=4)).replace(day=1)  # not money
    recent, _, _ = c.reporting.register_page(None, "1900-01-01", "9999-12-31", 1, 30)
    latest = tuple([r for r in recent if r.type != DocType.VAL][:LATEST])
    # An opening balance is not a payment: the first payment is the first row of real money.
    steps = _first_steps(c, any(r.type not in (DocType.OPN, DocType.VAL) for r in recent))
    if _first_run(c, steps):
        state = "first_run"
    elif away.away:
        state = "catch_up"
    elif any(r.kind == "payday" for r in rows):
        state = "payday"
    elif safe < 0:
        state = "overspent"
    else:
        state = "calm"
    first_run = state == "first_run"
    position = c.position.at(day)
    accounts, accounts_total, accounts_count = _cash_accounts(c, position)
    coming = None if first_run else ahead.build(c, day, back="%2Fhome")
    shown = _shown(rows)
    asked = {r.subject for r in shown if r.kind == "bill"}
    return HomeScreen(state=state, safe=None if first_run else safe, until=until, per_day=per_day,
                      per_day_days=everyday.days_left if everyday else 0,
                      per_day_to_payday=bool(until) and until <= next_month.isoformat(),
                      meter=None if first_run else payday_meter(everyday),
                      working=forecast.safe_to_spend_working, free_cash=position.free_cash,
                      free_working=position.free_cash_working,
                      safe_sum=one_sum(position.free_cash_working, forecast.safe_to_spend_working),
                      burn=None if first_run else river.burn(everyday), pace_gap=everyday.pace_gap if everyday else None,
                      ahead=coming, ahead_rows=tuple(r for r in coming.rows if r.name not in asked)[:AHEAD_SHOWN] if coming else (),
                      todo=shown, todo_total=len(rows), dismissed_count=len(dismissed),
                      todo_groups=listed.review_groups, todo_review=len(listed.review), todo_ideas=len(listed.ideas),
                      everyday_used_up=bool(everyday and everyday.everyday_plan > 0 and per_day is not None and quantize(per_day, 0) <= 0), latest=latest,
                      from_sms=c.linked.from_sms(r.txn_id for r in latest),
                      spent=c.reporting.cash_flow(day.replace(day=1), day).spent,
                      left_in_plan=plan["left"] if plan else None, month=month, catch_up=away,
                      everyday_left=everyday.everyday_left if everyday and everyday.current else None,
                      accounts=accounts, accounts_total=accounts_total, accounts_count=accounts_count,
                      bills_before_payday=forecast.due_before_payday,
                      spent_today=c.reporting.cash_flow(day, day).spent,
                      greeting=greeting_at(now().hour), name=welcome_name(c, profile_name), steps=steps,
                      today=day.isoformat(), days_to_payday=(parse_date(until) - day).days if until else None,  # not money: days
                      expected=None if first_run else expected_by_payday(forecast),
                      no_job=None if first_run else no_job_yet(safe, c.budgets.spending_average(month).amount, bool(until)))

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from lightning.core.money import ZERO, quantize

from .dated_cash import DatedCashForecast


class PlanKind(StrEnum):
    BILL = "BILL"
    SUBSCRIPTION = "SUBSCRIPTION"
    INCOME = "INCOME"
    LOAN = "LOAN"


KIND_LABELS = {PlanKind.BILL: "Bill", PlanKind.SUBSCRIPTION: "Subscription",
               PlanKind.INCOME: "Income", PlanKind.LOAN: "Loan"}
RECURRING_KINDS = (PlanKind.BILL, PlanKind.SUBSCRIPTION, PlanKind.INCOME)


class Frequency(StrEnum):
    ONCE = "ONCE"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    YEARLY = "YEARLY"


FREQUENCY_LABELS = {Frequency.ONCE: "Once", Frequency.WEEKLY: "Weekly", Frequency.MONTHLY: "Monthly",
                    Frequency.QUARTERLY: "Every 3 months", Frequency.YEARLY: "Yearly"}


class WeekendMove(StrEnum):
    """Where a payment that falls on Friday or Saturday goes."""
    NONE = "none"
    BEFORE = "before"   # Thursday: Egyptian payroll pays before the weekend
    AFTER = "after"     # Sunday


WEEKEND_MOVE_LABELS = {WeekendMove.NONE: "Keep", WeekendMove.BEFORE: "Day before", WeekendMove.AFTER: "Day after"}


class PaymentStatus(StrEnum):
    PAID = "PAID"          # settled by a posted transaction
    SKIPPED = "SKIPPED"    # the user says this one will not happen
    DUE = "DUE"            # date is today or earlier and nothing settled it
    UPCOMING = "UPCOMING"  # date is after today


@dataclass(frozen=True)
class OldRate:
    """The last known exchange rate behind a planned figure, when it is an old one."""
    currency: str
    base: str
    rate: Decimal
    date: str


@dataclass(frozen=True)
class PlannedItem:
    id: int
    kind: PlanKind
    name: str
    amount: Decimal                 # per payment, always positive
    frequency: Frequency
    interval_count: int
    start_date: str
    end_date: str | None
    payment_count: int | None
    account_id: int | None
    category_id: int | None
    counterparty_id: int | None
    principal: Decimal | None
    active: bool
    notes: str
    weekend_move: WeekendMove = WeekendMove.NONE
    month_day: int | None = None
    match_window_days: int = 7
    match_tolerance_pct: int = 10
    interest_rate: Decimal | None = None   # a loan's annual %, optional (IV-3H7)
    rate_kind: str | None = None             # FLAT or REDUCING, set with the rate

    @property
    def is_income(self) -> bool:
        return self.kind == PlanKind.INCOME

    @property
    def kind_label(self) -> str:
        return KIND_LABELS[self.kind]


def per_year(item: PlannedItem) -> Decimal:
    """What a repeating item comes to in a year; a one-off payment comes to nothing a year."""
    times = {Frequency.ONCE: 0, Frequency.WEEKLY: Decimal(52), Frequency.MONTHLY: Decimal(12),
             Frequency.QUARTERLY: Decimal(4), Frequency.YEARLY: Decimal(1)}[item.frequency]
    return (item.amount * times / item.interval_count).quantize(Decimal("0.01")) if times else ZERO


@dataclass(frozen=True)
class Payment:
    """One scheduled payment of a planned item and its status on the as-of date."""
    item: PlannedItem
    due_date: str
    number: int                     # 1-based position in the schedule
    status: PaymentStatus
    transaction_id: int | None = None
    paid_amount: Decimal | None = None  # what was actually paid, when it was recorded or linked
    amount_override: Decimal | None = None
    paid_base: Decimal = Decimal(0)  # posted value in the profile currency

    @property
    def amount(self) -> Decimal:
        return self.item.amount if self.amount_override is None else self.amount_override

    def days_late(self, as_of) -> int:
        """Whole days past its date while it is still unpaid (0 when due today or later, or settled)."""
        if not self.outstanding:
            return 0
        return max((as_of - date.fromisoformat(self.due_date)).days, 0)

    @property
    def outstanding(self) -> bool:
        return self.status in (PaymentStatus.DUE, PaymentStatus.UPCOMING) or (
            self.item.kind == PlanKind.LOAN and self.status == PaymentStatus.PAID
            and self.paid_amount is not None and self.paid_amount < self.amount)

    @property
    def still_owed(self) -> Decimal:
        """What is left of this payment: all of it while outstanding, and the shortfall of a payment
        recorded for less than its amount (a partial loan instalment is not a full one)."""
        if self.item.kind == PlanKind.LOAN and self.status == PaymentStatus.PAID and self.paid_amount is not None:
            return max(self.amount - self.paid_amount, Decimal(0))
        if self.outstanding:
            return self.amount
        return Decimal(0)


@dataclass(frozen=True)
class WhatYouOwe:
    bills_due: Decimal              # unpaid bills, subscriptions and loan payments dated on or before as-of
    loans_still_to_pay: Decimal     # every unpaid loan payment, due or upcoming
    bills_due_items: list[Payment] = field(default_factory=list)
    loans_due_in_base: Decimal | None = None

    @property
    def other_bills_due_items(self) -> list[Payment]:
        """The bills due that are not loan payments, oldest first."""
        return [p for p in self.bills_due_items if p.item.kind != PlanKind.LOAN]

    @property
    def other_bills_due(self) -> Decimal:
        """Bills due that are not loan payments (those are already in loans still to pay)."""
        return self.bills_due - (self.loans_due_in_base if self.loans_due_in_base is not None else
                                 sum((p.still_owed for p in self.bills_due_items if p.item.kind == PlanKind.LOAN), ZERO))

    @property
    def total(self) -> Decimal:
        """What you owe: bills due plus loans still to pay, each payment counted once."""
        return self.other_bills_due + self.loans_still_to_pay


@dataclass(frozen=True)
class ForecastMonth:
    month: str
    opening: Decimal
    income: Decimal
    income_estimated: bool          # True when Average monthly income stands in for scheduled income
    commitments: Decimal            # free cash needed for scheduled payments after their confirmed reserves
    budget_spending: Decimal        # remaining budget plan not already covered by scheduled bills
    goal_saving: Decimal            # what reserves with due dates still need this month
    closing: Decimal
    deposit_cash: Decimal = ZERO
    emergency_saving: Decimal = ZERO  # Emergency fund top-up: what the plan check asks the month to leave for it
    target_saving: Decimal = ZERO     # Rest of savings target: what the target asks beyond goals and the top-up
    circle_in: Decimal = ZERO         # gam'eya payout (and estimated interest) landing in the month
    circle_out: Decimal = ZERO        # gam'eya instalments falling in the month
    reserved_bills: Decimal = ZERO    # payments already covered by assigned cash, excluded from opening free cash
    kept_apart_bills: Decimal = ZERO  # payments their own kept-apart account pays, also outside free cash

    @property
    def money_in(self) -> Decimal:
        return self.income + self.deposit_cash + self.circle_in

    @property
    def money_out(self) -> Decimal:
        return (self.commitments + self.budget_spending + self.goal_saving + self.emergency_saving
                + self.target_saving + self.circle_out)

    @property
    def net(self) -> Decimal:
        return self.money_in - self.money_out


@dataclass(frozen=True)
class EverydayCategory:
    """BV-12AP: one category's everyday part this month: its plan less the bills and loan payments scheduled in it,
    and its spending less those payments, so the phone's Personal rows add up to Everyday plan and spending."""
    category_id: int
    plan: Decimal
    spent: Decimal

    @property
    def left(self) -> Decimal:
        return self.plan - self.spent


@dataclass(frozen=True)
class EverydayBudget:
    """A month's plan split into the bills it holds and the everyday money around them (guideline 3.32 A08.3,
    owner 2026-10-19: Budget's day rate counts everyday money only). Plan only: it moves no money."""
    month: str
    planned: Decimal                 # Planned: the Budget screen's plan (BudgetService.plan_summary)
    spent: Decimal                   # Spent of the plan, bills included
    left: Decimal                    # Left in plan
    bills_to_pay: Decimal            # bills and loan payments in planned categories not paid yet
    everyday_left: Decimal           # Left in plan less bills to pay: Budget until payday's own figure this month
    everyday_plan: Decimal           # Planned less the bills and loan payments scheduled in planned categories
    everyday_spent: Decimal          # Spent less payments marked paid against a bill or loan
    day: int                         # days of the month counted so far (all of a past month, 0 for a future one)
    days_in_month: int
    current: bool                    # the month holds today
    by_day: list[Decimal]            # everyday spending so far, added up day by day (index 0 is day 1)
    last_month_by_day: list[Decimal]  # the same for the month before, every day of it
    usual_shape: list[Decimal] = field(default_factory=list)  # the share of a usual month's everyday spending done by each day (BV-12B)
    usual_by_day: list[Decimal] = field(default_factory=list)  # a usual month's own cumulative spending by day, same history
    room: dict[int, Decimal] = field(default_factory=dict)  # each planned category's left less its bills to pay
    payments: list = field(default_factory=list)  # bill and loan payments in planned categories: the month's, and earlier unpaid ones

    estimated: Decimal = ZERO        # the part of Planned that no limit or bill sets: the usual of categories without one

    @property
    def days_left(self) -> int:
        return self.days_in_month - self.day + 1 if self.current else 0

    @property
    def left_working(self):
        """NF-12AB2: Left in plan is the plan less what was spent of it."""
        from lightning.core.working import Working
        return Working("left_in_plan", self.left, (*self._planned_rows, self._spent_row), home="/budget")

    @property
    def _planned_rows(self) -> tuple:
        """Planned as what makes it up, each part linked to where it is listed (owner, 2026-12-31)."""
        from lightning.core.working import WorkingRow
        plan = f"/budget?month={self.month}&open_group=all#groups"
        if not self.estimated:
            return (WorkingRow("Planned", self.planned, plan),)
        return (WorkingRow("Limits and bills", self.planned - self.estimated, plan),
                WorkingRow("Your usual, with no limit", self.estimated, plan))

    @property
    def _spent_row(self):
        from lightning.core.working import WorkingRow
        return WorkingRow("Spent", -self.spent, f"/birdview/expenses?period=month&month={self.month}")

    def everyday_left_working(self, bills_page: str = "/plan"):
        """NF-12AB4: the phone Budget hero's figure, Left in plan less the bills still to pay. ``bills_page`` is where
        the bills rows lead: the PC lists them on Planning, a phone on its own page."""
        from lightning.core.working import Working, WorkingRow
        rows = [*self._planned_rows, self._spent_row,
                WorkingRow("Bills to pay", -self.bills_to_pay, bills_page)]
        # IT-7BB: the figure is floored at zero, so bills beyond what is left get their own row; without it the
        # shown rows were bent to add up (Planned 34,417 here, 34,416 on Budget).
        beyond = self.everyday_left - sum((row.amount for row in rows), ZERO)
        if beyond:
            rows.append(WorkingRow("Bills beyond the plan", beyond, bills_page))
        return Working("everyday_left", self.everyday_left, tuple(rows), home="/budget")

    @property
    def everyday_balance(self) -> Decimal:
        """The everyday plan less what was spent from it, below zero when it is over: what a budget that sets itself shows."""
        return self.everyday_plan - self.everyday_spent

    @property
    def per_day(self) -> Decimal | None:
        """Everyday money left for each day still to come, today included."""
        return (self.everyday_left / self.days_left).quantize(Decimal("0.01")) if self.days_left > 0 else None

    @property
    def pace(self) -> Decimal:
        """What the everyday plan allows by today: spread over the month the way the person's last completed months
        went when there are two or more of them with spending, evenly otherwise (BV-12B)."""
        if not self.days_in_month:
            return ZERO
        if self.usual_shape and self.day:
            share = self.usual_shape[min(self.day, len(self.usual_shape)) - 1]
            return (self.everyday_plan * share).quantize(Decimal("0.01"))
        return (self.everyday_plan * self.day / self.days_in_month).quantize(Decimal("0.01"))

    @property
    def spent_share(self) -> Decimal | None:
        """Everyday money gone, as a share of the everyday plan, including spending over plan (IV-11D1)."""
        if self.everyday_plan <= 0:
            return None
        return max(self.everyday_spent / self.everyday_plan, ZERO)

    @property
    def pace_share(self) -> Decimal | None:
        """Where the pace stands today, as a share of the everyday plan (0 to 1): the tick of Home's payday meter.
        It is the days gone, weighted the way a usual month spends them (BV-12B)."""
        if self.everyday_plan <= 0:
            return None
        return min(max(self.pace / self.everyday_plan, ZERO), Decimal(1))

    @property
    def pace_gap(self) -> Decimal:
        """Everyday spending less the pace; never above zero while spending is at or below a usual month's by the same day."""
        gap = self.everyday_spent - self.pace
        if gap > ZERO and self.usual_by_day and self.day and \
                self.everyday_spent <= self.usual_by_day[min(self.day, len(self.usual_by_day)) - 1]:
            return ZERO
        return gap

    @property
    def last_month_same_day(self) -> Decimal | None:
        """The month before's everyday spending by the same day of the month (its last day when shorter)."""
        if not self.last_month_by_day or not self.day:
            return None
        return self.last_month_by_day[min(self.day, len(self.last_month_by_day)) - 1]

    # IT-12AE4: the Budget screens' derived figures, here beside their inputs so no screen works them out.
    @property
    def spent_percent(self) -> Decimal | None:
        """Spent as a percentage of Planned (0 to 100 and past it); None without a plan."""
        return self.spent / self.planned * 100 if self.planned else None

    @property
    def everyday_used_percent(self) -> Decimal | None:
        """Everyday spending as a percentage of the everyday plan; None when that plan is not above zero."""
        return self.everyday_spent / self.everyday_plan * 100 if self.everyday_plan > 0 else None

    @property
    def spent_less_pace(self) -> Decimal:
        """Everyday spending less the pace, as it stands (pace_gap forgives a usual month's spending; this does not)."""
        return self.everyday_spent - self.pace

    @property
    def against_last_month_same_day(self) -> Decimal | None:
        """Everyday spending less the month before's by the same day; None without that month."""
        before = self.last_month_same_day
        return None if before is None else self.everyday_spent - before

    @property
    def against_last_month(self) -> Decimal | None:
        """Everyday spending less the whole month before's; None without that month."""
        before = self.last_month_by_day[-1] if self.last_month_by_day else None
        return None if before is None else self.everyday_spent - before

    @property
    def everyday_parts(self) -> tuple[Decimal, Decimal, Decimal]:
        """The everyday plan as spent, left and over (spent past the plan): plan_parts of the two."""
        return plan_parts(self.everyday_plan, self.everyday_spent)


def plan_parts(plan: Decimal, spent: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """A plan split for one bar (IV-11D2): what was spent of it, what is left of it and what went past it.
    ``spent + left`` is the plan while within it; ``over`` is spending past it."""
    return min(spent, plan), max(plan - spent, ZERO), max(spent - plan, ZERO)


def a_year(monthly: Decimal) -> Decimal:
    """A monthly amount over twelve months."""
    return monthly * 12


def a_month(yearly: Decimal) -> Decimal:
    """A yearly amount spread over twelve months."""
    return yearly / 12


@dataclass(frozen=True)
class ExpectedIncome:
    """One income Expected by payday counts that has not arrived: what it is, when, and how much (profile currency)."""
    name: str
    date: str
    amount: Decimal


@dataclass(frozen=True)
class CashForecast:
    as_of: str
    free_cash: Decimal
    average_income: Decimal | None
    average_income_months: int
    next_income_date: str | None
    next_income_estimated: bool
    expected_by_payday: Decimal
    expected_by_payday_parts: list[tuple[str, Decimal]]
    months: list[ForecastMonth]
    upcoming: list[Payment]
    # The payments Safe to spend takes off: scheduled, not yet due, before the next income.
    payments_before_income: list[Payment] = field(default_factory=list)
    dated: DatedCashForecast | None = None
    # Due before payday: what is still owed on those payments, in the profile currency (the part Safe to spend takes off).
    payments_before_income_total: Decimal = Decimal(0)
    # Expected by payday counts these incomes (not the salary that ends the window), and says how payday was chosen:
    # "salary", "highest recurring income", "scheduled income" (only one-offs) or "estimated" (no dated income).
    income_before_payday: Decimal = Decimal(0)
    income_before_payday_items: tuple[ExpectedIncome, ...] = ()
    payday_source: str = "estimated"
    # BT-12AZ: bills late or due today and not paid (already out of Free cash), and what is still owed on them.
    payments_due_now: list[Payment] = field(default_factory=list)
    payments_due_now_total: Decimal = Decimal(0)

    @property
    def safe_to_spend(self) -> Decimal:
        """Safe to spend today: Expected by payday with the income that has not arrived taken out. Only money you
        hold and promises count; nothing is assumed to land."""
        return self.expected_by_payday - self.income_before_payday

    @property
    def safe_to_spend_parts(self) -> list[tuple[str, Decimal]]:
        """The steps from Free cash to Safe to spend today: Expected by payday's steps without Income before payday."""
        from lightning.core.figures import label
        name = label("income_before_payday")
        return [(n, v) for n, v in self.expected_by_payday_parts if n != name]

    @property
    def safe_to_spend_working(self):
        """NF-12AB2: from Free cash to Safe to spend today, the forecaster's own steps."""
        from lightning.core.working import Working, WorkingRow
        return Working("safe_to_spend", self.safe_to_spend,
                       tuple(WorkingRow(name, value) for name, value in self.safe_to_spend_parts), home="/plan")

    @property
    def expected_by_payday_working(self):
        """From Safe to spend today, plus each expected income, to Expected by payday."""
        from lightning.core.figures import label
        from lightning.core.working import Working, WorkingRow
        rows = [WorkingRow(label("safe_to_spend"), self.safe_to_spend)]
        rows += [WorkingRow(f"{i.name} · {i.date}", i.amount) for i in self.income_before_payday_items]
        return Working("expected_by_payday", self.expected_by_payday, tuple(rows), home="/plan")

    @property
    def first_short_month(self) -> ForecastMonth | None:
        """The first forecast month that ends below your reserves (free cash under zero), if any."""
        return next((m for m in self.months if m.closing < 0), None)

    @property
    def due_before_payday(self) -> Decimal:
        """Every payment to make before payday: late and due today (owner, 2026-12-22, BT-12AZ), plus what is still to come."""
        return self.payments_due_now_total + self.still_to_come_before_payday

    @property
    def still_to_come_before_payday(self) -> Decimal:
        """The part of Due before payday not due yet: bills and loans plus the gam'eya instalments Safe to spend takes
        off (IV-11T, r52 F1). What is late or due today already left Free cash."""
        from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
        return self.payments_before_income_total + self.taken_off(GAMEYA_BEFORE_PAYDAY)

    @property
    def lowest(self) -> ForecastMonth | None:
        return min(self.months, key=lambda m: m.closing) if self.months else None

    # IT-12AE4: the Cash planning screens' derived figures, beside Free cash and Safe to spend.
    @property
    def safe_percent_of_free_cash(self) -> Decimal | None:
        """Safe to spend as a percentage of Free cash; None without free cash."""
        return self.safe_to_spend / self.free_cash * 100 if self.free_cash > 0 else None

    @property
    def promised(self) -> Decimal:
        """Free cash already promised to bills, the plan and savings: Free cash less Safe to spend, never below zero."""
        return max(self.free_cash - self.safe_to_spend, ZERO)

    def taken_off(self, *labels: str) -> Decimal:
        """What the named Safe to spend steps take off Free cash, added up as a positive amount."""
        parts = dict(self.safe_to_spend_parts)
        return sum((-parts.get(name, ZERO) for name in labels), ZERO)

    @property
    def budget_can_cover_gap(self) -> bool:
        """Whether adjusting the remaining spending budget can cover the cash shortfall."""
        from lightning.core.figures import label
        return ZERO < -self.safe_to_spend <= self.taken_off(label("left_in_plan_after_bills"))

    def free_cash_change(self, before: Decimal) -> Decimal:
        """Free cash today less what it was at an earlier date."""
        return self.free_cash - before

    def free_cash_after(self, due: Decimal) -> Decimal:
        """Free cash left once ``due`` is paid (below zero when it is short)."""
        return self.free_cash - due

    def free_cash_short_of(self, due: Decimal) -> Decimal:
        """How much ``due`` is above Free cash."""
        return due - self.free_cash

    @property
    def drop_to_lowest(self) -> Decimal | None:
        """Free cash today less the lowest month-end ahead; None without a forecast month."""
        low = self.lowest
        return None if low is None else self.free_cash - low.closing

    @property
    def expected_repeats_safe_to_spend(self) -> bool:
        """r40 F18: no income is expected before payday, so Expected by payday is Safe to spend again (whole pounds)."""
        return quantize(self.expected_by_payday, 0) == quantize(self.safe_to_spend, 0)

    @property
    def lowest_repeats_safe_to_spend(self) -> bool:
        """IT-7BB (r40 F11): the lowest month-end ahead, in whole pounds, equals Safe to spend today, so a second card
        would show the same figure under another name."""
        low = self.lowest
        return low is not None and quantize(low.closing, 0) == quantize(self.safe_to_spend, 0)

    def lowest_in_months(self, monthly_spending: Decimal) -> Decimal | None:
        """The lowest month-end ahead in months of spending; None without either, or when that point is not above zero."""
        low = self.lowest
        if low is None or not monthly_spending or low.closing <= 0:
            return None
        return low.closing / monthly_spending

"""Cash forecast: free cash today, carried forward month by month.

An estimate. It reads the plan, the budget and reserves and never changes net worth or free cash.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Protocol

from lightning.budgeting.domain import funded_outside
from lightning.core.dates import add_months, fmt_date, month_of, parse_date, parse_month, today
from lightning.core.errors import ValidationError
from lightning.core.figures import label
from lightning.core.memo import request_cached
from lightning.core.money import ZERO, from_e6, to_decimal
from lightning.deposits.domain import DepositEvent

from .domain import CashForecast, EverydayBudget, EverydayCategory, ExpectedIncome, ForecastMonth, Payment, PaymentStatus, PlanKind
from .dated_cash import dated_cash_forecast
from .kept_apart import kept_apart_bills
from .schedule_view import reserve_goal_needs

HORIZON_MONTHS = 3


def _months(start: date, count: int) -> list[str]:
    index = start.year * 12 + start.month - 1
    return [f"{(index + i) // 12}-{(index + i) % 12 + 1:02d}" for i in range(count)]


def forecast_end(day: date, months: int = HORIZON_MONTHS) -> date:
    """Last date included in the monthly cash plan and its scenarios."""
    return parse_month(_months(day, months)[-1])[1]


def _due_circle_events(service, day: date) -> list[DepositEvent]:
    """Cash still needed today, without guessing when an overdue payout arrives."""
    gameya = getattr(service, "gameya", None)
    if gameya is None:
        return []
    result = []
    for circle, terms in gameya.circles():
        progress = gameya.progress(circle.id, day)
        if progress.due_amount:
            result.append(DepositEvent(fmt_date(day), terms.funding_account_id, -progress.due_amount,
                                       "INSTALLMENT", circle.id, source="GAMEYA"))
    return result


def _deposit_cash_events(service, as_of: date, end: date):
    """Return projected CD events, replacing maturity projections already posted as transfers."""
    events = service.future_events(as_of, end)
    db = getattr(service, "db", None)
    if db is None:
        return events
    replaced: set[tuple[int, int, str]] = set()
    actual = {}
    for event in events:
        if event.kind not in ("PRINCIPAL", "MATURITY"):
            continue
        destination_id = getattr(event, "destination_account_id", getattr(event, "account_id", None))
        key = (event.deposit_account_id, destination_id, event.date)
        if key in actual:
            continue
        rows = db.all(
            "SELECT dst.quantity_e6 FROM transactions t "
            "JOIN ledger_entries src ON src.transaction_id=t.id "
            "JOIN ledger_entries dst ON dst.transaction_id=t.id "
            "WHERE t.status='POSTED' AND t.type='TRF' AND t.date=? "
            "AND src.account_id=? AND src.effect='INTERNAL' "
            "AND dst.account_id=? AND dst.effect='INTERNAL'",
            (event.date, event.deposit_account_id, destination_id),
        )
        actual[key] = sum((abs(int(row["quantity_e6"])) for row in rows), 0)
        if actual[key]:
            replaced.add(key)
    if not replaced:
        return events
    adjusted = [event for event in events if (
        event.deposit_account_id,
        getattr(event, "destination_account_id", getattr(event, "account_id", None)),
        event.date,
    ) not in replaced]
    for deposit_id, destination_id, event_date in replaced:
        amount_e6 = actual[(deposit_id, destination_id, event_date)]
        adjusted.append(type("RecordedDepositEvent", (), {
            "date": event_date, "amount": from_e6(amount_e6),
            "deposit_account_id": deposit_id, "destination_account_id": destination_id,
        })())
    return adjusted


def emergency_fund(reserves, budgets, month: str, schedule):
    """The emergency fund the plan check and the forecast share: what Reserves sets aside, in months of the
    chosen average. Read straight from Reserves: building a whole position here doubled the budget page's queries.
    In the current month its top-up is the month's ask, fixed on the 1st less what was moved in since (BT-7AV1)."""
    reserve = next((row for row in reserves.list_active() if row["kind"] == "EMERGENCY"), None)
    start, moved = None, ZERO
    if reserve and month == month_of(today()) and hasattr(reserves, "month_moves"):
        moves = reserves.month_moves(fmt_date(parse_month(month)[0])).get(reserve["id"])
        if moves:
            start, moved = moves["effective"], moves["added"]
    return budgets.emergency_fund(month, reserve["effective_allocated"] if reserve else None, schedule=schedule,
                                  start=start, moved=moved)


class ReceiptAdjuster(Protocol):
    def adjust_events(self, events, as_of=None): ...


class CashForecaster:
    def __init__(self, planning, reporting, reserves, budgets, categories, position, schedules, health,
                 deposits, deposit_receipts: ReceiptAdjuster):
        if not callable(getattr(deposits, "future_events", None)):
            raise TypeError("deposits must provide future_events")
        if not callable(getattr(deposit_receipts, "adjust_events", None)):
            raise TypeError("deposit_receipts must provide adjust_events")
        self.planning = planning
        self.position = position
        self.reporting = reporting
        self.reserves = reserves
        self.budgets = budgets
        self.categories = categories
        self.deposits = deposits
        self.deposit_receipts = deposit_receipts
        self.schedules = schedules
        self.health = health  # its Savings rate limit sets the saving the forecast asks for

    # -------------------------------------------------------------- inputs
    def average_income(self, as_of: date) -> tuple[Decimal | None, int]:
        """Average monthly income: the same figure the budget uses (BudgetService.income_average)."""
        average = self.budgets.income_average(month_of(as_of), schedule=self.schedules.view())
        return average.amount, average.months_counted

    def free_cash(self, as_of: date, *, match_payments: bool = True) -> Decimal:
        """Free cash from the position (Position.free_cash, its one formula). Forecasts run on today, whose
        reserves are always known, so it is never None here; an older date without reserve history is refused.
        ``match_payments=False`` reads without linking recorded payments to the plan (a page that must not write)."""
        free = self.position.at(as_of, match_payments=match_payments).free_cash
        if free is None:
            raise ValueError(f"Free cash on {as_of} is unknown: reserve history is incomplete for that date.")
        return free

    @request_cached
    def _budget(self, month: str, current: bool, estimate_month: str | None = None) -> tuple[Decimal, frozenset[int]]:
        """Budget still to spend in the month, and the categories the plan covers.

        It is the Budget screen's own plan (BudgetService.plan_summary): limits plus background
        estimates, so the forecast and the Budget tab show one Left in plan (audit 2026-10-05 #7)."""
        view = self.budgets.month_view(month, schedule=self.schedules.view())
        summary = self.budgets.plan_summary(month, schedule=self.schedules.view(), estimate_month=estimate_month)
        covered = {line.category_id for section in view.sections for line in section.lines
                   if line.budget is not None or line.covered}
        covered |= {estimate["category_id"] for estimate in summary["estimates"]}
        covered -= self.budgets.one_off_ids()  # a bill outside the budget is paid beside the plan, not from it
        room = summary["left"] if current else summary["planned"]
        return max(room, ZERO), frozenset(covered)

    @request_cached
    def _goal_need(self, month: str, as_of: date) -> Decimal:
        """What dated reserve goals still need set aside, spread over the months left."""
        return sum((row["amount"] for row in self.goal_needs(month, as_of)), ZERO)

    def goal_needs(self, month: str, as_of: date | None = None) -> list[dict]:
        """Informational monthly saving needs for dated project reserves."""
        return reserve_goal_needs(self.reserves, month, as_of)

    # -------------------------------------------------------------- everyday
    def overspend_options(self, month: str, category_id: int):
        schedule = self.schedules.view()
        plan = self.budgets.plan_left(category_id, month, schedule=schedule)
        if not plan or plan["inside"] or not plan["over"]:
            return []
        return self.budgets.cover_options(month, category_id, -plan["left"], self.everyday(month).room, schedule=schedule)

    def cover_overspend(self, month: str, to_id: int, from_id: int, amount):
        value = to_decimal(amount)
        with self.budgets.db.transaction():
            if not any(row["id"] == from_id and row["amount"] == value for row in self.overspend_options(month, to_id)):
                raise ValidationError("The budget changed. Review the available room again.")
            self.budgets.move_room(month, to_id, from_id, value, True, schedule=self.schedules.view())

    def everyday(self, month: str, as_of: date | None = None) -> EverydayBudget:
        """The month's plan as bills and everyday money (owner 2026-10-19). Bills to pay are the bills and loan
        payments in planned categories not paid yet, counted as the forecast counts them for this month, so
        Everyday left here is Budget until payday's own figure; a month already over has none left to pay."""
        day = as_of or today()
        first, last = parse_month(month)
        current = first <= day <= last
        counted = day if current else last if day > last else None
        summary = self.budgets.plan_summary(month, schedule=self.schedules.view())
        _, covered = self._budget(month, current)
        payments = [p for p in self.planning.all_payments(last, day)
                    if not p.item.is_income and p.item.category_id in covered and p.status != PaymentStatus.SKIPPED
                    and (p.due_date[:7] == month or (current and p.outstanding and p.due_date < fmt_date(first)))]
        unpaid: dict[int, Decimal] = {}
        coverage = self.planning.bill_reserve_coverage(day, max(day, last))
        if current:
            for p in payments:
                if p.outstanding:
                    unpaid[p.item.category_id] = (unpaid.get(p.item.category_id, ZERO)
                        + self.planning.amount_in_base(p, p.still_owed, day)
                        - coverage.get((p.item.id, p.due_date), ZERO))
        bills_to_pay = sum(unpaid.values(), ZERO)
        everyday_left = max(summary["left"] - bills_to_pay, ZERO) if current else summary["left"]
        scheduled = sum((amount for cid, amount in self.budgets.scheduled_payments(month, schedule=self.schedules.view()).items() if cid in covered), ZERO)
        by_day = self._everyday_by_day(first, counted) if counted else []
        before_last = first - timedelta(days=1)
        last_month = self._everyday_by_day(before_last.replace(day=1), before_last)
        shape, usual_days = self._usual_month(first)
        view = self.budgets.month_view(month, schedule=self.schedules.view())
        protected = dict(unpaid)
        for cid, amount in unpaid.items():
            parent = self.categories.get(cid).parent_id
            while parent is not None:
                protected[parent] = protected.get(parent, ZERO) + amount
                parent = self.categories.get(parent).parent_id
        room = {line.category_id: line.remaining - protected.get(line.category_id, ZERO)
                for section in view.sections for line in section.lines
                if line.depth > 1 and line.remaining is not None}
        return EverydayBudget(month, summary["planned"], summary["spent"], summary["left"], bills_to_pay, everyday_left,
                              # r58 inbox: bills beyond the plan leave no everyday money, never less (was "0 of -6,718 spent")
                              max(summary["planned"] - scheduled, ZERO), by_day[-1] if by_day else ZERO,
                              counted.day if counted else 0, last.day, current, by_day, last_month, shape, usual_days, room, payments)

    USUAL_MONTHS = 3

    def _usual_month(self, first: date) -> tuple[list[Decimal], list[Decimal]]:
        """How a usual month goes (BV-12B): from the last three completed months with everyday spending (two at least),
        the share of the month's spending done by each day, and the average spending by each day. Empty without history."""
        curves = []
        end = first - timedelta(days=1)
        for _ in range(self.USUAL_MONTHS):
            start = end.replace(day=1)
            curve = self._everyday_by_day(start, end)
            if curve and curve[-1] > ZERO:
                curves.append(curve)
            end = start - timedelta(days=1)
        if len(curves) < 2:
            return [], []
        length = 31
        pad = lambda curve: curve + [curve[-1]] * (length - len(curve))
        padded = [pad(c) for c in curves]
        shape = [sum((c[i] / c[-1] for c in padded), ZERO) / len(padded) for i in range(length)]
        average = [sum((c[i] for c in padded), ZERO) / len(padded) for i in range(length)]
        return shape, average

    def everyday_by_category(self, month: str, as_of: date | None = None) -> dict[int, EverydayCategory]:
        """BV-12AP: each budgeted category's everyday part (its own and its subcategories'): the plan less the bills and
        loan payments scheduled in it, and the spending so far less bill payments (as Everyday spending counts it)."""
        day = as_of or today()
        first, last = parse_month(month)
        schedule = self.schedules.view()
        rolled_plan: dict[int, Decimal] = {}
        rolled_spent: dict[int, Decimal] = {}

        def roll(into: dict[int, Decimal], cid: int, amount: Decimal) -> None:
            while cid is not None:
                into[cid] = into.get(cid, ZERO) + amount
                cid = self.categories.get(cid).parent_id

        for cid, amount in self.budgets.scheduled_payments(month, schedule=schedule).items():
            roll(rolled_plan, cid, amount)
        if first <= day:
            for _, cid, amount in self._everyday_lines(first, min(day, last)):
                roll(rolled_spent, cid, amount)
        out = {}
        for section in self.budgets.month_view(month, schedule=schedule).sections:
            for line in section.lines:
                if line.depth > 1 and line.available is not None:
                    out[line.category_id] = EverydayCategory(line.category_id, line.available - rolled_plan.get(line.category_id, ZERO),
                                                             rolled_spent.get(line.category_id, ZERO))
        return out

    def _everyday_by_day(self, start: date, end: date) -> list[Decimal]:
        """Everyday spending added up day by day from ``start`` to ``end`` (``_everyday_lines``)."""
        daily: dict[str, Decimal] = {}
        for when, _, amount in self._everyday_lines(start, end):
            daily[when] = daily.get(when, ZERO) + amount
        out, total, cursor = [], ZERO, start
        while cursor <= end:
            total += daily.get(fmt_date(cursor), ZERO)
            out.append(total)
            cursor += timedelta(days=1)
        return out

    def _everyday_lines(self, start: date, end: date):
        """Everyday spending from ``start`` to ``end`` as (date, category, amount): the budget's spending (one-off and
        investment categories left out) less bill and loan payments. A payment is a bill's when it is marked paid
        against one, or when it pays a bill's payee in that bill's category (a bill paid before it was scheduled,
        or never marked paid)."""
        linked = self.planning.linked_transaction_ids()
        payees = {(item.counterparty_id, item.category_id) for item in self.planning.items()
                  if not item.is_income and item.counterparty_id and item.category_id}
        left_out = self.budgets.one_off_ids() | self.budgets._investment_ids()
        adjustments = self.budgets.funding.adjustments(start, end)
        deducted = set()
        for line in self.reporting.spending_lines(start, end):
            if (line["transaction_id"] in linked or line["category_id"] in left_out
                    or (line.get("counterparty_id"), line["category_id"]) in payees):
                continue
            paid_back = line.get("payment_id") not in (None, line["transaction_id"])
            key = ((line["payment_id"], line["transaction_id"]) if paid_back else line["transaction_id"], line["category_id"])
            adjustment = adjustments.get(key) if line["value"] and key not in deducted else None  # a refund's is negative (NF-12AK4)
            amount = line["value"] - (funded_outside(adjustment) if adjustment else ZERO)
            if adjustment:
                deducted.add(key)
            yield line["date"], line["category_id"], amount

    # -------------------------------------------------------------- forecast
    def forecast(self, as_of: date | None = None, months: int = HORIZON_MONTHS, *,
                 refill: Decimal = ZERO, match_payments: bool = True) -> CashForecast:
        """The cash forecast. ``refill`` asks "what if" this much free cash were moved into the emergency fund now:
        free cash falls by it and the top-up the plan still needs is recomputed (BT-2AH). Nothing is written.
        ``match_payments=False``: see free_cash."""
        day = as_of or today()
        free = self.free_cash(day, match_payments=match_payments) - refill
        average, average_months = self.average_income(day)
        month_keys = _months(day, months)
        horizon_end = parse_month(month_keys[-1])[1]
        bill_coverage = self.planning.bill_reserve_coverage(day, horizon_end)
        apart = kept_apart_bills(self.planning, self.reporting, day, horizon_end)
        all_events = _deposit_cash_events(self.deposits, day, horizon_end)
        all_events = self.deposit_receipts.adjust_events(all_events, day)
        deposit_events = [e for e in all_events if getattr(e, "source", "CD") != "GAMEYA"]
        circle_events = [e for e in all_events if getattr(e, "source", "CD") == "GAMEYA"]
        # A payment whose money already moved early (salary 12 days before payday) is in free cash: counting
        # it as upcoming too would add it twice (7K).
        early = {(e["item"].id, e["payment"].due_date) for e in self.planning.early_payments(day)}
        upcoming = [p for p in self.planning.all_payments(horizon_end, day)
                    if p.outstanding and p.due_date > fmt_date(day) and (p.item.id, p.due_date) not in early]
        # Payments already due: bills are in free cash already (Bills due); income not yet received
        # is still expected this month.
        due = [p for p in self.planning.all_payments(day, day) if p.outstanding and p.due_date <= fmt_date(day)]
        has_scheduled_income = any(i.kind == PlanKind.INCOME for i in self.planning.items((PlanKind.INCOME,)))

        rows, opening = [], free
        # The emergency fund's top-up, as the plan check counts it: what each month must leave for it until full.
        fund = emergency_fund(self.reserves, self.budgets, month_keys[0], self.schedules.view())
        if refill:
            # The what-if refill is a move this month: it counts against this month's ask like a real one.
            fund = self.budgets.emergency_fund(month_keys[0], (fund.set_aside or ZERO) + refill, schedule=self.schedules.view(),
                                               start=fund.start, moved=fund.moved + refill)
        emergency_gap = max((fund.target or ZERO) - (fund.set_aside or ZERO), ZERO)
        # Saving needed, as the plan check counts it: the savings target, or goals and the top-up when larger.
        target = (average * (self.health.limit_values()["savings_rate"] or ZERO) / 100).quantize(Decimal("0.01")) if average else ZERO
        # BT-7AV1: what was moved into the emergency fund and goals this month is saving done; it counts against this
        # month's savings target, as it does against their own asks. A bill's reserve is not saving.
        saved = refill + self._saved_this_month(month_keys[0])
        for index, key in enumerate(month_keys):
            current = index == 0
            in_month = [p for p in upcoming if p.due_date[:7] == key]
            due_now = due if current else []
            # Only this month's unreceived income is still expected now. Older paydays that were never
            # marked received are not added on top (audit 2026-10-05 #3: five months of salary at once).
            income = sum((self.planning.amount_in_base(p, p.still_owed, day) for p in in_month + [p for p in due_now if p.due_date[:7] == key]
                          if p.item.is_income), ZERO)
            estimated = False
            if not has_scheduled_income and average:
                received = (self.reporting.cash_flow(parse_month(key)[0], day).inflows if current else ZERO)
                income, estimated = max(average - received, ZERO), True
            outgoing = [p for p in in_month if not p.item.is_income]
            budget_room, covered = self._budget(key, current, estimate_month=month_keys[0])
            covered_bills = sum((self.planning.amount_in_base(p, p.still_owed, day)
                                 - bill_coverage.get((p.item.id, p.due_date), ZERO)
                                 for p in outgoing if p.item.category_id in covered), ZERO)
            other_bills = sum((self.planning.amount_in_base(p, p.still_owed, day)
                               - bill_coverage.get((p.item.id, p.due_date), ZERO)
                               for p in outgoing if p.item.category_id not in covered), ZERO)
            # A bill in a budgeted category is part of that budget, not on top of it. That holds for
            # bills already due too: they come off free cash, so they come off the budget room here.
            due_covered = sum((self.planning.amount_in_base(p, p.still_owed, day)
                               - bill_coverage.get((p.item.id, p.due_date), ZERO) for p in due_now if not p.item.is_income
                               and p.item.category_id in covered), ZERO)
            budget_spending = max(budget_room - covered_bills - due_covered, ZERO)
            reserved_bills = sum((bill_coverage.get((p.item.id, p.due_date), ZERO) for p in outgoing), ZERO)
            # A bill its own kept-apart account pays leaves Free cash alone, though it still uses its budget (above).
            paid_apart = sum((apart.get((p.item.id, p.due_date), ZERO) for p in outgoing), ZERO)
            commitments = covered_bills + other_bills - paid_apart
            goals = self._goal_need(key, day)
            # This month asks what is left of its ask; later months ask from today's balance (BT-7AV1).
            emergency = min(fund.top_up if current else fund.ongoing_top_up, emergency_gap)
            emergency_gap -= emergency
            rest = max(target - goals - emergency - (saved if current else ZERO), ZERO)
            deposit_cash = sum((event.amount for event in deposit_events if event.date[:7] == key), ZERO)
            circle_in = sum((e.amount for e in circle_events if e.date[:7] == key and e.amount > ZERO), ZERO)
            circle_out = -sum((e.amount for e in circle_events if e.date[:7] == key and e.amount < ZERO), ZERO)
            closing = (opening + income + deposit_cash + circle_in - circle_out - commitments - budget_spending
                       - goals - emergency - rest)
            rows.append(ForecastMonth(key, opening, income, estimated, commitments, budget_spending, goals, closing,
                                      deposit_cash, emergency, rest, circle_in, circle_out, reserved_bills, paid_apart))
            opening = closing

        # Payday is the salary only (BT-7AZ): other income before it is money in inside the window.
        payday_ids = self.planning.payday_item_ids()
        next_income = next((p for p in upcoming if p.item.is_income and p.item.id in payday_ids), None)
        if next_income:
            next_date, next_estimated = next_income.due_date, False
        elif average:
            next_date, next_estimated = fmt_date(parse_month(month_keys[1])[0]) if len(month_keys) > 1 else None, True
        else:
            next_date, next_estimated = None, False
        before = [p for p in upcoming if not p.item.is_income and (next_date is None or p.due_date < next_date)]
        instalments = -sum((e.amount for e in circle_events if e.kind == "INSTALLMENT"
                            and (next_date is None or e.date < next_date)), ZERO)
        expected = sorted(((p.due_date, p.item.name, self.planning.amount_in_base(p, p.still_owed, day)) for p in upcoming
                           if p.item.is_income and next_date is not None and p.due_date < next_date))
        income_before = sum((amount for _, _, amount in expected), ZERO)
        safe, parts, before_total = self._safe_to_spend(free, before, next_date, day, rows, instalments, income_before)
        source = "estimated" if next_estimated or not next_income else self.planning.payday_choice()[1]
        due_now = [p for p in due if not p.item.is_income]
        return CashForecast(fmt_date(day), free, average, average_months, next_date, next_estimated,
                            safe, parts, rows, [p for p in upcoming if p.due_date <= next_date] if next_date else upcoming[:10],
                            before, dated_cash_forecast(self.reporting, *self.scheduled_inputs(day, horizon_end), day, horizon_end),
                            before_total, income_before, tuple(ExpectedIncome(n, d, a) for d, n, a in expected), source,
                            payments_due_now=due_now, payments_due_now_total=self.planning.still_owed_in_base(due_now, day))

    def _saved_this_month(self, month: str) -> Decimal:
        """What went into the emergency fund and goals since the 1st and is still there, when ``month`` is this
        month: money set aside and spent the same month (the insurance paid from its goal) was not saved."""
        if month != month_of(today()) or not hasattr(self.reserves, "month_moves"):
            return ZERO
        moves = self.reserves.month_moves(fmt_date(parse_month(month)[0]))
        return sum((moves[r["id"]]["kept"] for r in self.reserves.list_active()
                    if r["id"] in moves and not r.get("planned_item_id")), ZERO)

    def refill_options(self, as_of: date | None, room: Decimal, top_up: Decimal | None = None) -> dict:
        """What moving free cash into the emergency fund does to Safe to spend, for the refill prompt (BT-2AH).

        ``room`` is the most that could move (the gap to the target, or free cash if less). Returns that amount's
        Safe to spend afterwards, and the largest whole amount, up to ``room``, that leaves Safe to spend at or above
        zero (0 when even a little would not). Every figure is the forecast itself run with the refill, because a
        refill also changes the savings the plan still asks for; nothing is written.

        ``top_up`` (the plan's Emergency fund top-up a month) gives the first offer (IV-12AA2): that amount, rounded
        up to whole units, when it is below the safe amount, else the safe amount; ``first_after`` is Safe to spend
        after it."""
        day = as_of or today()
        now = self.forecast(day, refill=ZERO)
        everything = self.forecast(day, refill=room)
        if everything.expected_by_payday >= ZERO:
            safe_amount, safe_after = room, everything.expected_by_payday
        elif now.expected_by_payday <= ZERO:
            safe_amount, safe_after = ZERO, now.expected_by_payday
        else:
            # Safe to spend falls about one for one with the amount moved: aim there, then check and correct once.
            guess = (room * now.expected_by_payday / (now.expected_by_payday - everything.expected_by_payday)).quantize(Decimal("1"), ROUND_DOWN)
            trial = self.forecast(day, refill=guess)
            if trial.expected_by_payday < ZERO:
                guess = max((guess + trial.expected_by_payday).quantize(Decimal("1"), ROUND_DOWN), ZERO)
                trial = self.forecast(day, refill=guess)
            safe_amount, safe_after = guess, trial.expected_by_payday
        first, first_after = safe_amount, safe_after
        modest = (top_up or ZERO).quantize(Decimal("1"), ROUND_UP)
        if ZERO < modest < safe_amount:
            first, first_after = modest, self.forecast(day, refill=modest).expected_by_payday
        return {"before": now.expected_by_payday, "until": now.next_income_date, "all": room,
                "all_after": everything.expected_by_payday, "safe": safe_amount, "safe_after": safe_after,
                "first": first, "first_after": first_after}

    def refill_schedule(self, as_of: date | None, gap: Decimal, options: dict, months: int = 6) -> list[dict]:
        """NF-3AZ7: the emergency refill as instalments after the upcoming needs, when one move now would not fit.

        The first instalment falls on the next income date and is what keeps Safe to spend at or above zero today
        (``options["safe"]``, BT-2AH); its after-state is Safe to spend. Each later one falls a month apart and counts
        the income the plan expects by then (BT-7AV3): it is at most the lowest month-end free cash from its month on,
        with every earlier instalment moved, so no row goes below zero. Its after-state is that lowest point. A month
        with nothing to spare gets no instalment; the schedule stops after 24 months. Nothing is stored; the person
        moves each one when they choose. ``months`` is kept for callers and no longer shapes the steps."""
        day = as_of or today()
        if gap <= ZERO:
            return []
        first = parse_date(options["until"]) if options.get("until") else day
        first = max(first, day)
        start = first.year * 12 + first.month - (day.year * 12 + day.month)   # months from now to the first one
        rows, moved = [], ZERO
        emergency = next((r for r in self.reserves.list_active() if r["kind"] == "EMERGENCY"), None)
        set_aside = emergency["effective_allocated"] if emergency else ZERO

        def lowest(run, index):
            ahead = run.months[index:index + HORIZON_MONTHS]
            return min((m.closing for m in ahead), default=ZERO)

        now = None
        for step in range(24):
            if moved >= gap:
                break
            index = start + step
            if step and (now is None or len(now.months) < index + HORIZON_MONTHS):
                now = self.forecast(day, months=index + HORIZON_MONTHS, refill=moved)
            room = options["safe"] if step == 0 else lowest(now, index)
            amount = min(gap - moved, max(room, ZERO).quantize(Decimal("1"), ROUND_DOWN))
            if amount <= ZERO:
                continue
            moved += amount
            # Run far enough for the next step too, so it starts from this run.
            now = self.forecast(day, months=index + 1 + HORIZON_MONTHS, refill=moved)
            after = now.expected_by_payday if step == 0 else lowest(now, index)
            rows.append({"date": fmt_date(add_months(first, step)), "amount": amount, "fund_after": set_aside + moved,
                         "safe_after": after, "keeps_plan": after >= ZERO, "lowest": step > 0})
        return rows

    def scheduled_inputs(self, day, end):
        """Read the same confirmed occurrences and receipt-adjusted events for every dated projection."""
        early = {(e['item'].id, e['payment'].due_date) for e in self.planning.early_payments(day)}
        payments = [p for p in self.planning.all_payments(end, day)
                    if p.outstanding and (p.item.id, p.due_date) not in early]
        linked = self.planning.linked_transaction_ids()
        possible = {}
        for payment in payments:
            # A future window cannot contain a posted transaction as of today. Avoid
            # querying it for every later occurrence in the dated projection.
            starts = date.fromisoformat(payment.due_date) - timedelta(days=payment.item.match_window_days)
            candidates = self.planning.candidates(payment, day) if starts <= day else ()
            possible[(payment.item.id, payment.due_date)] = {r['id'] for r in candidates if r['id'] not in linked}
        uses = {}
        for matches in possible.values():
            for txn_id in matches:
                uses[txn_id] = uses.get(txn_id, 0) + 1
        def already_recorded(payment):
            matches = possible[(payment.item.id, payment.due_date)]
            # Ambiguous income is not safe to assume a second time. Outgoing ambiguity stays conservative.
            return bool(matches) if payment.item.is_income else (len(matches) == 1 and uses[next(iter(matches))] == 1)
        payments = [p for p in payments if not already_recorded(p)]
        events = self.deposit_receipts.adjust_events(_deposit_cash_events(self.deposits, day, end), day)
        return payments, list(events) + _due_circle_events(self.deposits, day)

    def _safe_to_spend(self, free: Decimal, before: list[Payment], until: str | None, day: date,
                       rows: list[ForecastMonth], instalments: Decimal = ZERO, income_before: Decimal = ZERO
                       ) -> tuple[Decimal, list[tuple[str, Decimal]], Decimal]:
        """Expected by payday: free cash, plus income other than the salary that lands first, less what is already
        promised before payday. Safe to spend today is this less that income (CashForecast.safe_to_spend).

        Budget, goal and savings needs count for every month until the next income, not just this one: between
        jobs, next month's spending still comes out of today's cash. The month the income lands in
        counts for the days before it."""
        bills = self.planning.still_owed_in_base(before, day)  # Due before payday, also on its card (7N)
        coverage_end = parse_date(until) if until else max((parse_date(p.due_date) for p in before), default=day)
        coverage = self.planning.bill_reserve_coverage(day, coverage_end)
        apart = kept_apart_bills(self.planning, self.reporting, day, coverage_end)
        paid_apart = sum((apart.get((p.item.id, p.due_date), ZERO) for p in before), ZERO)
        saved_for_bills = sum((coverage.get((p.item.id, p.due_date), ZERO) for p in before), ZERO)
        spending = goals = emergency = rest = ZERO
        for index, row in enumerate(rows):
            share = Decimal(1)
            if index and until is not None:
                first_day, last_day = parse_month(row.month)
                pay_day = parse_date(until)
                if pay_day <= first_day:
                    break
                if pay_day <= last_day:
                    share = Decimal((pay_day - first_day).days) / Decimal((last_day - first_day).days + 1)
            spending += row.budget_spending * share
            goals += row.goal_saving * share
            emergency += row.emergency_saving * share
            rest += row.target_saving * share
        spending, goals = spending.quantize(Decimal("0.01")), goals.quantize(Decimal("0.01"))
        emergency, rest = emergency.quantize(Decimal("0.01")), rest.quantize(Decimal("0.01"))
        bills_part = (label("bills_and_loans_before_payday"), -bills)
        circle_part = ("Gam'eya instalments before next income", -instalments)
        parts = [(label("free_cash"), free), (label("income_before_payday"), income_before), bills_part, ("Bill cash already set aside", saved_for_bills),
                 (label("kept_apart_bills"), paid_apart), circle_part,
                 (label("left_in_plan_after_bills"), -spending), (label("saving_for_goals"), -goals),
                 (label("emergency_top_up"), -emergency), (label("savings_target_rest"), -rest)]
        return (free + income_before - bills + saved_for_bills + paid_apart - instalments - spending - goals - emergency - rest,
                [(name, value) for name, value in parts if value or name == label("free_cash")], bills)

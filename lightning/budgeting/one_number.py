"""A budget that sets itself (owner, 2026-12-26): one everyday amount, bills apart, that renews every month.

The person chooses how the amount is worked out: what they usually spend (USUAL), a share of their income (PERCENT) or
an amount they typed (FIXED). It is split between the categories the way they usually spend, so nobody fills in limits.

Rules
- Usual is the everyday spending of the last three completed months, bills and loan payments apart, one-time big
  purchases left out. A first month that was only partly recorded is not counted.
- A share follows the usual only when that moves by a tenth or more. Down moves by itself. Up never does while the
  budget is USUAL: the app asks, and Keep is remembered. PERCENT and FIXED keep their total, so their split just follows.
- A limit the person set for a category comes out of the amount first; the other categories share the rest.
- Nothing is written when a month begins: a month's limits are worked out from the choice and what was accepted.
This module is the only one that touches budget_rules, budget_rule_limits, budget_month_choices and
budget_counted_purchases.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from types import MappingProxyType

from lightning.core.dates import month_of, now_iso, parse_month, today
from lightning.core.errors import NotFoundError, ValidationError
from lightning.core.memo import request_cached
from lightning.core.money import ZERO, check_places, from_e6, to_decimal, to_e6

from .domain import ScheduleView

USUAL, PERCENT, FIXED, OFF = "USUAL", "PERCENT", "FIXED", "OFF"
WINDOW = 3                       # completed months behind the usual
RECORDED_BY = 7                  # a first month counts when recording began in its first week
MOVES_BY = Decimal("0.10")       # a smaller change leaves a limit where it is
ASKS_FROM = Decimal(100)         # EGP: a smaller rise is not worth a question
ONE_TIME_FLOOR = Decimal(1000)   # a purchase this small is ordinary spending
LONE_FLOOR = Decimal(5000)       # the same, in a category with no other month to compare with
SPLIT_STEP = Decimal(10)
MOST = Decimal(100_000_000)      # above it is a typo, as for one category's limit


@dataclass(frozen=True)
class Rule:
    month: str                   # yyyy-mm it holds from
    mode: str
    value: Decimal | None
    since: str                   # the first month of this unbroken run of one-number budgets
    only: bool = False           # chosen for this month only


@dataclass(frozen=True)
class Share:
    """One category's part of the usual in a month."""
    amount: Decimal
    before: Decimal | None = None  # the month before, when it moved
    usual: Decimal = ZERO          # what is usually spent now, rounded
    kept: Decimal | None = None    # the usual the person already answered Keep to
    asks: bool = False             # it is usually more than its limit: raise it?


@dataclass(frozen=True)
class Budget:
    """What a choice comes to in a month, before or after it is saved."""
    mode: str
    value: Decimal | None
    total: Decimal
    shares: dict[int, Decimal]     # everyday limits by category, largest first; empty with nothing to split by
    unsplit: Decimal               # the part no category holds yet


@dataclass(frozen=True)
class Recorded:
    """A completed month at the level limits are set."""
    lines: tuple[tuple[int, int, Decimal], ...]     # everyday spending: transaction, category, amount
    bills_paid: dict[int, Decimal]                  # spending already known to be a bill's, by category
    scheduled: dict[int, Decimal]                   # what was due that month, by category


class OneNumber:
    def __init__(self, budgets):
        self.b = budgets
        self.db = budgets.db
        self._read: tuple[tuple | None, dict] = (None, {})

    def _unchanged(self, key: tuple, work: Callable[[], dict]) -> dict:
        """``work()``, kept between pages while nothing was written and the day is the same: the split is carried month
        by month from the first one, which would cost more on every page each year. As in ``BankImportService``,
        total_changes sees this connection's writes and data_version everyone else's."""
        conn = self.db.conn
        if conn.in_transaction:
            return work()
        stamp = (id(conn), conn.total_changes, self.db.scalar("PRAGMA data_version"), today())
        seen, kept = self._read
        if seen != stamp:
            kept = {}
            self._read = (stamp, kept)
        if key not in kept:
            kept[key] = work()
        return dict(kept[key])

    # ------------------------------------------------------------------ the choice
    @request_cached
    def _rules(self) -> list[dict]:
        return [dict(row) for row in self.db.all("SELECT month, mode, value_e6 FROM budget_rules ORDER BY month")]

    @request_cached
    def rule(self, month: str) -> Rule | None:
        """The choice in force in a month; None while limits are set one by one."""
        rows = [row for row in self._rules() if row["month"] <= month]
        since = None
        for row in rows:
            since = None if row["mode"] == OFF else since or row["month"]
        if since is None:
            return None
        last = rows[-1]
        return Rule(last["month"], last["mode"], None if last["value_e6"] is None else from_e6(last["value_e6"]), since)

    @request_cached
    def choice(self, month: str) -> Rule | None:
        """The rule as the month reads it: a choice made for this month only stands in for it."""
        rule = self.rule(month)
        row = self.db.one("SELECT mode, value_e6 FROM budget_month_choices WHERE month=?", (month,)) if rule else None
        if row is None:
            return rule
        return replace(rule, mode=row["mode"], value=None if row["value_e6"] is None else from_e6(row["value_e6"]), only=True)

    def choose(self, month: str, mode: str, value: object = None, amounts: Mapping[int, object] = MappingProxyType({}),
               only: bool = False, *, schedule: ScheduleView) -> Budget:
        """Save the choice from a month on, or with ``only`` for that month alone, and the everyday ``amounts`` typed for
        single categories (None: back with the rest). Limits set one by one before it stay, inside the amount (owner,
        2026-12-31). Keeping the choice already in force moves no limit."""
        parse_month(month)
        amount, rule = self._value(mode, value), self.rule(month)
        if only and rule is None:
            raise ValidationError("Set your budget for every month first.")
        limits = {}
        for cid, typed in amounts.items():
            self.b._budgetable(int(cid))
            limits[int(cid)] = None if typed is None else self.with_bills(month, int(cid), typed, schedule=schedule)
        with self.db.transaction(undo_label="Budget changes"):
            if mode == PERCENT and self.b.budgeting_income(month, schedule=schedule) is None:
                raise ValidationError("Add your salary first, then the budget can follow it.", "value")
            self.db.execute("DELETE FROM budget_month_choices WHERE month>=?", (month,))
            same = rule is not None and (rule.mode, rule.value) == (mode, amount)
            if only and not same:
                stamp = now_iso()
                self.db.execute("INSERT INTO budget_month_choices(month,mode,value_e6,created_at,updated_at) VALUES(?,?,?,?,?)",
                                (month, mode, None if amount is None else to_e6(amount), stamp, stamp))
            elif not only and not same:
                self._save_rule(month, mode, amount)
                self.db.execute("DELETE FROM budget_rule_limits WHERE month=?", (month,))
                for cid, usual in self.usual(month, schedule=schedule).items():
                    self._accept(month, cid, self._rounded(usual), None)
            for cid, limit in limits.items():
                self.b._write_rule(cid, month, only, limit, None, None)
        return self.budget(month, schedule=schedule)

    def stop(self, month: str) -> None:
        """No budget from this month on; earlier months keep theirs."""
        parse_month(month)
        if self.rule(month) is not None:
            with self.db.transaction(undo_label="Budget changes"):
                self.db.execute("DELETE FROM budget_month_choices WHERE month>=?", (month,))
                self._save_rule(month, OFF, None)

    def answer_rise(self, month: str, category_id: int, raise_it: bool, *, schedule: ScheduleView) -> Decimal:
        """Raise a category's limit to what is usually spent there, or keep it and not ask again for the same rise."""
        share = self.shares(month, schedule=schedule).get(int(category_id))
        if share is None or not share.asks:
            raise ValidationError("That limit no longer needs an answer.", "category")
        with self.db.transaction(undo_label="Budget changes"):
            self._accept(month, int(category_id), share.usual if raise_it else share.amount, None if raise_it else share.usual)
        return share.usual if raise_it else share.amount

    def count_purchase(self, transaction_id: int, counted: bool, *, schedule: ScheduleView) -> bool:
        """Count a one-time purchase in the usual again, or leave it out; saying so moves this month's limit for its
        category with it. Returns whether anything changed."""
        transaction_id, month = int(transaction_id), month_of(today())
        if not self.db.scalar("SELECT 1 FROM transactions WHERE id=?", (transaction_id,)):
            raise NotFoundError("That transaction no longer exists.")
        if bool(counted) == (transaction_id in self.counted_ids()):
            return False
        before = self.usual(month, schedule=schedule) if self.rule(month) else None
        with self.db.transaction(undo_label="Budget changes"):
            if counted:
                stamp = now_iso()
                self.db.execute("INSERT INTO budget_counted_purchases(transaction_id,created_at,updated_at) VALUES(?,?,?)",
                                (transaction_id, stamp, stamp))
            else:
                self.db.execute("DELETE FROM budget_counted_purchases WHERE transaction_id=?", (transaction_id,))
            if before is not None:
                now = self.usual(month, schedule=schedule)
                for cid in {*before, *now}:
                    if before.get(cid) != now.get(cid):
                        self._accept(month, cid, self._rounded(now.get(cid, ZERO)), None)
        return True

    # ------------------------------------------------------------------ what it comes to
    def ready(self, month: str) -> bool:
        """Whether a whole month was recorded, so there is a usual to propose."""
        return bool(self._window(month))

    def offers(self, month: str, *, schedule: ScheduleView) -> dict[str, Budget]:
        """The three ways, each with its amount: USUAL once a month is recorded, PERCENT once an income is known. The
        percentage and the fixed amount start near the usual, or near half of what the bills leave."""
        current = self.choice(month)
        income = self.b.budgeting_income(month, schedule=schedule)
        near = sum(self._weights(month, schedule).values(), ZERO)
        if not near and income:
            bills = sum(self.b.scheduled_payments(month, schedule=schedule).values(), ZERO)
            near = max(income - bills, ZERO) / 2
        values = {}
        if self.ready(month) or (current and current.mode == USUAL):
            values[USUAL] = None
        if income:
            values[PERCENT] = max((near / income * 20).quantize(Decimal(1), ROUND_HALF_UP) * 5, Decimal(5))
        if near:
            values[FIXED] = self._round_up(near)
        if current:
            values[current.mode] = current.value
        return {mode: self.preview(month, mode, value, schedule=schedule) for mode, value in values.items()}

    def preview(self, month: str, mode: str, value: object = None, amounts: Mapping[int, object] = MappingProxyType({}),
                *, schedule: ScheduleView) -> Budget:
        """What a choice would come to in a month, before it is saved, with the ``amounts`` typed so far. The choice in
        force reads as it stands."""
        amount, current = self._value(mode, value), self.choice(month)
        own = self.typed(self.own(month, schedule=schedule), amounts)
        if current and (current.mode, current.value) == (mode, amount):
            return self._apply(current, month, own, schedule)
        usual = self._weights(month, schedule)
        total = amount if mode == FIXED else sum(usual.values(), ZERO)
        if mode == PERCENT:
            income = self.b.budgeting_income(month, schedule=schedule)
            if income is None:
                raise ValidationError("Add your salary first, then the budget can follow it.", "value")
            total = self._of_income(income, amount)
        return self._split(mode, amount, total, usual, own)

    @staticmethod
    def typed(own: dict[int, Decimal], amounts: Mapping[int, object]) -> dict[int, Decimal]:
        """The person's own amounts with the ones typed now: None goes back with the rest."""
        out = dict(own)
        for cid, typed in amounts.items():
            out.pop(int(cid), None)
            if typed is not None:
                out[int(cid)] = check_places(to_decimal(typed, "amount"), 2, "amount")
                if out[int(cid)] < ZERO:
                    raise ValidationError("Enter zero or more.", "amount")
        return out

    def every_month(self, month: str, *, schedule: ScheduleView) -> Budget | None:
        """The month's budget without what was changed for this month only: what the next one goes back to."""
        rule = self.rule(month)
        if rule is None:
            return None
        entries = [entry for entry in self.b.repo.entries_up_to(month) if not entry.one_off]
        own = {cid: row[0] for cid, row in self.b._amounts(month, entries, schedule).items()}
        return self._apply(rule, month, self._everyday(own, self.b.scheduled_payments(month, schedule=schedule)), schedule)

    def _weights(self, month: str, schedule: ScheduleView) -> dict[int, Decimal]:
        """The usual by category, rounded as limits are, categories outside the budget apart."""
        outside = self.b.one_off_ids()
        return {cid: self._rounded(v) for cid, v in self.usual(month, schedule=schedule).items() if cid not in outside}

    def with_bills(self, month: str, category_id: int, everyday: object, *, schedule: ScheduleView) -> Decimal:
        """A category's own everyday amount as the limit it is saved as: the bills it has every month are inside it."""
        amount = check_places(to_decimal(everyday, "amount"), 2, "amount")
        if amount < ZERO:
            raise ValidationError("Enter zero or more.", "amount")
        return amount + self._tree_sum(int(category_id), self._monthly_bills(month, schedule))

    def everyday_of(self, month: str, category_id: int, *, schedule: ScheduleView) -> Decimal | None:
        """A category's own everyday amount in a month; None while it shares the rest."""
        return self.own(month, schedule=schedule).get(int(category_id))

    @request_cached
    def budget(self, month: str, *, schedule: ScheduleView) -> Budget | None:
        """The month's everyday budget and its split; None while limits are set one by one."""
        rule = self.choice(month)
        if rule is None:
            return None
        return self._apply(rule, month, self.own(month, schedule=schedule), schedule)

    def limits(self, month: str, own: dict[int, Decimal | None], *, schedule: ScheduleView) -> dict[int, Decimal]:
        """The limits the choice adds to the ones set by hand (``own``: category to amount), bills included, as
        BudgetService reads them. With nothing to split by yet, the Personal group holds the whole amount."""
        rule = self.choice(month)
        if rule is None:
            return {}
        scheduled = self.b.scheduled_payments(month, schedule=schedule)
        budget = self._apply(rule, month, self._everyday(own, scheduled), schedule)
        out = {cid: amount + self._tree_sum(cid, scheduled) for cid, amount in budget.shares.items() if amount}
        if budget.unsplit:
            personal = next((c for c in self._categories().values() if c.code == "EXP.PERSONAL"), None)
            if personal is not None and personal.id not in own:
                held = {**scheduled, **{cid: v for cid, v in own.items() if v is not None}}
                out[personal.id] = budget.unsplit + self._tree_sum(personal.id, held)
        return out

    @request_cached
    def shares(self, month: str, *, schedule: ScheduleView) -> dict[int, Share]:
        """Each category's part of the usual in a month, carried forward from what was accepted."""
        return self._unchanged(("shares", month, type(schedule)), lambda: self._shares(month, schedule))

    def _shares(self, month: str, schedule: ScheduleView) -> dict[int, Share]:
        rule = self.rule(month)
        if rule is None:
            return {}
        accepted: dict[str, dict[int, tuple[Decimal, Decimal | None]]] = {}
        for row in self.db.all("SELECT month, category_id, amount_e6, kept_e6 FROM budget_rule_limits WHERE month>=? "
                               "AND month<=?", (rule.since, month)):
            accepted.setdefault(row["month"], {})[row["category_id"]] = (
                from_e6(row["amount_e6"]), None if row["kept_e6"] is None else from_e6(row["kept_e6"]))
        out: dict[int, Share] = {}
        cursor = rule.since
        while cursor <= month:
            asks = self.rule(cursor).mode == USUAL
            out = self._step(out, self.usual(cursor, schedule=schedule), accepted.get(cursor, {}), asks)
            cursor = month_of(parse_month(cursor)[1] + timedelta(days=1))
        outside = self.b.one_off_ids()
        return {cid: share for cid, share in out.items() if cid not in outside}

    @request_cached
    def usual(self, month: str, *, schedule: ScheduleView) -> dict[int, Decimal]:
        """Everyday spending a month by category over the completed months before ``month``. As every average here
        (owner, 2026-11-13), a full window counts its quiet months; a newer profile counts the months with spending."""
        window = self._window(month)
        skip = {row["transaction_id"] for row in self.one_time(month, schedule=schedule) if not row["counted"]}
        monthly = self._add_up(self._monthly_bills(month, schedule), self._levels()) if window else {}
        months = [self._by_category(key, skip, monthly, schedule) for key in window]
        out = {}
        for cid in {cid for spent in months for cid in spent}:
            seen = [spent[cid] for spent in months if spent.get(cid, ZERO) > ZERO]
            if seen:
                over = WINDOW if len(window) == WINDOW else len(seen)
                out[cid] = (sum(seen, ZERO) / over).quantize(Decimal("0.01"))
        return out

    @request_cached(deep=True)
    def one_time(self, month: str, *, schedule: ScheduleView) -> list[dict]:
        """Big one-time purchases in the window, largest first, each with ``counted``: more than half of what its
        category took in it, and, where the category has no other month, more than a usual month of everything else."""
        window, lines = self._window(month), []
        for key in window:
            lines += [(key, *line) for line in self._month(key, schedule).lines]
        if not lines:
            return []
        totals: dict[int, Decimal] = {}
        seen: dict[int, set[str]] = {}
        purchases: dict[tuple[int, int], Decimal] = {}
        for key, txn, cid, amount in lines:
            totals[cid] = totals.get(cid, ZERO) + amount
            seen.setdefault(cid, set()).add(key)
            purchases[(txn, cid)] = purchases.get((txn, cid), ZERO) + amount
        everything = sum(totals.values(), ZERO)
        counted = self.counted_ids()
        found = []
        for (txn, cid), amount in purchases.items():
            if amount < ONE_TIME_FLOOR or amount * 2 <= totals[cid]:
                continue
            if len(seen[cid]) == 1 and (amount < LONE_FLOOR or amount <= (everything - amount) / len(window)):
                continue
            found.append({"transaction_id": txn, "category_id": cid, "amount": amount, "counted": txn in counted})
        return sorted(found, key=lambda row: (-row["amount"], row["transaction_id"]))

    def moved(self, month: str, *, schedule: ScheduleView) -> dict[int, Share]:
        """The categories whose limit came down this month by itself."""
        return {cid: s for cid, s in self.shares(month, schedule=schedule).items() if s.before is not None}

    def asking(self, month: str, *, schedule: ScheduleView) -> dict[int, Share]:
        """The categories that usually take more than their limit, still to answer; one with its own limit never asks."""
        own = self.own(month, schedule=schedule)
        return {cid: s for cid, s in self.shares(month, schedule=schedule).items() if s.asks and cid not in own}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _step(before: dict[int, Share], usual: dict[int, Decimal], accepted: dict, asks: bool) -> dict[int, Share]:
        """One month on: each limit stays, comes down, or asks. The first usual ever recorded is simply taken."""
        out = {}
        asks = asks and any(share.amount for share in before.values())
        for cid in {*before, *usual, *accepted}:
            now = OneNumber._rounded(usual.get(cid, ZERO))
            if cid in accepted:
                amount, kept = accepted[cid]
                out[cid] = Share(amount, None, now, kept)
                continue
            was = before[cid].amount if cid in before else ZERO
            kept = before[cid].kept if cid in before else None
            if was and now <= was * (1 - MOVES_BY):
                out[cid] = Share(now, was, now)
            elif now >= was * (1 + MOVES_BY) and now > was and not asks:
                out[cid] = Share(now, was, now)
            else:
                rises = asks and now >= was * (1 + MOVES_BY) and now - was >= ASKS_FROM
                out[cid] = Share(was, None, now, kept, rises and (kept is None or now >= kept * (1 + MOVES_BY)))
        return out

    def _apply(self, rule: Rule, month: str, own: dict[int, Decimal], schedule: ScheduleView) -> Budget:
        shares = {cid: s.amount for cid, s in self.shares(month, schedule=schedule).items()}
        total = rule.value if rule.mode == FIXED else sum(shares.values(), ZERO)
        if rule.mode == PERCENT:
            income = self.b.budgeting_income(month, schedule=schedule)
            total = total if income is None else self._of_income(income, rule.value)  # no income known: what is usual
        return self._split(rule.mode, rule.value, total, shares, own)

    def _split(self, mode: str, value: Decimal | None, total: Decimal, weights: dict[int, Decimal],
               own: dict[int, Decimal]) -> Budget:
        """The person's own limits first, then the rest by weight in tens, what rounding leaves to the largest."""
        spoken = sum(own.values(), ZERO)
        rest = max(total - spoken, ZERO)
        apart = {cid for limit in own for cid in self._related(limit)}
        weights = {cid: w for cid, w in weights.items() if w > ZERO and cid not in apart}
        weight = sum(weights.values(), ZERO)
        if not weight:
            return Budget(mode, value, spoken + rest, {}, rest)
        if weight == rest:
            split = dict(weights)
        else:
            split = {cid: (rest * w / weight / SPLIT_STEP).quantize(Decimal(1), ROUND_DOWN) * SPLIT_STEP
                     for cid, w in weights.items()}
            split[max(weights, key=lambda cid: (weights[cid], -cid))] += rest - sum(split.values(), ZERO)
        ordered = dict(sorted(split.items(), key=lambda pair: (-pair[1], pair[0])))
        return Budget(mode, value, spoken + rest, ordered, ZERO)

    def own(self, month: str, *, schedule: ScheduleView) -> dict[int, Decimal]:
        """The everyday amounts the person gave single categories."""
        return self._everyday(self.b.own_limits(month, schedule=schedule), self.b.scheduled_payments(month, schedule=schedule))

    def _everyday(self, own: dict[int, Decimal | None], scheduled: dict[int, Decimal]) -> dict[int, Decimal]:
        """The everyday part of the limits set by hand; one inside another is already in it."""
        categories, outside, out = self._categories(), self.b.one_off_ids(), {}
        for cid, amount in own.items():
            if amount is None or cid in outside or cid not in categories:
                continue
            parent = categories[cid].parent_id
            while parent in categories and parent not in own:
                parent = categories[parent].parent_id
            if parent not in own:
                out[cid] = max(amount - self._tree_sum(cid, scheduled), ZERO)
        return out

    # ------------------------------------------------------------------ one category, for its popup and its suggestion
    def full_window(self, month: str) -> bool:
        return len(self._window(month)) == WINDOW

    def bills_in(self, month: str, category_id: int, *, schedule: ScheduleView) -> Decimal:
        """What a category has scheduled in a month: inside its limit, apart from its everyday part."""
        return self._tree_sum(category_id, self.b.scheduled_payments(month, schedule=schedule))

    def recent(self, month: str, category_id: int, *, schedule: ScheduleView) -> tuple[tuple[str, Decimal, int], ...]:
        """The window's months, oldest first, each with a category's everyday spending and its number of purchases."""
        monthly = self._add_up(self._monthly_bills(month, schedule), self._levels())
        return tuple((key, self._by_category(key, set(), monthly, schedule).get(category_id, ZERO),
                      len({txn for txn, cid, _ in self._month(key, schedule).lines if cid == category_id}))
                     for key in reversed(self._window(month)))

    def months_with_spending(self, month: str, category_id: int, *, schedule: ScheduleView) -> int:
        """How many of the window's months had everyday spending in a category, one-time purchases apart."""
        skip = {row["transaction_id"] for row in self.one_time(month, schedule=schedule) if not row["counted"]}
        monthly = self._add_up(self._monthly_bills(month, schedule), self._levels())
        return sum(category_id in self._by_category(key, skip, monthly, schedule) for key in self._window(month))

    def related(self, category_id: int) -> set[int]:
        return self._related(category_id) if category_id in self._categories() else set()

    def round_limit(self, amount: Decimal) -> Decimal:
        return self._rounded(amount)

    def _related(self, category_id: int) -> set[int]:
        """The category, the ones inside it and the ones it is inside."""
        code = self._categories()[category_id].code
        return {c.id for c in self._categories().values()
                if c.code == code or c.code.startswith(code + ".") or code.startswith(c.code + ".")}

    def _tree_sum(self, category_id: int, amounts: dict[int, Decimal]) -> Decimal:
        inside = self.b.tree_ids(category_id)
        return sum((amount for cid, amount in amounts.items() if cid in inside), ZERO)

    def _categories(self):
        return self.b._outflow_children()[0]

    @request_cached
    def _window(self, month: str) -> tuple[str, ...]:
        """Up to three completed months before ``month`` that were recorded from their first week, newest first."""
        started = self.b._history_start()
        out, cursor = [], month
        while started and len(out) < WINDOW:
            first = parse_month(month_of(parse_month(cursor)[0] - timedelta(days=1)))[0]
            cursor = month_of(first)
            if started > first.replace(day=RECORDED_BY).isoformat():
                break
            out.append(cursor)
        return tuple(out)

    @request_cached
    def _levels(self) -> dict[int, int]:
        """Each spending category's place at the level limits are set, itself or the one it is inside."""
        categories, out = self._categories(), {}
        for cid, node in categories.items():
            while node is not None and node.depth > 2:
                node = categories.get(node.parent_id)
            if node is not None and node.depth == 2:
                out[cid] = node.id
        return out

    @staticmethod
    def _add_up(amounts: dict[int, Decimal], levels: dict[int, int]) -> dict[int, Decimal]:
        out: dict[int, Decimal] = {}
        for cid, amount in amounts.items():
            if cid in levels:
                out[levels[cid]] = out.get(levels[cid], ZERO) + amount
        return out

    @request_cached
    def _month(self, month: str, schedule: ScheduleView) -> Recorded:
        """What a completed month recorded, read once for the three windows that use it."""
        first, last = parse_month(month)
        left_out, levels = self.b.left_out_ids(), self._levels()
        lines, bills_paid = [], self._add_up(self.b.plan_funded_spending(first, last), levels)
        for line in self.b.everyday_lines(first, last, schedule=schedule):
            cid = levels.get(line["category_id"])
            if cid is None:
                continue
            bills_paid[cid] = bills_paid.get(cid, ZERO) - line["amount"]
            if line["transaction_id"] not in left_out:
                lines.append((line["transaction_id"], cid, line["amount"]))
        return Recorded(tuple(lines), bills_paid, self._add_up(self.b.scheduled_payments(month, schedule=schedule), levels))

    def _by_category(self, month: str, skip: set[int], monthly: dict[int, Decimal], schedule: ScheduleView) -> dict[int, Decimal]:
        """A completed month's everyday spending by category. A bill nobody marked as paid is still in it, so what its
        category had scheduled that month (or has every month now, ``monthly``) comes out unless it already did."""
        recorded, out = self._month(month, schedule), {}
        for txn, cid, amount in recorded.lines:
            if txn not in skip:
                out[cid] = out.get(cid, ZERO) + amount
        for cid in out:
            bills = recorded.scheduled.get(cid) or monthly.get(cid, ZERO)
            out[cid] -= max(bills - recorded.bills_paid.get(cid, ZERO), ZERO)
        return {cid: amount for cid, amount in out.items() if amount > ZERO}

    def _monthly_bills(self, month: str, schedule: ScheduleView) -> dict[int, Decimal]:
        """What the categories have scheduled both this month and next: bills that come every month."""
        now = self.b.scheduled_payments(month, schedule=schedule)
        after = self.b.scheduled_payments(month_of(parse_month(month)[1] + timedelta(days=1)), schedule=schedule)
        return {cid: min(amount, after[cid]) for cid, amount in now.items() if cid in after}

    @request_cached
    def counted_ids(self) -> frozenset[int]:
        return frozenset(row["transaction_id"] for row in self.db.all("SELECT transaction_id FROM budget_counted_purchases"))

    @staticmethod
    def _rounded(amount: Decimal) -> Decimal:
        from .service import round_limit
        return round_limit(amount) if amount >= 25 else ZERO  # a few pounds a month is not a limit

    @staticmethod
    def _round_up(amount: Decimal) -> Decimal:
        step = Decimal(500)
        return -(-amount // step) * step

    @staticmethod
    def _of_income(income: Decimal, percent: Decimal) -> Decimal:
        return (income * percent / 100).quantize(Decimal(1), ROUND_HALF_UP)

    @staticmethod
    def _value(mode: str, value: object) -> Decimal | None:
        if mode == USUAL:
            return None
        if mode not in (PERCENT, FIXED):
            raise ValidationError("Choose your usual, a share of your income, or a fixed amount.", "mode")
        amount = check_places(to_decimal(value, "value"), 2, "value")
        if amount <= ZERO:
            raise ValidationError("Enter more than zero.", "value")
        if mode == PERCENT and amount > 100:
            raise ValidationError("Choose up to 100% of your income.", "value")
        if amount > MOST:
            raise ValidationError(f"A budget of more than {MOST:,} is not realistic. Check the amount.", "value")
        return amount

    def _save_rule(self, month: str, mode: str, value: Decimal | None) -> None:
        stamp = now_iso()
        self.db.execute("DELETE FROM budget_rules WHERE month>?", (month,))  # the newest choice is the one that holds
        self.db.execute("DELETE FROM budget_rule_limits WHERE month>?", (month,))
        self.db.execute("INSERT INTO budget_rules(month,mode,value_e6,created_at,updated_at) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(month) DO UPDATE SET mode=excluded.mode,value_e6=excluded.value_e6,"
                        "updated_at=excluded.updated_at",
                        (month, mode, None if value is None else to_e6(value), stamp, stamp))

    def _accept(self, month: str, category_id: int, amount: Decimal, kept: Decimal | None) -> None:
        stamp = now_iso()
        self.db.execute("INSERT INTO budget_rule_limits(month,category_id,amount_e6,kept_e6,created_at,updated_at) "
                        "VALUES(?,?,?,?,?,?) ON CONFLICT(month,category_id) DO UPDATE SET amount_e6=excluded.amount_e6,"
                        "kept_e6=excluded.kept_e6,updated_at=excluded.updated_at",
                        (month, category_id, to_e6(amount), None if kept is None else to_e6(kept), stamp, stamp))

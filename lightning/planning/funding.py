"""Optional cash funding. Actual cash, spending room and reserves remain distinct."""
from __future__ import annotations

from datetime import timedelta
from hashlib import sha256
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal
import json

from lightning.accounts.domain import AccountType
from lightning.core.dates import month_of, now_iso, parse_date, parse_month, today
from lightning.core.errors import ValidationError
from lightning.core.money import ZERO, check_places, from_e6, to_decimal, to_e6
from lightning.database.portable_ids import portable_ids
from lightning.planning.bill_state import next_income_date
from lightning.planning.kept_apart import kept_apart_bills
from lightning.planning.salary_day import review_identity, salary_review


WHOLE = Decimal("1")
HALF = Decimal("0.5")
GAMEYA_BEFORE_PAYDAY = "Gam'eya instalments before next income"


class CashFundingService:
    def __init__(self, db, budgets, reporting, reserves, planning, categories, settings, schedules, position=None,
                 forecaster=None):
        self.db, self.budgets, self.reporting = db, budgets, reporting
        self.forecaster = forecaster  # gam'eya instalments before payday, the figure Safe to spend takes off
        self.position = position  # NF-7AU: investments counted as cash join the cash this pool starts from
        self.schedules = schedules
        self.reserves, self.planning, self.categories, self.settings = reserves, planning, categories, settings

    @property
    def enabled(self):
        return self.settings.get("cash_funding_enabled") == "1"

    def preview(self, on=None):
        day = on or today()
        month = month_of(day)
        stored = {r["category_id"]: from_e6(r["amount_e6"]) for r in
                  self.db.all("SELECT * FROM cash_funding WHERE month=?", (month,))}
        view = self.budgets.month_view(month, schedule=self.schedules.view())
        candidates = [line for section in view.sections for line in section.lines
                      if not line.covered and (line.direct is not None or line.from_loans or line.from_bills)]
        selected = {key: self.categories.get(key) for key in stored}
        for line in candidates:
            cat = self.categories.get(line.category_id)
            if any(cat.code.startswith(other.code + ".") or other.code.startswith(cat.code + ".") for other in selected.values()):
                continue
            selected[cat.id] = cat
        lines = {line.category_id: line for section in view.sections for line in section.lines}
        start, _ = parse_month(month)
        spent = self.budgets.plan_funded_spending(start, day)
        due, missing = [], set()
        # Bills protected are the bills due before the next payday, as the page lists them and Safe to spend takes
        # them off (r37 W8, r40): counting only those due by today put the rent two days later under To your plan.
        payday = next_income_date(self.planning, day)
        through = parse_date(payday) - timedelta(days=1) if payday else day  # not money: the day before payday
        bill_coverage = self.planning.bill_reserve_coverage(day, through)
        apart = kept_apart_bills(self.planning, self.reporting, day, through)
        owed_in_base = {}
        for payment in self.planning.all_payments(through, day):
            if not payment.outstanding or payment.item.is_income:
                continue
            account = self.reporting.accounts.get(payment.item.account_id) if payment.item.account_id else None
            rate = self.reporting.valuer.fx(account.currency if account else self.reporting.base_currency, day.isoformat())
            if rate is None:
                missing.add(account.currency)
            amount = (payment.still_owed * rate.rate).quantize(Decimal("0.000001")) if rate else ZERO
            key = (payment.item.id, payment.due_date)
            owed_in_base[key] = amount
            due.append((payment, max(amount - bill_coverage.get(key, ZERO) - apart.get(key, ZERO), ZERO)))
        rows, outside = [], self.budgets.one_off_ids()
        for cid, cat in selected.items():
            ids = {cid, *(child.id for child in self.categories.descendants(cid))}
            if cid not in outside:
                ids -= outside  # paid beside the plan, so neither their bills nor their spending use this one's cash
            actual = max(sum((spent.get(key, ZERO) for key in ids), ZERO), ZERO)
            remaining = max(stored.get(cid, ZERO) - actual, ZERO)
            line = lines.get(cid)
            target = max((line.remaining if line and line.remaining is not None else ZERO), ZERO)
            owed = sum((amount for p, amount in due if p.item.category_id in ids), ZERO)
            rows.append({"id": cid, "name": cat.name, "code": cat.code, "ids": sorted(ids), "actual": actual,
                         "remaining": remaining, "target": target, "due": owed,
                         "stored": stored.get(cid, ZERO)})
        reserves = self.reserves.list_active()
        assigned_reserves = sum((r["effective_allocated"] for r in reserves), ZERO)
        own_cash = self.reporting.owned_spendable_cash(day)
        if self.position is not None:
            own_cash += self.position.at(day, match_payments=False).counted_as_cash
        for account in self.reporting.accounts.list():
            if account.account_type not in {AccountType.BANK, AccountType.CASH, AccountType.BROKERAGE}:
                continue
            owned = (self.reporting.account_balance(account.id, day)
                     - self.reporting.money_from_others.cash_total_for_account(account.id, day))
            if owned and self.reporting.valuer.fx(account.currency, day.isoformat()) is None:
                missing.add(account.currency)
        covered = {cid for row in rows for cid in row["ids"]}
        # Gam'eya instalments due before payday are protected too, the same amount Safe to spend takes off; they
        # sit in no category, so no envelope covers them.
        gameya = (self.forecaster.forecast(day, match_payments=False).taken_off(GAMEYA_BEFORE_PAYDAY) if self.forecaster is not None
                  else ZERO)
        unfunded_due = (sum((max(row["due"] - row["remaining"], ZERO) for row in rows), ZERO)
                        + sum((amount for p, amount in due if p.item.category_id not in covered), ZERO) + gameya)
        funded = sum((row["remaining"] for row in rows), ZERO)
        ready = own_cash - assigned_reserves - funded - unfunded_due if not missing else None
        pool = max(ready or ZERO, ZERO)
        # Essentials with bills due come first; no expected salary enters this pool.
        rows.sort(key=lambda row: (-row["due"], row["code"]))
        to_plan = ZERO
        for row in rows:
            # Unfunded bills already protect part of this category outside envelopes.
            protected = max(row["due"] - row["remaining"], ZERO)
            add = min(max(row["target"] - row["remaining"], ZERO), pool + protected)
            # A typed amount in whole pounds (IV-12Q1), never 60420.110000: the box shows what is suggested.
            add = max((row["remaining"] + add).quantize(WHOLE, rounding=ROUND_DOWN) - row["remaining"], ZERO)
            row["suggested"] = row["remaining"] + add
            # The part of this addition that covers its protected bills is already in Bills protected
            # (BT-12AD): only the rest is new money to the plan.
            pool -= max(add - protected, ZERO)
            to_plan += max(add - protected, ZERO)
        reserve_rows = []
        monthly, fund_target = self._monthly_needs(reserves, month, day)
        for reserve in reserves:
            gap = max(reserve["target"] - reserve["allocated"], ZERO)
            if reserve["kind"] == "EMERGENCY":
                # Its target is six months of today's average, not the one stored when it was last typed: a fund set
                # up before the first month of spending kept its own amount as the target and was never topped up.
                gap = max(gap, (fund_target or ZERO) - reserve["effective_allocated"])
            # IV-12Q1 (owner, 2026-11-09): a reserve is topped up by what it needs this month (the emergency
            # top-up, a dated goal's monthly share), less what it was given this month, never with all free cash.
            need = monthly.get(reserve["id"], ZERO)
            # BT-7AV2: the need in whole pounds as the plan shows it (5,404, not 5,403); the cash on hand still caps it.
            add = ZERO if reserve.get("planned_item_id") else min(gap, need.quantize(WHOLE, rounding=ROUND_HALF_UP),
                                                                  pool).quantize(WHOLE, rounding=ROUND_DOWN)
            pool -= add
            reserve_rows.append({"id": reserve["id"], "name": reserve["name"], "kind": reserve["kind"], "allocated": reserve["allocated"],
                                 "effective": reserve["effective_allocated"], "gap": gap, "monthly": need,
                                 "suggested": add})
        ids = portable_ids(self.db, {"categories": [r["id"] for r in rows],
                                     "cash_reserves": [r["id"] for r in reserve_rows]})
        salary = salary_review(self.db, day)
        state = {"month": month, "cash": str(own_cash), "reserve": [(ids[("cash_reserves", r["id"])], str(r["allocated"]), str(r["effective"]), str(r["gap"])) for r in reserve_rows],
                 "rows": [(ids[("categories", r["id"])], str(r["stored"]), str(r["actual"]), str(r["due"]), str(r["target"])) for r in rows],
                 "unfunded_due": str(unfunded_due), "missing": sorted(set(missing))}
        if any(isinstance(value, str) for value in ids.values()):
            # SQLite ids and ties in local row order differ across devices.
            state["reserve"].sort(key=lambda entry: entry[0])
            state["rows"].sort(key=lambda entry: entry[0])
        if salary:
            state["salary_review"] = review_identity(salary)
        token = sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
        # The proposal in four disjoint lines that add up to Cash to share out (F12 r24, BT-12AD): the bills
        # kept, what goes to your plan beyond them, what goes to reserves and goals, and what stays unassigned.
        available = None if ready is None else ready + unfunded_due
        reserves_added = sum((row["suggested"] for row in reserve_rows), ZERO)
        proposal = {"bills": unfunded_due, "to_plan": to_plan, "reserves": reserves_added,
                    "assigned": unfunded_due + to_plan + reserves_added,   # IV-12Q1: what Confirm gives a job
                    "available_before": available,
                    "unassigned": None if available is None else available - unfunded_due - to_plan - reserves_added}
        # What Bills protected is made of, for the row that opens it: each bill in full, the gam'eya, less what envelopes,
        # goals and accounts kept for bills already cover.
        bills = [{"name": p.item.name, "date": p.due_date, "kind": p.item.kind.value, "amount": owed_in_base[(p.item.id, p.due_date)]}
                 for p, _ in due]
        covered_by_funds = sum((bill["amount"] for bill in bills), ZERO) + gameya - unfunded_due
        return {"month": month, "rows": rows, "reserves": reserve_rows, "cash": own_cash, "gameya": gameya,
                "bills": bills, "bills_funded": covered_by_funds,
                "funded": funded, "reserved": assigned_reserves, "unfunded_due": unfunded_due,
                "ready": ready, "left_after_preview": pool, "missing": sorted(set(missing)), "token": token,
                # Cash to share out (BT-12AD, owner 2026-11-10): owned cash after reserves and funded
                # spending, before the bills due outside those funds, which are one of its parts.
                "available": available,
                "proposal": proposal}

    @staticmethod
    def _typed(plan, amounts, reserve_additions):
        """The person's own amounts checked against the preview: category and reserve id to what each gets."""
        if set(amounts) - {str(row["id"]) for row in plan["rows"]} or \
                set(reserve_additions) - {str(row["id"]) for row in plan["reserves"]}:
            raise ValidationError("The list changed. Open the page again and check it.")
        targets, additions = {}, {}
        for row in plan["rows"]:
            amount = check_places(to_decimal(amounts.get(str(row["id"]), row["remaining"])), 6)
            if amount < ZERO:
                raise ValidationError("Enter zero or more.")
            targets[row["id"]] = amount
        for row in plan["reserves"]:
            amount = check_places(to_decimal(reserve_additions.get(str(row["id"]), "0")), 6)
            if amount < ZERO or amount > row["gap"]:
                raise ValidationError("That is more than the goal still needs.")
            additions[row["id"]] = amount
        return targets, additions

    def preview_with(self, amounts, reserve_additions):
        """The preview with the person's own amounts in place of the suggested ones, its four lines worked out again.
        Nothing is saved."""
        plan = self.preview()
        targets, additions = self._typed(plan, amounts, reserve_additions)
        if plan["available"] is None:
            return plan
        to_plan = ZERO
        for row in plan["rows"]:
            row["suggested"] = targets[row["id"]]
            protected, still = max(row["due"] - row["remaining"], ZERO), max(row["due"] - row["suggested"], ZERO)
            to_plan += row["suggested"] - row["remaining"] + still - protected
        for row in plan["reserves"]:
            row["suggested"] = additions[row["id"]]
        added = sum(additions.values(), ZERO)
        bills = plan["proposal"]["bills"]
        plan["proposal"] |= {"to_plan": to_plan, "reserves": added, "assigned": bills + to_plan + added,
                             "unassigned": plan["available"] - bills - to_plan - added}
        return plan

    def _monthly_needs(self, reserves, month, day):
        """What each reserve asks of this month: the Emergency fund top-up for the emergency fund, Saving for goals
        for a dated goal; an undated goal asks nothing. Both are already the month's ask fixed on the 1st less what
        was moved in since (BT-7AV1), so a confirmed assignment is not offered again. With them, the emergency fund's
        target (None without a fund or an average)."""
        from lightning.planning.forecast import emergency_fund
        from lightning.planning.schedule_view import reserve_goal_needs
        needs = {row["id"]: row["amount"] for row in reserve_goal_needs(self.reserves, month, day)}
        emergency = next((r for r in reserves if r["kind"] == "EMERGENCY"), None)
        if not emergency:
            return needs, None
        fund = emergency_fund(self.reserves, self.budgets, month, self.schedules.view())
        return needs | {emergency["id"]: fund.top_up}, fund.target

    def apply(self, fingerprint, amounts, reserve_additions):
        if not self.enabled:
            raise ValidationError("Turn on cash funding before assigning cash.")
        with self.db.transaction(undo_label="Fund the payday plan"):
            plan = self.preview()
            if fingerprint != plan["token"]:
                raise ValidationError("Your cash or plans changed. Check the new amounts, then try again.")
            if plan["ready"] is None:
                raise ValidationError("Add current exchange rates before assigning cash.")
            targets, additions = self._typed(plan, amounts, reserve_additions)
            total = sum(targets.values(), ZERO)
            protected = sum((max(row["due"] - targets[row["id"]], ZERO) for row in plan["rows"]), ZERO)
            protected += plan["unfunded_due"] - sum((max(r["due"] - r["remaining"], ZERO) for r in plan["rows"]), ZERO)
            after = plan["cash"] - plan["reserved"] - total - protected - sum(additions.values(), ZERO)
            if after < ZERO and after < plan["ready"]:
                raise ValidationError("That is more than the cash you have.")
            for row in plan["rows"]:
                self.db.execute("INSERT INTO cash_funding(month,category_id,amount_e6,updated_at) VALUES(?,?,?,?) "
                                "ON CONFLICT(month,category_id) DO UPDATE SET amount_e6=excluded.amount_e6,updated_at=excluded.updated_at",
                                (plan["month"], row["id"], to_e6(row["actual"] + targets[row["id"]]), now_iso()))
            for row in plan["reserves"]:
                if additions[row["id"]] and row["kind"] == "EMERGENCY":  # its target keeps up with what it holds
                    self.reserves.set_emergency_fund(row["effective"] + additions[row["id"]],
                                                     (row["effective"] + row["gap"]).quantize(WHOLE, rounding=ROUND_UP))
                elif additions[row["id"]]:
                    self.reserves.allocate(row["id"], row["allocated"] + additions[row["id"]])
            salary = salary_review(self.db, today())
            if salary:
                self.settings.set("review_item_" + review_identity(salary), json.dumps({"status": "reviewed"}, sort_keys=True))


def payday_relations(preview: dict, forecast, position) -> dict | None:
    """IT-7BB (r40 M1): how the payday step's two figures relate to the ones every other screen leads with, as two
    workings whose rows add up: Cash to share out from Free cash, and Left unassigned from Safe to spend
    today. Each row is a figure the person has seen elsewhere; a row that is zero is left out, and anything the
    named rows do not explain is one last row, so the line never claims a sum that does not hold."""
    from lightning.core.figures import label
    from lightning.core.working import Working, WorkingRow

    pr = preview["proposal"]
    available, unassigned = preview["available"], pr["unassigned"]
    if available is None or unassigned is None:
        return None
    funded = preview["funded"]
    reserves_gap = preview["reserved"] - (position.reserves or ZERO)  # reserves the proposal keeps beyond Free cash's
    bills_due = position.bills_due - position.bill_reserve_coverage - position.kept_apart_bills

    def working(key: str, total: Decimal, rows: list[tuple[str, Decimal]]) -> Working:
        # A row under half a pound would show as 0: it joins the last row instead.
        kept = [WorkingRow(name, amount) for name, amount in rows if abs(amount) >= HALF]
        rest = total - sum((row.amount for row in kept), ZERO)
        if abs(rest) >= HALF:
            kept.append(WorkingRow("Other differences", rest))
        return Working(key, total, tuple(kept))

    gameya = forecast.taken_off(GAMEYA_BEFORE_PAYDAY) - preview.get("gameya", ZERO)
    budget = forecast.taken_off(label("left_in_plan_after_bills"))
    saving = forecast.taken_off(*(label(k) for k in ("saving_for_goals", "emergency_top_up", "savings_target_rest")))
    return {
        # Free cash already took off the bills due; here they stay in, as part of Bills protected.
        "available": working("cash_available_to_assign", available, [
            (label("free_cash"), forecast.free_cash), (label("bills_due"), bills_due),
            (label("funded_spending_left"), -funded), (label("reserves"), -reserves_gap)]),
        # Safe to spend keeps back the same bills before payday; the proposal differs where it funds categories
        # one by one and tops up reserves with what they need this month.
        "unassigned": working("left_unassigned", unassigned, [
            (label("safe_to_spend"), forecast.safe_to_spend), (label("funded_spending_left"), -funded),
            (label("reserves"), -reserves_gap), (GAMEYA_BEFORE_PAYDAY, gameya),
            ("To your plan beyond Budget until payday", -(pr["to_plan"] - budget)),
            ("Emergency and goals beyond Safe to spend's saving", -(pr["reserves"] - saving))]),
    }

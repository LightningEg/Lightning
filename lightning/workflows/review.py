"""One review inbox: every decision Lightning is waiting on, in one ordered list.

The Overview's Needs you shows it. Each item names what needs a decision, gives one line of
detail, and links to the page that settles it, with the action's name. Visibility preferences
never post money or settle the underlying financial action.
Reconciliation diagnostics stay in the Integrity checks view; this lists actions a user can take.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from hashlib import sha256

from lightning.core.errors import ValidationError
from lightning.core.memo import request_cached

from lightning.accounts.domain import AccountType
from lightning.core.dates import fmt_date, month_of
from lightning.core.money import ZERO, fmt, from_e6
from lightning.planning.domain import PlanKind
from lightning.planning.salary_day import review_identity, salary_review
from lightning.workflows.market_prices import missing_prices


def _month_name(month: str) -> str:
    """yyyy-mm as "September 2026"."""
    return date.fromisoformat(month + "-01").strftime("%B %Y")


def _day_name(day: str, on: date) -> str:
    """yyyy-mm-dd as "25 Dec", with the year when it is not `on`'s (A06.1)."""
    value = date.fromisoformat(day)
    return f"{value.day} {value.strftime('%b')}" + ("" if value.year == on.year else f" {value.year}")


def _ordinal(day: int) -> str:
    return f"{day}{'th' if 11 <= day % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th')}"


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def cover_from(c, month: str, target: dict, room: dict[int, Decimal]) -> dict | None:
    to_id = target["category_id"]
    options = c.budgets.cover_options(month, to_id, target["over"], room, schedule=c.schedules.view())
    if not options:
        return None
    row = options[0]
    amount_text = fmt(row["amount"], 0 if row["amount"] == row["amount"].to_integral_value() else 2)
    return {**row, "amount_text": amount_text,
            "href": f"/budget/move?month={month}&to={to_id}&from={row['id']}&amount={row['amount']}&cover=1"}


def glance(name: str, verb: str, amount=None, when: str = "", n=None, sa: str = "") -> dict:
    """The item at a glance, for Home's To do (IV-11E, guideline C11.1: `Vodafone 350 · in 3 days  Pay ›`): what it is
    about, its figure, when or how many as a translatable phrase (``{n}`` and ``{sa}`` filled in), and one verb that
    says what happens. Not part of the item's identity: the label and detail already carry the same facts."""
    return {"name": name, "verb": verb, "amount": amount, "when": when, "n": n, "sa": sa}


# Needs you groups its items by what they are about (feedback ticket 84): one row per group on the Overview,
# and each group opens its own page. First match on the item's link wins; the order is the order shown.
UNUSUAL_SHOWN = 2  # NF-12AK5: at most this many large purchases at a time

GROUPS = (("checks", "Data checks", ("/checks",)),
          ("payments", "Bills and payments", ("/plan/items/", "/plan/bill-alerts/", "/gameya/", "/deposits/")),
          ("activity", "Activity to sort out", ("/rules", "/sms", "/accounts/", "/transactions", "/activity", "/reimbursements")),
          ("budget", "Budget and saving", ("/budget", "/financial-health")),
          ("cash", "Cash and goals", ("/plan", "/payday")),
          ("prices", "Prices and valuations", ("/investments/", "/settings")))
GROUP_LABELS = {key: label for key, label, _ in GROUPS}


def group_of(item: dict) -> str:
    return next((key for key, _, prefixes in GROUPS if item["href"].startswith(prefixes)), "other")


# NF-3AZ10: the same items by job and consequence, whatever page shows them: what puts money at risk, events that
# do not yet agree with the bank or the ledger, and cleanup that can wait. Reviewed and snoozed items are still open.
CONSEQUENCES = (("risk", "Late or due"), ("unreconciled", "To match"), ("cleanup", "Optional cleanup"))
CONSEQUENCE_LABELS = dict(CONSEQUENCES)
_UNRECONCILED = ("/sms", "/accounts/", "/transactions", "/activity", "/deposits/", "/reimbursements")


def consequence_of(item: dict) -> str:
    explicit = item.get("consequence")
    if explicit in CONSEQUENCE_LABELS:
        return explicit
    label = item.get("label", "")
    if item["href"].startswith(_UNRECONCILED) or "arrived early" in label or "paid early" in label:
        return "unreconciled" if not item["label"].startswith(("Bill due", "Loan payment due")) else "risk"
    return "risk" if item.get("priority", 2) <= 1 else "cleanup"


def by_consequence(items: list[dict]) -> list[dict]:
    """The inbox as three sections, each with its items in the inbox's order; an empty section is left out."""
    out = []
    for key, label in CONSEQUENCES:
        mine = [item for item in items if item.get("consequence") == key]
        if mine:
            out.append({"key": key, "label": label, "items": mine, "count": len(mine)})
    return out


# Each page shows its own items under its Lead (guideline A09); the Overview shows them all. First match wins.
PAGES = (("budget", ("/budget",)), ("health", ("/financial-health",)), ("cash", ("/plan",)),
         ("investments", ("/investments/", "/deposits/")), ("accounts", ("/accounts/", "/sms", "/transactions")))


def page_of(item: dict) -> str:
    return next((key for key, prefixes in PAGES if item["href"].startswith(prefixes)), "overview")


def grouped(items: list[dict]) -> list[dict]:
    """The inbox as groups, most urgent first: key, label, its items, and where the row leads. A group of one
    leads straight to its item, so a single decision is still one click away."""
    groups: dict[str, dict] = {}
    for item in items:
        key = group_of(item)
        group = groups.setdefault(key, {"key": key, "label": GROUP_LABELS.get(key, "Other"), "items": []})
        group["items"].append(item)
    out = []
    for group in groups.values():
        first = group["items"][0]
        group["priority"] = min(item["priority"] for item in group["items"])
        # IV-3AM O2: Strong rose means Needs you as a problem (A03); a group with no money at risk is a to-do
        group["risk"] = any(consequence_of(item) == "risk" for item in group["items"])
        if len(group["items"]) == 1:  # shown as itself: its own words, detail and action
            group.update(label=first["label"], detail=first["detail"], href=first["href"],
                         popup=bool(first.get("popup")), action=first.get("action") or "Review", count=1,
                         late_days=first.get("late_days", 0))
        else:
            names = ", ".join(i["label"] for i in group["items"][:2])
            more = f" and {len(group['items']) - 2} more" if len(group["items"]) > 2 else ""
            group.update(detail=names + more, href=f"/needs-you/{group['key']}", popup=False, action="See them",
                         count=len(group["items"]))
        out.append(group)
    order = [key for key, _, _ in GROUPS] + ["other"]
    return sorted(out, key=lambda g: (g["priority"], order.index(g["key"])))


class _Same:
    """A container as a request-memo key: one profile's container is one key (Container itself is not hashable)."""
    __slots__ = ("c",)

    def __init__(self, c):
        self.c = c

    def __hash__(self) -> int:
        return id(self.c)

    def __eq__(self, other) -> bool:
        return isinstance(other, _Same) and other.c is self.c


@request_cached(deep=True)
def _inbox(key: _Same, on: date, include_handled: bool) -> tuple[list[dict], dict, object]:
    """One page asks for the inbox up to three times (Home's To do, Money's two counts): build it once per request."""
    inbox = ReviewInbox(key.c)
    items = inbox._items(on, include_handled=include_handled)
    return items, inbox.handled, getattr(inbox, "forecast", None)


class ReviewInbox:
    def __init__(self, container):
        self.c = container
        self.handled = {"reviewed": 0, "snoozed": 0}

    def items(self, on: date, *, include_handled: bool = False) -> list[dict]:
        """Everything waiting on the user on `on`, most urgent first (priority 0, then 1, then 2)."""
        items, self.handled, forecast = _inbox(_Same(self.c), on, include_handled)
        if forecast is not None:
            self.forecast = forecast
        return items

    def _items(self, on: date, *, include_handled: bool = False) -> list[dict]:
        c = self.c
        items = [{"label": "Missing valuation", "detail": item, "priority": 0,
                  # a missing exchange rate is typed in Settings; a missing price on the prices page
                  "href": "/settings?section=currencies&tab=rates" if " rate within " in item else "/investments/prices"}
                 for item in c.reporting.net_worth(on).unvalued]
        # NF-2AJ: a data check that does not add up says so here, one tap from Home (INCOMPLETE is already the
        # Missing valuation rows above). The checks are request-cached, so /checks on the same request reuses them.
        integrity = getattr(c, "integrity", None)
        if integrity is not None:
            items.extend({"label": "A data check does not add up", "detail": check.name, "priority": 0,
                          "href": "/checks", "action": "Review", "consequence": "risk",
                          "glance": glance("Data checks", "Review", None, "does not add up")}
                         for check in integrity.checks(on) if check.status == "ISSUE")
        items.extend(self._statements())
        items.extend(self._sms(on))
        items.extend(self._sms_balances())
        items.extend(self._uncategorized())
        items.extend(self._smart_suggestions(on))
        from lightning.workflows.bill_alerts import bill_alerts
        intelligence = bill_alerts(c, on)
        items.extend(intelligence)
        salary = salary_review(c.db, on)
        if salary:
            items.append(salary)
        for reserve in c.reserves.list_active():
            if (reserve["spent"] > ZERO and reserve["remaining"] > ZERO
                    and (reserve["kind"] == "EMERGENCY" or reserve["recurrence"] != "NONE")):
                items.append({"label": "Refill a reserve",
                              "detail": f"{reserve['name']} · {fmt(reserve['remaining'], 0)} {c.base_currency} to refill.",
                              "href": "/plan/reserves", "action": "Refill", "priority": 2,
                              "glance": glance(reserve["name"], "Refill", reserve["remaining"], "to refill"),
                              "source_version": {"reserve": reserve["id"],
                                                 "payments": [(row["id"], row["amount_e6"]) for row in
                                                              c.reserves.links_for_reserve(reserve["id"])]}})
            if reserve.get("due_date") and reserve["due_date"] < fmt_date(on) and reserve["effective_allocated"] > ZERO:
                items.append({"label": f"{reserve['name']} is past its date",
                              "detail": f"Due {reserve['due_date']} · {fmt(reserve['effective_allocated'], 0)} {c.base_currency} still set aside.",
                              "href": "/plan/reserves", "priority": 2,
                              "glance": glance(reserve["name"], "Open", reserve["effective_allocated"], "past its date")})
        # Payments that are due and unpaid on this day, whatever period a page shows.
        for payment in c.planning.what_you_owe(on).bills_due_items:
            kind = "Loan payment due" if payment.item.kind.value == "LOAN" else "Bill due"
            items.append({"label": f"{kind}: {payment.item.name}",
                          "detail": f"Due {payment.due_date} · {fmt(payment.amount, 0)} {c.base_currency} · not paid yet.",
                          "href": f"/plan/items/{payment.item.id}/pay?due={payment.due_date}&back=%2F",
                          "popup": True, "action": "Mark paid", "priority": 1,
                          "show": {"name": payment.item.name, "kind": payment.item.kind.value,
                                   "due": payment.due_date, "amount": payment.amount},
                          "late_days": payment.days_late(on)})
        for payment in c.planning.all_payments(on, on, (PlanKind.INCOME,)):
            if not payment.outstanding or payment.days_late(on) < 2:
                continue
            item = payment.item
            currency = c.accounts.get(item.account_id).currency if item.account_id else c.base_currency
            items.append({"label": f"{item.name} has not arrived",
                          "detail": f"Expected {payment.due_date} · {fmt(payment.amount)} {currency}. "
                                    "Record it when it arrives.",
                          "href": f"/plan/items/{item.id}/pay?due={payment.due_date}&back=%2F",
                          "popup": True, "action": "Record", "priority": 1,
                          "late_days": payment.days_late(on)})
        # Money that moved before the payment was due (salary 12 days early): the forecast no longer counts it
        # twice, and one press links it (7K).
        for early in c.planning.early_payments(on):
            item, payment, txn = early["item"], early["payment"], early["transaction"]
            currency = c.accounts.get(item.account_id).currency if item.account_id else c.base_currency
            items.append({"label": f"{item.name} arrived early" if item.is_income else f"{item.name} was paid early",
                          "detail": f"{fmt(txn['amount'], 0)} {currency} on {txn['date']}, for the payment due {payment.due_date}. "
                                    "Link it so the plan does not count it again.",
                          "href": f"/plan/items/{item.id}/pay?due={payment.due_date}&back=%2F", "popup": True,
                          "action": "Link", "priority": 1,
                          "glance": glance(item.name, "Link", txn["amount"], "arrived early" if item.is_income else "paid early"),
                          "post": {"href": f"/plan/items/{item.id}/pay", "label": "Link this payment",
                                   "fields": {"outcome": "link", "due": payment.due_date,
                                              "transaction_id": str(txn["id"])}}})
        items.extend(c.gameya.attention(on))  # an instalment or payout past its date and not recorded
        items.extend(c.deposits.attention(on))  # a certificate matured or just unlocked (IV-12J4)
        for changed in c.db.all(
                "SELECT i.id,i.name,i.amount_e6,i.account_id,p.amount_e6 AS paid_e6,p.due_date "
                "FROM planned_items i JOIN planned_payments p ON p.planned_item_id=i.id "
                "WHERE i.active=1 AND i.kind IN ('BILL','SUBSCRIPTION') AND p.status='PAID' "
                "AND p.amount_e6<>i.amount_e6 AND p.amount_e6>0 AND p.created_at>i.updated_at "
                "AND p.due_date BETWEEN date(?,'-45 days') AND ? AND p.due_date=(SELECT MAX(q.due_date) "
                "FROM planned_payments q WHERE q.planned_item_id=i.id AND q.status='PAID' AND q.due_date<=?)",
                (on.isoformat(), on.isoformat(), on.isoformat())):
            if any(alert["plan_id"] == changed["id"] for alert in intelligence):
                continue
            currency = c.accounts.get(changed["account_id"]).currency if changed["account_id"] else c.base_currency
            items.append({"label": f"{changed['name']} was paid at a different amount",
                          "detail": f"Latest payment {fmt(from_e6(changed['paid_e6']), 0)} {currency}; "
                                    f"planned {fmt(from_e6(changed['amount_e6']), 0)}. Review future payments.",
                          "href": f"/plan/items/{changed['id']}/edit", "priority": 2,
                          "glance": glance(changed["name"], "Update", from_e6(changed["paid_e6"]), "new amount")})
        if getattr(c, "deposit_receipts", None) is not None:
            # One item per certificate, not per month: the bank's fixed payout rarely equals the day-count figure.
            for account in c.accounts.list(active_only=True):
                if account.account_type != AccountType.DEPOSIT:
                    continue
                by_certificate: dict[int, list[dict]] = {}
                for occurrence in c.deposit_receipts.match_plan(account.id, on):
                    if c.deposit_receipts.needs_match(occurrence):
                        by_certificate.setdefault(occurrence["certificate_id"], []).append(occurrence)
                for certificate_id, issues in by_certificate.items():
                    name = c.deposits.certificate(certificate_id).terms.name
                    suggested = sum(1 for issue in issues if issue["suggested"])
                    item = {"label": f"{name}: {len(issues)} interest payments to match" if len(issues) != 1
                                     else f"{name}: 1 interest payment to match",
                            "detail": f"{fmt(sum(i['remaining'] for i in issues), 0)} {account.currency} still unmatched"
                                      + (f"; {suggested} have a suggested bank receipt." if suggested else "."),
                            "href": f"/deposits/{account.id}#interest-receipts", "priority": 1, "action": "Review",
                            # IV-11S (r51 P5): the job in plain words; "arrived" only when a bank receipt is found.
                            "glance": glance(name, "Confirm" if suggested else "Check",
                                             sum(i["remaining"] for i in issues),
                                             # r58 F6: the sum says how much; the count made the row three lines.
                                             "interest arrived" if suggested else "interest to check", len(issues))}
                    if suggested:
                        item["post"] = {"href": f"/deposits/{account.id}/certificates/{certificate_id}/interest/match-all",
                                        "label": "Confirm the ones found"}
                    items.append(item)
        if getattr(c, "reimbursements", None) is not None:
            claims = c.reimbursements.list_claims()
            pairs = c.reimbursements.suggested_pairs(on, claims=claims)
            if pairs:
                tracked = [p for p in pairs if p["claim_id"] is not None]
                count = len(tracked or pairs)
                items.append({"label": "Reimbursement receipts to pair",
                              "review_only": not tracked,
                              "source_version": [(p["expense_id"], p["receipt_id"], p["claim_id"], str(p["amount"]))
                                                 for p in tracked or pairs],
                              "detail": f"{count} possible pairs in the original expense category. Review before linking.",
                              "href": "/reimbursements#suggested-pairs", "priority": 2, "action": "Review",
                              "glance": glance("Reimbursement receipts", "Pair", None,
                                               "1 to pair" if count == 1 else "{n} to pair", count)})
            for claim in claims:
                if claim["issues"] or (claim["outstanding"] and claim["due_date"] and claim["due_date"] <= on.isoformat()):
                    expense = dict(claim["expense"] or {})
                    subject = claim.get("payer_name") or expense.get("counterparty") or expense.get("ref") or "Reimbursement"
                    items.append({"label": "Reimbursement needs review",
                                  "source_version": (claim["due_date"], claim["issues"], str(claim["outstanding"])),
                                  "detail": f"{subject} · {fmt(claim['outstanding'], 0)} {c.base_currency} outstanding.",
                                  "href": f"/reimbursements#claim-{claim['id']}", "priority": 1,
                                  "glance": glance(subject, "Check", claim["outstanding"], "outstanding")})
        forecast = self.forecast = c.forecaster.forecast(on)  # the Overview's Safe to spend card reads it too
        # A dated daily forecast takes precedence over its monthly summary: the summary can hide which
        # day or account runs short, and would duplicate a more useful warning.
        dated = getattr(forecast, "dated", None)  # older forecast doubles may not expose this yet
        first_shortfall = getattr(dated, "first_shortfall", None)
        account_shortfalls = getattr(dated, "account_shortfalls", ()) or ()
        if first_shortfall is not None:
            items.append({"label": "Cash may run short",
                          "detail": f"Scheduled payments may leave cash short by {fmt(abs(first_shortfall.balance), 0)} "
                                    f"{first_shortfall.currency} on {first_shortfall.date}.",
                          "href": "/plan#plan-dated-cash", "priority": 1,
                          "glance": glance("Cash", "See", abs(first_shortfall.balance), "short on {sa}", sa=first_shortfall.date)})
        elif account_shortfalls:
            earliest = min(account_shortfalls, key=lambda item: item.date)
            items.append({"label": f"{earliest.account_name} may run short",
                          "detail": f"Scheduled payments may leave this account short by {fmt(abs(earliest.balance), 0)} "
                                    f"{earliest.currency} on {earliest.date}.",
                          "href": "/plan#plan-dated-cash", "priority": 1,
                          "glance": glance(earliest.account_name, "See", abs(earliest.balance), "short on {sa}", sa=earliest.date)})
        else:
            # Keep the existing monthly warning for deficits caused by the variable-budget forecast.
            lowest = forecast.lowest
            if lowest is not None and lowest.closing < ZERO:
                items.append({"label": "Cash may run short",
                              "detail": f"The cash forecast ends {lowest.month} at {fmt(lowest.closing, 0)} {c.base_currency}.",
                              "href": "/plan", "priority": 1,
                              "glance": glance("Cash", "See", -lowest.closing, "short in {sa}", sa=lowest.month)})
        # Honest numbers: a holding priced more than two months ago is shown at an old value.
        # Month-end prices the price files lack (a fund they do not cover, a stock listed later): typed by hand.
        missing = missing_prices(c)
        if missing:
            by_name: dict[str, list[str]] = {}
            for name, day in missing:
                by_name.setdefault(name, []).append(date.fromisoformat(day).strftime("%B %Y"))
            named = "; ".join(f"{name}, {', '.join(months[:3])}{' and more' if len(months) > 3 else ''}"
                              for name, months in list(by_name.items())[:2])
            more = f"; and {len(by_name) - 2} more" if len(by_name) > 2 else ""
            items.append({"label": _plural(len(missing), "price missing", "prices missing"),
                          "detail": f"{named}{more}.", "href": "/investments/prices#missing",
                          "action": "Get prices", "priority": 2,
                          "glance": glance("Prices", "Get prices", None, "1 missing" if len(missing) == 1 else "{n} missing", len(missing))})
        stale = c.reporting.stale_prices(on)
        if stale:
            named = ", ".join(f"{row['name']} ({row['price_date']})" for row in stale[:2])
            more = f" and {len(stale) - 2} more" if len(stale) > 2 else ""
            items.append({"label": "Prices are out of date",
                          "detail": f"Last priced: {named}{more}. Values use these old prices.",
                          "href": "/investments/prices", "action": "Update prices", "priority": 2,
                          "glance": glance("Prices", "Update", None, "1 out of date" if len(stale) == 1 else "{n} out of date", len(stale))})
        # The month's plan against the savings target and dated goals (one check: HealthService.plan_check).
        check = c.health.plan_check(month_of(on))
        if check.planned is not None and check.over_by and check.planned_savings_rate is not None:
            if check.short_for == "goals":
                items.append({"label": "This month's plan is short for your goals" if check.goals else
                                       "This month's plan is short for your emergency fund",
                              "detail": f"It leaves {fmt(check.plan_saves, 0)} {c.base_currency}; {check.needs_label} "
                                        f"{fmt(check.needs, 0)}. Plan {fmt(check.over_by, 0)} less.",
                              "href": f"/budget?month={check.month}", "priority": 2,
                              "glance": glance("This month's plan", "Plan less", check.over_by,
                                               "short for your goals" if check.goals else "short for your emergency fund")})
            else:
                items.append({"label": "This month's plan is below your savings target",
                              "detail": f"It saves {fmt(check.planned_savings_rate, 0)}% of income; your target is "
                                        f"{fmt(check.target_percent, 0)}%. Plan {fmt(check.over_by, 0)} {c.base_currency} less.",
                              "href": f"/budget?month={check.month}", "priority": 2,
                              "glance": glance("This month's plan", "Plan less", check.over_by, "below your savings target")})
        items.extend(self._smarter_plan(on, forecast.free_cash))
        items.extend(self._health_alerts(on, items))
        visible = []
        self.handled = {"reviewed": 0, "snoozed": 0}
        # NF-12AL3: what changed in the plan is one row here, the count, leading to the card on Budget (one home).
        changes = self.changes(on, include_handled=True)
        items.extend(item for item in changes if item.get("overspend_id"))
        open_changes = [item for item in changes if not item.get("overspend_id") and item["review_state"] == "active"]
        if open_changes:
            items.append({"label": _plural(len(open_changes), "change to look at in Budget", "changes to look at in Budget"),
                          "detail": open_changes[0]["label"],
                          "href": f"/budget?month={month_of(on)}#changes", "action": "Look at them", "priority": 2,
                          "glance": glance("Budget", "Look", None, "1 change" if len(open_changes) == 1
                                           else "{n} changes", len(open_changes))})
        for item in sorted(items, key=lambda item: item["priority"]):
            # Visible facts define the situation, not days-late badges or the current date.
            # A changed amount, due date, count or recommendation gets a fresh reminder.
            if "review_id" not in item:  # Budget changes already carry their saved decision.
                self._stamp(item, on)
            if item["review_state"] in self.handled:
                self.handled[item["review_state"]] += 1   # still open: never counted as resolved
            if include_handled or item["review_state"] == "active":
                if item.get("overspend_id"):
                    item = dict(item, href=f"/budget?month={month_of(on)}#overspend-{item['overspend_id']}",
                                popup=False, action="See it")
                visible.append(item)
        return visible

    def _smart_suggestions(self, on: date) -> list[dict]:
        """Existing suggestion engines, routed through the same durable review decisions."""
        from lightning.workflows.weekly import WeeklyReview
        items = []
        for offer in self.c.planning.suggestions(on):
            currency = offer.get("currency") or self.c.base_currency
            verb = "Track income" if offer.get("kind") == "INCOME" else "Make it a bill"
            items.append({"label": "Looks recurring",
                          "detail": f"{offer['name']} · {fmt(offer['amount'], 0)} {currency} · {offer['months']} months · last {offer['last_date']}.",
                          "href": "/plan/recurring#" + offer.get("anchor", "recurring-suggest"),
                          "action": "Track", "priority": 2,
                          "glance": glance(offer["name"], verb, offer["amount"], "every month"),
                          "source_version": str(offer["counterparty_id"])})
        for offer in WeeklyReview(self.c).rule_offers():
            items.append({"label": "Make a rule",
                          "detail": f"{offer['name']} · {offer['count']} corrections · {offer['category']}.",
                          "href": offer["href"], "action": "Make a rule", "popup": True,
                          "glance": glance(offer["name"], "Make a rule", None,
                                           "1 correction" if offer["count"] == 1 else "{n} corrections", offer["count"]),
                          "priority": 2, "source_version": offer["id"]})
        return items

    def _health_alerts(self, on: date, existing: list[dict]) -> list[dict]:
        """Reuse Health's alert bands, keeping its existing saving reminders as the single action."""
        from lightning.planning.health import LIMIT_LABELS
        items = []
        for figure in self.c.health.figures(on):
            if figure.band != "alert":
                continue
            if figure.key == "planned_savings_rate" and any(
                    item["label"].startswith("This month's plan is ") for item in existing):
                continue
            if figure.key == "savings_rate" and any(
                    item["label"].endswith(" saved less than your target") for item in existing):
                continue
            if figure.key == "emergency_fund":
                items.append({"label": "Emergency fund needs you",
                              "detail": f"{fmt(figure.value, 1)} months of cover. Review your emergency reserve.",
                              "href": "/financial-health", "action": "Review", "priority": 2,
                              "glance": glance("Emergency fund", "Top up", self.c.health.emergency_fund(on).top_up or None,
                                               "this month")})
                continue
            label = "Planned savings rate" if figure.key == "planned_savings_rate" else LIMIT_LABELS[figure.key]
            if figure.gap:
                detail = figure.gap + "."
            else:
                side = "below" if figure.direction == "minimum" else "above"
                detail = f"{fmt(figure.value, 1)}% · Needs you {side} {fmt(figure.alert, 1)}%."
            if figure.key in {"savings_rate", "planned_savings_rate"}:
                detail += f" {figure.period}."
            items.append({"label": f"{label} needs you", "detail": detail,
                          "href": f"/financial-health#health-{figure.key}", "action": "Review", "priority": 2,
                          "source_version": {"good": str(figure.limit), "alert": str(figure.alert)}})
        return items

    def _state(self, identity: str) -> dict:
        try:
            value = json.loads(self.c.settings.get("review_item_" + identity) or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, ValueError):
            return {}

    def decide(self, identity: str, action: str, on: date, until: str = "") -> None:
        """Change only this reminder's visibility. Its financial action remains outstanding."""
        if action not in ("reviewed", "snoozed", "restore"):
            raise ValidationError("Choose Mark as reviewed, Snooze or Restore.")
        if identity not in {item["review_id"] for item in [*self.items(on, include_handled=True),
                                                           *self.changes(on, include_handled=True)]}:
            raise ValidationError("This item changed or no longer needs you. Review the current list.")
        state = {"status": action}
        if action == "snoozed":
            try:
                wake = date.fromisoformat(until)
                if wake.isoformat() != until or wake <= on:
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValidationError("Choose a snooze date after today.") from None
            state["until"] = until
        # One setting per situation avoids overwriting decisions on unrelated items.
        with self.c.db.transaction(undo_label="Needs you preference"):
            self.c.settings.set("review_item_" + identity, json.dumps(state, sort_keys=True))

    def decide_all(self, identities: list[str], action: str, on: date, until: str = "") -> None:
        """One row on the phone can stand for several reminders with one fix (three accounts waiting for one exchange
        rate): the same decision for each, saved together or not at all."""
        with self.c.db.transaction(undo_label="Needs you preference"):
            for identity in identities:
                self.decide(identity, action, on, until)

    def _smarter_plan(self, on: date, free_cash) -> list[dict]:
        """Where the plan's parts disagree: a goal it cannot reach in time, income above the average, a month
        that saved less than the target, a category over its plan two months running (owner decision 2026-10-05)."""
        c, month, cur = self.c, month_of(on), self.c.base_currency
        found = []
        for goal in c.health.goal_reach(month):
            # Nothing moves into a goal by itself: the pace holds only if he sets that much aside each month.
            pace = (f"Setting aside {fmt(goal['can'], 0)} a month, it is ready in {_month_name(goal['reached'])}."
                    if goal["reached"] else "Your plan leaves nothing for it.")
            # Free cash that already covers the goal is the quickest way: set it aside now (Reserves).
            way = (f"Set aside {fmt(goal['missing'], 0)} of your {fmt(free_cash, 0)} free cash now, or give it a later date."
                   if free_cash >= goal["missing"] else "Give it a later date, or plan less.")
            found.append({"label": f"{goal['name']} will not be ready by its date",
                          "detail": f"Due {goal['due_date']} · it needs {fmt(goal['need'], 0)} {cur} a month and your plan "
                                    f"leaves {fmt(goal['can'], 0)} for it. {pace} {way}",
                          "href": "/plan/reserves", "action": "See reserves", "priority": 2,
                          "glance": glance(goal["name"], "Set aside", goal["need"], "a month")})
        short = c.health.short_month(on)
        if short:
            found.append({"label": f"{_month_name(short['month'])} saved less than your target",
                          "detail": f"It saved {fmt(short['rate'], 0)}% of money in; your target is {fmt(short['limit'], 0)}%, "
                                    f"{fmt(short['short'], 0)} {cur} more.",
                          "href": "/financial-health", "action": "See financial health", "priority": 2,
                          "glance": glance(_month_name(short["month"]), "See", short["short"], "short of your target")})
        return found

    def _overspends(self, on: date, addressed: set[int]) -> list[dict]:
        """One suggestion on Budget for each overspent limit. A parent roll-up is the same spending."""
        c, month = self.c, month_of(on)
        schedule = c.schedules.view()
        if not c.budgets.has_plan(month, schedule=schedule):
            return []
        view = c.budgets.month_view(month, schedule=schedule)
        over = [line for section in view.sections for line in section.lines if line.over]
        if not over:
            return []
        room = c.forecaster.everyday(month, on).room
        overspent_ids = {line.category_id for line in over}
        rows = []
        for line in sorted(over, key=lambda line: line.remaining):
            cid = line.category_id
            if cid in addressed or (c.budgets.tree_ids(cid) - {cid}) & overspent_ids:
                continue
            gap = -line.remaining
            move = cover_from(c, month, {"category_id": cid, "over": gap}, room)
            places = 0 if all(v == v.to_integral_value() for v in (line.planned_actual, line.available)) else 2
            rows.append({"overspend_id": cid, "label": f"{line.name} is {fmt(gap, places)} over its plan",
                         "detail": f"{fmt(line.planned_actual, places)} spent of {fmt(line.available, places)}",
                         "href": move["href"] if move else f"/budget/category/{cid}/sheet?month={month}",
                         "popup": True, "action": f"Move {move['amount_text']} from {move['name']}" if move else "See it",
                         # NF-12AR4 (r43): the named suggestion confirms in one tap, this month only (the same check
                         # as the cover sheet's choice); Other source opens the sheet with every option. Kept out of
                         # "post", which is part of the row's identity, so a dismissed row stays dismissed.
                         **({"confirm": {"href": "/budget/move", "label": f"Move {move['amount_text']} from {move['name']}",
                                      "fields": {"month": month, "to": cid, "cover_choice": f"{move['id']}/{move['amount']}"}},
                             "other": {"href": move["href"], "label": "Other source"}} if move else {}),
                         "source_version": f"{month}:{cid}:{gap}", "priority": 2,
                         "glance": glance(line.name, "See it", gap, "over plan")})
        return rows

    def _budget_changes(self, on: date) -> list[dict]:
        """NF-12AL3 (owner, 2026-11-13): what changed in this month's plan, gathered for the one card that leads Budget:
        an income change (NF-12AL1), a plan below its bills, a category over plan two months running, one running out
        (NF-12AL2), a purchase that dominates its category's estimate (NF-12AK5) and Fill rows that would change
        (NF-12AI). Each row is decided like any Needs you row, so a dismissal holds until its evidence changes."""
        c, month, cur = self.c, month_of(on), self.c.base_currency
        found = []
        offer = c.health.income_change_offer(month)
        if offer and offer["kind"] == "drop":  # NF-12AL1: scheduled pay falls from a date
            found.append({"label": f"Your income falls to {fmt(offer['recurring'], 0)} from {_day_name(offer['from'], on)}",
                          "detail": f"{fmt(offer['drop'], 0)} a month less than your average of "
                                    f"{fmt(offer['average'], 0)}. Plan on it from then, or keep the average.",
                          "href": f"/budget/raise?month={month}", "popup": True, "action": "Choose", "priority": 2,
                          "glance": glance("Your income", "Choose", offer["drop"], "less a month")})
        elif offer:
            found.append({"label": "Your income went up",
                          "detail": f"Recurring expects {fmt(offer['recurring'], 0)} {cur} a month, {fmt(offer['raise'], 0)} "
                                    f"more than your average of {fmt(offer['average'], 0)}. Plan with it, or save the difference.",
                          "href": f"/budget/raise?month={month}", "popup": True, "action": "Choose", "priority": 2,
                          "glance": glance("Your income", "Choose", offer["raise"], "more a month")})
        # A category's own plan below what is already scheduled in it: the bill will overrun the plan.
        below = set()
        for row in c.budgets.below_scheduled(month, schedule=c.schedules.view()):
            below.add(row["category_id"])
            found.append({"label": f"{row['name']} is planned below its bills",
                          "detail": f"Planned {fmt(row['planned'], 0)} {c.base_currency}; bills and loan payments "
                                    f"scheduled this month come to {fmt(row['scheduled'], 0)}.",
                          "href": f"/budget?month={month}&open_group=all#limit-{row['category_id']}",
                          "action": "Change the plan", "priority": 2,  # where its limit is typed (IV-3AL2)
                          "glance": glance(row["name"], "Adjust", row["scheduled"] - row["planned"], "below its bills")})
        addressed = set(below)
        for row in (row for row in c.budgets.over_twice(month, schedule=c.schedules.view()) if row["category_id"] not in below):
            addressed.add(row["category_id"])
            first, second = (_month_name(key).split()[0] for key in row["months"])
            detail = f"Over its plan in {first} and {second}, by up to {fmt(row['amount'], 0)} {cur}."
            if row["from_id"]:
                found.append({"label": f"{row['name']} over plan two months running",
                              "detail": f"{detail} Move {fmt(row['amount'], 0)} from {row['from_name']}, "
                                        "which had that left both months.",
                              "href": f"/budget/move?month={month}&to={row['category_id']}&from={row['from_id']}"
                                      f"&amount={row['amount']}", "popup": True, "action": "Move it", "priority": 2,
                              "glance": glance(row["name"], "Move it", row["amount"], "over plan 2 months")})
            else:
                found.append({"label": f"{row['name']} over plan two months running",
                              "detail": f"{detail} Raise its plan, or plan less elsewhere.",
                              "href": f"/budget?month={month}&open_group=all#limit-{row['category_id']}",
                              "action": "Change the plan", "priority": 2,
                              "glance": glance(row["name"], "Adjust", row["amount"], "over plan 2 months")})
        found.extend(self._overspends(on, addressed))
        for row in c.budgets.running_out(month, on, schedule=c.schedules.view()):  # NF-12S
            raise_href = f"/budget?month={month}&open_group=all#limit-{row['category_id']}"
            # NF-12AL2: "may" when the category has too little history for a curve of its own.
            label = "may" if row["may"] else "will"
            passes = (f"At this pace it passes the {fmt(row['limit'], 0)} {cur} left after bills before the month ends."
                      if row["bills"] else
                      f"At this pace it passes its {fmt(row['limit'], 0)} {cur} limit before the month ends.")
            history = " It has too little history to read your usual pace." if row["may"] else ""
            item = {"label": f"{row['name']} {label} run out around the {_ordinal(row['day'])}",
                    "detail": f"{passes} It needs about {fmt(row['amount'], 0)} {cur} more.{history}",
                    "priority": 2, "source_version": f"running-out:{month}:{row['category_id']}"}
            if row["can_move"]:
                item.update(href=f"/budget/move?month={month}&to={row['category_id']}&from={row['from_id']}"
                                 f"&amount={row['amount']}", popup=True, action="Move room",
                            alt={"label": "Raise", "href": raise_href})
            else:
                item.update(href=raise_href, action="Raise")
            item["glance"] = glance(row["name"], item["action"], row["amount"],
                                   "may run out around day {n}" if row["may"] else "runs out around day {n}", n=row["day"])
            found.append(item)
        for row in c.budgets.large_purchases(month, on)[:UNUSUAL_SHOWN]:  # NF-12AR1: It was a one-off
            found.append({"label": f"A {fmt(row['amount'], 0)} purchase in {row['category']}"
                                   + (f" at {row['name']}" if row["name"] else ""),
                          "detail": "Was it a one-off? Pay it from a reserve, or keep it outside this month’s plan "
                                    "and your averages.",
                          "href": f"/budget/one-off?transaction_id={row['transaction_id']}&month={month}",
                          "popup": True, "action": "It was a one-off", "priority": 2,
                          "source_version": f"one-off:{row['transaction_id']}",
                          "glance": glance(row["category"], "It was a one-off", row["amount"], "this month")})
        for row in c.budgets.unusual_purchases(month)[:UNUSUAL_SHOWN]:  # NF-12AK5
            found.append({"label": f"{row['category']}'s average includes a {fmt(row['amount'], 0)} purchase on "
                                   f"{_day_name(row['date'], on)}",
                          "detail": f"It is {fmt(row['amount'], 0)} of the {fmt(row['window_total'], 0)} spent there in "
                                    "the last three months. Leave it out of estimates, or keep it.",
                          "href": f"/transactions/{row['transaction_id']}", "action": "See it", "priority": 2,
                          "post": {"href": "/budget/leave-out", "label": "Leave out",
                                   "fields": {"transaction_id": row["transaction_id"], "month": month}},
                          "source_version": f"unusual:{row['transaction_id']}",
                          "glance": glance(row["category"], "Leave out", row["amount"], "in its average")})
        fill = c.budgets.fill_proposal(month, "changes", schedule=c.schedules.view())  # NF-12AI's What changed
        differ = sum(1 for row in fill.rows if row.selectable)
        if differ:
            found.append({"label": _plural(differ, "limit looks out of date", "limits look out of date"),
                          "detail": "Fill shows each one beside what you set; nothing changes until you choose.",
                          "href": f"/budget/fill?month={month}", "popup": True, "action": "Update", "priority": 2,
                          "source_version": f"fill:{month}:{differ}",
                          "glance": glance("Fill", "Fill", None, "1 limit" if differ == 1 else "{n} limits", differ)})
        for item in found:
            item["change"] = True
        return found

    def changes(self, on: date, *, include_handled: bool = False) -> list[dict]:
        """The Budget card's rows (NF-12AL3), each with its review id and state."""
        return [item for item in (self._stamp(item, on) for item in self._budget_changes(on))
                if include_handled or item["review_state"] == "active"]

    def _stamp(self, item: dict, on: date) -> dict:
        """Give a row its identity and its remembered decision. A changed amount, date or count is a new row."""
        identity = review_identity(item)
        item["review_id"] = identity
        item["consequence"] = consequence_of(item)
        state = self._state(identity)
        item["review_state"] = "active"
        if state.get("status") == "reviewed":
            item["review_state"] = "reviewed"
        elif state.get("status") == "snoozed" and state.get("until", "") > on.isoformat():
            item["review_state"] = "snoozed"
            item["snoozed_until"] = state["until"]
        return item

    def _sms(self, on: date) -> list[dict]:
        """Bank SMS waiting on the owner before they reach a review: an account to choose, or words to read."""
        found = []
        (count, waiting_id), (unread, unread_id), (saved, saved_id) = self.c.sms_imports.reminder_counts(on)
        if count:
            found.append({"label": "Bank SMS need their account", "source_version": waiting_id,
                          "detail": f"{_plural(count, 'message waits', 'messages wait')} until you say which account "
                                    "they belong to.", "href": "/sms#endings-heading", "action": "Choose the account", "priority": 1,
                          "glance": glance("Bank SMS", "Choose", None, "1 needs an account" if count == 1 else "{n} need an account", count)})
        if unread:
            found.append({"label": "Bank SMS kept for you", "source_version": unread_id,
                          "detail": f"{_plural(unread, 'message waits', 'messages wait')}: unread, or the other side "
                                    "of a transfer. Enter or dismiss.", "href": "/sms#unread-heading", "action": "Look at them", "priority": 2,
                          "glance": glance("Bank SMS", "Enter", None, "1 kept for you" if unread == 1 else "{n} kept for you", unread)})
        if saved:  # NF-7AO2: what saved itself is seen and can be undone; marked as reviewed, it returns with the next one
            found.append({"label": "Saved from SMS", "source_version": saved_id,
                          "detail": f"{_plural(saved, 'bank message', 'bank messages')} Lightning was sure about "
                                    "saved themselves this week. Look at them, or undo any.",
                          "href": "/sms#saved", "action": "Undo", "priority": 2, "consequence": "cleanup",
                          "glance": glance("Bank SMS", "Review", None, "1 saved from SMS" if saved == 1 else "{n} saved from SMS", saved)})
        return found

    def _sms_balances(self) -> list[dict]:
        """One quiet row per account whose balance a bank message stated and the ledger does not match (NF-7AP). It
        clears when a later message agrees or when marked as reviewed; it never changes an entry."""
        found = []
        for gap in self.c.sms_imports.balance_gaps():
            day = gap["date"]
            when = date.fromisoformat(day).strftime("%d %b").lstrip("0")
            amount = abs(gap["difference"])
            found.append({"label": f"{gap['name']} is {fmt(amount, 0)} off the bank's balance",
                          "detail": f"The bank's message of {when} said {fmt(gap['stated'], 2)}; Lightning has {fmt(gap['ledger'], 2)}. "
                                    "A pending hold can make the bank's figure lag.",
                          "href": f"/accounts/{gap['account_id']}?date_from={day}&date_to={day}", "action": "Look at that day",
                          "priority": 2,
                          "glance": glance(gap["name"], "Look", amount, "off the bank’s balance since {sa}", sa=when),
                          "source_version": {"account": gap["account_id"], "date": day, "stated": str(gap["stated"])}})
        return found

    def _statements(self) -> list[dict]:
        """One item per statement left half reviewed, opening at its first waiting row."""
        found = []
        for batch in self.c.bank_imports.waiting_all():
            try:
                source = json.loads(batch["first_raw_json"])
            except (TypeError, ValueError):
                source = {}
            parsed = source.get("parsed") if isinstance(source, dict) else None
            day = (parsed.get("Date") if isinstance(parsed, dict) else None) or str(batch["created_at"])[:10]
            found.append({"label": "Imported activity needs a decision",
                          "detail": f"{batch['file_name']} · {_plural(batch['waiting'], 'row waits', 'rows wait')}"
                                    f" · from row {batch['first_row_number']} · {day}.",
                          "href": f"/accounts/{batch['account_id']}/import/{batch['batch_id']}"
                                  f"#import-row-{batch['first_row_id']}",
                          "action": "Finish the import", "priority": 1,
                          "glance": glance(batch["file_name"], "Finish", None,
                                           "1 row waits" if batch["waiting"] == 1 else "{n} rows wait", batch["waiting"])})
        return found

    def _uncategorized(self) -> list[dict]:
        """Posted activity filed as Unaccounted: an import posted it before anyone chose a category."""
        found = []
        for code, one, many in (("EXP.UNACCOUNTED", "payment has no category", "payments have no category"),
                                ("INC.UNACCOUNTED", "incoming amount has no category", "incoming amounts have no category")):
            category = self.c.categories.get_by_code(code)
            # Count each document once. Only its unclassified lines belong in the amount.
            rows = self.c.db.all(
                "SELECT t.id, t.updated_at, SUM(CASE WHEN a.currency=? THEN ABS(l.quantity_e6) ELSE 0 END) "
                "FROM transactions t JOIN ledger_entries l ON l.transaction_id=t.id "
                "JOIN accounts a ON a.id=l.account_id WHERE l.category_id=? AND t.status='POSTED' "
                "GROUP BY t.id ORDER BY t.id", (self.c.base_currency, category.id))
            total = len(rows)
            if total:
                waiting = from_e6(sum(row[2] for row in rows))
                found.append({"label": _plural(total, one, many).capitalize(),
                              "detail": "Choose a category for each, so the budget and reports count it.",
                              "href": f"/transactions?category_id={category.id}",
                              "action": "Sort them out", "priority": 2,
                              "glance": glance("No category", "Sort", waiting or None,
                                               ("1 payment" if total == 1 else "{n} payments") if code.startswith("EXP")
                                               else ("1 amount in" if total == 1 else "{n} amounts in"), total),
                              "source_version": sha256(json.dumps([tuple(row[:2]) for row in rows]).encode()).hexdigest()})
        return found

"""To do, the one list on the phone and the PC (IV-3AY6, IV-11E, guideline C04.4, C11.1; IV-11AR): the actions waiting on the person, one row each with its
figure and one verb, in the order a failed data check, late or due-soon bill (on payday, the payday row first), catch-up, to sort, recorded twice, prices, then the
rest. Bills come from the one bill state (planning/bill_state.py); everything else from the review inbox, one row per
item, read from the item's glance."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256

from lightning.core.dates import parse_date
from lightning.core.memo import request_cached
from lightning.planning import bill_state
from lightning.planning.bill_state import BillRow, BillState, CatchUp
from lightning.planning.domain import OldRate
from lightning.planning.salary_day import review_identity
from lightning.reporting.period_compare import total as total_of
from lightning.transactions.duplicates import possible_duplicates
from lightning.workflows.review import FORGOTTEN, ReviewInbox, Same, consequence_of, forgotten, group_of, to_match

ORDER = ("check", "bill", "payday", "catch_up", "sort", "duplicate", "prices", "other")  # a figure that is wrong first (NF-2AJ)
PAYDAY_ORDER = ("check", "payday", "bill", "catch_up", "sort", "duplicate", "prices", "other")  # income arrived today or yesterday (C13)
GROUPS = ("review", "suggestion")  # IV-11P: Needs review first, Suggestions below


@dataclass(frozen=True)
class TodoRow:
    """One row read at a glance (IV-11E, guideline C11.1): who or what, its figure, when or how many, one verb."""
    kind: str                  # one of ORDER
    subject: str               # a bill's or a thing's name; the screen words the rest
    action: str                # the one verb: Pay, Confirm, Top up, Make it a bill, Catch up, Sort, Plan...
    href: str
    popup: bool = False
    amount: Decimal | None = None
    days: int | None = None    # bills: days until due (0 today); catch-up: days since the last entry
    late: int = 0              # bills: days late
    count: int | None = 1      # catch-up: bills left stale; others: the {n} in ``when``
    since: str = ""            # catch-up: the last day anything was recorded; others: the {sa} in ``when``
    when: str = ""             # others: when or how many, a translatable phrase ("every month", "interest arrived")
    group: str = "review"      # one of GROUPS (IV-11P)

    review_id: str = ""
    why: str = ""              # the reason, behind the row's "?", only when the item works one out
    currency: str = ""         # the {currency} in ``subject``: one exchange rate settles every account waiting for it
    old_rate: OldRate | None = None  # bills: the old exchange rate ``amount`` is worked out at

    parts: tuple[str, ...] = ()  # the things a row counts, when it stands for several (workflows.review)

    @property
    def was(self) -> str:
        """The row as its figures stand now: any new figure is a new row."""
        # Bill URLs include the due date. Catch-up follows the last entry, not the running day count.
        return self.review_id or review_identity(dict(label=self.subject, href=self.href,
                                                      source_version=(self.since, self.count,
                                                                      None if self.kind == "catch_up" else self.amount)))

    @property
    def key(self) -> str:
        """What Forget remembers (NF-12BG). An idea, one due date, one pair of payments, one claim or one statement stays
        forgotten whatever its figures do; a figure that is wrong or missing returns when it changes."""
        if self.parts:
            return _id("set", *self.parts)
        if self.group == "suggestion":
            return _id("idea", self.subject, self.action, _about(self.href))
        if self.href.startswith("/reimbursements#claim-"):
            return _id("claim", self.href)
        if self.kind in ("bill", "duplicate") or _STATEMENT.match(self.href):
            return _id("one", self.href.partition("#")[0])
        return self.was

    @property
    def forgets(self) -> tuple[str, ...]:
        return self.parts or (self.key,)


_STATEMENT = re.compile(r"/accounts/\d+/import/")
_LASTING = ("idea:", "claim:", "refund:", "change:")  # remembered while the thing is not on the list too; the rest is over when it goes


def _id(kind: str, *facts: str) -> str:
    return f"{kind}:{sha256(json.dumps(facts).encode()).hexdigest()[:16]}"


def _about(href: str) -> str:
    """Where an idea leads, without the figures and the month in its link. Going over a limit is about its month."""
    return href if "#overspend-" in href else re.sub(r"([?&])(month|amount|from)=[^&#]*", r"\1", href)


TOPICS = ("look", "bill", "payday", "catch_up", "sort", "repeat", "plan")  # what a row is about: what the phone groups by
NAMES = {"look": "Worth a look", "bill": "Bills to pay", "sort": "Payments to sort", "repeat": "Payments that repeat", "plan": "Your plan"}  # the rest are one row
_REPEATS = ("Make it a bill", "Track income", "Make a rule")


def topic_of(row: TodoRow) -> str:
    """What a row is about (owner, 2026-12-27: never a warning for each thing). Payday and catch-up are one row by nature."""
    if row.kind in ("bill", "payday", "catch_up"):
        return row.kind
    if row.group == "suggestion":
        return "repeat" if row.action in _REPEATS else "plan"
    return "sort" if row.kind in ("sort", "duplicate") or row.kind == "other" and to_match(row.href) else "look"


@dataclass(frozen=True)
class TodoGroup:
    """The rows about one thing, as one row that opens them."""
    topic: str                      # one of TOPICS
    rows: tuple[TodoRow, ...]
    amount: Decimal | None = None   # bills: what they come to together

    @property
    def name(self) -> str:
        return NAMES.get(self.topic, "")

    @property
    def late(self) -> int:
        return sum(row.late > 0 for row in self.rows)


def grouped(rows: Iterable[TodoRow]) -> tuple[TodoGroup, ...]:
    """The rows by topic, a topic where its most urgent row stands."""
    topics: dict[str, list[TodoRow]] = {}
    for row in rows:
        topics.setdefault(topic_of(row), []).append(row)
    return tuple(TodoGroup(topic, tuple(own), total_of(row.amount for row in own if row.amount is not None) if topic == "bill" else None)
                 for topic, own in topics.items())


def _split(c, rows):
    hidden = forgotten(c)
    visible, dismissed = [], []
    for row in rows:
        (dismissed if hidden.issuperset(row.forgets) or row.was in hidden else visible).append(row)
    return visible, dismissed


def _group(kind: str, item: dict) -> str:
    """Needs review for every named kind and for any other item that is late, due or not yet matched; the rest are
    Suggestions (IV-11P)."""
    return "review" if kind != "other" or consequence_of(item) in ("risk", "unreconciled") else "suggestion"


def _row(kind: str, item: dict) -> TodoRow:
    """An inbox item as one To do row, from its glance (workflows.review.glance); an item without one keeps its label
    and its own action, and "Review" becomes "Open": every row says what happens."""
    identity = item.get("review_id", "")
    why = item["detail"] if item.get("explains") else ""
    g = item.get("glance")
    if g:
        return TodoRow(kind, g["name"], g["verb"], item["href"], popup=bool(item.get("popup")), amount=g.get("amount"),
                       count=g.get("n"), since=g.get("sa") or "", when=g.get("when") or "", group=_group(kind, item), review_id=identity,
                       why=why, parts=item.get("parts", ()))
    action = item.get("action") or "Open"
    return TodoRow(kind, item["label"], "Open" if action == "Review" else action, item["href"],
                   popup=bool(item.get("popup")), count=None, group=_group(kind, item), review_id=identity,
                       why=why, parts=item.get("parts", ()))


_RATE = re.compile(r"^(.*) — No ([A-Z]{3})/[A-Z]{3} rate within ")


def _one_per_rate(rows: list[TodoRow], items: list[dict]) -> list[TodoRow]:
    """Accounts waiting for the same exchange rate are one row, naming them: one rate settles them all (IV-11AM2)."""
    names: dict[str, list[str]] = {}
    out = []
    for row, item in zip(rows, items):
        found = _RATE.match(item["detail"]) if item["label"] == "Missing valuation" else None
        if found is None:
            out.append(row)
            continue
        name, currency = found.groups()
        if currency not in names:
            out.append(replace(row, action="Add", currency=currency, when="Needed for {sa}", review_id="",
                               subject="Add the dollar rate" if currency == "USD" else "Add the {currency} rate"))
        names.setdefault(currency, []).append(name)
    return [replace(row, since=", ".join(dict.fromkeys(names[row.currency]))) if row.currency else row for row in out]


def _kind(item: dict) -> str:
    return {"activity": "sort", "prices": "prices", "checks": "check"}.get(group_of(item), "other")


def _is_bill(item: dict) -> bool:
    """The inbox's own bill items: To do reads bills from the one bill state instead."""
    return item["label"].startswith(("Bill due:", "Loan payment due:"))


def todo_rows(c, day: date, bills: list[BillRow], inbox_items: list[dict], away: CatchUp,
              paid_today: bool = False, duplicates: tuple[TodoRow, ...] = ()) -> list[TodoRow]:
    """Every action waiting, Needs review before Suggestions, most urgent first, one row per thing. The screen shows the
    first three and links to the rest. ``paid_today``: income arrived today or yesterday, the only time the payday row leads (C13)."""
    rows: list[TodoRow] = []
    for r in bills:
        if r.state in (BillState.LATE, BillState.DUE_SOON):
            p = r.payment
            rows.append(TodoRow("bill", p.item.name, "Pay",
                                f"/plan/items/{p.item.id}/pay?due={p.due_date}&back=%2F", popup=True,
                                amount=c.planning.amount_in_base(p, p.still_owed, day), days=r.days_until, late=r.late_days,
                                old_rate=c.planning.old_rate(p.item, day)))
    others = [i for i in inbox_items if not _is_bill(i)]
    payday = [i for i in others if i["href"] == "/payday"]
    others = [i for i in others if i["href"] != "/payday"]
    if payday and paid_today:
        rows.append(_row("payday", payday[0]))
    if away.away:
        stale = [r.payment for r in bills if r.state == BillState.LATE_STALE]
        rows.append(TodoRow("catch_up", "", "Catch up", "/catch-up", days=away.days_since_entry, count=away.stale_bills,
                            since=away.last_entry or "", amount=c.planning.still_owed_in_base(stale, day) if stale else None))
    rows.extend(_one_per_rate([_row(_kind(item), item) for item in others], others))
    rows.extend(duplicates)
    # C13: on payday "Salary arrived · Share it out" is the first row; only a figure that is wrong comes before it (NF-2AJ),
    # since a wrong figure would make the plan wrong too. Bills follow it, earliest first.
    order = PAYDAY_ORDER if paid_today else ORDER
    # stable: bills earliest first, the rest in the inbox's order
    return sorted(rows, key=lambda r: (GROUPS.index(r.group), order.index(r.kind)))


@dataclass(frozen=True)
class TodoList:
    """What every screen shows and counts: the rows waiting, and the ones the person hid."""
    rows: tuple[TodoRow, ...]
    dismissed: tuple[TodoRow, ...]

    @property
    def review(self) -> tuple[TodoRow, ...]:
        """What needs the person; the rest are ideas that can wait."""
        return tuple(row for row in self.rows if row.group == "review")

    @property
    def ideas(self) -> tuple[TodoRow, ...]:
        return tuple(row for row in self.rows if row.group == "suggestion")

    @property
    def review_groups(self) -> tuple[TodoGroup, ...]:
        return grouped(self.review)

    @property
    def idea_groups(self) -> tuple[TodoGroup, ...]:
        return grouped(self.ideas)


DUPLICATE_DAYS = 90  # not money


@request_cached
def _duplicates(key: Same, day: date) -> tuple[TodoRow, ...]:
    """A payment that may be recorded twice, one row a pair, opening the two side by side."""
    c, rows = key.c, []
    pairs = possible_duplicates(c, day - timedelta(days=DUPLICATE_DAYS), day)  # not money
    entries = c.transactions.get_many([number for pair in pairs for number in pair])
    for keep_id, drop_id in pairs:
        keep, drop = entries[keep_id], entries[drop_id]
        rows.append(TodoRow("duplicate", keep.counterparty or drop.counterparty or keep.description or "A payment", "Compare",
                            f"/transactions/merge?keep={keep_id}&drop={drop_id}", popup=True,
                            amount=abs(c.transactions.summarize(keep).amount), when="recorded twice?"))
    return tuple(rows)


def build(c, day: date) -> TodoList:
    """The one list. Home, To do, One by one, Activity, Money and the PC's Overview all read this."""
    items = ReviewInbox(c).items(day, include_handled=True)
    active = [item for item in items if item.get("review_state", "active") in ("active", "forgotten")]
    bills = bill_state.unpaid_bills(c.planning, day, bill_state.SOON_DAYS)
    last_income = bill_state.last_income_date(c.planning, day)
    paid_today = bool(last_income and (day - parse_date(last_income)).days <= 1)  # not money: income arrived today or yesterday
    rows, dismissed = _split(c, todo_rows(c, day, bills, active, bill_state.catch_up(c, day, bills), paid_today,
                                          _duplicates(Same(c), day)))
    # Marked as reviewed or snoozed before there was one list: here too, with the same way back.
    handled = [_row(_kind(item), item) for item in items
               if item.get("review_state", "active") not in ("active", "forgotten") and not _is_bill(item) and item["href"] != "/payday"]
    return TodoList(tuple(rows), tuple([*dismissed, *handled]))


def count(c, day: date) -> int:
    """How many need the person, for a page that only links here: the phone's own count, without the ideas."""
    try:
        return len(build(c, day).review)
    except ValueError:  # history the inbox cannot read yet (free cash unknown): the page still opens, without the count
        return 0


def set_dismissed(c, day: date, keys: str | Iterable[str], dismiss: bool) -> int:
    """Forget these rows, or bring them back; how many it was. One save, so one Undo. No bill is paid, no import undone."""
    # Work the list out before the transaction: inside one the request's memo is off, and it took seconds.
    asked = {keys} if isinstance(keys, str) else set(keys)
    shown = build(c, day)
    chosen = [row for row in (shown.rows if dismiss else shown.dismissed) if asked & {row.key, row.was}]
    if not chosen:
        return 0
    ids = {i for row in chosen for i in row.forgets}
    here = {i for row in (*shown.rows, *shown.dismissed) for i in (*row.forgets, row.was)}
    before = forgotten(c)
    with c.db.transaction(undo_label="To do"):
        for row in () if dismiss else chosen:
            if not before & {*row.forgets, row.was}:
                ReviewInbox(c).decide(row.review_id, "restore", day)  # marked as reviewed or snoozed before there was one list
        # Read again: another row's X may have saved meanwhile. Reminders that no longer exist drop out.
        hidden = {i for i in forgotten(c) if i in here or i.startswith(_LASTING)}
        c.settings.set(FORGOTTEN, " ".join(sorted(hidden | ids if dismiss else hidden - ids - {row.was for row in chosen})))
    return len(chosen)

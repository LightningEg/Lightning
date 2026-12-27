"""One by one (IV-11AR; the cards of IV-3AY8): To do's own rows, in its order, one card at a time. The Primary is the
row's verb; Skip moves on and the row stays; Hide is the row's X. Three kinds know more than their row does: payments with
no category come one payment at a time under the category their payee usually gets (*Looks right*), a payment that may be
recorded twice shows its answers (*Delete the copy*, *Keep both*), one that looks monthly is tracked or *Not recurring*."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

from lightning.ui.row_sheet import category_for_party
from lightning.workflows import todo
from lightning.workflows.todo import TodoRow

SORT_DAYS = 90      # rows nobody sorted in the last three months; older ones stay on the register's To sort
SORT_CARDS = 40     # a queue a thumb can finish; the register holds the rest
UP_NEXT = 3         # not money


@dataclass(frozen=True)
class Card:
    row: TodoRow                   # what is asked: the title, the figure and the words beside it
    verb: str                      # the Primary's words
    href: str = ""                 # the Primary opens this ...
    post: dict | None = None       # ... or posts this form: {action, fields}
    popup: bool = False
    note: str = ""                 # what the Primary is about to say, e.g. the category it files under
    day: str = ""
    change: str = ""               # a second way in: Change or Compare
    change_label: str = "Change"
    second: dict | None = None     # a second answer: {label, action, fields}, posted
    hide: bool = False             # Hide does what the row's X does


@dataclass(frozen=True)
class CardScreen:
    card: Card
    index: int                     # 0-based position in To do's rows
    total: int                     # To do's own count
    waiting: int                   # payments still to sort inside this row; 0 when the row is one thing
    here: str                      # this card's own address: where its answers come back to
    skip: str                      # the next one, "" when it is the only one
    up_next: tuple[TodoRow, ...]


def _address(index: int, inside: int = 0) -> str:
    return "/todo/cards?" + urlencode({"i": index, "s": inside} if inside else {"i": index})  # not money: a link


def _to_sort(c, row: TodoRow, day: date) -> list[int]:
    """The payments behind a "No category" row, newest first; [] for any other row."""
    asked = parse_qs(urlsplit(row.href).query).get("category_id", [""])[0]
    if urlsplit(row.href).path != "/transactions" or not asked.isdigit():
        return []
    ids = c.reporting.unsorted_in_order(None, day - timedelta(days=SORT_DAYS), day)[:SORT_CARDS]  # not money
    return [i for i in ids if any(line.category_id == int(asked) for line in c.transactions.get(i).lines)]


def _sort_card(c, row: TodoRow, txn_id: int, here: str) -> Card:
    txn = c.transactions.get(txn_id)
    usual = c.transactions.usual_categories()
    pickable = {item.id for item in c.categories.pickable()}
    party = c.counterparties.resolve(txn.counterparty) if txn.counterparty else None
    learned = category_for_party(party, usual, pickable)
    if learned is None and txn.counterparty:   # a payee never saved as a counterparty still has a usual category
        seen = (usual.get(txn.counterparty) or {}).get("category_id")
        learned = int(seen) if seen and int(seen) in pickable else None
    back = urlencode({"return_to": here})
    shown = TodoRow("sort", txn.counterparty or txn.description or "A payment with no category", "", "",
                    amount=abs(c.transactions.summarize(txn).amount))
    if learned:
        return Card(shown, "Looks right", note=c.categories.get(learned).name, day=txn.date, popup=True,
                    post={"action": f"/transactions/{txn_id}/category", "fields": {"category_id": learned, "return_to": here}},
                    change=f"/transactions/{txn_id}/sheet?change=1&{back}")
    return Card(shown, "Choose a category", href=f"/transactions/{txn_id}/sheet?{back}", day=txn.date, popup=True)


def _duplicate_card(c, row: TodoRow, here: str) -> Card:
    asked = parse_qs(urlsplit(row.href).query)
    keep_id, drop_id = int(asked["keep"][0]), int(asked["drop"][0])
    days = sorted({c.transactions.get(keep_id).date, c.transactions.get(drop_id).date})
    return Card(row, "Delete the copy", day=" · ".join(days), popup=True,
                post={"action": "/transactions/merge",
                      "fields": {"keep_id": keep_id, "drop_id": drop_id, "return_to": here,
                                 "fingerprint": c.transactions.merge_preview(keep_id, drop_id).fingerprint}},
                change=row.href, change_label="Compare",
                second={"label": "Keep both", "action": "/todo/keep-both", "fields": {"keep_id": keep_id, "drop_id": drop_id}})


def _recurring_card(c, row: TodoRow, day: date) -> Card | None:
    anchor = urlsplit(row.href).fragment
    s = next((s for s in c.planning.suggestions(day) if s.get("anchor") == anchor), None) if anchor else None
    if s is None:
        return None
    query = urlencode({"kind": s.get("kind", "BILL"), "name": s["name"], "amount": s["amount"], "frequency": "MONTHLY",
                       "counterparty": s["name"], "account_id": s.get("account_id") or "",
                       "category_id": s.get("category_id") or "", "start_date": s.get("start_date", ""),
                       "match_tolerance_pct": s.get("match_tolerance_pct", "")})
    return Card(row, row.action, href=f"/plan/items/new?{query}", popup=True,
                second={"label": "Not recurring", "action": f"/plan/suggestions/{s['counterparty_id']}/not-recurring", "fields": {}})


def _card(c, row: TodoRow, day: date, here: str, to_sort: list[int], inside: int) -> Card:
    if to_sort:
        return _sort_card(c, row, to_sort[inside], here)
    if row.kind == "duplicate":
        return _duplicate_card(c, row, here)
    return _recurring_card(c, row, day) or Card(row, row.action, href=row.href, popup=row.popup, hide=True)


def build(c, day: date, index: int = 0, inside: int = 0) -> CardScreen | None:
    """The card at ``index``; past the end the queue starts again. None: nothing waits."""
    listed = todo.build(c, day)
    rows = listed.review or listed.rows   # To do's lead counts what needs the person; ideas come when nothing does
    if not rows:
        return None
    index = index if index < len(rows) else 0
    row = rows[index]
    to_sort = _to_sort(c, row, day)
    inside = inside if inside < len(to_sort) else 0
    here = _address(index, inside)
    more_inside = inside + 1 < len(to_sort)  # not money: a position
    after = (index + 1) % len(rows)  # not money: a position
    skip = _address(index, inside + 1) if more_inside else _address(after) if len(rows) > 1 else ""  # not money
    return CardScreen(card=_card(c, row, day, here, to_sort, inside), index=index, total=len(rows), waiting=len(to_sort),
                      here=here, skip=skip, up_next=(rows[index + 1:] + rows[:index])[:UP_NEXT])  # not money

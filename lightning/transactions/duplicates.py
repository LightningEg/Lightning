"""Possible duplicates (IV-3AY8): two active money-in, money-out or transfer entries with the same cash effect (same
accounts, assets, amounts and owners) dated at most three days apart, that the merge would accept, and that came in a way
a payment recorded twice does: one typed and one imported, two different imports, or typed twice the same day within
the hour. The same coffee bought on two days by hand is not offered. Each entry is in one
pair at most; a pair the person chose to keep (Keep both) is not offered again. The merge itself stays MergeService's,
preview first, so nothing here changes money.

An investment and the payment that bought it are one payment too (BT-12BE): a purchase, a sale or a transfer to or from
a broker beside a money-in or money-out entry of the same amount on the same account. However the two came in, they
are offered, since the same amount leaving twice for two different kinds of thing is rare."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from lightning.core.dates import parse_date
from lightning.core.errors import LightningError
from lightning.core.memo import request_cached
from lightning.core.money import to_decimal, to_e6

WINDOW_DAYS = 3          # a bank posts a card payment a day or two after it was typed in by hand
KEPT = "duplicates_kept"
TYPED_TWICE_SECONDS = 3600  # pairs answered Keep both, as "low-high" ids


def _kept(c) -> set[str]:
    try:
        value = json.loads(c.settings.get(KEPT) or "[]")
    except (TypeError, ValueError):
        return set()
    return {str(v) for v in value} if isinstance(value, list) else set()


def _twice(a: tuple, b: tuple, gap: int) -> bool:
    """Whether two entries came in as one payment recorded twice would: (source, import batch, created at)."""
    if a[0] != b[0]:
        return True                                   # typed by hand and imported (bank file or message)
    if a[0] == "IMPORT":
        return a[1] != b[1]                           # the same payment in two imports
    try:
        apart = abs((datetime.fromisoformat(a[2]) - datetime.fromisoformat(b[2])).total_seconds())
    except (TypeError, ValueError):
        return False
    return gap == 0 and apart <= TYPED_TWICE_SECONDS  # typed twice by mistake


def pair_key(a: int, b: int) -> str:
    low, high = sorted((int(a), int(b)))
    return f"{low}-{high}"


@request_cached
def _entries(db, since: date, until: date) -> list:
    return db.all(
        "SELECT t.id, t.date, t.source, COALESCE(b.batch, 0) AS batch, t.created_at, le.account_id, le.asset_id, le.quantity_e6, le.effect, COALESCE(le.owner_id, 0) AS owner, "
        "fa.is_cash, t.type, a.account_type FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
        "JOIN financial_assets fa ON fa.id=le.asset_id JOIN accounts a ON a.id=le.account_id "
        "LEFT JOIN (SELECT transaction_id, MIN(batch_id) AS batch FROM bank_import_rows WHERE transaction_id IS NOT NULL "
        "GROUP BY transaction_id) b ON b.transaction_id=t.id "  # read once, not once for each entry
        "WHERE t.status<>'VOID' AND t.type IN ('IN','OUT','TRF','BUY','SEL') AND t.date BETWEEN ? AND ? ORDER BY t.id",
        (since.isoformat(), until.isoformat()))


def possible_duplicates(c, since: date, until: date, limit: int = 10) -> list[tuple[int, int]]:
    """Pairs (keep, drop), the entry recorded first kept, newest pairs first. Only pairs MergeService would merge."""
    from .merge import MergeService
    rows = _entries(c.db, since, until)
    lines: dict[int, list] = {}
    dated: dict[int, str] = {}
    cash: dict[int, bool] = {}
    origin: dict[int, tuple] = {}
    ordinary: dict[int, dict] = {}   # a money-in or money-out entry -> what it does to each cash balance
    invested: dict[int, dict] = {}   # a purchase, a sale or a broker transfer -> the same
    at_broker = {r["id"] for r in rows if r["type"] == "TRF" and r["account_type"] == "BROKERAGE"}
    for r in rows:
        kind = ordinary if r["type"] in ("IN", "OUT") else invested if r["type"] != "TRF" or r["id"] in at_broker else None
        if kind is not None and r["is_cash"]:
            key = (int(r["account_id"]), int(r["asset_id"]), int(r["owner"]))
            moves = kind.setdefault(r["id"], {})
            moves[key] = moves.get(key, 0) + int(r["quantity_e6"])
        origin[r["id"]] = (r["source"], int(r["batch"]), r["created_at"])
        lines.setdefault(r["id"], []).append((int(r["account_id"]), int(r["asset_id"]), int(r["quantity_e6"]),
                                               r["effect"], int(r["owner"])))
        dated[r["id"]] = r["date"]
        cash[r["id"]] = cash.get(r["id"], True) and bool(r["is_cash"])
    by_effect: dict[tuple, list[int]] = {}
    for txn_id, parts in lines.items():
        if cash[txn_id]:
            by_effect.setdefault(tuple(sorted(parts)), []).append(txn_id)
    kept, merge, used = _kept(c), MergeService(c.transactions), set()
    found: list[tuple[str, int, int]] = []

    def offer(keep: int, drop: int) -> None:
        if keep in used or drop in used or pair_key(keep, drop) in kept:
            return
        try:
            keep_txn, drop_txn = merge._validate_pair(keep, drop)
        except LightningError:
            return
        used.update((keep, drop))
        found.append((max(dated[keep], dated[drop]), keep_txn.id, drop_txn.id))

    payments: dict[tuple, list[int]] = {}
    for txn_id, moves in ordinary.items():
        if len(moves) == 1:
            payments.setdefault(next(iter(moves.items())), []).append(txn_id)
    for txn_id, moves in invested.items():
        near = [p for move in moves.items() for p in payments.get(move, ())
                if abs((date.fromisoformat(dated[p]) - date.fromisoformat(dated[txn_id])).days) <= WINDOW_DAYS]
        for payment in sorted(near, key=lambda p: abs((date.fromisoformat(dated[p]) - date.fromisoformat(dated[txn_id])).days)):
            offer(txn_id, payment)
    for ids in by_effect.values():
        for i, keep in enumerate(ids):
            for drop in ids[i + 1:]:
                if keep in used or drop in used or pair_key(keep, drop) in kept:
                    continue
                gap = abs((date.fromisoformat(dated[keep]) - date.fromisoformat(dated[drop])).days)
                if gap <= WINDOW_DAYS and _twice(origin[keep], origin[drop], gap):
                    offer(keep, drop)
    found.sort(key=lambda f: (f[0], f[2]), reverse=True)
    return [(keep, drop) for _, keep, drop in found[:limit]]


def keep_both(c, keep_id: int, drop_id: int, on: date) -> None:
    """Keep both: the pair is not offered again. Only a pair still offered can be answered."""
    from lightning.core.errors import ValidationError
    if (keep_id, drop_id) not in possible_duplicates(c, on - timedelta(days=90), on, limit=1000):  # not money
        raise ValidationError("These two are no longer offered as possible duplicates.")
    with c.db.transaction(undo_label="Keep both"):
        _remember_kept(c, keep_id, drop_id)


def _remember_kept(c, a: int, b: int) -> None:
    c.settings.set(KEPT, json.dumps(sorted(_kept(c) | {pair_key(a, b)})))


WAYS = {"buy": ("OUT", -1), "sell": ("IN", 1)}


def payment_like(c, way: str, account_id: int, amount, day):
    """The payment an investment about to be saved may already be in the ledger as, or None: the same amount, out of
    (``buy``) or into (``sell``) the same account, at most ``WINDOW_DAYS`` apart. The nearest day wins, then the newest."""
    from .merge import MergeService
    if way not in WAYS:
        return None
    kind, sign = WAYS[way]
    on, money = parse_date(day), to_decimal(amount)
    rows = c.db.all(
        "SELECT t.id, t.date FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
        "JOIN financial_assets fa ON fa.id=le.asset_id AND fa.is_cash=1 "
        "WHERE t.status<>'VOID' AND t.type=? AND t.date BETWEEN ? AND ? AND le.account_id=? AND le.owner_id IS NULL "
        "GROUP BY t.id HAVING SUM(le.quantity_e6)=? ORDER BY t.id DESC",
        (kind, (on - timedelta(days=WINDOW_DAYS)).isoformat(), (on + timedelta(days=WINDOW_DAYS)).isoformat(),
         account_id, sign * to_e6(money)))
    merge = MergeService(c.transactions)
    for row in sorted(rows, key=lambda r: abs((date.fromisoformat(r["date"]) - on).days)):
        payment = c.transactions.get(int(row["id"]))
        if merge.can_be_taken_over(payment):
            return payment
    return None


def record_answered(c, answer: str, post):
    """Save an investment with the answer to "Is this the same payment?": ``same:<id>`` records it in place of that
    payment, ``other:<id>`` beside it and To do doesn't ask again; anything else just saves. ``post`` records it."""
    said, _, number = str(answer or "").partition(":")
    payment_id = int(number) if number.isdigit() and len(number) < 19 else None  # not money: an id
    if payment_id is None or said not in ("same", "other"):
        return post()
    if said == "same" and not getattr(c, "is_journal", False):
        return c.transactions.record_instead(payment_id, post)
    # A synchronized profile sends commands one by one, so the investment comes first; a device that waits for the
    # home stops there and To do offers the pair.
    txn = post()
    if said == "same":
        return c.transactions.merge(txn.id, payment_id, c.transactions.merge_preview(txn.id, payment_id).fingerprint)
    _remember_kept(c, txn.id, payment_id)
    return txn

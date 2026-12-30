"""Pays back (NF-12AT, owner 2026-12-22): money in with an expense's category names the expenses it pays back.

One way to link money back, whatever it is called: a shop's refund, a friend's share, a company's trip money. An
expense someone still owes you for (an open claim) takes the money as that claim's receipt; any other takes it as a
refund that names its purchase. One payment can cover several expenses: each takes what it still waits for, in the
order they were ticked, and together they never take more than the payment: the last one may count in part. A link annotates posted transactions and posts nothing.
Only ``refunds`` and ``reimbursements`` write the links; this module chooses which one an expense needs.
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import combinations, islice

from lightning.core.dates import now_iso
from lightning.core.errors import LightningError, ValidationError
from lightning.core.money import ZERO, from_e6, to_e6
from lightning.core.refs import parse_row_id
from lightning.transactions.refunds import PICK_DAYS, linked_refunds_sql
from lightning.undo import user_action

MAX_CHOICES = 60   # the newest unpaid expenses of the category: more is a search, not a list
MAX_WAITING = 20
SHOWN = 5          # the rest wait under Other (owner, 2026-12-24)
WAITING_DAYS = 366
# Finding a refund's purchases (owner, 2026-12-30): only sums that match exactly, of one to five purchases among the
# latest ten. A wider search finds many accidental sums (NF-12BF).
MATCH_AMONG = 10
MATCH_DAYS = 60
MATCH_UP_TO = 5
FRESH_DAYS = 31    # an older refund, as in an imported history, is only suggested
_OWNED = ("le.owner_id IS NULL AND a.is_cash=1 AND le.effect='OUTFLOW' AND c.movement='OUTFLOW' AND c.is_system=0 "
          "AND NOT EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=t.id)")


_LINES = "ledger_entries le JOIN categories c ON c.id=le.category_id JOIN financial_assets a ON a.id=le.asset_id"


class PayBacks:
    def __init__(self, db, refunds, reimbursements, categories):
        self.db, self.refunds, self.reimbursements, self.categories = db, refunds, reimbursements, categories

    # ------------------------------------------------------------------ reads
    def choices(self, category_id: int, on: str, payment_id: int | None = None, keep=()) -> list[dict]:
        """The category's expenses up to six months before ``on`` with something still to come back, newest first.
        ``payment_id``'s own links do not count against them, so a saved payment shows its choices ticked. Those and
        ``keep`` come first, so a long list never cuts them off."""
        last = date.fromisoformat(str(on)[:10])
        first = (last - timedelta(days=PICK_DAYS)).isoformat()
        rows = self.db.all(
            "SELECT t.id,t.date,t.ref,t.counterparty,t.description,SUM(-le.amount_base_e6) cost_e6,"
            f"{linked_refunds_sql('t.id', condition='rl.payment_id IS NOT ?')} refund_e6,"
            "(SELECT COALESCE(SUM(p.live_e6),0) FROM payback_links p WHERE p.kind='receipt' AND p.expense_id=t.id "
            " AND p.payment_id IS NOT ?) received_e6,"
            "(SELECT group_concat(DISTINCT ac.name) FROM ledger_entries x JOIN accounts ac ON ac.id=x.account_id "
            " WHERE x.transaction_id=t.id) account,"
            "EXISTS (SELECT 1 FROM payback_links p WHERE p.payment_id=? AND p.expense_id=t.id) chosen "
            "FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
            "JOIN categories c ON c.id=le.category_id JOIN financial_assets a ON a.id=le.asset_id "
            f"WHERE t.type='OUT' AND t.status='POSTED' AND t.date BETWEEN ? AND ? AND {_OWNED} "
            "AND EXISTS (SELECT 1 FROM ledger_entries x WHERE x.transaction_id=t.id AND x.category_id=? AND x.amount_base_e6<0) "
            "GROUP BY t.id HAVING cost_e6>0 ORDER BY t.date DESC,t.id DESC",
            (payment_id, payment_id, payment_id, first, last.isoformat(), int(category_id)))
        claims = {claim["expense_id"]: claim for claim in self.reimbursements.list_claims()} if rows else {}
        own = self._own_parts(payment_id)
        found = []
        for row in rows:
            left = max(int(row["cost_e6"]) - int(row["refund_e6"]) - int(row["received_e6"]), 0)
            claim = claims.get(row["id"])
            if claim and claim["issues"]:
                continue
            owed = to_e6(claim["outstanding"]) + own.get(("receipt", int(row["id"])), 0) if claim else 0
            if owed > 0:
                left = min(owed, left)
            if left <= 0:
                continue
            found.append({"id": int(row["id"]), "date": row["date"], "account": row["account"], "left": from_e6(left),
                          "who": row["counterparty"] or row["description"] or "", "chosen": bool(row["chosen"]) or row["id"] in keep,
                          "category_id": int(category_id), "claim_id": claim["id"] if owed > 0 else None,
                          "payer": claim["payer_name"] if owed > 0 else None})
        return [*(x for x in found if x["chosen"]), *(x for x in found if not x["chosen"])][:MAX_CHOICES]

    def preview(self, category_id: int, on: str, amount=None, picked: list[int] | None = None,
                payment_id: int | None = None) -> dict:
        """The choices with the ticked ones (``picked`` in the order they were ticked, or a saved payment's own), the
        part each one takes and what is left to pick. The parts never add up to more than the payment: a tick that
        finds nothing left is dropped, and nothing more can be ticked. While no amount is typed yet nothing is limited."""
        rows = self.choices(category_id, on, payment_id)
        by_id = {row["id"]: row for row in rows}
        order = self._saved_order(payment_id, by_id) if picked is None else [key for key in dict.fromkeys(picked) if key in by_id]
        remaining = amount or None
        chosen = []
        for row in (by_id[key] for key in order):
            part = row["left"] if remaining is None else min(row["left"], remaining)
            if part > 0:
                row["part"] = part
                chosen.append(row)
                remaining = None if remaining is None else remaining - part
        full = remaining is not None and remaining <= 0
        for row in rows:
            row["picked"] = "part" in row
            row["off"] = full and not row["picked"]
        covered = sum((row["part"] for row in chosen), ZERO)
        shown = max(SHOWN, sum(1 for row in rows if row["chosen"]))
        if len(rows) == shown + 1:
            shown += 1  # Other never holds a single row
        return {"category": self.categories.get(int(category_id)).name, "rows": rows[:shown], "other": rows[shown:],
                "other_picked": any(row["picked"] for row in rows[shown:]), "picked": chosen, "amount": amount,
                "covered": covered, "remaining": remaining, "full": full,
                "percent": int(covered * 100 / amount) if amount else 0}

    def _saved_order(self, payment_id, offered: dict) -> list[int]:
        """A saved payment's expenses as they were ticked: the one it paid only in part was the last."""
        if payment_id is None:
            return []
        rows = [row for row in self.db.all(
            "SELECT expense_id,live_e6 FROM payback_links WHERE payment_id=? AND expense_id IS NOT NULL ORDER BY before_e6,link_id",
            (payment_id,)) if row["expense_id"] in offered]
        return [int(row["expense_id"]) for row in
                sorted(rows, key=lambda row: row["live_e6"] < to_e6(offered[row["expense_id"]]["left"]))]

    def payment_preview(self, payment_id: int, picked: list[int] | None = None) -> dict:
        """``preview`` for a saved payment. With nothing linked yet, the purchases that add up to it come ticked."""
        amount_e6, category_id, day = self.refunds.payment(payment_id)
        if picked is None and not self.linked(payment_id):
            picked = self.match(payment_id)[0]
            if not picked:  # an open claim takes a part of what is owed, and a purchase may be older
                pairs = [pair["expense_id"] for pair in self.reimbursements.suggested_pairs() if pair["receipt_id"] == payment_id]
                picked = pairs if len(pairs) == 1 else None
        return self.preview(category_id, day, from_e6(amount_e6), picked, payment_id)

    def _own_parts(self, payment_id) -> dict:
        if payment_id is None:
            return {}
        return {(row["kind"], int(row["expense_id"])): int(row["live_e6"]) for row in self.db.all(
            "SELECT kind,expense_id,live_e6 FROM payback_links WHERE payment_id=? AND expense_id IS NOT NULL", (payment_id,))}

    def linked(self, payment_id: int) -> list[dict]:
        """The expenses a payment pays back, oldest first, with the part each one takes."""
        return [{**dict(row), "amount": from_e6(row["live_e6"]),
                 "who": row["counterparty"] or row["description"] or row["ref"]} for row in self.db.all(
            "SELECT p.kind,p.link_id,p.expense_id,p.claim_id,p.live_e6,t.date,t.ref,t.counterparty,t.description "
            "FROM payback_links p JOIN transactions t ON t.id=p.expense_id WHERE p.payment_id=? ORDER BY t.date,t.id",
            (payment_id,))]

    def came_back(self) -> list[dict]:
        """Expenses that refunds paid back, the newest first; a claim's money is on its claim."""
        return [{**dict(row), "amount": from_e6(row["live_e6"]), "who": row["counterparty"] or row["description"] or ""}
                for row in self.db.all(
            "SELECT p.payment_id,p.expense_id,p.live_e6,t.date,t.ref,t.counterparty,t.description,m.counterparty payer,"
            "(SELECT MIN(category_id) FROM ledger_entries le WHERE le.transaction_id=t.id) category_id,"
            "(SELECT c.name FROM categories c WHERE c.id=(SELECT MIN(category_id) FROM ledger_entries le WHERE le.transaction_id=t.id)) category "
            "FROM payback_links p JOIN transactions t ON t.id=p.expense_id JOIN transactions m ON m.id=p.payment_id "
            "WHERE p.kind='refund' AND p.live_e6>0 AND m.status='POSTED' AND t.status='POSTED' ORDER BY m.date DESC,p.link_id DESC LIMIT ?", (MAX_CHOICES,))]

    def not_linked(self, on: date) -> list[dict]:
        """Money back in an expense category that names no expense yet, newest first, when there is one to choose."""
        rows = self.db.all(
            "SELECT t.id,t.date,t.ref,t.counterparty,t.description,MIN(le.category_id) category_id,"
            "SUM(le.amount_base_e6) amount_e6 FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
            "JOIN categories c ON c.id=le.category_id JOIN financial_assets a ON a.id=le.asset_id "
            f"WHERE t.type='IN' AND t.status='POSTED' AND t.date BETWEEN ? AND ? AND le.amount_base_e6>0 AND {_OWNED} "
            "AND NOT EXISTS (SELECT 1 FROM payback_links p WHERE p.payment_id=t.id) "
            "AND NOT EXISTS (SELECT 1 FROM cd_interest_receipt_links x WHERE x.transaction_id=t.id) "
            "AND NOT EXISTS (SELECT 1 FROM planned_payments x WHERE x.transaction_id=t.id) "
            "GROUP BY t.id HAVING COUNT(DISTINCT le.category_id)=1 ORDER BY t.date DESC,t.id DESC LIMIT ?",
            ((on - timedelta(days=WAITING_DAYS)).isoformat(), on.isoformat(), MAX_CHOICES))
        waiting = (
               {"id": int(row["id"]), "date": row["date"], "category_id": int(row["category_id"]),
                 "who": row["counterparty"] or row["description"] or row["ref"], "amount": from_e6(row["amount_e6"]),
                 "fits": len(self._best(self._fits(int(row["amount_e6"]), row["date"], offered)))}
                for row in rows if (offered := self.choices(row["category_id"], row["date"])))
        return list(islice(waiting, MAX_WAITING))

    # ------------------------------------------------------------------ finding a refund's purchases
    @staticmethod
    def _fits(amount_e6: int, on: str, offered: list[dict]) -> list[tuple[int, list[dict]]]:
        """Every set of the latest purchases that adds up to the refund exactly, the likeliest first: the nearest ones
        in a row, then the fewest, then the nearest. The number says how far back a set reaches."""
        first = (date.fromisoformat(on[:10]) - timedelta(days=MATCH_DAYS)).isoformat()
        near = [row for row in offered if row["date"][:10] >= first][:MATCH_AMONG]
        parts = [to_e6(row["left"]) for row in near]
        found = [places for size in range(1, min(MATCH_UP_TO, len(near)) + 1)  # not money: how many purchases
                 for places in combinations(range(len(near)), size) if sum(parts[at] for at in places) == amount_e6]
        found.sort(key=lambda places: (places[-1] >= len(places), len(places), sum(places)))
        return [(places[-1], [near[at] for at in places]) for places in found]

    @staticmethod
    def _best(fits: list) -> list[int]:
        return [row["id"] for row in fits[0][1]] if fits else []

    def match(self, payment_id: int) -> tuple[list[int], bool]:
        """The purchases that add up to a payment, and whether that is clear: they are the latest ones in a row, no
        other set fits, and nobody owes for any of them."""
        amount_e6, category_id, day = self.refunds.payment(payment_id)
        fits = self._fits(amount_e6, day, self.choices(category_id, day, payment_id))
        best = self._best(fits)
        clear = len(fits) == 1 and fits[0][0] == len(best) - 1 and not any(row["claim_id"] for row in fits[0][1])  # not money
        return best, clear

    def match_new(self, on: date) -> list[int]:
        """Look once at each money back that is new, and link the clear ones, each as an action of its own so Undo
        takes back the link alone. Returns the payments it linked. Whatever already names a purchase counts as looked at."""
        if self.db.read_only or self.db.conn.in_transaction:
            return []
        new = self.db.all(
            "SELECT t.id,t.date,EXISTS (SELECT 1 FROM payback_links p WHERE p.payment_id=t.id) named "
            "FROM transactions t WHERE t.type='IN' AND t.status='POSTED' "
            "AND NOT EXISTS (SELECT 1 FROM refund_matches m WHERE m.payment_id=t.id) "
            f"AND EXISTS (SELECT 1 FROM {_LINES} WHERE le.transaction_id=t.id AND le.amount_base_e6>0 AND {_OWNED})")
        if not new:
            return []
        waiting = {row["id"] for row in self.not_linked(on)}
        fresh = (on - timedelta(days=FRESH_DAYS)).isoformat()
        linked = []
        for row in new:
            payment_id = int(row["id"])
            try:
                best, clear = self.match(payment_id) if payment_id in waiting and row["date"][:10] >= fresh else ([], False)
                with user_action("Link money back to its expense"), self.db.transaction():
                    if clear:
                        self.set_links(payment_id, best)
                        linked.append(payment_id)
                    self._looked(payment_id, clear)
            except LightningError:
                self._looked(payment_id, False)  # it waits for the person instead
        return linked

    def _looked(self, payment_id: int, linked: bool) -> None:
        with self.db.transaction():
            self.db.execute("INSERT INTO refund_matches(payment_id,linked,looked_at) VALUES (?,?,?) "
                            "ON CONFLICT(payment_id) DO UPDATE SET linked=excluded.linked,looked_at=excluded.looked_at",
                            (payment_id, int(linked), now_iso()))

    def linked_for_you(self) -> list[dict]:
        """The latest refunds Lightning linked by itself, each with the purchases it named."""
        rows = self.db.all(
            "SELECT m.payment_id,t.date FROM refund_matches m JOIN transactions t ON t.id=m.payment_id "
            "WHERE m.linked=1 AND t.status='POSTED' AND EXISTS (SELECT 1 FROM payback_links p WHERE p.payment_id=t.id) "
            "ORDER BY t.date DESC,t.id DESC LIMIT ?", (SHOWN,))
        found = []
        for row in rows:
            links = self.linked(row["payment_id"])
            amount_e6, category_id, day = self.refunds.payment(row["payment_id"])
            found.append({"payment_id": int(row["payment_id"]), "date": day, "amount": from_e6(amount_e6), "links": links,
                          "category_id": category_id, "category": self.categories.get(category_id).name})
        return found

    # ------------------------------------------------------------------ write
    def set_links(self, payment_id: int, expense_ids: list[int]) -> list[dict]:
        """Name exactly these expenses as what the payment pays back (none: it names nothing), in the order they were
        ticked: the last may be paid in part. A kept expense keeps the estimate date chosen for it. Every expense must
        take something, else the choice is refused whole."""
        payment_id = parse_row_id(payment_id, "payment_id")
        wanted = list(dict.fromkeys(parse_row_id(value, "expense_id") for value in expense_ids))
        with self.db.transaction(undo_label="Link money back to its expense"):
            dates = {(row["kind"], int(row["expense_id"])): row["estimate_date_override"] for row in self.db.all(
                "SELECT kind,expense_id,estimate_date_override FROM payback_links WHERE payment_id=? "
                "AND expense_id IS NOT NULL", (payment_id,))}
            self._looked(payment_id, False)
            self.refunds.clear(payment_id)
            self.reimbursements.clear_receipt(payment_id)
            if not wanted:
                return []
            left, category_id, day = self.refunds.payment(payment_id)
            offered = {row["id"]: row for row in self.choices(category_id, day, payment_id, keep=wanted)}
            for expense_id in wanted:
                expense = offered.get(expense_id)
                if expense is None:
                    raise ValidationError("Choose an expense in the same category that is not paid back yet.", "pays_back")
                part = min(left, to_e6(expense["left"]))
                if part <= 0:
                    raise ValidationError("This money is used up before the last expense. Untick one.", "pays_back")
                left -= part
                if expense["claim_id"]:
                    kind, link = "receipt", self.reimbursements.add_receipt(expense["claim_id"], payment_id, from_e6(part))
                else:
                    kind, link = "refund", self.refunds.add(payment_id, expense_id, from_e6(part))
                if dates.get((kind, expense_id)):
                    owner = self.reimbursements if kind == "receipt" else self.refunds
                    owner.set_estimate_date(link["id"], dates[(kind, expense_id)])
            return self.linked(payment_id)

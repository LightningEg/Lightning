"""One-off or usual (owner, 2026-12-29): which purchases to leave out to see what a person usually spends day by day.

A purchase is a one-off when it is big for this person and does not repeat:

- big: at least twice their middle spending day over the 90 days up to the end of its month, and never under ``FLOOR``;
- not repeating: nothing of a similar size (half to double) went to the same payee in the month before or after, nor in
  two other months of the half year around it. With no payee, its category stands in;
- in a category of daily things (food, transport...), only at twice the most ever paid there in the other months, so a
  first big grocery run is not called a one-off.

What the person says wins, nearest first: about the purchase, about one like it (same payee, similar size), about its
category. Then the two answers Budget already has. Nothing the rule finds is stored; this service is the only writer of
``one_off_answers``. Budget, Pace and Safe to spend do not read it."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from lightning.core.dates import fmt_date, now_iso, parse_date, parse_month, today
from lightning.core.errors import NotFoundError, ValidationError
from lightning.core.memo import request_cached
from lightning.core.money import ZERO
from lightning.reporting.spending_parts import SpendingPart, split

FLOOR = Decimal(500)
BIG_DAYS = 90            # how far back the middle spending day is taken
NEAR_DAYS = 190          # how far a repeat is looked for, either side
# Categories Lightning ships that hold daily things: a purchase there has to stand out from the others in it.
DAILY = ("EXP.PERSONAL.FOOD", "EXP.PERSONAL.DINING", "EXP.PERSONAL.TRANSPORT", "EXP.PERSONAL.UTILITIES",
         "EXP.PERSONAL.FEES", "EXP.WORK.TRANSPORT")


@dataclass(frozen=True)
class Purchase:
    transaction_id: int
    category_id: int
    date: str
    payee_id: int | None
    name: str
    amount: Decimal
    one_off: bool = False


def _alike(a: Decimal, b: Decimal) -> bool:
    return a <= b * 2 and b <= a * 2


def _months(day: str) -> int:
    return int(day[:4]) * 12 + int(day[5:7])


class OneOffService:
    def __init__(self, db, reporting, budgets):
        self.db, self.reporting, self.budgets = db, reporting, budgets

    # ------------------------------------------------------------------ what the person said
    def category_answer(self, category_id: int) -> bool | None:
        """True: always a one-off. False: always usual. None: Lightning decides."""
        return self._answers()[1].get(int(category_id))

    def category_answers(self) -> dict[int, bool]:
        return dict(self._answers()[1])

    def set_category(self, category_id: int, one_off: bool | None) -> bool:
        category_id = int(category_id)
        if self.reporting.categories.get(category_id).direction.value == "IN":
            raise ValidationError("Only an expense category can be usual or one-off.")
        return self._save("category_id", category_id, one_off)

    def set_purchase(self, transaction_id: int, one_off: bool) -> bool:
        """What the person says about one purchase. It speaks for later ones like it too: same payee, similar size."""
        transaction_id = int(transaction_id)
        if not self.db.scalar("SELECT 1 FROM transactions WHERE id=? AND status='POSTED'", (transaction_id,)):
            raise NotFoundError("That transaction no longer exists.")
        return self._save("transaction_id", transaction_id, bool(one_off))

    def _save(self, column: str, row_id: int, one_off: bool | None) -> bool:
        now = self.db.scalar(f"SELECT one_off FROM one_off_answers WHERE {column}=?", (row_id,))
        if (None if now is None else bool(now)) == one_off:
            return False
        with self.db.transaction(undo_label="Usual or one-off"):
            if one_off is None:
                self.db.execute(f"DELETE FROM one_off_answers WHERE {column}=?", (row_id,))
            else:
                stamp = now_iso()
                self.db.execute(f"INSERT INTO one_off_answers({column},one_off,created_at,updated_at) VALUES(?,?,?,?) "
                                f"ON CONFLICT({column}) DO UPDATE SET one_off=excluded.one_off,updated_at=excluded.updated_at",
                                (row_id, int(one_off), stamp, stamp))
        return True

    @request_cached
    def _answers(self) -> tuple[dict[int, bool], dict[int, bool]]:
        purchases, categories = {}, {}
        for row in self.db.all("SELECT transaction_id,category_id,one_off FROM one_off_answers ORDER BY updated_at,id"):
            if row["transaction_id"] is not None:
                purchases[int(row["transaction_id"])] = bool(row["one_off"])
            else:
                categories[int(row["category_id"])] = bool(row["one_off"])
        return purchases, categories

    # ------------------------------------------------------------------ which ones are
    def usual(self, source, first: date, last: date, bill_payments) -> SpendingPart:
        """``source``'s spending with the one-offs between two days left out, money back for one of them included."""
        found = {(p.transaction_id, p.category_id) for p in self.purchases(first, last, bill_payments) if p.one_off}
        back = self._money_back({transaction for transaction, _ in found})
        return SpendingPart(source, lambda line: (line["transaction_id"], line["category_id"]) not in found
                            and line["transaction_id"] not in back)

    @request_cached
    def purchases(self, first: date, last: date, bill_payments: tuple) -> tuple[Purchase, ...]:
        """Everyday purchases between two days, largest first, each marked one-off or usual. Bills are never listed."""
        until = min(last + timedelta(days=NEAR_DAYS), today())
        known = self._everyday(first - timedelta(days=NEAR_DAYS + BIG_DAYS), until, bill_payments)
        by_payee, by_category = defaultdict(list), defaultdict(list)
        for p in known:
            by_payee[p.payee_id].append(p)
            by_category[self._broad(p.category_id)].append(p)
        said, about = self._answers()
        outside, counted = self.budgets.outside_plan_ids(), self.budgets.counted_purchase_ids()
        spoken = self._spoken(said)
        days: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for p in known:
            days[p.date] += p.amount
        big: dict[str, Decimal] = {}

        def one_off(p: Purchase) -> bool:
            if p.transaction_id in said:
                return said[p.transaction_id]
            for answer, amount in spoken.get(p.payee_id, ()) if p.payee_id is not None else ():
                if _alike(p.amount, amount):
                    return answer
            for category_id in self._up(p.category_id):
                if category_id in about:
                    return about[category_id]
            if p.transaction_id in outside or p.transaction_id in counted:
                return p.transaction_id in outside
            month = p.date[:7]
            if month not in big:
                big[month] = self._big(days, month)
            if p.amount < big[month]:
                return False
            broad = self._broad(p.category_id)
            like = by_payee[p.payee_id] if p.payee_id is not None else by_category[broad]
            again = {_months(o.date) for o in self._around(p, like) if _alike(p.amount, o.amount)}
            if len(again) > 1 or any(abs(month_ - _months(p.date)) == 1 for month_ in again):  # not money: months
                return False
            if self._code(broad).startswith(DAILY):
                most = max((o.amount for o in self._around(p, by_category[broad])), default=None)
                return most is not None and p.amount >= most * 2
            return True

        start, end = fmt_date(first), fmt_date(last)
        found = [Purchase(p.transaction_id, p.category_id, p.date, p.payee_id, p.name, p.amount, one_off(p))
                 for p in known if start <= p.date <= end]
        return tuple(sorted(found, key=lambda p: (-p.amount, p.transaction_id, p.category_id)))

    # ------------------------------------------------------------------ helpers
    @request_cached
    def _everyday(self, first: date, last: date, bill_payments: tuple) -> tuple[Purchase, ...]:
        """One entry for each purchase and category, bills and money back apart."""
        rows: dict[tuple[int, int], list] = {}
        for line in split(self.reporting, bill_payments)["everyday"].spending_lines(first, last):
            if line["value"] > ZERO:
                rows.setdefault((line["transaction_id"], line["category_id"]), []).append(line)
        return tuple(Purchase(txn, cid, lines[0]["date"], lines[0]["counterparty_id"],
                              lines[0]["counterparty"] or lines[0]["description"] or "",
                              sum((line["value"] for line in lines), ZERO)) for (txn, cid), lines in rows.items())

    @staticmethod
    def _around(p: Purchase, others: list[Purchase]) -> list[Purchase]:
        """The ones in other months, up to half a year either side."""
        day = parse_date(p.date)
        return [o for o in others if o.date[:7] != p.date[:7] and abs((parse_date(o.date) - day).days) <= NEAR_DAYS]

    @staticmethod
    def _big(days: dict[str, Decimal], month: str) -> Decimal:
        end = min(parse_month(month)[1], today())
        start = fmt_date(end - timedelta(days=BIG_DAYS))
        spent = [amount for day, amount in days.items() if start < day <= fmt_date(end)]
        return max(FLOOR, 2 * median(spent)) if spent else FLOOR

    def _spoken(self, said: dict[int, bool]) -> dict[int, list[tuple[bool, Decimal]]]:
        """Each answer about a purchase as its payee and size, the latest answer first."""
        out: dict[int, list[tuple[bool, Decimal]]] = defaultdict(list)
        if not said:
            return out
        marks = ",".join("?" * len(said))
        dates = {int(row["id"]): row["date"] for row in
                 self.db.all(f"SELECT id,date FROM transactions WHERE id IN ({marks})", tuple(said))}
        for transaction_id, answer in reversed(said.items()):
            amounts: dict[int, Decimal] = defaultdict(lambda: ZERO)
            for line in self.reporting.spending_lines(dates[transaction_id], dates[transaction_id]):
                if line["transaction_id"] == transaction_id and line["counterparty_id"] is not None:
                    amounts[line["counterparty_id"]] += line["value"]
            for payee, amount in amounts.items():
                if amount > ZERO:
                    out[payee].append((answer, amount))
        return out

    def _money_back(self, transactions: set[int]) -> set[int]:
        """Refunds that only name purchases in ``transactions``."""
        named: dict[int, set[int]] = defaultdict(set)
        for row in self.db.all("SELECT payment_id,expense_id FROM payback_links WHERE kind='refund'") if transactions else ():
            named[int(row["payment_id"])].add(int(row["expense_id"]))
        return {payment for payment, expenses in named.items() if expenses <= transactions}

    def _up(self, category_id: int | None):
        categories = self.reporting.categories.by_id()
        while category_id:
            yield category_id
            category_id = categories[category_id].parent_id

    @request_cached
    def _code(self, category_id: int) -> str:
        return self.reporting.categories.get(category_id).code

    @request_cached
    def _broad(self, category_id: int) -> int:
        """The second-level category a purchase sits in."""
        code = ".".join(self._code(category_id).split(".")[:3])
        return self.reporting.categories.get_by_code(code).id


__all__ = ("OneOffService", "Purchase")

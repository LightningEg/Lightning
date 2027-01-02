"""Explicit reimbursement claims and their cash receipts.

Claims annotate existing transactions. They never post ledger entries or create cash.
All amounts are stored in the profile's base currency using each ledger line's recorded FX value.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import entry_date, estimate_date_override, now_iso, today
from lightning.core.errors import ConflictError, NotFoundError, ValidationError
from lightning.core.money import check_places, from_e6, to_decimal, to_e6
from lightning.core.refs import parse_row_id
from lightning.database.connection import Database
from lightning.database.currencies import minor_units
from lightning.database.settings import SettingsStore
from lightning.transactions.refunds import linked_refunds_sql

PAIR_WITHIN_DAYS = 90  # how long after an expense its repayment is still offered as a pair


def still_owed(claims: list[dict]) -> Decimal:
    """What these claims together still wait for."""
    return sum((claim["outstanding"] for claim in claims), Decimal(0))


class ReimbursementService:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _id(value, field: str) -> int:
        return parse_row_id(value, field)

    def set_estimate_date(self, link_id: int, estimate_date: str | None) -> None:
        self._require_writable()
        day = estimate_date_override(estimate_date)
        with self.db.transaction(undo_label="Change the date it counts on"):
            row = self.db.one("SELECT estimate_date_override FROM reimbursement_receipts WHERE id=?", (link_id,))
            if row is None:
                raise NotFoundError("This recovery link no longer exists.")
            if row["estimate_date_override"] != day:
                self.db.execute("UPDATE reimbursement_receipts SET estimate_date_override=?,updated_at=? WHERE id=?",
                                (day, now_iso(), link_id))

    def _require_writable(self) -> None:
        if self.db.read_only:
            raise ValidationError("This copy is read-only.")

    def _expense_capacity(self, transaction_id: int) -> dict:
        transaction_id = self._id(transaction_id, "transaction_id")
        return self._expense_capacities([transaction_id])[transaction_id]

    def _expense_capacities(self, transaction_ids: list[int] | None = None) -> dict[int, dict]:
        """Each expense's reimbursable amount, in six reads whatever the count (9I).

        ``None`` reads every posted expense, newest first; a list reads those transactions, whatever they are.
        """
        if transaction_ids is not None and not transaction_ids:
            return {}
        if transaction_ids is None:
            scope, params, order = "t.type='OUT' AND t.status='POSTED'", (), " ORDER BY t.date DESC,t.id DESC"
        else:
            scope, params, order = f"t.id IN ({','.join('?' for _ in transaction_ids)})", tuple(transaction_ids), ""
        transactions = {int(row["id"]): row for row in self.db.all(
            "SELECT t.id,t.ref,t.type,t.date,t.status,t.description,t.counterparty,t.counterparty_id,"
            f"{linked_refunds_sql('t.id')} refund_e6 FROM transactions t WHERE {scope}{order}", params)}
        # Money from others and another owner's lines are not the user's expense.
        shared = {int(row["id"]) for row in self.db.all(
            f"SELECT t.id FROM transactions t WHERE {scope} AND ("
            "EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=t.id) OR "
            "EXISTS (SELECT 1 FROM ledger_entries le WHERE le.transaction_id=t.id AND le.owner_id IS NOT NULL))",
            params)}
        # Owned expense is the user's posted cash outflow, grouped by account/category.
        expense_e6: dict[int, int] = {}
        for row in self.db.all(
                "SELECT le.transaction_id tid,le.account_id,le.category_id,SUM(ABS(le.amount_base_e6)) AS amount_e6 "
                "FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
                f"JOIN financial_assets a ON a.id=le.asset_id WHERE {scope} "
                "AND a.is_cash=1 AND le.effect='OUTFLOW' AND le.owner_id IS NULL "
                "GROUP BY le.transaction_id,le.account_id,le.category_id", params):
            tid = int(row["tid"])
            expense_e6[tid] = expense_e6.get(tid, 0) + int(row["amount_e6"] or 0)
        suggested: dict[int, bool] = {}
        for row in self.db.all(
                "SELECT DISTINCT le.transaction_id tid,c.default_reimbursable FROM transactions t "
                "JOIN ledger_entries le ON le.transaction_id=t.id JOIN categories c ON c.id=le.category_id "
                f"WHERE {scope} AND le.effect='OUTFLOW' AND le.owner_id IS NULL", params):
            tid = int(row["tid"])
            suggested[tid] = suggested.get(tid, False) or bool(row["default_reimbursable"])
        categories: dict[int, list[str]] = {}
        for row in self.db.all(
                "SELECT DISTINCT le.transaction_id tid,c.name FROM transactions t "
                "JOIN ledger_entries le ON le.transaction_id=t.id JOIN categories c ON c.id=le.category_id "
                f"WHERE {scope} AND le.effect='OUTFLOW' AND le.owner_id IS NULL "
                "ORDER BY le.transaction_id,c.name COLLATE NOCASE", params):
            categories.setdefault(int(row["tid"]), []).append(row["name"])
        accounts: dict[int, list[str]] = {}
        for row in self.db.all(
                "SELECT DISTINCT le.transaction_id tid,ac.id,ac.name FROM transactions t "
                "JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id "
                f"JOIN accounts ac ON ac.id=le.account_id WHERE {scope} "
                "AND a.is_cash=1 AND le.effect='OUTFLOW' AND le.owner_id IS NULL "
                "ORDER BY le.transaction_id,ac.name COLLATE NOCASE", params):
            accounts.setdefault(int(row["tid"]), []).append(row["name"])

        result: dict[int, dict] = {}
        for transaction_id in (list(transactions) if transaction_ids is None else transaction_ids):
            transaction = transactions.get(transaction_id)
            nothing = {"transaction_id": transaction_id, "expense_e6": 0, "refund_e6": 0, "net_e6": 0,
                       "eligible": False}
            if not transaction:
                result[transaction_id] = nothing
                continue
            amount_e6 = expense_e6.get(transaction_id, 0)
            if (transaction["type"] != "OUT" or transaction["status"] != "POSTED" or transaction_id in shared or
                    amount_e6 <= 0):
                result[transaction_id] = {**nothing, "transaction": transaction}
                continue
            refund_e6 = int(transaction["refund_e6"])
            net_e6 = max(amount_e6 - refund_e6, 0)
            result[transaction_id] = {
                "transaction_id": transaction_id, "transaction": transaction, "expense_e6": amount_e6,
                "refund_e6": refund_e6, "net_e6": net_e6, "eligible": net_e6 > 0,
                "suggested": suggested.get(transaction_id, False),
                "categories": categories.get(transaction_id, []),
                "accounts": accounts.get(transaction_id, [])}
        return result

    def _receipt_capacity(self, transaction_id: int) -> dict:
        return self._receipt_capacities([transaction_id])[transaction_id]

    def _receipt_capacities(self, transaction_ids: list[int] | None = None) -> dict[int, dict]:
        """Each receipt's owned cash inflow, in two reads whatever the count (9I).

        ``None`` reads every posted money in, newest first; a list reads those transactions, whatever they are.
        """
        if transaction_ids is not None and not transaction_ids:
            return {}
        if transaction_ids is None:
            scope, params, order = "t.type='IN' AND t.status='POSTED'", (), " ORDER BY t.date DESC,t.id DESC"
        else:
            scope, params, order = f"t.id IN ({','.join('?' for _ in transaction_ids)})", tuple(transaction_ids), ""
        transactions = {int(row["id"]): row for row in self.db.all(
            "SELECT t.id,t.ref,t.type,t.date,t.status,t.description,t.counterparty,t.counterparty_id "
            f"FROM transactions t WHERE {scope}{order}", params)}
        amounts = {int(row["tid"]): int(row["amount_e6"] or 0) for row in self.db.all(
            "SELECT le.transaction_id tid,SUM(ABS(le.amount_base_e6)) amount_e6 FROM transactions t "
            "JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id "
            f"WHERE {scope} AND a.is_cash=1 AND le.quantity_e6>0 AND le.effect IN ('INFLOW','OUTFLOW') "
            "AND le.owner_id IS NULL AND COALESCE(le.category_id,0) NOT IN "
            "(SELECT id FROM categories WHERE code='EXP.SYSTEM.CUSTODY') GROUP BY le.transaction_id", params)}
        result: dict[int, dict] = {}
        for transaction_id in (list(transactions) if transaction_ids is None else transaction_ids):
            transaction = transactions.get(transaction_id)
            if not transaction or transaction["type"] != "IN" or transaction["status"] != "POSTED":
                result[transaction_id] = {"transaction_id": transaction_id, "amount_e6": 0, "eligible": False,
                                          "transaction": transaction}
                continue
            amount_e6 = amounts.get(transaction_id, 0)
            result[transaction_id] = {"transaction_id": transaction_id, "transaction": transaction,
                                      "amount_e6": amount_e6, "eligible": amount_e6 > 0}
        return result

    def eligible_expenses(self, transaction_ids: list[int] | None = None) -> list[dict]:
        """Posted expenses with something left to claim, or only the ones named."""
        claimed = {int(row["expense_id"]) for row in self.db.all(
            "SELECT expense_id FROM reimbursement_claims WHERE expense_id IS NOT NULL")}
        expenses = []
        for transaction_id, info in self._expense_capacities(transaction_ids).items():
            if transaction_id in claimed:
                continue
            if info["eligible"]:
                info["max_amount"] = from_e6(info["net_e6"])
                expenses.append(info)
        # Query order is newest first; stable sorting moves suggested categories to the top.
        expenses.sort(key=lambda row: not row.get("suggested", False))
        return expenses

    def _one_claim(self, row) -> dict:
        return self._claim_summaries([row])[0]

    def _claim_summaries(self, rows) -> list[dict]:
        """Every claim with what is left of it, in the same few reads whatever the count."""
        rows, claims = [dict(row) for row in rows], []
        for at in range(0, len(rows), 500):  # SQLite limits a list
            chunk = rows[at:at + 500]
            marks, ids = ",".join("?" for _ in chunk), tuple(row["id"] for row in chunk)
            links: dict[int, list[dict]] = {}
            for link in self.db.all(
                    "SELECT rr.*,t.ref,t.date,t.description,t.counterparty,t.type,t.status "
                    "FROM reimbursement_receipts rr LEFT JOIN transactions t ON t.id=rr.receipt_id "
                    f"WHERE rr.claim_id IN ({marks}) ORDER BY rr.id", ids):
                links.setdefault(int(link["claim_id"]), []).append(dict(link))
            linked = [link for own in links.values() for link in own]
            live = {int(row["link_id"]): int(row["live_e6"]) for row in self.db.all(  # its part of a shared payment
                f"SELECT link_id,live_e6 FROM payback_links WHERE kind='receipt' AND claim_id IN ({marks})", ids)} if linked else {}
            expenses = self._expense_capacities([row["expense_id"] for row in chunk if row["expense_id"] is not None])
            receipts: dict[int, dict] = {}
            paid = list(dict.fromkeys(link["receipt_id"] for link in linked if link["receipt_id"] is not None))
            for start in range(0, len(paid), 500):
                receipts.update(self._receipt_capacities(paid[start:start + 500]))
            claims += [self._claim_summary(row, links.get(row["id"], []), live, expenses, receipts) for row in chunk]
        return claims

    def _claim_summary(self, claim: dict, links: list[dict], live: dict[int, int], expenses: dict[int, dict],
                       receipts: dict[int, dict]) -> dict:
        claim["expected"] = from_e6(claim["expected_e6"])
        expense = expenses[claim["expense_id"]] if claim["expense_id"] is not None else {
            "eligible": False, "net_e6": 0, "transaction": None, "categories": [], "accounts": []}
        expense_limit = min(claim["expected_e6"], int(expense.get("net_e6", 0)))
        refunded_e6 = 0
        if claim["paid_for_work"]:
            refunded_e6 = int(self.db.scalar(
                "SELECT COALESCE(SUM(work_e6),0) FROM work_claim_refund_lines WHERE claim_id=?", (claim["id"],)))
            expense_limit = min(claim["expected_e6"], int(expense.get("expense_e6", 0)))
        current_limit = max(0, expense_limit - refunded_e6)
        receipt_rows = []
        received_e6 = 0
        issues = []
        for link in links:
            link["amount"] = from_e6(link["amount_e6"])
            capacity = receipts[link["receipt_id"]] if link["receipt_id"] is not None else {
                "eligible": False, "amount_e6": 0, "transaction": None}
            valid_e6 = min(live.get(link["id"], 0), int(capacity["amount_e6"])) if capacity["eligible"] else 0
            link["counted"] = from_e6(valid_e6)
            link["issue"] = None
            if not capacity["eligible"]:
                link["issue"] = "Receipt is no longer a posted owned cash inflow."
                issues.append(link["issue"])
            elif valid_e6 < link["amount_e6"]:
                link["issue"] = "Receipt amount changed below the amount linked here."
                issues.append(link["issue"])
            received_e6 += valid_e6
            receipt_rows.append(link)
        txn = expense.get("transaction")
        if claim["expense_id"] is None or not txn or txn["type"] != "OUT" or txn["status"] != "POSTED":
            issues.append("The linked expense is no longer a posted owned expense.")
        elif not expense.get("expense_e6"):
            issues.append("The expense no longer has an eligible owned amount.")
        elif claim["expected_e6"] > int(expense["expense_e6"]):
            issues.append("The expense changed; the claim exceeds its current owned amount.")
        if received_e6 > current_limit:
            issues.append("Linked receipts now exceed the current claim amount.")
        claim.update({"expense": expense.get("transaction"), "current_expense": from_e6(int(expense.get("net_e6", 0))),
                      "categories": expense.get("categories", []), "accounts": expense.get("accounts", []),
                      "receipts": receipt_rows, "received": from_e6(received_e6),
                      "merchant_refund": from_e6(refunded_e6),
                      "outstanding": from_e6(0 if claim["work_closed_on"] else max(current_limit - received_e6, 0)),
                      "over_received": from_e6(max(received_e6 - current_limit, 0)),
                      "issues": issues})
        return claim

    def list_claims(self) -> list[dict]:
        rows = self.db.all(
            "SELECT rc.*,cp.name AS payer_name FROM reimbursement_claims rc "
            "LEFT JOIN counterparties cp ON cp.id=rc.payer_id "
            "ORDER BY CASE WHEN rc.due_date IS NULL THEN 1 ELSE 0 END,rc.due_date,rc.id DESC"
        )
        return self._claim_summaries(rows)

    def available_receipts(self) -> list[dict]:
        used = {int(row["receipt_id"]) for row in self.db.all(
            "SELECT receipt_id FROM reimbursement_receipts WHERE receipt_id IS NOT NULL "
            "UNION SELECT refund_id FROM refund_links")}
        interest = {int(row["transaction_id"]) for row in self.db.all(
            "SELECT transaction_id FROM cd_interest_receipt_links WHERE transaction_id IS NOT NULL")}
        receipts = []
        for transaction_id, info in self._receipt_capacities().items():
            if transaction_id in used or transaction_id in interest:
                continue
            if info["eligible"]:
                info["amount"] = from_e6(info["amount_e6"])
                receipts.append(info)
        return receipts

    def category_recoveries(self, on: date) -> list[dict]:
        """Actual owned cash by expense category. Claims never change these posted totals."""
        rows = self.db.all("""
            SELECT le.category_id, c.active, MAX(le.date) AS latest,
                   SUM(CASE WHEN le.amount_base_e6 < 0 THEN -le.amount_base_e6 ELSE 0 END) AS paid,
                   SUM(CASE WHEN le.amount_base_e6 > 0 THEN le.amount_base_e6 ELSE 0 END) AS returned
            FROM ledger_entries le JOIN transactions t ON t.id = le.transaction_id
            JOIN categories c ON c.id = le.category_id
            JOIN financial_assets a ON a.id = le.asset_id
            WHERE t.status = 'POSTED' AND le.date <= ? AND le.owner_id IS NULL AND a.is_cash = 1
              AND le.effect IN ('INFLOW', 'OUTFLOW') AND c.movement = 'OUTFLOW' AND c.is_system = 0
              AND c.code != 'EXP.SYSTEM.CUSTODY'
            GROUP BY le.category_id
            HAVING returned > 0 OR c.scope = 'WORK' OR c.default_reimbursable = 1
            ORDER BY latest DESC, le.category_id
        """, (on.isoformat(),))
        return [{"category_id": row["category_id"], "active": bool(row["active"]), "paid": from_e6(row["paid"]),
                 "returned": from_e6(row["returned"]), "net": from_e6(row["paid"] - row["returned"])}
                for row in rows]

    def suggested_pairs(self, as_of: date | None = None, *, claims: list[dict] | None = None) -> list[dict]:
        """Reviewable same-category pairs, never automatic settlements or ledger changes.

        An unclaimed expense needs an exact repayment. An explicit claim may accept
        a partial receipt. Payer identity, when known, must agree. Several possible
        expenses or receipts remain choices for the person, never a guessed match.
        """
        on = as_of or today()
        claims = self.list_claims() if claims is None else claims
        settled = {int(row["transaction_id"]) for row in self.db.all(
            "SELECT transaction_id FROM planned_payments WHERE transaction_id IS NOT NULL "
            "UNION SELECT transaction_id FROM loan_extra_payments WHERE transaction_id IS NOT NULL")}
        receipts = [receipt for receipt in self.available_receipts()
                    if receipt["transaction_id"] not in settled and receipt["transaction"]["date"] <= on.isoformat()]
        if not receipts:
            return []
        # Only one owned cash line: split categories/ownership need manual review.
        one_line = ("SELECT le.transaction_id,le.category_id,c.name category_name,t.date,ac.currency,"
                    "ABS(le.amount_base_e6) amount_e6 FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
                    "JOIN financial_assets a ON a.id=le.asset_id "
                    "JOIN categories c ON c.id=le.category_id JOIN accounts ac ON ac.id=le.account_id "
                    "WHERE +t.status='POSTED' AND a.is_cash=1 AND le.owner_id IS NULL AND c.movement='OUTFLOW' AND c.is_system=0 "
                    "AND NOT EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=le.transaction_id) "
                    "AND (SELECT COUNT(*) FROM ledger_entries x WHERE x.transaction_id=le.transaction_id)=1 ")
        facts = {int(row["transaction_id"]): dict(row) for row in self.db.all(one_line + "AND t.type='IN'")}
        by_category: dict[int, list[dict]] = {}
        by_amount: dict[tuple[int, int], list[dict]] = {}
        for receipt in receipts:
            fact = facts.get(receipt["transaction_id"])
            if fact:
                by_category.setdefault(fact["category_id"], []).append(receipt)
                by_amount.setdefault((fact["category_id"], receipt["amount_e6"]), []).append(receipt)
        if not by_category:
            return []
        spent = {int(row["transaction_id"]): dict(row) for row in self.db.all(
            one_line + f"AND t.type='OUT' AND le.category_id IN ({','.join('?' for _ in by_category)})", tuple(by_category))}
        facts.update(spent)
        # Every page's alerts ask this, so only an expense that can pair is measured: one in a receipt's category, paid on
        # its day or up to the limit before it, for the same amount unless some of it came back already.
        returned = {int(row["expense_id"]) for row in self.db.all("SELECT expense_id FROM refund_links")}
        near = []
        for tid, fact in spent.items():
            candidates = by_category[fact["category_id"]] if tid in returned else by_amount.get(
                (fact["category_id"], int(fact["amount_e6"])), ())
            if candidates:
                paid = date.fromisoformat(fact["date"])
                if any(0 <= (date.fromisoformat(receipt["transaction"]["date"]) - paid).days <= PAIR_WITHIN_DAYS
                       for receipt in candidates):
                    near.append(tid)
        expenses = [{"expense_id": info["transaction_id"], "expense": info["transaction"],
                     "outstanding": info["max_amount"], "id": None, "payer_id": None, "issues": []}
                    for info in self.eligible_expenses(near if len(near) <= 900 else None)] if near else []  # SQLite limits a list
        expenses.extend(claim for claim in claims if claim["outstanding"] > 0 and not claim["issues"])
        pairs = []
        for claim in expenses:
            tid = claim["expense_id"]
            fact = facts.get(tid)
            if not fact or not claim["expense"]:
                continue
            first = date.fromisoformat(claim["expense"]["date"])
            last = first + timedelta(days=PAIR_WITHIN_DAYS)
            candidates = (by_category.get(fact["category_id"], []) if claim["id"] is not None else
                          by_amount.get((fact["category_id"], to_e6(claim["outstanding"])), []))
            for receipt in candidates:
                txn = receipt["transaction"]
                if not first.isoformat() <= txn["date"] <= last.isoformat():
                    continue
                if facts[receipt["transaction_id"]]["currency"] != fact["currency"]:
                    continue
                if claim["payer_id"] is not None and claim["payer_id"] != txn["counterparty_id"]:
                    continue
                amount = receipt["amount"]
                if amount > claim["outstanding"] or (claim["id"] is None and amount != claim["outstanding"]):
                    continue
                try:
                    self._money(amount, "amount")
                except ValidationError:
                    continue  # a converted value must still fit the claim's profile-currency precision
                pairs.append({"claim_id": claim["id"], "expense_id": tid, "expense": claim["expense"],
                              "receipt_id": receipt["transaction_id"], "receipt": txn, "amount": amount,
                              "category_id": fact["category_id"], "category_name": fact["category_name"],
                              "payer_id": txn["counterparty_id"]})
        expense_counts: dict[int, int] = {}
        receipt_counts: dict[int, int] = {}
        for pair in pairs:
            expense_counts[pair["expense_id"]] = expense_counts.get(pair["expense_id"], 0) + 1
            receipt_counts[pair["receipt_id"]] = receipt_counts.get(pair["receipt_id"], 0) + 1
        for pair in pairs:
            pair["ambiguous"] = expense_counts[pair["expense_id"]] > 1 or receipt_counts[pair["receipt_id"]] > 1
        return sorted(pairs, key=lambda pair: (pair["ambiguous"], pair["receipt"]["date"], pair["expense_id"],
                                               pair["receipt_id"]))

    def _money(self, value, field):
        """Whole minor units of the profile currency, as every other money field (audit 2026-10-26)."""
        return check_places(to_decimal(value, field), minor_units(SettingsStore(self.db).base_currency), field)

    def create_claim(self, transaction_id: int, expected, payer_id: int | None = None,
                     due_date: str | None = None) -> dict:
        self._require_writable()
        transaction_id = self._id(transaction_id, "transaction_id")
        if payer_id is not None:
            payer_id = self._id(payer_id, "payer_id")
        value = self._money(expected, "expected")
        value_e6 = to_e6(value)
        if value_e6 <= 0:
            raise ValidationError("Enter an expected amount greater than zero.", "expected")
        if due_date:
            try:
                parsed_date = entry_date(date.fromisoformat(str(due_date)))
            except (TypeError, ValueError, ValidationError):
                raise ValidationError("Enter a valid due date.", "due_date") from None
            if str(due_date) != parsed_date.isoformat():
                raise ValidationError("Enter a valid due date.", "due_date")
            due_date = parsed_date.isoformat()
        try:
            with self.db.transaction(undo_label="Create reimbursement claim"):
                expense = self._expense_capacity(int(transaction_id))
                if not expense["eligible"]:
                    raise ValidationError("Choose an expense of yours that is not fully paid back yet.",
                                          "transaction_id")
                if value_e6 > int(expense["net_e6"]):
                    raise ValidationError("That is more than you paid for this expense.", "expected")
                if payer_id is not None and not self.db.scalar(
                        "SELECT 1 FROM counterparties WHERE id=? AND active=1", (payer_id,)):
                    raise ValidationError("Choose an active saved payee.", "payer_id")
                now = now_iso()
                cur = self.db.execute(
                    "INSERT INTO reimbursement_claims(expense_id,expected_e6,payer_id,due_date,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?)", (transaction_id, value_e6, payer_id, due_date, now, now),
                )
        except self.db.IntegrityError:
            raise ConflictError("This expense already has a reimbursement claim.", "transaction_id") from None
        row = self.db.one(
            "SELECT rc.*,cp.name AS payer_name FROM reimbursement_claims rc "
            "LEFT JOIN counterparties cp ON cp.id=rc.payer_id WHERE rc.id=?", (cur.lastrowid,),
        )
        return self._one_claim(row)

    def create_work_claim(self, transaction_id: int, expected=None, payer_id: int | None = None):
        """Use the posted base-currency expense for the default, including foreign account payments."""
        self._require_writable()
        with self.db.transaction(undo_label="Create work claim"):
            if expected is None:
                expected = from_e6(self._expense_capacity(transaction_id)["net_e6"])
            claim = self.create_claim(transaction_id, expected, payer_id)
            self.mark_paid_for_work(claim["id"])
            return claim | {"paid_for_work": 1}

    def mark_paid_for_work(self, claim_id: int):
        self._require_writable()
        with self.db.transaction(undo_label="Mark paid for work"):
            if not self.db.execute("UPDATE reimbursement_claims SET paid_for_work=1,updated_at=? WHERE id=?",
                                   (now_iso(), claim_id)).rowcount:
                raise NotFoundError("Reimbursement claim not found.")

    def close_work_claim(self, claim_id: int, on: str):
        self._require_writable()
        day = date.fromisoformat(on)
        with self.db.transaction(undo_label="Close work claim"):
            row = self.db.one("SELECT * FROM reimbursement_claims WHERE id=? AND paid_for_work=1", (claim_id,))
            if not row:
                raise NotFoundError("Work claim not found.")
            claim = self._one_claim(row)
            if claim["issues"] or day > today() or day.isoformat() < max(
                    [claim["expense"]["date"]] + [r["date"] for r in claim["receipts"]]):
                raise ValidationError("Check the expense and its receipts before closing this claim.")
            if not row["work_closed_on"]:
                self.db.execute("UPDATE reimbursement_claims SET work_closed_on=?,updated_at=? WHERE id=?",
                                (day.isoformat(), now_iso(), claim_id))

    def sms_work_matches(self):
        """Posted SMS deposits that could settle an open work claim. A person chooses the allocation."""
        if not self.db.scalar("SELECT 1 FROM reimbursement_claims WHERE paid_for_work=1 AND work_closed_on IS NULL LIMIT 1"):
            return []
        ids = {r[0] for r in self.db.all(
            "SELECT DISTINCT r.transaction_id FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
            "JOIN transactions t ON t.id=r.transaction_id WHERE b.file_name LIKE 'SMS %' AND t.type='IN' "
            "AND r.status IN ('LINKED','POSTED') AND t.status='POSTED'")}
        claims = [c for c in self.list_claims() if c["paid_for_work"] and c["outstanding"] and not c["issues"]]
        suggested = {(p["claim_id"], p["receipt_id"]) for p in self.suggested_pairs(claims=claims)}
        matches = []
        for receipt in self.available_receipts():
            if receipt["transaction_id"] not in ids:
                continue
            txn = receipt["transaction"]
            for claim in claims:
                same_payer = claim["payer_id"] is not None and claim["payer_id"] == txn["counterparty_id"]
                if claim["expense"]["date"] <= txn["date"] and (
                        same_payer or (claim["id"], txn["id"]) in suggested):
                    matches.append({"claim": claim, "receipt": txn, "amount": min(receipt["amount"], claim["outstanding"])})
        return matches

    def work_period(self, start, end):
        """Personal cost for the purchase period, with outstanding measured at the end of the period."""
        first, last = str(start), str(end)
        rows = self.db.all(
            "SELECT rc.id,rc.expected_e6,rc.work_closed_on,t.date,t.ref,t.description,t.counterparty,"
            "SUM(CASE WHEN w.kind='expense' THEN -w.amount_e6 ELSE 0 END) excluded,"
            "SUM(CASE WHEN w.kind IN ('receipt','refund') AND w.date<=? THEN w.amount_e6 ELSE 0 END) recovered,"
            "SUM(CASE WHEN w.kind='receipt' AND w.date BETWEEN ? AND ? THEN w.amount_e6 ELSE 0 END) repaid,"
            "SUM(CASE WHEN w.kind='refund' AND w.date BETWEEN ? AND ? THEN w.amount_e6 ELSE 0 END) refunded,"
            "(SELECT SUM(-le.amount_base_e6) FROM ledger_entries le JOIN financial_assets a ON a.id=le.asset_id "
            "WHERE le.transaction_id=t.id AND a.is_cash=1 AND le.effect='OUTFLOW' AND le.owner_id IS NULL) capacity "
            "FROM reimbursement_claims rc JOIN transactions t ON t.id=rc.expense_id "
            "JOIN work_claim_allocations w ON w.claim_id=rc.id WHERE t.date<=? GROUP BY rc.id ORDER BY t.date,rc.id",
            (last, first, last, first, last, last))
        result = []
        for row in rows:
            owed = 0 if row["work_closed_on"] and row["work_closed_on"] <= last else max(
                0, min(row["expected_e6"], row["capacity"]) - row["recovered"])
            excluded = row["excluded"] if row["date"] >= first else 0
            if owed or excluded or row["repaid"] or row["refunded"]:
                result.append(dict(row) | {"owed": from_e6(owed), "excluded": from_e6(excluded),
                                           "repaid": from_e6(row["repaid"]), "refunded": from_e6(row["refunded"])})
        return result

    def expected_back(self, category_ids, start, end) -> Decimal:
        """NF-12AK5: what personal claims on purchases in these categories, counted between start and end, still expect
        back today. A claim's outstanding (its expected amount, never more than the purchase, less the receipts linked
        to it) is shared across the purchase's categories by their amounts. Work claims (NF-12AM) are already out of
        personal spending and are left out here, so nothing is counted twice."""
        wanted = {int(cid) for cid in category_ids}
        if not wanted:
            return Decimal(0)
        rows = self.db.all(
            "SELECT rc.id,rc.expected_e6,le.category_id,SUM(-le.amount_base_e6) line_e6,"
            f"{linked_refunds_sql('t.id')} refund_e6,"
            "(SELECT COALESCE(SUM(p.live_e6),0) FROM payback_links p JOIN transactions r "
            " ON r.id=p.payment_id WHERE p.kind='receipt' AND p.claim_id=rc.id AND r.status='POSTED') received_e6 "
            "FROM reimbursement_claims rc JOIN transactions t ON t.id=rc.expense_id "
            "LEFT JOIN budget_estimate_dates d ON d.transaction_id=t.id "
            "JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id "
            "WHERE rc.paid_for_work=0 AND t.type='OUT' AND t.status='POSTED' "
            "AND COALESCE(d.estimate_date,t.date) BETWEEN ? AND ? "  # in the month its purchase counts, as Paid does
            "AND a.is_cash=1 AND le.effect='OUTFLOW' AND le.owner_id IS NULL AND le.category_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=t.id) "
            "GROUP BY rc.id,le.category_id", (str(start)[:10], str(end)[:10]))
        claims: dict[int, dict] = {}
        for row in rows:
            claim = claims.setdefault(int(row["id"]), {"expected": int(row["expected_e6"]),
                                                       "received": int(row["received_e6"]),
                                                       "refunded": int(row["refund_e6"]), "lines": {}})
            claim["lines"][int(row["category_id"])] = int(row["line_e6"] or 0)
        total_e6 = 0
        for claim in claims.values():
            cost = sum(claim["lines"].values())
            outstanding = max(min(claim["expected"], cost - claim["refunded"]) - claim["received"], 0)
            share = sum(amount for cid, amount in claim["lines"].items() if cid in wanted)
            if outstanding and cost and share:
                total_e6 += outstanding * share // cost
        return from_e6(total_e6)

    def link_receipt(self, claim_id: int, transaction_id: int, amount) -> dict:
        self._require_writable()
        claim_id = self._id(claim_id, "claim_id")
        transaction_id = self._id(transaction_id, "receipt_id")
        value = self._money(amount, "amount")
        value_e6 = to_e6(value)
        if value_e6 <= 0:
            raise ValidationError("Enter a receipt amount greater than zero.", "amount")
        try:
            with self.db.transaction(undo_label="Link reimbursement receipt"):
                claim = self.db.one("SELECT * FROM reimbursement_claims WHERE id=?", (claim_id,))
                if not claim:
                    raise NotFoundError("Reimbursement claim not found.")
                expense = self._expense_capacity(claim["expense_id"]) if claim["expense_id"] is not None else {"eligible": False}
                if not expense["eligible"]:
                    raise ValidationError("This expense changed. Open it and check it, then link the money.")
                if self.db.scalar("SELECT 1 FROM cd_interest_receipt_links WHERE transaction_id=?", (transaction_id,)):
                    raise ValidationError("This receipt is already matched to certificate interest.")
                if self.db.scalar("SELECT 1 FROM refund_links WHERE refund_id=?", (transaction_id,)):
                    raise ConflictError("This money is already linked to a purchase as a refund.", "receipt_id")
                receipt = self._receipt_capacity(transaction_id)
                if not receipt["eligible"]:
                    raise ValidationError("Choose money that came into one of your accounts.", "receipt_id")
                if self.db.scalar("SELECT 1 FROM reimbursement_receipts WHERE receipt_id=?", (transaction_id,)):
                    raise ConflictError("This receipt is already linked to a reimbursement claim.", "receipt_id")
                summary = self._one_claim(claim)
                if value_e6 > to_e6(summary["outstanding"]):
                    raise ValidationError("That is more than you are still owed for this expense.", "amount")
                if value_e6 > int(receipt["amount_e6"]):
                    raise ValidationError("That is more than the money that came in.", "amount")
                now = now_iso()
                cur = self.db.execute(
                    "INSERT INTO reimbursement_receipts(claim_id,receipt_id,amount_e6,created_at,updated_at) "
                    "VALUES (?,?,?,?,?)", (claim_id, transaction_id, value_e6, now, now),
                )
        except self.db.IntegrityError:
            raise ConflictError("This receipt is already linked to a reimbursement claim.", "receipt_id") from None
        return {"id": int(cur.lastrowid), "claim_id": claim_id, "receipt_id": transaction_id,
                "amount": from_e6(value_e6)}

    def add_receipt(self, claim_id: int, transaction_id: int, amount) -> dict:
        """A claim's part of a payment, inside `PayBacks.set_links`, which has already shared the money out."""
        self._require_writable()
        if self.db.scalar("SELECT 1 FROM cd_interest_receipt_links WHERE transaction_id=?", (transaction_id,)):
            raise ValidationError("This receipt is already matched to certificate interest.")
        now = now_iso()
        cur = self.db.execute(
            "INSERT INTO reimbursement_receipts(claim_id,receipt_id,amount_e6,created_at,updated_at) VALUES (?,?,?,?,?)",
            (claim_id, transaction_id, to_e6(self._money(amount, "amount")), now, now))
        return {"id": int(cur.lastrowid)}

    def clear_receipt(self, transaction_id: int) -> None:
        """Take this money off every claim it paid, inside the caller's transaction."""
        self._require_writable()
        self.db.execute("DELETE FROM reimbursement_receipts WHERE receipt_id=?", (transaction_id,))

    def link_dated_receipt(self, claim_id, transaction_id, amount, estimate_date):
        with self.db.transaction(undo_label="Link reimbursement receipt"):
            link = self.link_receipt(claim_id, transaction_id, amount)
            self.set_estimate_date(link["id"], estimate_date)
            return link

    def unlink_receipt(self, claim_id: int, link_id: int) -> None:
        self._require_writable()
        claim_id = self._id(claim_id, "claim_id")
        link_id = self._id(link_id, "link_id")
        with self.db.transaction(undo_label="Unlink reimbursement receipt"):
            cur = self.db.execute("DELETE FROM reimbursement_receipts WHERE id=? AND claim_id=?", (link_id, claim_id))
            if cur.rowcount == 0:
                raise NotFoundError("Linked receipt not found.")

    def delete_claim(self, claim_id: int) -> None:
        self._require_writable()
        claim_id = self._id(claim_id, "claim_id")
        with self.db.transaction(undo_label="Delete reimbursement claim"):
            cur = self.db.execute("DELETE FROM reimbursement_claims WHERE id=?", (claim_id,))
            if cur.rowcount == 0:
                raise NotFoundError("Reimbursement claim not found.")

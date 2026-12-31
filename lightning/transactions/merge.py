"""Preview and safely merge two entries of one payment: two ordinary cash entries, or (BT-12BE) a payment and the
investment it bought or came from, where the investment is always the one kept."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date

from lightning.accounts.domain import AccountType
from lightning.core.errors import NotFoundError, ValidationError
from lightning.core.memo import request_cached
from lightning.core.refs import DocType
from .domain import TxnStatus
from .tags import tags_in


ALLOWED_DEPENDENCIES = {"ledger_entries", "bank_import_rows", "planned_payments", "reopened_payment_matches", "reserve_transaction_links"}
# A payment an investment replaces carries only its bank lines over; a bill or a goal it paid stays the person's to unlink.
INVESTMENT_DEPENDENCIES = {"ledger_entries", "bank_import_rows"}
ORDINARY = {DocType.IN, DocType.OUT, DocType.TRF}


@request_cached
def _fk_columns(db) -> dict[str, list[str]]:
    """Every table and column that points at a transaction. Asked for each pair a list offers, read once."""
    result = {}
    for table_row in db.all("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        table = table_row["name"]
        for fk in db.all(f'PRAGMA foreign_key_list("{table}")'):
            if fk["table"] == "transactions":
                result.setdefault(table, []).append(fk["from"])
    return result


@dataclass(frozen=True)
class MergePreview:
    keep: object
    drop: object
    fingerprint: str
    dependencies: tuple[str, ...]


class MergeService:
    def __init__(self, transactions):
        self.tx = transactions
        self.db = transactions.db

    def preview(self, keep_id: int, drop_id: int) -> MergePreview:
        keep, drop = self._validate_pair(keep_id, drop_id)
        return MergePreview(keep, drop, self._fingerprint(keep.id, drop.id),
                            tuple(self._dependency_summary(drop.id)))

    def merge(self, keep_id: int, drop_id: int, fingerprint: str):
        if not fingerprint:
            raise ValidationError("Review the merge preview before confirming.")
        with self.db.transaction(undo_label="Merge duplicate transactions"):
            current = self.preview(keep_id, drop_id)
            if current.fingerprint != fingerprint:
                raise ValidationError("These entries changed. Check them again before merging.")
            keep, drop = current.keep, current.drop
            keep_id, drop_id = keep.id, drop.id
            self._preserve_header_and_categories(keep, drop)
            self._move_supported_links(keep_id, drop_id)
            self.tx.void(drop_id, f"Merged into {keep.ref}")
            self.tx.audit.record("transaction", keep_id, "merge", f"Merged duplicate {drop.ref} into {keep.ref}")
        return self.tx.get(keep_id)

    def can_be_taken_over(self, payment) -> bool:
        """Whether an investment may stand in for this payment: nothing but bank lines tied to it, in open history."""
        try:
            self._check_dependencies(None, payment.id, INVESTMENT_DEPENDENCIES)
        except ValidationError:
            return False
        return not payment.is_void and len(self._cash_moves(payment)) == 1 and not self._is_reconciled(payment.id)

    def record_instead(self, payment_id: int, post):
        """Record an investment in place of the payment already in the ledger for it; ``post`` records it.

        The payment steps aside first: its money has already left the account, so the purchase would otherwise be
        refused for cash the account no longer has. It is back before the merge, which checks the pair and voids it.
        """
        payment = self.tx.get(payment_id)
        if payment is None or payment.is_void:
            raise ValidationError("These entries changed. Check them again before merging.")
        with self.db.transaction():
            self.tx.repo.set_status(payment.id, TxnStatus.VOID)
            investment = post()
            self.tx.repo.set_status(payment.id, payment.status)
            return self.merge(investment.id, payment.id, self.preview(investment.id, payment.id).fingerprint)

    def moves_an_investment(self, txn) -> bool:
        """A purchase or sale of an investment, or a transfer to or from a broker's cash."""
        if txn.type in (DocType.BUY, DocType.SEL):
            return True
        return txn.type == DocType.TRF and any(
            self.tx.accounts.get(line.account_id).account_type == AccountType.BROKERAGE for line in txn.lines)

    def _investment_first(self, keep, drop):
        """(investment, payment) when the pair is one money movement recorded as both; None for two ordinary entries."""
        for investment, payment in ((keep, drop), (drop, keep)):
            if payment.type in (DocType.IN, DocType.OUT) and self.moves_an_investment(investment):
                return investment, payment
        return None

    def _cash_moves(self, txn) -> dict:
        """What the entry does to each cash balance: {(account, asset, owner): millionths}."""
        moves: dict[tuple[int, int, int], int] = {}
        for row in self.db.all(
                "SELECT le.account_id,le.asset_id,le.quantity_e6,le.owner_id FROM ledger_entries le "
                "JOIN financial_assets fa ON fa.id=le.asset_id WHERE le.transaction_id=? AND fa.is_cash=1", (txn.id,)):
            key = (int(row["account_id"]), int(row["asset_id"]), int(row["owner_id"] or 0))
            moves[key] = moves.get(key, 0) + int(row["quantity_e6"])
        return moves

    def _validate_pair(self, keep_id, drop_id):
        if any(isinstance(value, bool) or not isinstance(value, int) or
               not 1 <= value <= 2**63 - 1 for value in (keep_id, drop_id)):
            raise ValidationError("Choose two valid transactions.")
        if keep_id == drop_id:
            raise ValidationError("Choose two different transactions.")
        keep = self.tx.get(keep_id)
        drop = self.tx.get(drop_id)
        if keep is None or drop is None:
            raise NotFoundError("Transaction not found.")
        pair = self._investment_first(keep, drop)
        for txn in (keep, drop):
            if txn.is_void:
                raise ValidationError("Only active transactions can be merged.")
            if pair is None and txn.type not in ORDINARY:
                raise ValidationError("Only ordinary money in, money out, and transfer entries can be merged.")
        if abs((date.fromisoformat(keep.date) - date.fromisoformat(drop.date)).days) > 7:
            raise ValidationError("Transactions must be dated within seven days of each other.")
        if pair is None:
            keep_sig = self._cash_signature(keep)
            same = keep_sig and keep_sig == self._cash_signature(drop)
        else:
            keep, drop = pair
            keep_id, drop_id = keep.id, drop.id
            paid = self._cash_moves(drop)
            same = len(paid) == 1 and paid.items() <= self._cash_moves(keep).items()
        if not same:
            raise ValidationError("These transactions do not have identical cash effects.")
        if self._is_reconciled(keep_id) or self._is_reconciled(drop_id):
            raise ValidationError("Unlock the checked account history before merging these transactions.")
        refs = {txn_id: self.db.scalar(
            "SELECT COUNT(*) FROM bank_import_rows WHERE transaction_id=? AND bank_reference IS NOT NULL AND trim(bank_reference)<>''",
            (txn_id,)) for txn_id in (keep_id, drop_id)}
        if pair is None and bool(refs[keep_id]) != bool(refs[drop_id]) and not refs[keep_id]:
            keep, drop = drop, keep
            keep_id, drop_id = keep.id, drop.id
        self._check_dependencies(keep_id, drop_id, ALLOWED_DEPENDENCIES if pair is None else INVESTMENT_DEPENDENCIES)
        self._check_link_collisions(keep_id, drop_id)
        return keep, drop

    def _cash_signature(self, txn):
        rows = self.db.all(
            "SELECT le.account_id,le.asset_id,le.quantity_e6,le.effect,le.owner_id,fa.is_cash "
            "FROM ledger_entries le JOIN financial_assets fa ON fa.id=le.asset_id WHERE le.transaction_id=?",
            (txn.id,))
        if not rows or any(not row["is_cash"] for row in rows):
            return ()
        return tuple(sorted((int(r["account_id"]), int(r["asset_id"]), int(r["quantity_e6"]),
                             r["effect"], int(r["owner_id"] or 0)) for r in rows))

    def _is_reconciled(self, txn_id):
        return bool(self.db.scalar(
            "SELECT 1 FROM ledger_entries le JOIN reconciled_through r ON r.account_id=le.account_id "
            "WHERE le.transaction_id=? AND le.date<=r.date LIMIT 1", (txn_id,)))

    def _dependency_summary(self, txn_id):
        links = []
        for table, columns in _fk_columns(self.db).items():
            for col in columns:
                count = self.db.scalar(f'SELECT COUNT(*) FROM "{table}" WHERE "{col}"=?', (txn_id,)) or 0
                if count:
                    links.append(f"{table}:{count}")
        return links

    def _check_dependencies(self, keep_id, drop_id, allowed):
        for table, columns in _fk_columns(self.db).items():
            if table not in allowed:
                for col in columns:
                    if self.db.scalar(f'SELECT 1 FROM "{table}" WHERE "{col}"=? LIMIT 1', (drop_id,)):
                        raise ValidationError("Other entries are linked to this one. Unlink them first.")

    def _check_link_collisions(self, keep_id, drop_id):
        linked = int(self.db.scalar("SELECT COALESCE(SUM(amount_e6),0) FROM reserve_transaction_links "
                                    "WHERE transaction_id IN (?,?)", (keep_id, drop_id)) or 0)
        if linked:
            capacity = int(self.db.scalar("SELECT COALESCE(-SUM(amount_base_e6),0) FROM ledger_entries "
                                         "WHERE transaction_id=? AND effect='OUTFLOW' AND owner_id IS NULL",
                                         (keep_id,)) or 0)
            if linked > capacity:
                raise ValidationError("The goals linked to these entries add up to more than the expense. Unlink one first.")
        if self.db.scalar(
            "SELECT 1 FROM bank_import_rows d JOIN bank_import_rows k ON k.batch_id=d.batch_id "
            "AND k.account_id=d.account_id WHERE d.transaction_id=? AND k.transaction_id=? "
            "AND d.status IN ('POSTED','LINKED') AND k.status IN ('POSTED','LINKED') LIMIT 1",
            (drop_id, keep_id)):
            raise ValidationError("Both transactions are already linked to the same imported account row batch.")
        if self.db.scalar("SELECT 1 FROM planned_payments WHERE transaction_id=?", (drop_id,)) and \
                self.db.scalar("SELECT 1 FROM planned_payments WHERE transaction_id=?", (keep_id,)):
            raise ValidationError("Both transactions are linked to planned payments. Resolve those links first.")
        if self.db.scalar(
            "SELECT 1 FROM reserve_transaction_links d JOIN reserve_transaction_links k ON k.reserve_id=d.reserve_id "
            "WHERE d.transaction_id=? AND k.transaction_id=? LIMIT 1", (drop_id, keep_id)):
            raise ValidationError("Both entries are linked to the same goal. Unlink one first.")

    def _fingerprint(self, keep_id, drop_id):
        tables = ["transactions", "ledger_entries", "bank_import_rows", "planned_payments",
                  "reserve_transaction_links"]
        snapshot = {}
        for table in tables:
            if table == "transactions":
                rows = self.db.all("SELECT * FROM transactions WHERE id IN (?,?) ORDER BY id", (keep_id, drop_id))
            elif table == "ledger_entries":
                rows = self.db.all("SELECT * FROM ledger_entries WHERE transaction_id IN (?,?) ORDER BY transaction_id,line_no",
                                   (keep_id, drop_id))
            elif table == "bank_import_rows":
                rows = self.db.all("SELECT * FROM bank_import_rows WHERE transaction_id IN (?,?) ORDER BY id",
                                   (keep_id, drop_id))
            elif table == "planned_payments":
                rows = self.db.all("SELECT * FROM planned_payments WHERE transaction_id IN (?,?) ORDER BY id",
                                   (keep_id, drop_id))
            else:
                rows = self.db.all("SELECT * FROM reserve_transaction_links WHERE transaction_id IN (?,?) ORDER BY id",
                                   (keep_id, drop_id))
            snapshot[table] = [dict(row) for row in rows]
        reopened = [dict(row) for row in self.db.all(
            "SELECT * FROM reopened_payment_matches WHERE transaction_id IN (?,?) "
            "ORDER BY planned_item_id,due_date,transaction_id", (keep_id, drop_id))]
        if reopened:
            snapshot["reopened_payment_matches"] = reopened
        snapshot["other_links"] = self._dependency_summary(drop_id)
        packed = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(packed.encode("utf-8")).hexdigest()

    def _preserve_header_and_categories(self, keep, drop):
        header = self.db.one("SELECT counterparty_id FROM transactions WHERE id=?", (keep.id,))
        dropped = self.db.one("SELECT counterparty_id FROM transactions WHERE id=?", (drop.id,))
        cp = keep.counterparty or drop.counterparty
        cp_id = header["counterparty_id"] if keep.counterparty else dropped["counterparty_id"] or header["counterparty_id"]
        notes = keep.notes or drop.notes
        if keep.notes and drop.notes:
            missing_tags = [tag for tag in tags_in(drop.notes) if tag not in tags_in(keep.notes)]
            if missing_tags:
                notes = f"{keep.notes.rstrip()} {' '.join('#' + tag for tag in missing_tags)}".strip()
        if cp != keep.counterparty or cp_id != header["counterparty_id"] or notes != keep.notes:
            self.db.execute("UPDATE transactions SET counterparty=?,counterparty_id=?,notes=?,updated_at=datetime('now') WHERE id=?",
                            (cp, cp_id, notes, keep.id))
        if self._investment_first(keep, drop):
            return  # an investment's cash line has no category to fill
        keep_lines = self.db.all("SELECT id,account_id,asset_id,quantity_e6,effect,owner_id,category_id FROM ledger_entries "
                                 "WHERE transaction_id=? ORDER BY line_no", (keep.id,))
        drop_lines = self.db.all("SELECT account_id,asset_id,quantity_e6,effect,owner_id,category_id FROM ledger_entries "
                                 "WHERE transaction_id=? ORDER BY line_no", (drop.id,))
        grouped = {}
        for row in drop_lines:
            sig = (row["account_id"], row["asset_id"], row["quantity_e6"], row["effect"], row["owner_id"])
            grouped.setdefault(sig, []).append(row["category_id"])
        seen = {}
        for row in keep_lines:
            sig = (row["account_id"], row["asset_id"], row["quantity_e6"], row["effect"], row["owner_id"])
            pos = seen.get(sig, 0)
            seen[sig] = pos + 1
            incoming = grouped[sig][pos]
            if row["category_id"] is None and incoming is not None:
                # Duplicate signature lines with different categories are too ambiguous to transfer.
                if len(set(grouped[sig])) > 1:
                    raise ValidationError("Categories on matching split lines are ambiguous; resolve them before merging.")
                self.db.execute("UPDATE ledger_entries SET category_id=? WHERE id=?", (incoming, row["id"]))

    def _move_supported_links(self, keep_id, drop_id):
        self.db.execute("UPDATE bank_import_rows SET transaction_id=? WHERE transaction_id=?", (keep_id, drop_id))
        self.db.execute("UPDATE planned_payments SET transaction_id=? WHERE transaction_id=?", (keep_id, drop_id))
        self.db.execute("INSERT OR IGNORE INTO reopened_payment_matches(planned_item_id,due_date,transaction_id) "
                        "SELECT planned_item_id,due_date,? FROM reopened_payment_matches WHERE transaction_id=?",
                        (keep_id, drop_id))
        self.db.execute("DELETE FROM reopened_payment_matches WHERE transaction_id=?", (drop_id,))
        self.db.execute("UPDATE reserve_transaction_links SET transaction_id=? WHERE transaction_id=?", (keep_id, drop_id))

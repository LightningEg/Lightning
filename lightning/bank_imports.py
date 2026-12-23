"""Reviewed, idempotent bank CSV imports into the transaction ledger."""

from __future__ import annotations

from copy import deepcopy
import hashlib
from threading import local
import json
from decimal import Decimal

from lightning.core.dates import now_iso, today
from lightning.core.errors import ConflictError, LightningError, NotFoundError, ValidationError
from lightning.core.money import from_e6

# Re-export the original helpers for the UI, journal capture and existing callers.
from lightning.bank_import_rows import (INTERNAL_WORDS as INTERNAL_WORDS, MAX_BYTES as MAX_BYTES, OPTIONAL, REQUIRED, SEPARATE_AMOUNT_FIELDS, HEADER_ALIASES, direction_sign, normalize_header,
                                          _amount as _amount, _date as _date, _decimal_amount as _decimal_amount,
                                          _separate_amount as _separate_amount, decode_csv, is_internal as is_internal)
from lightning.bank_import_proposals import ImportProposals, LINK_WINDOW_DAYS as LINK_WINDOW_DAYS
from lightning.bank_import_posting import ImportPoster
from lightning.bank_import_parsing import normalize_rows
from lightning.database.settings import SettingsStore
from lightning.import_profile import profile_dates


class _ImportReviewRequired(Exception):
    """Abort the whole import while returning row-level validation errors."""

    def __init__(self, errors):
        self.errors = errors


class BankImportService:
    def __init__(self, db, accounts, categories, counterparties, transactions, money_from_others=None, reserves=None,
                 rules=None):
        self.db, self.accounts, self.categories = db, accounts, categories
        self.counterparties, self.transactions = counterparties, transactions
        self.money_from_others = money_from_others
        self.reserves = reserves
        self.rules = rules
        self._review = local()
        self._poster = ImportPoster(db, accounts, categories, counterparties, transactions, money_from_others, reserves, rules)

    def first_pending_review(self):
        """Earliest staged import row still requiring a decision."""
        return self.db.one(
            "SELECT r.id,r.batch_id,r.row_number,r.raw_json,b.account_id,b.file_name,b.created_at "
            "FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
            "WHERE r.status='REVIEW' ORDER BY r.id LIMIT 1"
        )

    def history(self, limit: int = 20) -> list[dict]:
        """Recent statements, newest first, with how many entries each one created that are still posted."""
        return [dict(r) for r in self.db.all(
            "SELECT b.id, b.account_id, b.file_name, b.status, b.created_at, b.posted_at, a.name AS account,"
            " (SELECT COUNT(*) FROM bank_import_rows r JOIN transactions t ON t.id=r.transaction_id"
            "  WHERE r.batch_id=b.id AND r.status='POSTED' AND t.source='IMPORT' AND t.status='POSTED') AS live"
            " FROM bank_import_batches b JOIN accounts a ON a.id=b.account_id ORDER BY b.id DESC LIMIT ?", (limit,))]

    def has_posted_import(self, account_id: int) -> bool:
        """True once a statement into this account has been posted: later imports are not the first one."""
        return bool(self.db.one("SELECT 1 FROM bank_import_batches WHERE account_id=? AND status='POSTED' LIMIT 1", (account_id,)))

    def source_header(self, batch_id: int) -> list[str]:
        """The statement's own column names, as the file had them (names only, never a row's values)."""
        row = self.db.one("SELECT raw_json FROM bank_import_rows WHERE batch_id=? ORDER BY row_number LIMIT 1", (batch_id,))
        return [key for key in json.loads(row["raw_json"])["raw"] if key != "__line__"] if row else []

    def created_transactions(self, batch_id: int) -> list[int]:
        """The entries a statement created (not the ones it only linked to), still in the books: what undo removes."""
        return [int(r["transaction_id"]) for r in self.db.all(
            "SELECT r.transaction_id FROM bank_import_rows r JOIN transactions t ON t.id=r.transaction_id"
            " WHERE r.batch_id=? AND r.status='POSTED' AND t.source='IMPORT' AND t.status='POSTED'", (batch_id,))]

    def waiting_all(self) -> list[dict]:
        """Every statement with rows still waiting for a decision, oldest first, with its first waiting row."""
        return [dict(row) for row in self.db.all(
            "SELECT w.*,f.row_number AS first_row_number,f.raw_json AS first_raw_json FROM ("
            "SELECT b.id AS batch_id,b.account_id,b.file_name,b.created_at,COUNT(r.id) AS waiting,"
            "MIN(r.id) AS first_row_id FROM bank_import_batches b "
            "JOIN bank_import_rows r ON r.batch_id=b.id AND r.status='REVIEW' GROUP BY b.id) w "
            "JOIN bank_import_rows f ON f.id=w.first_row_id ORDER BY w.first_row_id")]

    def suggested_mapping(self, account_id: int, headers: list[str], rows: list[dict] | None = None) -> dict[str, str]:
        """Return saved or best-effort column matches for the reviewable map step."""
        saved = self.saved_mapping(account_id, headers)
        if saved:
            return saved
        normalized = {header: normalize_header(header) for header in headers}
        aliases = HEADER_ALIASES
        result = {}
        for target, names in aliases.items():
            found = next((header for header, name in normalized.items() if name in names), None)
            if found:
                result[target] = found
        if "Amount" not in result and rows:
            # An amount column named for its currency ("EGP" in Money Manager), when it is the account's own.
            currency = self.accounts.get(account_id).currency
            for header in headers:
                if header.strip().upper() == currency and header not in result.values():
                    values = [row.get(header, "") for row in rows if row.get(header, "")]
                    try:
                        if values and all(_decimal_amount(v) is not None for v in values):
                            result["Amount"] = header
                    except (ValueError, ArithmeticError):
                        pass
        if "Direction" not in result and rows:
            # A bare "Type" column is a direction only when every value in it says money in or out.
            for header in headers:
                if normalized[header] == "type" and header not in result.values():
                    values = {row.get(header, "") for row in rows if row.get(header, "")}
                    try:
                        if values and all(direction_sign(v) for v in values):
                            result["Direction"] = header
                    except ValueError:
                        pass
        if "Amount" not in result and not ("Inflow" in result and "Outflow" in result) \
                and "Balance" in result and "Date" in result:
            result["amount_model"] = "BALANCE"  # a statement that lists only the running balance
        elif "Amount" in result:
            result["amount_model"] = "SINGLE"
        elif "Inflow" in result and "Outflow" in result and result["Inflow"] != result["Outflow"]:
            result["amount_model"] = "SEPARATE"
        else:
            result["amount_model"] = "SINGLE"
        return result

    def saved_mapping(self, account_id: int, headers: list[str]) -> dict[str, str] | None:
        """Return a prior user-confirmed mapping for these exact headers, if available."""
        signature = hashlib.sha256(json.dumps(headers, ensure_ascii=False).encode()).hexdigest()
        saved = self.db.one("SELECT mapping_json,invert_amount FROM bank_import_column_maps WHERE account_id=? AND header_signature=?",
                            (account_id, signature))
        if not saved:
            institution = (self.accounts.get(account_id).institution or "").strip().casefold()
            if not institution:
                return None
            # Reuse actual confirmed bank columns, never a guessed bank-specific format. Conflicting
            # interpretations of the same headers must return to the mapping step.
            candidates = [row for row in self.db.all(
                "SELECT m.mapping_json,m.invert_amount,a.institution FROM bank_import_column_maps m "
                "JOIN accounts a ON a.id=m.account_id WHERE m.header_signature=?", (signature,))
                if (row["institution"] or "").strip().casefold() == institution]
            distinct = {(row["mapping_json"], row["invert_amount"]) for row in candidates}
            if len(distinct) != 1:
                return None
            mapping_json, invert_amount = next(iter(distinct))
            return json.loads(mapping_json) | {"amount_sign": "invert" if invert_amount else "normal"}
        return json.loads(saved["mapping_json"]) | {"amount_sign": "invert" if saved["invert_amount"] else "normal"}

    def _other_account_check(self, account_id: int):
        """IT-7Z2: a row whose Account column names a different account of yours is not this statement's money."""
        accounts = self.accounts.list(active_only=True)

        def names(account):
            return {account.label.casefold(), account.code.casefold(), account.name.casefold(),
                    (account.institution or "").strip().casefold()} - {""}

        def check(text: str):
            wanted = " ".join((text or "").split()).casefold()
            if not wanted:
                return None
            matches = [a for a in accounts if wanted in names(a)]
            if not matches or any(a.id == account_id for a in matches) or len(matches) > 1:
                return None  # unknown or ambiguous names are left alone: another app's names rarely match ours
            return (f"This row belongs to {matches[0].label}, not this account. Import it into that account, "
                    "or skip the row.")
        return check

    def _claim_file_hash(self, account_id: int, digest: str) -> str:
        """The hash this upload is stored under: a waiting review of the same file is replaced; a posted one is kept
        and the new attempt gets a numbered hash so it goes through review again."""
        attempts = self.db.all("SELECT id,status,file_hash FROM bank_import_batches WHERE account_id=? "
                               "AND (file_hash=? OR file_hash LIKE ?) ORDER BY id DESC",
                               (account_id, digest, digest + "#%"))
        file_hash = digest
        if attempts:
            old = attempts[0]
            if old["status"] == "REVIEW":
                file_hash = old["file_hash"]
                with self.db.transaction():
                    self.db.execute("DELETE FROM bank_import_rows WHERE batch_id=?", (old["id"],))
                    self.db.execute("DELETE FROM bank_import_batches WHERE id=?", (old["id"],))
            else:
                file_hash = f"{digest}#{len(attempts) + 1}"
        return file_hash

    def _route_by_account(self, account_id: int, raw_rows: list[dict], mapping: dict) -> dict[int, list[dict]]:
        """IT-7Z2: with an Account column mapped, each row goes to the account its name says (label, code, name or an
        institution with one account). Unknown or ambiguous names, and the importing account's own, stay here. Nothing is
        split unless at least one row belongs to the importing account."""
        column = mapping.get("Account")
        if not column:
            return {account_id: raw_rows}
        accounts = self.accounts.list(active_only=True)
        names = {a.id: {a.label.casefold(), a.code.casefold(), a.name.casefold(),
                        (a.institution or "").strip().casefold()} - {""} for a in accounts}
        routes: dict[int, list[dict]] = {}
        for raw in raw_rows:
            wanted = " ".join(str(raw.get(column, "")).split()).casefold()
            hits = [a.id for a in accounts if wanted and wanted in names[a.id]]
            target = hits[0] if len(hits) == 1 and account_id not in hits else account_id
            routes.setdefault(target, []).append(raw)
        return routes if account_id in routes else {account_id: raw_rows}

    def stage(self, account_id: int, filename: str, data: bytes, mapping: dict[str, str] | None = None, invert_amount: bool = False):
        self.accounts.require_usable(account_id)
        digest = hashlib.sha256(data).hexdigest()
        headers, raw_rows = decode_csv(data)
        header_signature = hashlib.sha256(json.dumps(headers, ensure_ascii=False).encode()).hexdigest()
        saved = self.db.one("SELECT mapping_json,invert_amount FROM bank_import_column_maps WHERE account_id=? AND header_signature=?",
                            (account_id, header_signature))
        if mapping is None and saved:
            mapping = json.loads(saved["mapping_json"])
        if mapping is None:
            if all(key in headers for key in SEPARATE_AMOUNT_FIELDS) and "Amount" not in headers:
                mapping = {"amount_model": "SEPARATE", "Date": "Date", "Inflow": "Inflow", "Outflow": "Outflow"}
            else:
                mapping = {"amount_model": "SINGLE"} | {key: key for key in (*REQUIRED, *OPTIONAL) if key in headers}
        amount_model = str(mapping.get("amount_model") or
                           ("SEPARATE" if any(mapping.get(key) for key in SEPARATE_AMOUNT_FIELDS) else "SINGLE"))
        if amount_model not in {"SINGLE", "SEPARATE", "BALANCE"}:
            raise ValidationError("Choose one amount column, or one for money in and one for money out.", "mapping")
        missing = [key for key in (("Date", *SEPARATE_AMOUNT_FIELDS) if amount_model == "SEPARATE"
                                   else ("Date", "Balance") if amount_model == "BALANCE" else REQUIRED)
                   if mapping.get(key) not in headers]
        if amount_model == "SEPARATE" and mapping.get("Inflow") == mapping.get("Outflow"):
            missing.append("different inflow and outflow columns")
        if missing:
            raise ValidationError(
                "Map Date and either a signed Amount column or two different columns for Inflow and Outflow.", "mapping")
        routes = self._route_by_account(account_id, raw_rows, mapping)
        date_profile = profile_dates(raw.get(mapping.get("Date", ""), "") for raw in raw_rows)  # one decision per file
        stored_by_account = {
            target: normalize_rows(rows, mapping, amount_model, invert_amount, self.accounts.get(target).currency,
                                   self._other_account_check(target), date_profile)
            for target, rows in routes.items()}
        stored = stored_by_account[account_id]
        now = now_iso()
        with self.db.transaction():
            file_hash = self._claim_file_hash(account_id, digest)
            other_hashes = {target: self._claim_file_hash(target, digest) for target in routes if target != account_id}
            canonical_fields = (("Date", *SEPARATE_AMOUNT_FIELDS, *OPTIONAL) if amount_model == "SEPARATE" else (*REQUIRED, *OPTIONAL))
            if mapping and (saved is not None or amount_model in {"SEPARATE", "BALANCE"}
                            or any(mapping.get(key) != key for key in canonical_fields if mapping.get(key)) or invert_amount):
                self.db.execute("INSERT INTO bank_import_column_maps(account_id,header_signature,mapping_json,invert_amount,created_at,updated_at) "
                                "VALUES (?,?,?,?,?,?) ON CONFLICT(account_id,header_signature) DO UPDATE SET "
                                "mapping_json=excluded.mapping_json,invert_amount=excluded.invert_amount,updated_at=excluded.updated_at",
                                (account_id, header_signature, json.dumps(mapping | {"amount_model": amount_model}),
                                 int(invert_amount), now, now))
            batch_id = self._insert_batch(account_id, file_hash, filename, stored, now)
            for target, rows in stored_by_account.items():
                if target != account_id:  # the rows of this file that belong to another of your accounts: its own review
                    self._insert_batch(target, other_hashes[target], filename, rows, now)
        return batch_id, False

    def _insert_batch(self, account_id: int, file_hash: str, filename: str, stored, now: str) -> int:
        cur = self.db.execute(
            "INSERT INTO bank_import_batches(account_id,file_hash,file_name,status,created_at) "
            "VALUES (?,?,?,'REVIEW',?)", (account_id, file_hash, filename[:255], now))
        batch_id = int(cur.lastrowid)
        for raw, parsed in stored:
            ref = parsed["Reference"].strip() or None
            self.db.execute(
                "INSERT INTO bank_import_rows(batch_id,account_id,row_number,raw_json,bank_reference,status) "
                "VALUES (?,?,?,?,?,?)", (batch_id, account_id, int(raw["__line__"]),
                json.dumps({"raw": raw, "parsed": parsed}, ensure_ascii=False), ref, "REVIEW"))
        return batch_id

    @property
    def _proposals(self):
        # A review's mutable lookup tables belong to this operation, including overlapping requests.
        return ImportProposals(self.db, self.accounts, self.categories, self.counterparties, self.transactions, self.rules)

    def posted_spending_categories(self, batch_id: int) -> dict[str, set[int]]:
        """Months and spending categories shown in the budget feedback after posting."""
        rows = self.db.all(
            "SELECT substr(t.date,1,7) AS month, l.category_id FROM bank_import_rows r "
            "JOIN transactions t ON t.id=r.transaction_id JOIN ledger_entries l ON l.transaction_id=t.id "
            "WHERE r.batch_id=? AND r.status='POSTED' AND l.effect='OUTFLOW' AND l.category_id IS NOT NULL "
            "ORDER BY r.row_number,l.line_no", (batch_id,))
        by_month: dict[str, set[int]] = {}
        for row in rows:
            by_month.setdefault(row["month"], set()).add(row["category_id"])
        return by_month

    def preview(self, batch_id: int):
        return self._proposals.preview(self.get_batch(batch_id))

    def get_batch(self, batch_id: int):
        batch = self.db.one("SELECT * FROM bank_import_batches WHERE id=?", (batch_id,))
        if not batch:
            raise NotFoundError("Import batch not found.")
        return batch

    def review_page(self, batch_id: int):
        """One bounded, connection-local display snapshot. Confirmation always rebuilds proposals.

        total_changes catches this connection's edits and data_version catches external commits.
        Never cache uncommitted data or carry it between profiles or business days.
        """
        conn = self.db.conn
        if conn.in_transaction:
            return self.review_rows(batch_id)

        def stamp():
            return batch_id, today(), conn.total_changes, self.db.scalar("PRAGMA data_version")

        key = stamp()
        cached = getattr(self._review, "last", None)
        if cached and cached[0] == key and cached[1] is conn:
            return self.get_batch(batch_id), deepcopy(cached[2])
        self._review.last = None
        batch, rows = self.review_rows(batch_id)
        if batch["status"] != "POSTED" and 100 <= len(rows) <= 5000 and stamp() == key:
            self._review.last = key, conn, deepcopy(rows)
        return batch, rows

    def review_rows(self, batch_id: int):
        """A pending batch needs proposals. A completed receipt needs only its source rows and links."""
        batch = self.get_batch(batch_id)
        if batch["status"] != "POSTED":
            return self._proposals.preview(batch)
        rows = self.db.all("SELECT raw_json,status,transaction_id FROM bank_import_rows "
                           "WHERE batch_id=? ORDER BY row_number", (batch_id,))
        return batch, [json.loads(row["raw_json"])["parsed"] |
                       {"_status": row["status"], "_transaction_id": row["transaction_id"]} for row in rows]

    def row_count(self, batch_id: int) -> int:
        return self.db.scalar("SELECT COUNT(*) FROM bank_import_rows WHERE batch_id=?", (batch_id,))

    def _category_for(self, parsed, counterparty, outcome=None, usual=None):
        return self._proposals._category_for(parsed, counterparty, outcome, usual)

    def waiting(self, account_id: int) -> list[dict]:
        """Statements this account left half-reviewed, oldest first: Import CSV offers to finish or
        discard them before another one starts."""
        return [dict(row) for row in self.db.all(
            "SELECT b.id,b.file_name,b.created_at,COUNT(r.id) AS waiting FROM bank_import_batches b "
            "JOIN bank_import_rows r ON r.batch_id=b.id AND r.status='REVIEW' "
            "WHERE b.account_id=? AND b.status='REVIEW' GROUP BY b.id ORDER BY b.id", (account_id,))]

    def discard(self, batch_id: int) -> int:
        """Throw away a statement still in review. Rows already posted stay posted; the rest are
        marked skipped, or the whole batch is removed when nothing from it was posted. Returns the
        number of rows discarded."""
        batch = self.db.one("SELECT * FROM bank_import_batches WHERE id=?", (batch_id,))
        if not batch:
            raise NotFoundError("Import batch not found.")
        if batch["status"] == "POSTED":
            raise ConflictError("This statement has already been posted.")
        waiting = self.db.scalar("SELECT COUNT(*) FROM bank_import_rows WHERE batch_id=? AND status='REVIEW'", (batch_id,))
        posted = self.db.scalar("SELECT COUNT(*) FROM bank_import_rows WHERE batch_id=? AND status='POSTED'", (batch_id,))
        with self.db.transaction():
            if posted:
                self.db.execute("UPDATE bank_import_rows SET status='SKIPPED' WHERE batch_id=? AND status='REVIEW'", (batch_id,))
                self.db.execute("UPDATE bank_import_batches SET status='POSTED',posted_at=? WHERE id=?", (now_iso(), batch_id))
            else:
                self.db.execute("DELETE FROM bank_import_rows WHERE batch_id=?", (batch_id,))
                self.db.execute("DELETE FROM bank_import_batches WHERE id=?", (batch_id,))
        return int(waiting or 0)

    def confirm(self, batch_id: int, decisions: dict[int, dict]):
        batch = self.db.one("SELECT * FROM bank_import_batches WHERE id=?", (batch_id,))
        if not batch:
            raise NotFoundError("Import batch not found.")
        if batch["status"] == "POSTED":
            raise ConflictError("This statement has already been posted.")
        _, rows = self.preview(batch_id)
        row_by_id = {r["_import_row_id"]: r for r in rows}
        accounts = self.accounts.list(active_only=True)
        def parsed(item):
            row_id, decision = item
            row = row_by_id.get(int(row_id), {})
            try:
                day = _date(str(decision.get("date", row.get("Date", ""))))
            except ValueError:
                day = "9999-12-31"
            try:
                amount = Decimal(_amount(str(decision.get("amount", row.get("Amount", "0")))))
            except (ValueError, ArithmeticError):
                amount = Decimal(0)
            match = str(decision.get("match") or "")
            posts = not (decision.get("skip") or match == "skip" or match.startswith("link:"))
            return day, int(row.get("_line", 0)), amount if posts else Decimal(0), posts

        # Same-day order: a day whose account balance ends at or above zero posts its inflows first (a newest-first
        # statement lists the day's spending before the salary); a day ending below zero keeps the statement's order.
        items = {int(k): parsed((k, v)) for k, v in decisions.items()}
        day_total: dict[str, Decimal] = {}
        for day, _line, amount, posts in items.values():
            if posts:
                day_total[day] = day_total.get(day, Decimal(0)) + amount
        inflows_first: set[str] = set()
        running = None
        for day in sorted(day_total):
            if running is None:
                running = from_e6(self.db.scalar(
                    "SELECT COALESCE(SUM(le.quantity_e6),0) FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id "
                    "WHERE le.account_id=? AND le.date<? AND t.status='POSTED' "
                    "AND le.asset_id IN (SELECT id FROM financial_assets WHERE is_cash=1)",
                    (batch["account_id"], day)) or 0)
            running += day_total[day]
            if running >= 0:
                inflows_first.add(day)

        def posting_order(item):
            day, line, amount, _ = items[int(item[0])]
            return day, int(day in inflows_first and amount <= 0), line

        errors = {}
        learned: dict[str, int] = {}
        ambiguous_reserves = 0
        # A merchant typed as new on several rows (salary every month) is
        # created once; later rows in this batch reuse it.
        self._poster._created_in_batch = {}
        try:
            with self.db.transaction():
                # Custody debits depend on earlier credits. Statements often arrive
                # newest-first, so post in date order rather than CSV display order.
                for row_id, decision in sorted(decisions.items(), key=posting_order):
                    row = row_by_id.get(int(row_id))
                    if not row or self.db.scalar("SELECT status FROM bank_import_rows WHERE id=?", (row_id,)) != "REVIEW":
                        continue
                    match = str(decision.get("match") or "")
                    if decision.get("skip") or match == "skip":
                        skip_status = "DUPLICATE" if row["_possible_duplicate"] else "SKIPPED"
                        self.db.execute("UPDATE bank_import_rows SET status=? WHERE id=?", (skip_status, row_id))
                        continue
                    if match.startswith("link:"):
                        try:
                            with self.db.transaction():
                                self._link_import_row(row_id, row, match)
                        except LightningError as exc:
                            errors[int(row_id)] = exc.message
                        continue
                    checked = self.db.scalar("SELECT date FROM reconciled_through WHERE account_id=?", (batch["account_id"],))
                    try:
                        effective_date = _date(str(decision.get("date", row["Date"])))
                    except ValueError:
                        effective_date = None
                    if checked and effective_date and effective_date <= checked:
                        self.db.execute("UPDATE bank_import_rows SET status='SKIPPED' WHERE id=?", (row_id,))
                        continue
                    self._poster._pending_created = {}
                    try:
                        with self.db.transaction():
                            matched = self._post_import_row(batch, row_id, decision, row, accounts)
                            ambiguous_reserves += int(matched < 0)
                            if decision.get("remember_sms_category") and row.get("_sms_category_key") and decision.get("category_id") and decision.get("counterparty_id"):
                                category = self.categories.get(int(decision["category_id"]))
                                party = self.counterparties.get(int(decision["counterparty_id"]))
                                SettingsStore(self.db).set(row["_sms_category_key"], json.dumps([party["name"], category.code]))
                        if row.get("_file_label") and str(decision.get("category_id") or "").isdigit():
                            learned[str(row["_file_label"]).casefold()] = int(decision["category_id"])
                        self._poster._created_in_batch.update(self._poster._pending_created)
                    except LightningError as exc:
                        errors[int(row_id)] = exc.message
                if errors:
                    # Validation used temporary postings to check dependent rows;
                    # roll all of them back so this CSV remains completely unposted.
                    raise _ImportReviewRequired(errors)
                # A statement's rows say so themselves, so an import recorded before this rule replays as it was saved.
                keeps = (list(decisions) if str(batch["file_name"]).startswith("SMS ")
                         else [row_id for row_id, decision in decisions.items() if decision.get("keeps_typed_balance")])
                self._keep_typed_balances([int(row_id) for row_id in keeps])
                if learned:  # IT-7Z1: next month's file from the same app resolves these names before review
                    self.remember_names(batch["account_id"], learned)
                remaining = self.db.scalar(
                    "SELECT COUNT(*) FROM bank_import_rows WHERE batch_id=? AND status='REVIEW'", (batch_id,))
                if not remaining:
                    self.db.execute("UPDATE bank_import_batches SET status='POSTED',posted_at=? WHERE id=?",
                                    (now_iso(), batch_id))
        except _ImportReviewRequired as exc:
            errors = exc.errors
        return self.summary(batch_id) | {"errors": errors, "ambiguous_reserves": ambiguous_reserves}

    def _keep_typed_balances(self, row_ids: list[int]) -> None:
        """Payments older than the balance the person typed for the account do not change it (owner, 2026-12-22 for bank SMS,
        2026-12-23 for statements)."""
        marks = ",".join("?" for _ in row_ids)
        saved = [int(row["transaction_id"]) for row in self.db.all(
            f"SELECT transaction_id FROM bank_import_rows WHERE id IN ({marks}) AND status='POSTED' "
            "AND transaction_id IS NOT NULL", tuple(row_ids))] if row_ids else []
        if saved:
            self.transactions.keep_balances_known_before(saved)

    def remembered_names(self, account_id: int) -> dict[str, int]:
        """The category a person chose for each of a file's own category names, kept per account (IT-7Z1)."""
        from lightning.database.settings import SettingsStore
        try:
            return {str(k): int(v) for k, v in json.loads(SettingsStore(self.db).get(f"import_names_{account_id}") or "{}").items()}
        except (ValueError, TypeError):
            return {}

    def remember_names(self, account_id: int, names: dict[str, int]) -> None:
        from lightning.database.settings import SettingsStore
        SettingsStore(self.db).set(f"import_names_{account_id}",
                                   json.dumps(self.remembered_names(account_id) | names, ensure_ascii=False, sort_keys=True))

    def _link_import_row(self, row_id, row, match: str) -> None:
        self._poster._link_import_row(row_id, row, match)

    def _post_import_row(self, batch, row_id, decision, row, accounts):
        return self._poster._post_import_row(batch, row_id, decision, row, accounts)

    def summary(self, batch_id: int) -> dict[str, int]:
        counts = {row["status"]: row["n"] for row in self.db.all(
            "SELECT status,COUNT(*) AS n FROM bank_import_rows WHERE batch_id=? GROUP BY status", (batch_id,))}
        return {"posted": counts.get("POSTED", 0), "linked": counts.get("LINKED", 0),
                "skipped": counts.get("SKIPPED", 0), "duplicates": counts.get("DUPLICATE", 0)}

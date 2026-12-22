"""Build reviewable proposals for staged bank statement rows."""
from __future__ import annotations

import difflib
import functools
import hashlib
import json
import re
from collections import defaultdict, deque
from decimal import Decimal

from lightning.bank_import_rows import is_balance_row, is_internal, split_category_path
from lightning.categories.domain import Movement
from lightning.core.errors import NotFoundError, ValidationError
from lightning.database.settings import SettingsStore
from lightning.foreign_amounts import ForeignAmounts
from lightning.rules.import_suggestions import suggest_categories
from lightning.transactions.tags import tags_in

# A bank may post a purchase days after the transaction already in the ledger.
LINK_WINDOW_DAYS = 3


class ImportProposals:
    def __init__(self, db, accounts, categories, counterparties, transactions, rules):
        self.db, self.accounts, self.categories = db, accounts, categories
        self.counterparties, self.transactions, self.rules = counterparties, transactions, rules

    def _active(self):
        """The active accounts, read once per preview: they do not change while one is built (IT-7AA8)."""
        if self._accounts_seen is None:
            return self.accounts.list(active_only=True)
        if "active" not in self._accounts_seen:
            self._accounts_seen["active"] = self.accounts.list(active_only=True)
        return self._accounts_seen["active"]

    def _account(self, account_id: int):
        if self._accounts_seen is None:
            return self.accounts.get(account_id)
        key = ("one", account_id)
        if key not in self._accounts_seen:
            self._accounts_seen[key] = self.accounts.get(account_id)
        return self._accounts_seen[key]

    _accounts_seen = None
    _remembered: dict = {}
    _seen = None  # what one preview read for all its rows at once (IT-9N); None outside a preview

    @staticmethod
    def _lower(text: str) -> str:
        """SQLite's lower(): ASCII letters only, so a lookup here answers as ``lower(name)=lower(?)`` did."""
        return "".join(ch.lower() if ch < "\x80" else ch for ch in text)

    def _read_together(self, batch, rows, dates: set) -> dict:
        """The questions every row used to ask alone, answered once for the whole file (IT-9N1, IT-9N2)."""
        account_id, batch_id = batch["account_id"], batch["id"]
        digest = batch["file_hash"].split("#", 1)[0]
        known = {
            "references": {r[0] for r in self.db.all(
                "SELECT r.bank_reference FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='POSTED' "
                "WHERE b.account_id=? AND b.id<>? AND r.status IN ('POSTED','LINKED') "
                "AND r.bank_reference IS NOT NULL", (account_id, batch_id))},
            "repeats": {r[0] for r in self.db.all(
                "SELECT r.row_number FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='POSTED' "
                "WHERE b.account_id=? AND b.id<>? AND (b.file_hash=? OR b.file_hash LIKE ?) "
                "AND r.status IN ('POSTED','LINKED')", (account_id, batch_id, digest, digest + "#%"))},
            "voided": {r[0] for r in self.db.all(
                "SELECT r.bank_reference FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='VOID' "
                "WHERE b.account_id=? AND b.id<>? AND r.bank_reference IS NOT NULL", (account_id, batch_id))},
            "names": {},
            "own_amounts": set(),
            "opposite": {},
        }
        for a in self.db.all("SELECT id, name FROM accounts WHERE active=1"):
            known["names"].setdefault(self._lower(a["name"]), []).append(a["id"])
        days = sorted(dates)
        for start in range(0, len(days), 500):
            chunk = days[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            for r in self.db.all(
                    "SELECT DISTINCT t.date, l.amount_e6 FROM transactions t JOIN ledger_entries l ON l.transaction_id=t.id "
                    f"WHERE t.status='POSTED' AND l.account_id=? AND t.date IN ({marks})", (account_id, *chunk)):
                known["own_amounts"].add((r["date"], r["amount_e6"]))
            for r in self.db.all(
                    "SELECT DISTINCT t.date, le.amount_e6, le.account_id FROM ledger_entries le "
                    "JOIN transactions t ON t.id=le.transaction_id "
                    f"WHERE t.status='POSTED' AND t.type IN ('IN','OUT') AND t.date IN ({marks}) AND le.account_id<>?",
                    (*chunk, account_id)):
                known["opposite"].setdefault((r["date"], r["amount_e6"]), set()).add(r["account_id"])
        return known

    def _remembered_names(self, account_id: int) -> dict:
        """IT-7Z1: what the person chose before for a name in this account's files (kept by `remember_names`)."""
        from lightning.database.settings import SettingsStore
        try:
            return {str(k): int(v) for k, v in json.loads(SettingsStore(self.db).get(f"import_names_{account_id}") or "{}").items()}
        except (ValueError, TypeError):
            return {}

    def preview(self, batch):
        self._accounts_seen = {}
        self._remembered = {}
        try:
            return self._preview(batch)
        finally:
            self._accounts_seen = None
            self._seen = None

    def _preview(self, batch):
        batch_id = batch["id"]
        self._remembered = self._remembered_names(batch["account_id"])
        rows = self.db.all("SELECT * FROM bank_import_rows WHERE batch_id=? ORDER BY row_number", (batch_id,))
        result = []
        amount_dates = {}
        dates = set()
        unreferenced_dates = set()
        records = [(row, json.loads(row["raw_json"])) for row in rows]
        wanted_links = set()
        for source_row, record in records:
            staged = record["parsed"]
            if not staged.get("_errors"):
                dates.add(staged["Date"])
                if source_row["status"] == "REVIEW" and staged["Date"].strip():
                    amount_e6 = int(Decimal(staged["Amount"]) * 1_000_000)
                    if -(2 ** 63) <= amount_e6 < 2 ** 63:  # only SQLite integer totals can match
                        wanted_links.add((staged["Date"], amount_e6))
                if not source_row["bank_reference"]:
                    unreferenced_dates.add(staged["Date"])
            if not staged.get("_errors") and not staged.get("_skip_reason"):
                key = (staged["Date"], staged["Amount"])
                amount_dates[key] = amount_dates.get(key, 0) + 1
        if self._accounts_seen is not None:  # inside preview(): ask the per-row questions once
            self._seen = self._read_together(batch, rows, dates)
        # The same date and amount waiting in another review of this account (an SMS and a statement, or two
        # copies of one message): flagged like a posted look-alike, so neither posts twice unnoticed.
        pending_elsewhere = {}
        for other in self.db.all(
                "SELECT r.raw_json, b.file_name FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "WHERE b.account_id=? AND b.id<>? AND r.status='REVIEW'", (batch["account_id"], batch_id)):
            try:
                staged = json.loads(other["raw_json"])["parsed"]
                pending_elsewhere.setdefault((staged["Date"], staged["Amount"]), other["file_name"])
            except (TypeError, ValueError, KeyError):
                continue
        voided_amounts = self._voided_amounts(batch["account_id"], batch_id, unreferenced_dates)
        active_accounts = self._active()
        pairs = self._paired_rows(records)
        exact_links = self._exact_links(batch["account_id"], batch_id, wanted_links)
        open_purchases = functools.cache(ForeignAmounts(self.db).open_on_day)
        suggestions = functools.cache(self.counterparties.suggestions)
        names = {record["parsed"]["Counterparty"] for _, record in records}
        if len(names) > 2:  # resolve_many costs two reads irrespective of name count
            resolve = self.counterparties.resolve_many(names).get
        else:
            resolve = functools.cache(self.counterparties.resolve)
        sms_match = functools.cache(self.counterparties.sms_match)
        seen_refs = set()
        # A full-history query: run it at most once per preview, not once per row (7O).
        usual = functools.cache(self.transactions.usual_categories)
        category_lookup = functools.cache(self.categories.find_by_text)
        for row, record in records:
            parsed = record["parsed"]
            raw = record.get("raw") if isinstance(record.get("raw"), dict) else {}
            parsed["_message"] = str(raw.get("Message", ""))[:1000]  # a bank SMS row keeps its message (IV-3AU)
            # NF-7AK3: "USD 12.99" paid, Amount its pounds; only SMS batches write the column (a file's own is not read).
            parsed["_foreign"] = str(raw.get("Foreign", ""))[:40] if batch["file_name"].startswith("SMS ") else ""
            parsed["_sms_kind"] = str(raw.get("SMS kind") or "") if batch["file_name"].startswith("SMS ") else ""
            ref_duplicate = bool(row["bank_reference"] and (row["bank_reference"] in seen_refs or (
                row["bank_reference"] in self._seen["references"] if self._seen is not None else self.db.scalar(
                "SELECT 1 FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='POSTED' "
                "WHERE b.account_id=? AND r.bank_reference=? AND b.id<>? AND r.status IN ('POSTED','LINKED') LIMIT 1",
                (batch["account_id"], row["bank_reference"], batch_id)))))
            file_digest = batch["file_hash"].split("#", 1)[0]
            repeat_import = bool(row["row_number"] in self._seen["repeats"] if self._seen is not None else self.db.scalar(
                "SELECT 1 FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='POSTED' "
                "WHERE b.account_id=? AND b.id<>? AND (b.file_hash=? OR b.file_hash LIKE ?) "
                "AND r.row_number=? AND r.status IN ('POSTED','LINKED') LIMIT 1",
                (batch["account_id"], batch_id, file_digest, file_digest + "#%", row["row_number"])))
            if row["bank_reference"]:
                seen_refs.add(row["bank_reference"])
            sms_ambiguous = False
            if batch["file_name"].startswith("SMS ") and raw.get("Message"):
                cp, sms_ambiguous = sms_match(parsed["Counterparty"])
            else:
                cp = resolve(parsed["Counterparty"])
            parsed["_sms_category_key"] = ""
            remembered_category = None
            if (batch["file_name"].startswith("SMS ") and raw.get("SMS kind") == "purchase"
                    and raw.get("Read") == "sure" and raw.get("Message") and parsed["Counterparty"]):
                from lightning.counterparties import normalize
                label = normalize(parsed["Counterparty"])
                digest = hashlib.sha256(label.encode()).hexdigest()
                key = f"sms_purchase_choice:{self._account(batch['account_id']).code}:{digest}"
                parsed["_sms_category_key"] = key
                saved = SettingsStore(self.db).get(key)
                if saved:
                    try:
                        name, code = json.loads(saved)
                        party = self.counterparties.resolve(name)
                        category = self.categories.get_by_code(code)
                        if party and party["active"] and category.active and category.movement == Movement.OUTFLOW:
                            cp, sms_ambiguous, remembered_category = party, False, category
                    except (ValueError, TypeError, NotFoundError):
                        pass
            parsed["_counterparty_id"] = cp["id"] if cp else None
            parsed["_suggestions"] = [] if cp else list(suggestions(
                parsed["Counterparty"], known_missing=not batch["file_name"].startswith("SMS ")))
            parsed["_reference_duplicate"] = ref_duplicate
            parsed["_repeat_import"] = repeat_import
            parsed["_pending_elsewhere"] = pending_elsewhere.get((parsed.get("Date"), parsed.get("Amount")), "")
            parsed["_similarity_warning"] = (self._similarity_warning(batch["account_id"], parsed)
                or amount_dates.get((parsed["Date"], parsed["Amount"]), 0) > 1 or bool(parsed["_pending_elsewhere"]))
            parsed["_voided_earlier"] = not ref_duplicate and self._voided_earlier(
                batch["account_id"], batch_id, row["bank_reference"], parsed, voided_amounts)
            parsed["_link_candidates"] = ([] if ref_duplicate or repeat_import or row["status"] != "REVIEW"
                                          else self._link_candidates(batch["account_id"], parsed, batch_id, exact_links, open_purchases))
            self._split_path(parsed)
            if row["id"] in pairs and not parsed.get("_skip_reason"):
                parsed["_skip_reason"] = (f"Pairs with line {pairs[row['id']]}: the same movement written twice (opposite "
                                          "amounts, same day). Skipped; untick Skip to post it on its own.")
            parsed["_internal"] = is_internal(parsed["Category"])
            parsed["_balance_row"] = bool(parsed.get("_skip_reason")) or is_balance_row(parsed["Category"], parsed["Counterparty"])
            outcome = self._rules_outcome(batch["account_id"], parsed, cp)
            parsed["_category_id"] = None if parsed["_internal"] else self._category_for(parsed, cp, outcome, usual, category_lookup)
            if remembered_category and not parsed["_rule_id"]:
                parsed["_category_id"] = remembered_category.id
            if parsed.get("_file_split") and not parsed["_internal"]:
                parts = self._file_split_parts(parsed)
                if parts:
                    parsed["_file_split_ids"] = parts
                    parsed["_category_id"] = parts[0][0]
                    parsed["_split_note"] = " · ".join(
                        f"{self.categories.get(cid).name} {format(amount, 'f')}" for cid, amount in parts)
                else:
                    parsed["_category_ambiguous"] = ("Your file splits this purchase, but a part names a category "
                                                     "Lightning does not have.")
                    parsed["_category_id"] = None
            parsed["_transfer_target_suggestion"] = (self._own_account(batch["account_id"], parsed["Counterparty"])
                or self._transfer_target_suggestion(batch["account_id"], parsed["Notes"])
                or self._transfer_target_suggestion(batch["account_id"], parsed["Counterparty"])
                or self._matching_bank_transfer(batch["account_id"], parsed))
            # One of your accounts as the counterparty, or "Internal" in the category, is a transfer.
            # A transfer whose account is known needs no category; one marked internal whose account
            # cannot be matched waits for the user to pick it.
            target = next((a for a in self._active()
                           if a.name == parsed["_transfer_target_suggestion"]), None)
            same_name = [a for a in active_accounts if a.id != batch["account_id"]
                         and a.name.casefold() == parsed["Counterparty"].strip().casefold()]
            parsed["_identity_ambiguous"] = (sms_ambiguous and not same_name) or len(same_name) > 1 or bool(same_name and cp)
            if parsed["_identity_ambiguous"]:
                target = None
                parsed["_transfer_target_suggestion"] = None
            is_transfer = parsed["_internal"] or self._own_account(batch["account_id"], parsed["Counterparty"])
            parsed["_transfer_target"] = target.name if target and is_transfer else None
            parsed["_transfer_account_id"] = str(target.id) if target and is_transfer else ""
            parsed["_needs_account"] = parsed["_internal"] and not parsed["_transfer_target"]
            # The file's own category name that matched none of yours: the review sets it once for all its rows.
            group = (parsed.get("Group") or "").strip()
            parsed["_file_label"] = ("" if parsed["_category_id"] or parsed["_internal"] or parsed["_balance_row"]
                                     or parsed["_transfer_target"] or not parsed["Category"].strip()
                                     else f"{group} › {parsed['Category'].strip()}" if group else parsed["Category"].strip())
            if parsed["_transfer_target"]:
                parsed["_suggestions"] = []
            category = self.categories.get(parsed["_category_id"]) if parsed["_category_id"] else None
            parsed["_is_custody"] = bool(category and category.code == "EXP.SYSTEM.CUSTODY")
            # Keep the canonical owner ready in the form: the user may choose
            # the custody category during review rather than in the CSV.
            parsed["_whom"] = cp["name"] if cp and cp["active"] else ""
            parsed["_possible_duplicate"] = bool(ref_duplicate or repeat_import or parsed["_similarity_warning"]
                                                 or parsed["_link_candidates"])
            ready_to_file = not (parsed.get("_errors") or parsed["_possible_duplicate"] or parsed["_balance_row"]
                                 or parsed["_suggestions"] or parsed["_needs_account"] or parsed["_identity_ambiguous"])
            parsed["_ready"] = bool(ready_to_file and (parsed["_category_id"] or parsed["_transfer_target"]))
            parsed["_quick_purchase"] = bool(parsed["_sms_category_key"] and not any(parsed.get(flag) for flag in (
                "_possible_duplicate", "_balance_row", "_errors", "_voided_earlier", "_transfer_target_suggestion",
                "_internal", "_is_custody", "_rule_split", "_rule_id")))
            parsed["_known_purchase_without_category"] = bool(
                ready_to_file and raw.get("SMS kind") == "purchase" and cp and cp["active"]
                and not parsed["_category_id"] and not parsed["_transfer_target_suggestion"])
            parsed["_import_row_id"] = row["id"]
            parsed["_account_id"] = batch["account_id"]
            parsed["_status"] = row["status"]
            parsed["_transaction_id"] = row["transaction_id"]
            result.append(parsed)
        claimed = set()
        for parsed in result:
            free = [c for c in parsed["_link_candidates"] if c["id"] not in claimed]
            # A single candidate can be a useful default. When more than one
            # transaction fits, require the reviewer to choose explicitly.
            # An SMS and the statement line for it are one payment: a lone candidate that only an SMS backs is
            # offered as the default link (NF-3AZ2); one a statement already backs stays a choice.
            if len(parsed["_link_candidates"]) == 1 and free and (
                    not free[0].get("source_count") or free[0]["from_sms"] and free[0]["source_count"] == 1):
                parsed["_default_match"] = f"link:{free[0]['id']}"
                claimed.add(free[0]["id"])
            else:
                parsed["_default_match"] = "skip" if parsed["_possible_duplicate"] else "new"
            parsed["_link_question"] = ("More than one recorded payment fits this line. Choose the one it is, or skip it."
                                        if len(parsed["_link_candidates"]) > 1 else None)
        if self.rules and not batch["file_name"].startswith("SMS ") and any(r["_status"] == "REVIEW" for r in result):
            suggest_categories(result, self.categories, self.rules, self._account(batch["account_id"]))
        return batch, result

    def _exact_links(self, account_id: int, batch_id: int, wanted: set) -> dict:
        """Aggregate the account's posted cash legs once per batch of date/amount pairs.
        Nearest date and then transaction id is the review's existing order for ties."""
        found = {}
        keys = sorted(wanted)
        chunk_size = 400  # two bindings per key, below SQLite's 999-variable limit
        for start in range(0, len(keys), chunk_size):
            chunk = keys[start:start + chunk_size]
            values = ",".join("(?,?)" for _ in chunk)
            params = [value for pair in chunk for value in pair]
            rows = self.db.all(
                f"WITH wanted(day,amount) AS (VALUES {values}), totals AS ("
                "SELECT t.id,t.date,t.type,t.counterparty,t.notes,SUM(l.amount_e6) AS amount "
                "FROM transactions t JOIN ledger_entries l ON l.transaction_id=t.id "
                "WHERE l.account_id=? AND t.status='POSTED' AND (t.type<>'CNV' OR l.owner_id IS NULL) "
                "AND l.asset_id IN (SELECT id FROM financial_assets WHERE is_cash=1) "
                "AND julianday(t.date) BETWEEN julianday(?)-? AND julianday(?)+? GROUP BY t.id) "
                "SELECT w.day, t.*, "
                "(SELECT COUNT(*) FROM bank_import_rows r WHERE r.transaction_id=t.id AND r.account_id=? "
                "AND r.status IN ('POSTED','LINKED')) AS source_count, "
                "(SELECT GROUP_CONCAT(DISTINCT b.file_name) FROM bank_import_rows r "
                "JOIN bank_import_batches b ON b.id=r.batch_id WHERE r.transaction_id=t.id AND r.account_id=? "
                "AND r.status IN ('POSTED','LINKED')) AS source_files "
                "FROM wanted w JOIN totals t ON w.amount=t.amount "
                "AND abs(julianday(t.date)-julianday(w.day))<=? "
                "WHERE NOT EXISTS (SELECT 1 FROM bank_import_rows r WHERE r.transaction_id=t.id "
                "AND r.account_id=? AND r.batch_id=? AND r.status IN ('POSTED','LINKED')) "
                "ORDER BY w.day,w.amount,abs(julianday(t.date)-julianday(w.day)),t.id",
                (*params, account_id, chunk[0][0], LINK_WINDOW_DAYS,
                 chunk[-1][0], LINK_WINDOW_DAYS, account_id, account_id, LINK_WINDOW_DAYS, account_id, batch_id))
            for row in rows:
                found.setdefault((row["day"], row["amount"]), []).append(row)
        return found

    def _link_candidates(self, account_id, parsed, batch_id, exact_links, open_purchases):
        if parsed.get("_errors"):
            return []
        amount = Decimal(parsed["Amount"])
        rows = exact_links.get((parsed["Date"], int(amount * 1_000_000)), ())
        found = [{"id": r["id"], "date": r["date"], "type": r["type"],
                  "counterparty": r["counterparty"] or "", "notes": r["notes"] or "",
                  "amount": parsed["Amount"], "source_count": r["source_count"],
                  "conversion": self._conversion_legs(r["id"]) if r["type"] == "CNV" else "",
                  "source_files": r["source_files"] or "",
                  "from_sms": any(name.startswith("SMS ") for name in (r["source_files"] or "").split(","))} for r in rows]
        if not parsed.get("_foreign") and amount < 0:
            purchases = open_purchases(account_id, parsed["Date"])
            found += self._settles(account_id, parsed, batch_id, {r["id"] for r in found}, purchases)
        return found

    def _settles(self, account_id: int, parsed: dict, batch_id: int | None, known: set[int], purchases) -> list[dict]:
        """NF-7AK3: a pound debit that may be the bank's charge for a purchase made in another currency. Offered as
        that entry; linking it sets the entry to this amount (`ImportPoster._link_import_row`), so it stays one."""
        found = []
        for item in ForeignAmounts.match_amount(purchases, Decimal(parsed["Amount"])):
            if item["id"] in known or (batch_id is not None and self.db.scalar(
                    "SELECT 1 FROM bank_import_rows WHERE transaction_id=? AND batch_id=? AND status IN ('POSTED','LINKED')",
                    (item["id"], batch_id))):
                continue
            txn = self.db.one("SELECT type,counterparty,notes FROM transactions WHERE id=?", (item["id"],))
            sources = self.db.all("SELECT b.file_name FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                                  "WHERE r.transaction_id=? AND r.account_id=? AND r.status IN ('POSTED','LINKED')",
                                  (item["id"], account_id))
            found.append({"id": item["id"], "date": item["date"], "type": txn["type"],
                          "counterparty": txn["counterparty"] or "", "notes": txn["notes"] or "",
                          "amount": parsed["Amount"], "source_count": len(sources), "conversion": "",
                          "source_files": ",".join(r["file_name"] for r in sources),
                          "from_sms": any(r["file_name"].startswith("SMS ") for r in sources),
                          "settles": item["settles"], "estimate": format(item["estimate"], "f")})
        return found

    def _voided_amounts(self, account_id: int, batch_id: int, dates: set[str]) -> set[tuple[str, int]]:
        """Read prior voided imports on the dates where a statement row has no reference."""
        amounts = set()
        days = sorted(dates)
        for start in range(0, len(days), 500):
            chunk = days[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            rows = self.db.all(
                "SELECT t.date, SUM(l.amount_e6) AS amount_e6 "
                "FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='VOID' "
                "JOIN ledger_entries l ON l.transaction_id=t.id AND l.account_id=b.account_id "
                f"WHERE b.account_id=? AND b.id<>? AND t.date IN ({marks}) GROUP BY t.id",
                (account_id, batch_id, *chunk))
            amounts.update((r["date"], r["amount_e6"]) for r in rows)
        return amounts

    def _voided_earlier(self, account_id: int, batch_id: int, reference: str | None, parsed: dict,
                        voided_amounts: set[tuple[str, int]]) -> bool:
        """An earlier import of this row was voided: importing it again must not quietly bring it back."""
        if parsed.get("_errors"):
            return False
        if reference:
            if self._seen is not None:
                return reference in self._seen["voided"]
            return bool(self.db.scalar(
                "SELECT 1 FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
                "JOIN transactions t ON t.id=r.transaction_id AND t.status='VOID' "
                "WHERE b.account_id=? AND b.id<>? AND r.bank_reference=? LIMIT 1",
                (account_id, batch_id, reference)))
        amount_e6 = int(Decimal(parsed["Amount"]) * 1_000_000)
        return (parsed["Date"], amount_e6) in voided_amounts

    def _own_account(self, source_account_id: int, name: str):
        """The name of another of your accounts typed as the counterparty, if it is one."""
        wanted = " ".join((name or "").split()).casefold()
        matches = [a.name for a in self._active()
                   if a.id != source_account_id and a.name.casefold() == wanted]
        return matches[0] if len(matches) == 1 else None

    def _transfer_target_suggestion(self, source_account_id: int, notes: str):
        """Suggest an internal destination from an account name or transfer wording."""
        destination = re.search(r"\b(?:transfer(?:red)?|send|sent|payment)\s+(?:to|into)\s+(.+)",
                                notes or "", re.IGNORECASE)

        def compact(value):
            return "".join(character.casefold() for character in value if character.isalnum())

        tokens = re.findall(r"[\w]+", destination.group(1), re.UNICODE) if destination else []
        candidates = []
        source_currency = self._account(source_account_id).currency
        accounts = [account for account in self._active()
                    if account.id != source_account_id and account.currency == source_currency]
        for account in accounts:
            name = compact(account.name)
            if not name:
                continue
            if compact(notes or "") == name:
                candidates.append((1.0, account))
                continue
            score = 0.0
            for start in range(len(tokens)):
                for width in range(1, min(4, len(tokens) - start) + 1):
                    phrase = compact(" ".join(tokens[start:start + width]))
                    if phrase == name:
                        score = 1.0
                    elif min(len(phrase), len(name)) >= 4:
                        score = max(score, difflib.SequenceMatcher(None, phrase, name).ratio())
            if score >= 0.8:
                candidates.append((score, account))
        candidates.sort(key=lambda match: (-match[0], match[1].name.casefold()))
        if not candidates or (len(candidates) > 1 and candidates[0][0] - candidates[1][0] < 0.08):
            return None
        return candidates[0][1].name

    def _matching_bank_transfer(self, source_account_id: int, parsed: dict):
        """Spot the opposite side already posted in another bank on this date."""
        if parsed.get("_errors"):
            return None
        amount_e6 = int(Decimal(parsed["Amount"]) * 1_000_000)
        if self._seen is not None:
            rows = [{"account_id": i} for i in self._seen["opposite"].get((parsed["Date"], -amount_e6), ())]
        else:
            rows = self.db.all(
                "SELECT DISTINCT le.account_id FROM ledger_entries le "
                "JOIN transactions t ON t.id=le.transaction_id "
                "WHERE t.status='POSTED' AND t.type IN ('IN','OUT') AND t.date=? "
                "AND le.account_id<>? AND le.amount_e6=?",
                (parsed["Date"], source_account_id, -amount_e6))
        source_currency = self._account(source_account_id).currency
        bank_ids = {account.id: account.name for account in self._active()
                    if account.account_type.value == "BANK" and account.currency == source_currency}
        matches = {bank_ids[row["account_id"]] for row in rows if row["account_id"] in bank_ids}
        return next(iter(matches)) if len(matches) == 1 else None

    def _rules_outcome(self, account_id, parsed, counterparty):
        """What the user's rules say about a row (Rules with conditions). Their tags go into the row's notes
        now, so the review shows them and the user can remove them; a split is shown and applied on posting."""
        parsed["_rule_id"], parsed["_rule_split"] = None, []
        if self.rules is None or parsed.get("_errors") or parsed["_internal"]:
            return None
        names = [parsed["Counterparty"], counterparty["name"] if counterparty else ""]
        outcome = self.rules.outcome(names, parsed["Notes"], parsed["Amount"], account_id)
        missing = [t for t in outcome.tags if t not in tags_in(parsed["Notes"])]
        if missing:
            parsed["Notes"] = " ".join([parsed["Notes"].strip(), *(f"#{t}" for t in missing)]).strip()
        return outcome

    @staticmethod
    def _paired_rows(rows) -> dict[int, int]:
        """IT-7Z3: a movement another app wrote as two lines ("Ownership to you" and "Ownership from Mama": the same
        day, opposite amounts, the same first word of the note). The later line is offered as skipped, pointing at the
        first, so the movement is posted once. Returns {row id: line of its partner}."""
        unmatched = defaultdict(deque)
        out: dict[int, int] = {}
        for source, record in rows:
            parsed = record["parsed"]
            if parsed.get("_errors") or parsed.get("_skip_reason"):
                continue
            words = re.findall(r"[^\W\d_]+", (parsed.get("Notes") or "").split("|")[0].casefold())
            if not words or words[0] not in {"ownership", "transfer"}:
                continue
            try:
                amount = Decimal(parsed["Amount"])
            except ArithmeticError:
                continue
            if not amount.is_finite() or not amount:
                continue
            key = (parsed["Date"], words[0])
            # Repeated equal transfers are distinct. Consume each opposite leg once, in file order.
            opposite = unmatched.get((key, -amount))
            if opposite:
                out[source["id"]] = opposite.popleft()
            else:
                unmatched[key, amount].append(int(parsed.get("_line") or source["row_number"]))
        return out

    def _split_path(self, parsed) -> None:
        """"Personal:Food", "Work > Transportation" in the Category cell are a group and a name (IT-7AA7), unless the
        whole text is already one of your categories ("Bills/Utilities")."""
        text = (parsed.get("Category") or "").strip()
        if not text or (parsed.get("Group") or "").strip():
            return
        group, name = split_category_path(text)
        if not group:
            return
        try:
            self.categories.find_by_text(text)
            return
        except ValidationError as exc:
            if str(exc.message).startswith("Which one"):
                return
        parsed["Group"], parsed["Category"] = group, name

    def _file_split_parts(self, parsed):
        """The parts of a split from the file as (category id, amount), or None when a part names no category."""
        parts = []
        for part in parsed.get("_file_split") or []:
            try:
                text = f"{part['group']} › {part['category']}" if part["group"] else part["category"]
                try:
                    category = self.categories.find_by_text(text)
                except ValidationError:
                    category = self.categories.find_by_text(part["category"])
            except ValidationError:
                return None
            parts.append((category.id, Decimal(part["amount"])))
        return parts or None

    def _category_for(self, parsed, counterparty, outcome=None, usual=None, category_lookup=None):
        """`usual` returns `transactions.usual_categories()`; a preview passes one that computes it once."""
        if outcome and outcome.category_id:
            category = self.categories.get(outcome.category_id)
            # Money out needs a spending category; money in takes income or, as a refund, spending.
            if category.active and (Decimal(parsed["Amount"]) > 0 or category.movement == Movement.OUTFLOW):
                parsed["_rule_id"] = outcome.rule_id
                if Decimal(parsed["Amount"]) < 0:
                    parsed["_rule_split"] = [
                        {"category": self.categories.get(category_id).name, "amount": format(value, "f")}
                        for category_id, value in self.rules.split_for(outcome.rule_id, parsed["Amount"]) or []]
                return category.id
        category_lookup = category_lookup or self.categories.find_by_text
        group = (parsed.get("Group") or "").strip()
        label = (f"{group} › {parsed['Category'].strip()}" if group else (parsed["Category"] or "").strip()).casefold()
        if label and label in self._remembered:
            try:
                saved = self.categories.get(self._remembered[label])
                if saved.active and (Decimal(parsed["Amount"]) > 0 or saved.movement == Movement.OUTFLOW):
                    return saved.id
            except Exception:  # a category deleted since: the name is asked again
                pass
        if parsed["Category"] and group:
            # The file's own group says which of two same-named categories it means ("Work › Transportation").
            try:
                return category_lookup(f"{group} › {parsed['Category']}").id
            except ValidationError:
                pass
        if parsed["Category"]:
            try:
                return category_lookup(parsed["Category"]).id
            except ValidationError as exc:
                if str(exc.message).startswith("Which one"):
                    # "Transportation" under Personal and under Work: say so and leave it for the person, never let the
                    # counterparty's history pick one of two same-named categories (owner, 2026-10-30: ids, not names).
                    parsed["_category_ambiguous"] = exc.message
                    return None
        if counterparty and counterparty["default_category_id"]:
            return counterparty["default_category_id"]
        found = (usual or self.transactions.usual_categories)()
        name = counterparty["name"] if counterparty else parsed["Counterparty"]
        return (found.get(name) or {}).get("category_id")

    def _similarity_warning(self, account_id, parsed):
        if parsed["_errors"]:
            return False
        amount = Decimal(parsed["Amount"])
        if self._seen is not None:
            ids = self._seen["names"].get(self._lower(parsed["Counterparty"].strip()), [])
            target = {"id": ids[0]} if len(ids) == 1 else None
        else:
            targets = self.db.all("SELECT id FROM accounts WHERE active=1 AND lower(name)=lower(?)",
                                  (parsed["Counterparty"].strip(),))
            target = targets[0] if len(targets) == 1 else None
        if target:
            transfer = self.db.scalar(
                "SELECT 1 FROM transactions t "
                "JOIN ledger_entries mine ON mine.transaction_id=t.id AND mine.account_id=? "
                "JOIN ledger_entries other ON other.transaction_id=t.id AND other.account_id=? "
                "WHERE t.status='POSTED' AND t.type='TRF' AND t.date=? "
                "AND mine.amount_e6=? AND other.amount_e6=? LIMIT 1",
                # The imported row is from this account's point of view. If it
                # is the other side of an existing transfer, its signed amount
                # must match this account's existing ledger line exactly.
                (account_id, target["id"], parsed["Date"], int(amount * 1_000_000), int(-amount * 1_000_000)),
            )
            if transfer:
                return True
        if self._seen is not None:
            return (parsed["Date"], int(amount * 1_000_000)) in self._seen["own_amounts"]
        row = self.db.one(
            "SELECT 1 FROM transactions t JOIN ledger_entries l ON l.transaction_id=t.id "
            "WHERE t.status='POSTED' AND t.date=? AND l.account_id=? "
            "AND l.amount_e6=? LIMIT 1",
            (parsed["Date"], account_id, int(amount * 1_000_000)),
        )
        return bool(row)



    def _conversion_legs(self, txn_id):
        from lightning.core.money import from_e6
        rows = self.db.all("SELECT a.name,a.currency,SUM(l.quantity_e6) quantity FROM ledger_entries l "
                           "JOIN accounts a ON a.id=l.account_id JOIN financial_assets f ON f.id=l.asset_id "
                           "WHERE l.transaction_id=? AND l.owner_id IS NULL AND f.is_cash=1 "
                           "GROUP BY a.id ORDER BY a.id", (txn_id,))
        return " · ".join(f"{r['name']}: {from_e6(r['quantity']):f} {r['currency']}" for r in rows)

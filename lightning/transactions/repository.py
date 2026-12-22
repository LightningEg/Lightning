"""SQL for transactions and ledger_entries. Only this module writes them."""

from __future__ import annotations

import re
import sqlite3
from decimal import Decimal

from lightning.core.balances import running_balances
from lightning.core.dates import now_iso
from lightning.core.ledger import Effect, PostingLine
from lightning.core.memo import request_cached
from lightning.core.money import ascii_digits, from_e6, to_e6
from lightning.core.matching import fold_search_text, folded_match_score, NUMERIC
from lightning.core.refs import DocType, parse_ref
from lightning.database.connection import Database

from .domain import LedgerLine, Transaction, TxnFilter, TxnSource, TxnStatus  # noqa: F401


def _line(row: sqlite3.Row) -> LedgerLine:
    return LedgerLine(
        id=row["id"],
        transaction_id=row["transaction_id"],
        line_no=row["line_no"],
        date=row["date"],
        account_id=row["account_id"],
        asset_id=row["asset_id"],
        quantity=from_e6(row["quantity_e6"]),
        unit_price=from_e6(row["unit_price_e6"]),
        amount=from_e6(row["amount_e6"]),
        fx_rate=from_e6(row["fx_rate_e6"]),
        amount_base=from_e6(row["amount_base_e6"]),
        effect=Effect(row["effect"]),
        category_id=row["category_id"],
        memo=row["memo"],
        owner_id=row["owner_id"],
    )


def _header(row: sqlite3.Row) -> Transaction:
    return Transaction(
        id=row["id"],
        ref=row["ref"],
        type=DocType(row["type"]),
        date=row["date"],
        description=row["description"],
        counterparty=row["counterparty"],
        status=TxnStatus(row["status"]),
        source=TxnSource(row["source"]),
        notes=row["notes"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _like(term: str) -> str:
    """A user word -> a safe LIKE pattern (so % and _ are matched literally)."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# One search word must appear somewhere in the transaction: its ref, date, counterparty, description, notes,
# or on one of its lines — account code/name, category code/name, or the amount (e.g. 450.00).
_TERM_SQL = (
    "(t.ref LIKE ? ESCAPE '\\' OR t.date LIKE ? ESCAPE '\\' OR fold(t.counterparty) LIKE ? ESCAPE '\\'"
    " OR fold(t.description) LIKE ? ESCAPE '\\' OR fold(t.notes) LIKE ? ESCAPE '\\'"
    " OR EXISTS (SELECT 1 FROM ledger_entries s JOIN accounts a ON a.id = s.account_id"
    " LEFT JOIN categories c ON c.id = s.category_id WHERE s.transaction_id = t.id AND ("
    " a.code LIKE ? ESCAPE '\\' OR fold(a.name) LIKE ? ESCAPE '\\' OR c.code LIKE ? ESCAPE '\\'"
    " OR fold(c.name) LIKE ? ESCAPE '\\' OR printf('%.2f', abs(s.amount_e6) / 1000000.0) LIKE ? ESCAPE '\\'"
    " OR CAST(abs(s.amount_e6) / 1000000.0 + 0.5 AS INTEGER) = ?)))"  # a whole number finds the figure the pages show
)


def search_terms(text: str) -> list[str]:
    """'Carrefour 10,000' -> ['Carrefour', '10000']: every word must match; thousands separators ignored."""
    terms = []
    for word in re.findall(r"\S+", ascii_digits(text or "")):
        if re.fullmatch(r"[\d,.\-]+", word):
            word = word.replace(",", "").lstrip("-")
        if word:
            terms.append(word)
    return terms


class TransactionRepository:
    def __init__(self, db: Database):
        self.db = db

    # -- refs --------------------------------------------------------------
    def next_seq(self, prefix: str) -> int:
        # Refs starting with the prefix ("OUT-2026-09-25-") sort between it and the prefix with its
        # last character raised by one, so the ref index answers a range instead of a LIKE scan (9I).
        rows = self.db.all("SELECT ref FROM transactions WHERE ref>=? AND ref<?",
                           (prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)))
        return max((parse_ref(r["ref"])[2] for r in rows), default=0) + 1

    # -- writing -----------------------------------------------------------
    def insert(self, t: Transaction, lines: list[PostingLine], counterparty_id: int | None = None) -> int:
        now = now_iso()
        cur = self.db.execute(
            "INSERT INTO transactions(ref, type, date, description, counterparty, status, source,"
            " notes, created_at, updated_at, counterparty_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                t.ref,
                t.type.value,
                t.date,
                t.description,
                t.counterparty,
                t.status.value,
                t.source.value,
                t.notes,
                now,
                now,
                counterparty_id,
            ),
        )
        txn_id = int(cur.lastrowid)
        self._insert_lines(txn_id, t.date, lines)
        return txn_id

    def update_header(self, t: Transaction, counterparty_id: int | None = None) -> None:
        self.db.execute(
            "UPDATE transactions SET date=?, description=?, counterparty=?, status=?, notes=?,"
            " updated_at=?, counterparty_id=? WHERE id=?",
            (t.date, t.description, t.counterparty, t.status.value, t.notes, now_iso(), counterparty_id, t.id),
        )

    def replace_lines(self, txn_id: int, date: str, lines: list[PostingLine]) -> None:
        self.db.execute("DELETE FROM ledger_entries WHERE transaction_id = ?", (txn_id,))
        self._insert_lines(txn_id, date, lines)

    def reserve_links(self, txn_id: int) -> list[dict]:
        """The reserves that paid for an expense, as stored: its lines cannot be replaced without clearing them."""
        return [dict(row) for row in self.db.all(
            "SELECT id,reserve_id,transaction_id,amount_e6,planned_item_id,created_at,updated_at "
            "FROM reserve_transaction_links WHERE transaction_id=? ORDER BY id", (txn_id,))]

    def restore_reserve_links(self, links: list[dict], spent: Decimal) -> None:
        """Put cleared links back, together never above ``spent`` (a new date may bring another exchange rate)."""
        room = to_e6(spent)
        for link in links:
            link["amount_e6"] = min(link["amount_e6"], room)
            room -= link["amount_e6"]
            if link["amount_e6"] > 0:
                self.db.execute(
                    "INSERT INTO reserve_transaction_links(id,reserve_id,transaction_id,amount_e6,planned_item_id,"
                    "created_at,updated_at) VALUES (:id,:reserve_id,:transaction_id,:amount_e6,:planned_item_id,"
                    ":created_at,:updated_at)", link)

    def set_status(self, txn_id: int, status: TxnStatus) -> None:
        self.db.execute(
            "UPDATE transactions SET status=?, updated_at=? WHERE id=?", (status.value, now_iso(), txn_id)
        )

    def _insert_lines(self, txn_id: int, date: str, lines: list[PostingLine]) -> None:
        for n, line in enumerate(lines, start=1):
            self.db.execute(
                "INSERT INTO ledger_entries(transaction_id, line_no, date, account_id, asset_id,"
                " quantity_e6, unit_price_e6, amount_e6, fx_rate_e6, amount_base_e6, effect,"
                " category_id, memo, owner_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    txn_id,
                    n,
                    date,
                    line.account_id,
                    line.asset_id,
                    to_e6(line.quantity),
                    to_e6(line.unit_price),
                    to_e6(line.amount),
                    to_e6(line.fx_rate),
                    to_e6(line.amount_base),
                    line.effect.value,
                    line.category_id,
                    line.memo,
                    line.owner_id,
                ),
            )

    # -- reading -----------------------------------------------------------
    def get(self, txn_id: int) -> Transaction | None:
        row = self.db.one("SELECT * FROM transactions WHERE id = ?", (txn_id,))
        if not row:
            return None
        t = _header(row)
        t.lines = self.lines_for([t.id])[t.id]
        return t

    def get_many(self, txn_ids: list[int]) -> dict[int, Transaction]:
        """The transactions with these ids, with their lines, in two reads (the ones that do not exist are left out)."""
        found: dict[int, Transaction] = {}
        for start in range(0, len(txn_ids), 500):
            chunk = txn_ids[start : start + 500]
            marks = ",".join("?" * len(chunk))
            for row in self.db.all(f"SELECT * FROM transactions WHERE id IN ({marks})", tuple(chunk)):
                found[row["id"]] = _header(row)
        for txn_id, lines in self.lines_for(list(found)).items():
            found[txn_id].lines = lines
        return found

    def get_by_ref(self, ref: str) -> Transaction | None:
        txn_id = self.db.scalar("SELECT id FROM transactions WHERE ref = ?", (ref,))
        return self.get(txn_id) if txn_id else None

    def lines_for(self, txn_ids: list[int]) -> dict[int, list[LedgerLine]]:
        result: dict[int, list[LedgerLine]] = {i: [] for i in txn_ids}
        for start in range(0, len(txn_ids), 500):
            chunk = txn_ids[start : start + 500]
            marks = ",".join("?" * len(chunk))
            for row in self.db.all(
                f"SELECT * FROM ledger_entries WHERE transaction_id IN ({marks}) ORDER BY transaction_id, line_no",
                tuple(chunk),
            ):
                result[row["transaction_id"]].append(_line(row))
        return result

    def list(self, f: TxnFilter) -> tuple[list[Transaction], int]:
        clause, params = self._where(f)
        total = self.db.scalar(f"SELECT COUNT(*) FROM transactions t WHERE {clause}", tuple(params)) or 0
        rows = self.db.all(
            f"SELECT t.* FROM transactions t WHERE {clause} ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?",
            (*params, f.limit, f.offset),
        )
        txns = [_header(r) for r in rows]
        lines = self.lines_for([t.id for t in txns])
        for t in txns:
            t.lines = lines[t.id]
        return txns, int(total)

    def editable_text(self, f: TxnFilter):
        """Project just the editable fields. Apply the same eligibility rules as bulk_update."""
        clause, params = self._where(f)
        return self.db.all(
            f"SELECT t.id, t.counterparty, t.notes FROM transactions t WHERE {clause} "
            "AND t.type IN ('IN','OUT') AND (SELECT COUNT(*) FROM ledger_entries l "
            "WHERE l.transaction_id=t.id AND l.category_id IS NOT NULL)=1 ORDER BY t.id", tuple(params))

    def ids(self, f: TxnFilter) -> list[int]:
        """The ids `list` would return for the same filter, without building the transactions."""
        clause, params = self._where(f)
        rows = self.db.all(
            f"SELECT t.id FROM transactions t WHERE {clause} ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?",
            (*params, f.limit, f.offset),
        )
        return [int(row["id"]) for row in rows]

    def newest_search_ids(self, text: str, limit: int) -> tuple[list[int], int]:
        clause, params = self._where(TxnFilter(search=text))
        rows = self.db.all(
            f"SELECT t.id, COUNT(*) OVER () AS total FROM transactions t WHERE {clause}"
            " ORDER BY t.date DESC, t.id DESC LIMIT ?", (*params, limit))
        return [row["id"] for row in rows], rows[0]["total"] if rows else 0

    def _where(self, f: TxnFilter) -> tuple[str, list]:
        where, params = ["1=1"], []
        if f.restorable:
            where.append("t.status='VOID' AND NOT (t.type='VAL' AND t.source='SYSTEM' AND NOT EXISTS "
                         "(SELECT 1 FROM reevaluation_account_posts p WHERE p.transaction_id=t.id))")
        elif not f.include_void:
            where.append("t.status != 'VOID'")
        if f.account_id is not None:
            where.append("EXISTS (SELECT 1 FROM ledger_entries le WHERE le.transaction_id = t.id AND le.account_id = ?)")
            params.append(f.account_id)
        if f.category_ids:
            marks = ",".join("?" * len(f.category_ids))
            where.append(
                f"EXISTS (SELECT 1 FROM ledger_entries le WHERE le.transaction_id = t.id AND le.category_id IN ({marks}))"
            )
            params.extend(f.category_ids)
        if f.types:
            where.append(f"t.type IN ({','.join('?' * len(f.types))})")
            params.extend(t.value for t in f.types)
        if f.date_from:
            where.append("t.date >= ?")
            params.append(f.date_from)
        if f.date_to:
            where.append("t.date <= ?")
            params.append(f.date_to)
        category_labels = {key: fold_search_text(label) for key, label in (f.category_labels or {}).items()}
        for term in search_terms(f.search):
            folded = fold_search_text(term)
            alternatives, identity_params = self._entity_matches(term, folded, category_labels)
            where.append("(" + _TERM_SQL + (" OR " + " OR ".join(alternatives) if alternatives else "") + ")")
            literal_pattern = _like(term)
            folded_pattern = _like(folded) if folded else None
            # An amount is matched as an amount (IV-11Z, r57 F5): "500" finds 500 (and 499.75, shown as 500), never
            # 45,000 or 138,500; "3250.7" finds 3,250.75. Other words still match inside the printed amount.
            amount_pattern = (None if re.fullmatch(r"\d+", term) else _like(term)[1:] if re.fullmatch(r"\d+\.\d*", term)
                              else literal_pattern)
            params.extend((literal_pattern, literal_pattern, folded_pattern, folded_pattern, folded_pattern,
                           literal_pattern, folded_pattern, literal_pattern, folded_pattern, amount_pattern))
            params.append(int(term) if term.isdecimal() else None)
            params.extend(identity_params)  # 3251 finds 3,250.75, shown as 3,251
        return " AND ".join(where), params

    def _entity_matches(self, term: str, folded: str, category_labels: dict[int, str]) -> tuple[list[str], list]:
        """History includes archived identities; numeric/date/ref terms remain literal."""
        if NUMERIC.fullmatch(term) or re.fullmatch(r"[A-Z]{2,5}-\d{4}-\d{2}-\d{2}-\d+(?:/\d+)?", term.upper()):
            return [], []
        clauses, params = [], []
        sources = (
            ("Counterparty", "SELECT c.id,c.name label,'' code FROM counterparties c"
             " WHERE EXISTS (SELECT 1 FROM transactions t WHERE t.counterparty_id=c.id) UNION ALL"
             " SELECT a.counterparty_id,a.alias,'' FROM counterparty_aliases a"
             " WHERE EXISTS (SELECT 1 FROM transactions t WHERE t.counterparty_id=a.counterparty_id)",
             "t.counterparty_id"),
            ("Account", "SELECT id,name label,code FROM accounts", "account_id"),
            ("Category", "SELECT id,name label,code FROM categories", "category_id"),
        )
        for kind, sql, column in sources:
            matches = {row["id"] for row in self.db.all(sql)
                       if folded_match_score(folded, fold_search_text(row["label"]), True, kind) or
                       (row["code"] and folded_match_score(folded, fold_search_text(row["code"]), False, kind))}
            if kind == "Category" and folded:
                matches.update(key for key, label in category_labels.items() if folded in label)
            ids = sorted(matches)
            # Chunk to keep SQLite variable/expression limits bounded, including very short prefixes.
            for start in range(0, len(ids), 400):
                chunk = ids[start:start + 400]
                test = f"{column} IN ({','.join('?' for _ in chunk)})"
                clauses.append(test if column == "t.counterparty_id" else
                               f"EXISTS (SELECT 1 FROM ledger_entries em WHERE em.transaction_id=t.id AND em.{test})")
                params.extend(chunk)
        return clauses, params

    def opening_txn_id(self, account_id: int, asset_id: int | None = None, exclude_id: int | None = None) -> int | None:
        """The live opening balance of an account's cash (asset_id None) or of one holding."""
        asset_rule = "le.asset_id = ?" if asset_id is not None else \
            "le.asset_id IN (SELECT id FROM financial_assets WHERE is_cash = 1)"
        params = [account_id] + ([asset_id] if asset_id is not None else []) + [exclude_id]
        return self.db.scalar(
            "SELECT t.id FROM transactions t JOIN ledger_entries le ON le.transaction_id = t.id"
            f" WHERE t.type = 'OPN' AND t.status != 'VOID' AND le.account_id = ? AND {asset_rule}"
            " AND t.id IS NOT ? ORDER BY t.id LIMIT 1",
            tuple(params),
        )

    def lowest_running_quantity(self, account_id: int, asset_id: int) -> tuple[int, str | None]:
        """Smallest quantity an (account, holding) ever reaches over time, and the date it happens."""
        # Preserve the old SQL window's exact row order, but stream the shared walk.
        # Do not net same-day entries: a historical intraday deficit still matters here.
        cursor = self.db.execute(
            "SELECT le.date, le.quantity_e6 FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id "
            "WHERE t.status='POSTED' AND le.account_id=? AND le.asset_id=? "
            "ORDER BY le.date, t.id, le.line_no", (account_id, asset_id))
        try:
            steps = running_balances((row["date"], int(row["quantity_e6"])) for row in cursor)
            lowest = min(steps, key=lambda step: step.after, default=None)
            return (lowest.after, lowest.day) if lowest is not None else (0, None)
        finally:
            cursor.close()


    def common_categories(self, kind: str, since: str, limit: int) -> list[int]:
        """The categories most often used on posted entries of one kind (IN or OUT) since a date, most used first."""
        return [int(row["category_id"]) for row in self.db.all(
            "SELECT le.category_id, COUNT(DISTINCT t.id) AS n FROM transactions t"
            " JOIN ledger_entries le ON le.transaction_id = t.id"
            " WHERE t.status = 'POSTED' AND t.type = ? AND t.date >= ? AND le.category_id IS NOT NULL"
            " GROUP BY le.category_id ORDER BY n DESC, le.category_id LIMIT ?", (kind, since, limit))]

    @request_cached
    def recent_categories(self, window: int) -> list:
        """Each counterparty's last ``window`` categorised transactions, newest first, under its saved
        name (so aliases count together); one row per transaction and category."""
        return self.db.all(
            "SELECT counterparty, category_id, date, id FROM ("
            " SELECT COALESCE(cp.name, t.counterparty) AS counterparty, le.category_id, t.date, t.id,"
            "  DENSE_RANK() OVER (PARTITION BY COALESCE(cp.name, t.counterparty) ORDER BY t.date DESC, t.id DESC) AS n"
            " FROM transactions t JOIN ledger_entries le ON le.transaction_id = t.id"
            " LEFT JOIN counterparties cp ON cp.id = t.counterparty_id"
            " WHERE t.status = 'POSTED' AND t.counterparty != '' AND le.category_id IS NOT NULL"
            " GROUP BY t.id, le.category_id"
            ") WHERE n <= ? ORDER BY counterparty, date DESC, id DESC",
            (window,),
        )

    def payee_entries_since(self, since: str) -> list:
        """Money in/out with a payee since a day, newest first, one row per transaction: [{counterparty, account_id,
        category_id, effect, date, id}] under the saved name. The account and category are the first money line's."""
        return self.db.all(
            "SELECT COALESCE(cp.name, t.counterparty) AS counterparty, le.account_id, le.category_id, le.effect, t.date, t.id"
            " FROM transactions t JOIN ledger_entries le ON le.transaction_id = t.id"
            " LEFT JOIN counterparties cp ON cp.id = t.counterparty_id"
            " WHERE t.status = 'POSTED' AND t.type IN ('IN','OUT') AND t.counterparty != '' AND t.date >= ?"
            "  AND le.effect IN ('INFLOW','OUTFLOW') AND le.category_id IS NOT NULL"
            " GROUP BY t.id ORDER BY t.date DESC, t.id DESC",
            (since,),
        )

    def has_expense(self, account_id: int, day: str, payee: str, amount) -> bool:
        """Check a draft against the cash paid on this account, including all parts of a split."""
        rows = self.db.all(
            "SELECT t.counterparty, SUM(le.quantity_e6) FROM transactions t "
            "JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id "
            "WHERE t.status='POSTED' AND t.type='OUT' AND t.date=? AND le.account_id=? AND a.is_cash=1 "
            "GROUP BY t.id", (day, account_id))
        return any(row[0].strip().casefold() == payee and abs(from_e6(row[1])) == amount for row in rows)

    def recent_expense_entries(self, limit: int = 60) -> list:
        """Money-out entries with a payee, newest first, one row per transaction: [{counterparty, account_id,
        category_id, amount_e6, date, id}] (IV-11M4: the Add sheet's Log again chips)."""
        return self.db.all(
            "SELECT COALESCE(cp.name, t.counterparty) AS counterparty, le.account_id, le.category_id,"
            " SUM(ABS(le.amount_e6)) AS amount_e6, t.date, t.id"
            " FROM transactions t JOIN ledger_entries le ON le.transaction_id = t.id"
            " JOIN categories cat ON cat.id = le.category_id AND cat.is_system = 0"  # never Unaccounted
            " LEFT JOIN counterparties cp ON cp.id = t.counterparty_id"
            " WHERE t.status = 'POSTED' AND t.type = 'OUT' AND t.counterparty != ''"
            "  AND le.effect = 'OUTFLOW' AND le.category_id IS NOT NULL"
            " GROUP BY t.id ORDER BY t.date DESC, t.id DESC LIMIT ?",
            (limit,),
        )

    def expense_extras(self, limit: int = 400) -> list:
        """Money-out entries with a payee, newest first: [{counterparty, split, work}], where ``split`` says a share
        went to someone's Owed to you account and ``work`` that the expense has a work claim (IV-11U: the Add sheet
        opens those fields for a payee whose last expense had them)."""
        return self.db.all(
            "SELECT COALESCE(cp.name, t.counterparty) AS counterparty,"
            " EXISTS (SELECT 1 FROM ledger_entries s JOIN accounts a ON a.id = s.account_id"
            "  WHERE s.transaction_id = t.id AND a.account_type = 'RECEIVABLE') AS split,"
            " EXISTS (SELECT 1 FROM reimbursement_claims rc WHERE rc.expense_id = t.id) AS work"
            " FROM transactions t LEFT JOIN counterparties cp ON cp.id = t.counterparty_id"
            " WHERE t.status = 'POSTED' AND t.type = 'OUT' AND t.counterparty != ''"
            " ORDER BY t.date DESC, t.id DESC LIMIT ?",
            (limit,),
        )

    def cash_after(self, account_id: int, day: str, txn_id: int) -> int:
        """The account's cash (millionths) just after one transaction: everything on earlier days plus that day's own
        entries up to and including it, in the register's order (date, then id)."""
        return int(self.db.scalar(
            "SELECT COALESCE(SUM(le.quantity_e6), 0) FROM ledger_entries le"
            " JOIN transactions t ON t.id = le.transaction_id AND t.status = 'POSTED'"
            " WHERE le.account_id = ? AND le.asset_id IN (SELECT id FROM financial_assets WHERE is_cash = 1)"
            "  AND (le.date < ? OR (le.date = ? AND t.id <= ?))",
            (account_id, day, day, txn_id)) or 0)

    def recent_accounts(self, window: int) -> list:
        """Each counterparty's last ``window`` money in/out transactions with the account each used, newest first,
        under its saved name: [{counterparty, account_id, date, id}] (one row per transaction)."""
        return self.db.all(
            "SELECT counterparty, account_id, date, id FROM ("
            " SELECT COALESCE(cp.name, t.counterparty) AS counterparty, le.account_id, t.date, t.id,"
            "  DENSE_RANK() OVER (PARTITION BY COALESCE(cp.name, t.counterparty) ORDER BY t.date DESC, t.id DESC) AS n"
            " FROM transactions t JOIN ledger_entries le ON le.transaction_id = t.id"
            " LEFT JOIN counterparties cp ON cp.id = t.counterparty_id"
            " WHERE t.status = 'POSTED' AND t.type IN ('IN','OUT') AND t.counterparty != ''"
            "  AND le.effect IN ('INFLOW','OUTFLOW')"
            " GROUP BY t.id"
            ") WHERE n <= ? ORDER BY counterparty, date DESC, id DESC",
            (window,),
        )

    def last_accounts(self) -> list:
        """Each counterparty's most recent account (money in or out), under its saved name: [{counterparty, account_id}]."""
        return self.db.all(
            "SELECT counterparty, account_id FROM ("
            " SELECT COALESCE(cp.name, t.counterparty) AS counterparty, le.account_id,"
            "  ROW_NUMBER() OVER (PARTITION BY COALESCE(cp.name, t.counterparty) ORDER BY t.date DESC, t.id DESC, le.line_no) AS n"
            " FROM transactions t JOIN ledger_entries le ON le.transaction_id = t.id"
            " LEFT JOIN counterparties cp ON cp.id = t.counterparty_id"
            " WHERE t.status = 'POSTED' AND t.type IN ('IN','OUT') AND t.counterparty != '' AND le.category_id IS NOT NULL"
            ") WHERE n = 1",
        )

    def category_use(self, effect: str, since: str, hours: tuple[int, int] | None = None) -> list:
        """Categories a person filed money of one effect (INFLOW or OUTFLOW) under since a day, most used first:
        [{category_id, uses}]. One count per transaction; split rows count once per category. With ``hours`` (first,
        last local hour) the ones this person typed by hand in those hours come first (3AY7: the chips follow the time
        of day); imports and samples share one moment, so only hand-typed entries count for the hour."""
        low, high = hours if hours else (-1, -1)
        return self.db.all(
            "SELECT le.category_id AS category_id, COUNT(DISTINCT t.id) AS uses, MAX(t.date) AS last,"
            " COUNT(DISTINCT CASE WHEN t.source = 'MANUAL' AND CAST(substr(t.created_at, 12, 2) AS INTEGER) BETWEEN ? AND ?"
            " THEN t.id END) AS band"
            " FROM ledger_entries le JOIN transactions t ON t.id = le.transaction_id"
            " WHERE t.status = 'POSTED' AND t.type IN ('IN','OUT') AND le.effect = ? AND le.category_id IS NOT NULL"
            " AND t.date >= ? GROUP BY le.category_id ORDER BY band DESC, uses DESC, last DESC, le.category_id",
            (low, high, effect, since),
        )

    def account_use(self, since: str) -> list:
        """Accounts that took a person's own entries (money in, out or a transfer) since a day, most used first:
        [{account_id, uses}]."""
        return self.db.all(
            "SELECT le.account_id AS account_id, COUNT(DISTINCT t.id) AS uses, MAX(t.date) AS last"
            " FROM ledger_entries le JOIN transactions t ON t.id = le.transaction_id"
            " WHERE t.status = 'POSTED' AND t.type IN ('IN','OUT','TRF') AND t.date >= ?"
            " GROUP BY le.account_id ORDER BY uses DESC, last DESC, le.account_id",
            (since,),
        )

    def earliest_activity(self, account_id: int) -> str | None:
        return self.db.scalar(
            "SELECT MIN(le.date) FROM ledger_entries le JOIN transactions t ON t.id = le.transaction_id"
            " WHERE le.account_id = ? AND t.status = 'POSTED' AND t.type != 'OPN'",
            (account_id,),
        )

    def count_for_account(self, account_id: int) -> int:
        return int(
            self.db.scalar(
                "SELECT COUNT(DISTINCT le.transaction_id) FROM ledger_entries le"
                " JOIN transactions t ON t.id = le.transaction_id"
                " WHERE le.account_id = ? AND t.status != 'VOID'",
                (account_id,),
            )
            or 0
        )

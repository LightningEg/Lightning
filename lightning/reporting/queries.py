"""Read-only SQL for reports.

Reporting owns no tables; it reads the ledger (and later prices/FX) directly for speed.
Only POSTED transactions count. All sums are over exact integer (_e6) columns.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from operator import itemgetter

from lightning.core.memo import in_request, request_cached
from lightning.database.connection import Database

from .price_sources import source_rank

# "+" keeps SQLite off the status index: nearly every entry is posted, so starting there read the whole ledger for one month.
POSTED = "JOIN transactions t ON t.id = le.transaction_id AND +t.status = 'POSTED'"
CASH_ONLY = "le.asset_id IN (SELECT id FROM financial_assets WHERE is_cash = 1)"
IN_PERIOD = "le.account_id IN (SELECT id FROM accounts) AND le.date BETWEEN ? AND ?"  # every account: its index by date finds the days


# The lines of money in and out that a category figure counts. Naming the categories lets the index by category and date
# find the days asked for.
CATEGORISED = ("le.category_id IN (SELECT id FROM categories WHERE code<>'EXP.SYSTEM.CUSTODY')"
               " AND le.effect IN ('INFLOW','OUTFLOW') AND le.owner_id IS NULL")


class _PriceHistory:
    """Read-only rows, one preferred quote per day in chronological order."""

    def __init__(self, rows):
        preferred = {}
        for row in rows:
            day = row["date"]
            current = preferred.get(day)
            if current is None or source_rank(row["source"]) < source_rank(current["source"]):
                preferred[day] = row
        self.rows = tuple(preferred[day] for day in sorted(preferred))

    def latest(self, day: str) -> dict | None:
        end = bisect_right(self.rows, day, key=itemgetter("date"))
        return dict(self.rows[end - 1]) if end else None


@request_cached
def has_work_claims(db: Database) -> bool:
    """Whether any claim is paid for work. The views of what work covers read the whole ledger, and are empty without one."""
    return bool(db.scalar("SELECT 1 FROM reimbursement_claims WHERE paid_for_work=1 LIMIT 1"))


def work_totals(db: Database) -> str:
    """What to join for the part of each line that work covers: the view, or an empty table when no claim is for work."""
    return "work_claim_line_totals" if has_work_claims(db) else "(SELECT 0 transaction_id,0 line_no,0 amount_e6 WHERE 0)"


@request_cached
def effective_parts(db: Database) -> list[dict]:
    """The view ``effective_lines`` with each part's transaction, read once: the view works out every linked payment,
    whatever is asked of it."""
    if not db.scalar("SELECT EXISTS(SELECT 1 FROM refund_links) OR EXISTS(SELECT 1 FROM budget_estimate_dates) "
                     "OR EXISTS(SELECT 1 FROM reimbursement_receipts WHERE receipt_id IS NOT NULL)"):
        return []  # nothing linked and no date changed: the view is empty
    return [dict(row) for row in db.all(
        "SELECT v.kind,v.transaction_id payment_id,v.line_no,v.category_id,v.posting_date,v.effective_date,"
        "v.amount_e6,le.effect,t.id transaction_id,t.ref,t.counterparty,t.counterparty_id,t.description,"
        "CASE WHEN v.expense_id IS NULL THEN le.account_id ELSE (SELECT x.account_id FROM ledger_entries x "
        "WHERE x.transaction_id=v.expense_id ORDER BY x.line_no LIMIT 1) END account_id "
        "FROM effective_lines v JOIN ledger_entries le ON le.transaction_id=v.transaction_id AND le.line_no=v.line_no "
        "JOIN transactions t ON t.id=COALESCE(v.expense_id,v.transaction_id)")]


class ReportQueries:
    def __init__(self, db: Database):
        self.db = db

    @request_cached
    def _month_ends(self) -> tuple[list[str], list[dict]]:
        """What every account held of every asset, units and cost, after each month with entries. A chart asks for a
        dozen days and one read of the ledger answers them all."""
        months, ends = [], []
        for row in self.db.all(
                "SELECT substr(le.date,1,7) AS month, le.account_id, le.asset_id, SUM(le.quantity_e6) AS quantity_e6,"
                f" SUM(le.amount_base_e6) AS cost_base_e6 FROM ledger_entries le {POSTED} GROUP BY 1,2,3 ORDER BY 1"):
            if not months or months[-1] != row["month"]:
                months.append(row["month"])
                ends.append(dict(ends[-1]) if ends else {})
            key = (row["account_id"], row["asset_id"])
            quantity, cost = ends[-1].get(key, (0, 0))
            ends[-1][key] = (quantity + row["quantity_e6"], cost + row["cost_base_e6"])
        return months, ends

    def holdings(self, as_of: str) -> list[dict]:
        months, ends = self._month_ends()
        month = as_of[:7]
        before = bisect_left(months, month)
        held = dict(ends[before - 1]) if before else {}
        if before < len(months) and months[before] == month:  # the days of its own month
            for row in self.db.all(
                    f"SELECT le.account_id, le.asset_id, SUM(le.quantity_e6) AS quantity_e6,"
                    f" SUM(le.amount_base_e6) AS cost_base_e6"
                    f" FROM ledger_entries le {POSTED} WHERE {IN_PERIOD}"
                    f" GROUP BY le.account_id, le.asset_id", (month, as_of)):
                key = (row["account_id"], row["asset_id"])
                quantity, cost = held.get(key, (0, 0))
                held[key] = (quantity + row["quantity_e6"], cost + row["cost_base_e6"])
        return [{"account_id": account_id, "asset_id": asset_id, "quantity_e6": quantity, "cost_base_e6": cost}
                for (account_id, asset_id), (quantity, cost) in sorted(held.items())]

    def flows_by_holding(self, date_from: str, date_to: str) -> list[dict]:
        rows = self.db.all(
            f"SELECT le.account_id, le.asset_id, SUM(le.quantity_e6) AS quantity_e6,"
            f" SUM(le.amount_base_e6) AS amount_base_e6"
            f" FROM ledger_entries le {POSTED} WHERE {IN_PERIOD} AND le.effect<>'REVALUATION'"
            f" GROUP BY le.account_id, le.asset_id",
            (date_from, date_to),
        )
        return [dict(r) for r in rows]

    @request_cached(deep=True)
    def effect_totals(self, date_from: str, date_to: str) -> dict[str, int]:
        rows = self.db.all(
            f"SELECT le.effect, SUM(le.amount_base_e6) AS total"
            f" FROM ledger_entries le {POSTED} WHERE {IN_PERIOD}"
            " GROUP BY le.effect",
            (date_from, date_to),
        )
        return {r["effect"]: int(r["total"] or 0) for r in rows}

    @request_cached
    def effective_lines(self) -> list[dict]:
        """Every part of a spending line that counts on its own terms (view ``effective_lines``): money that pays an
        expense back counts on that expense's day, in its name and account; an entry with a chosen date on that day."""
        return [row for row in effective_parts(self.db) if row["amount_e6"]]

    @request_cached
    def _work_lines(self) -> list[dict]:
        """What work covers of each counted line. The view works out every claim, so a page reads it once and takes it
        off its totals, instead of joining it into each of them."""
        if not has_work_claims(self.db):
            return []
        return [dict(row) for row in self.db.all(
            "SELECT le.transaction_id,le.line_no,le.date,le.category_id,le.effect,w.amount_e6 FROM work_claim_line_totals w "
            "JOIN ledger_entries le ON le.transaction_id=w.transaction_id AND le.line_no=w.line_no "
            f"{POSTED} WHERE w.amount_e6<>0 AND {CATEGORISED}")]

    def _less_work(self, rows: list[dict], start: str, end: str, key_length: int = 0) -> list[dict]:
        """Totals of whole lines, less what work covers of them. A covered line is in its own total, so no row is added."""
        off: dict[tuple, int] = {}
        for line in self._work_lines():
            if start <= line["date"] <= end:
                key = (line["date"][:key_length], line["category_id"], line["effect"])
                off[key] = off.get(key, 0) + line["amount_e6"]
        for row in rows if off else ():
            row["total"] -= off.get((row.get("key", ""), row["category_id"], row["effect"]), 0)
        return rows

    def _on_effective_dates(self, rows, start: str, end: str, key_length: int = 0) -> list[dict]:
        """Totals read by posting date, with each effective line taken off its posting day and put on its effective one."""
        moved = self.effective_lines()
        if not moved:
            return rows
        totals = {(row.get("key", ""), row["category_id"], row["effect"]): int(row["total"]) for row in rows}
        left, arrived = set(), set()  # a day whose only line moved away spent nothing of its own: no row, not a zero
        for line in moved:
            for day, effect, amount, seen in ((line["posting_date"], line["effect"], -line["amount_e6"], left),
                                              (line["effective_date"], "OUTFLOW", line["amount_e6"], arrived)):
                if start <= day <= end:
                    key = (day[:key_length], line["category_id"], effect)
                    totals[key] = totals.get(key, 0) + amount
                    seen.add(key)
        return [{"key": key[0], "category_id": key[1], "effect": key[2], "total": total}
                for key, total in totals.items() if total or key in arrived or key not in left]

    @request_cached(deep=True)
    def category_totals(self, date_from: str, date_to: str, *, personal: bool = False, posted: bool = False) -> list[dict]:
        """``personal`` reads what counts as the person's own spending: less what work covers and, unless ``posted``
        asks for the days money moved, on its effective date."""
        rows = [dict(row) for row in self._category_rows(date_from, date_to)]
        if not personal:
            return rows
        rows = self._less_work(rows, date_from, date_to)
        return rows if posted else self._on_effective_dates(rows, date_from, date_to)

    @request_cached
    def _category_rows(self, date_from: str, date_to: str) -> list:
        """Read once for a month's money in and out and for its spending."""
        return self.db.all(
            f"SELECT le.category_id, le.effect, SUM(le.amount_base_e6) AS total"
            f" FROM ledger_entries le {POSTED}"
            f" WHERE le.date BETWEEN ? AND ? AND {CATEGORISED}"
            " GROUP BY le.category_id, le.effect", (date_from, date_to))

    @request_cached(deep=True)
    def category_totals_by_date(self, date_from: str, date_to: str, key_length: int = 10, *, personal: bool = False) -> list[dict]:
        """The same totals as category_totals, split by day (key_length 10, yyyy-mm-dd) or month (7)."""
        rows = self.db.all(
            f"SELECT substr(le.date, 1, ?) AS key, le.category_id, le.effect, SUM(le.amount_base_e6) AS total"
            f" FROM ledger_entries le {POSTED}"
            f" WHERE le.date BETWEEN ? AND ? AND {CATEGORISED}"
            " GROUP BY key, le.category_id, le.effect",
            (key_length, date_from, date_to),
        )
        rows = [dict(r) for r in rows]
        if not personal:
            return rows
        return self._on_effective_dates(self._less_work(rows, date_from, date_to, key_length), date_from, date_to, key_length)

    def work_spending_offsets(self, start: str, end: str, key_length: int) -> list[dict]:
        """What work covers (below zero) per day or month and category."""
        totals: dict[tuple[str, int], int] = {}
        for day, category_id, amount in self._work_offsets_by_day():
            if start <= day <= end:
                key = (day[:key_length], category_id)
                totals[key] = totals.get(key, 0) + amount
        return [{"key": key, "category_id": category_id, "total": total} for (key, category_id), total in totals.items()]

    @request_cached
    def _work_offsets_by_day(self) -> list[tuple[str, int, int]]:
        """Read once: the view works every claim out whatever days are asked for, and one page asks for ten periods."""
        if not has_work_claims(self.db):
            return []
        return [(row["date"], row["category_id"], int(row["total"])) for row in self.db.all(
            "SELECT date,category_id,SUM(amount_e6) total FROM work_claim_allocations GROUP BY date,category_id "
            "ORDER BY date,category_id")]

    def spending_lines(self, date_from: str, date_to: str, *, personal: bool = True) -> list[dict]:
        """Categorised money in and out lines with their transaction, account and counterparty: the
        same lines as category_totals, one row per line. Money that pays an expense back is that expense's own row,
        with the payment in ``payment_id``."""
        rows = self.db.all(
            f"SELECT le.transaction_id, le.line_no, le.date, le.account_id, le.category_id, le.effect, le.amount_base_e6 AS amount,"
            f" t.ref, t.counterparty, t.counterparty_id, t.description"
            f" FROM ledger_entries le {POSTED}"
            f" WHERE le.date BETWEEN ? AND ? AND {CATEGORISED} ORDER BY le.transaction_id, le.line_no",
            (date_from, date_to),
        )
        lines = [dict(r) for r in rows]
        if personal and (covered := {(w["transaction_id"], w["line_no"]): w["amount_e6"] for w in self._work_lines()}):
            for line in lines:
                line["amount"] -= covered.get((line["transaction_id"], line["line_no"]), 0)
        moved = self.effective_lines() if personal else []
        if not moved:
            return lines
        off: dict[tuple[int, int], int] = {}
        for part in moved:
            key = (part["payment_id"], part["line_no"])
            off[key] = off.get(key, 0) + part["amount_e6"]
        for line in lines:
            line["amount"] -= off.get((line["transaction_id"], line["line_no"]), 0)
        lines = [line for line in lines if line["amount"] or (line["transaction_id"], line["line_no"]) not in off]
        return lines + [{**part, "date": part["effective_date"], "effect": "OUTFLOW", "amount": part["amount_e6"]}
                        for part in moved if date_from <= part["effective_date"] <= date_to]

    def ai_analysis_lines(self, date_from: str, date_to: str) -> list[dict]:
        """Owned posted ledger lines for a local analysis workbook, without pagination."""
        rows = self.db.all(
            "SELECT le.transaction_id,le.line_no,le.date,le.account_id,a.code AS account_code,a.name AS account_name,"
            "a.currency AS account_currency,le.asset_id,f.code AS asset_code,f.name AS asset_name,f.currency AS currency,"
            "t.ref,t.type,t.description,t.counterparty,t.notes,le.category_id,c.code AS category_code,"
            "c.name AS category_name,c.direction,c.income_class,c.family,le.effect,le.quantity_e6,"
            "le.unit_price_e6,le.amount_e6,le.amount_base_e6,le.fx_rate_e6,le.memo,le.owner_id,"
            "EXISTS(SELECT 1 FROM ledger_entries custody JOIN categories cc ON cc.id=custody.category_id "
            "WHERE custody.transaction_id=t.id AND cc.code='EXP.SYSTEM.CUSTODY' AND custody.effect='INFLOW') "
            "AS has_custody_entry "
            "FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' "
            "JOIN accounts a ON a.id=le.account_id JOIN financial_assets f ON f.id=le.asset_id "
            "LEFT JOIN categories c ON c.id=le.category_id "
            "WHERE le.date BETWEEN ? AND ? AND le.owner_id IS NULL "
            "ORDER BY le.date,t.id,le.line_no", (date_from,date_to))
        return [dict(row) for row in rows]

    def account_quantity(self, account_id: int, as_of: str | None = None, before: str | None = None) -> int:
        quantities = self.account_quantities(as_of, before)
        return quantities.get(account_id, 0)

    def account_quantity_at_days(self, account_id: int, days: list[str]) -> list[int]:
        """One account's cash position at each of ``days``, read in one ledger query (a balance chart's points)."""
        if not days:
            return []
        cols = ", ".join(f"SUM(CASE WHEN le.date <= ? THEN le.quantity_e6 ELSE 0 END) AS d{i}" for i in range(len(days)))
        row = self.db.conn.execute(f"SELECT {cols} FROM ledger_entries le {POSTED} WHERE {CASH_ONLY} AND le.account_id = ?",
                                   [*days, account_id]).fetchone()
        return [int(row[i] or 0) for i in range(len(days))]

    @request_cached(deep=True)
    def account_quantities(self, as_of: str | None = None, before: str | None = None) -> dict[int, int]:
        """Cash positions for every account at a date, read in one grouped ledger query."""
        sql = f"SELECT le.account_id, SUM(le.quantity_e6) AS quantity_e6 FROM ledger_entries le {POSTED} WHERE {CASH_ONLY}"
        params: list = []
        if as_of:
            sql += " AND le.date <= ?"
            params.append(as_of)
        if before:
            sql += " AND le.date < ?"
            params.append(before)
        sql += " GROUP BY le.account_id"
        return {int(row["account_id"]): int(row["quantity_e6"] or 0)
                for row in self.db.all(sql, tuple(params))}

    def category_totals_for(self, txn_ids: list[int], account_id: int | None = None) -> list[dict]:
        """Category totals for the selected transactions, restricted to this account on its register."""
        rows: list[dict] = []
        scope = " AND le.account_id = ?" if account_id is not None else ""
        for at in range(0, len(txn_ids), 500):
            chunk = txn_ids[at:at + 500]
            params = chunk if account_id is None else [*chunk, account_id]
            rows += [dict(r) for r in self.db.all(
                f"SELECT le.category_id, le.effect, SUM(le.amount_base_e6) AS total"
                f" FROM ledger_entries le {POSTED}"
                f" WHERE le.transaction_id IN ({','.join('?' * len(chunk))}) AND {CATEGORISED}{scope}"
                " GROUP BY le.category_id, le.effect", tuple(params))]
        return rows

    def account_category_totals_for(self, txn_ids: list[int]) -> list[dict]:
        """category_totals_for split by account too: a tag's total across categories and accounts (7T4)."""
        rows: list[dict] = []
        for at in range(0, len(txn_ids), 500):
            chunk = txn_ids[at:at + 500]
            rows += [dict(r) for r in self.db.all(
                f"SELECT le.account_id, le.category_id, le.effect, SUM(le.amount_base_e6) AS total"
                f" FROM ledger_entries le {POSTED}"
                f" WHERE le.transaction_id IN ({','.join('?' * len(chunk))}) AND le.category_id IS NOT NULL"
                f" AND le.effect IN ('INFLOW','OUTFLOW')"
                " AND COALESCE(le.category_id,0) NOT IN (SELECT id FROM categories WHERE code='EXP.SYSTEM.CUSTODY')"
                " AND le.owner_id IS NULL"
                " GROUP BY le.account_id, le.category_id, le.effect", tuple(chunk))]
        return rows

    def counterparty_month_totals(self, counterparty_id: int, date_from: str, date_to: str) -> list[dict]:
        """The same totals as category_totals, for one counterparty's transactions, by month (7T2)."""
        return [dict(r) for r in self.db.all(
            f"SELECT substr(le.date,1,7) AS month, le.category_id, le.effect, SUM(le.amount_base_e6) AS total"
            f" FROM ledger_entries le {POSTED}"
            f" WHERE t.counterparty_id = ? AND le.date BETWEEN ? AND ? AND le.category_id IS NOT NULL"
            f" AND le.effect IN ('INFLOW','OUTFLOW')"
            " AND COALESCE(le.category_id,0) NOT IN (SELECT id FROM categories WHERE code='EXP.SYSTEM.CUSTODY')"
            " AND le.owner_id IS NULL"
            " GROUP BY month, le.category_id, le.effect", (counterparty_id, date_from, date_to))]

    def category_totals_of_account(self, account_id: int, date_from: str, date_to: str) -> list[dict]:
        """The same totals as category_totals, for one account's lines (the phone's account page)."""
        return [dict(r) for r in self.db.all(
            f"SELECT le.category_id, le.effect, SUM(le.amount_base_e6) AS total"
            f" FROM ledger_entries le {POSTED}"
            f" WHERE le.account_id = ? AND le.date BETWEEN ? AND ? AND le.category_id IS NOT NULL"
            f" AND le.effect IN ('INFLOW','OUTFLOW')"
            " AND COALESCE(le.category_id,0) NOT IN (SELECT id FROM categories WHERE code='EXP.SYSTEM.CUSTODY')"
            " AND le.owner_id IS NULL"
            " GROUP BY le.category_id, le.effect",
            (account_id, date_from, date_to))]

    def statement_unsorted_txn_ids(self, account_id: int | None, date_from: str, date_to: str,
                                   category_ids: list[int]) -> set[int]:
        """Transactions of money in or out whose one register row has no category, or one of ``category_ids``."""
        where, params = self._statement_filter(account_id, date_from, date_to)
        marks = ",".join("?" * len(category_ids))
        rows = self.db.all(
            f"SELECT t.id AS txn_id FROM ledger_entries le {POSTED} WHERE {where} AND t.type IN ('IN','OUT')"
            f" GROUP BY le.date,le.account_id,t.id"
            f" HAVING COUNT(*) = 1 AND (MAX(le.category_id) IS NULL"
            f"{f' OR MAX(le.category_id) IN ({marks})' if category_ids else ''})",
            (*params, *category_ids))
        return {int(row["txn_id"]) for row in rows}

    def transaction_days(self, txn_ids) -> dict[int, str]:
        """{transaction id: its day}."""
        ids = sorted(set(txn_ids))
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        return {int(row["id"]): row["date"] for row in self.db.all(
            f"SELECT id, date FROM transactions WHERE id IN ({marks})", tuple(ids))}

    def newest_first(self, txn_ids) -> list[int]:
        """Transaction ids ordered as the register lists them: newest day first, the later entry first within a day."""
        days = self.transaction_days(txn_ids)
        return sorted(days, key=lambda txn_id: (days[txn_id], txn_id), reverse=True)

    def category_transaction_ids(self, category_ids: set[int]) -> set[int]:
        if not category_ids:
            return set()
        marks = ",".join("?" for _ in category_ids)
        return {int(row["id"]) for row in self.db.all(
            f"SELECT DISTINCT t.id FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
            f"WHERE t.status='POSTED' AND le.category_id IN ({marks})", tuple(sorted(category_ids)))}

    @staticmethod
    def _statement_filter(account_id: int | None, date_from: str, date_to: str,
                          one_transfer_row: bool = False) -> tuple[str, list]:
        where = f"le.date BETWEEN ? AND ? AND {CASH_ONLY}"
        if one_transfer_row and account_id is None:  # IV-12E: all accounts show a transfer once, from its sending side
            where += " AND NOT (t.type = 'TRF' AND le.quantity_e6 > 0)"
        params: list = [date_from, date_to]
        if account_id is not None:
            where = "le.account_id = ? AND " + where
            params.insert(0, account_id)
        return where, params

    # One register row per transaction, account and date, oldest first. The account breaks ties so
    # the two rows of a transfer keep one order, and a page boundary never repeats or skips one.
    _STATEMENT_GROUP = " GROUP BY le.date,le.account_id,t.id ORDER BY le.date, t.id, le.account_id"

    def statement_day_flows(self, account_id: int | None, day: str):
        """Read only row keys and owned flow when a day can extend past the page."""
        where, params = self._statement_filter(account_id, day, day, one_transfer_row=True)
        return self.db.all(
            f"SELECT t.id, SUM(CASE WHEN {CATEGORISED} THEN le.amount_base_e6 END) AS flow_e6 "
            f"FROM ledger_entries le {POSTED} WHERE {where} GROUP BY le.account_id, t.id", tuple(params))

    @request_cached(deep=True)  # Home's latest entries
    def statement_lines(self, account_id: int | None, date_from: str, date_to: str,
                        limit: int = -1, offset: int = 0, one_transfer_row: bool = False) -> list[dict]:
        """Posted cash lines for one account (or every account when account_id is None) — the register.
        ``limit``/``offset`` select a slice of the rows, oldest first. ``one_transfer_row``: with every account,
        a transfer is one row (its sending side) instead of two."""
        where, params = self._statement_filter(account_id, date_from, date_to, one_transfer_row)
        return self._grouped_statement_lines(where, params, limit, offset)

    def newest_statement_lines(self, count: int) -> list[dict]:
        """The last ``count`` rows of the register of every account, without reading the ones before. The newest
        transactions come from the index of dates; each has a row or more, so theirs are enough."""
        where, params = self._statement_filter(None, "1900-01-01", "9999-12-31", one_transfer_row=True)
        ids = [row["id"] for row in self.db.all(
            "SELECT t.id FROM transactions t WHERE +t.status='POSTED' AND EXISTS (SELECT 1 FROM ledger_entries le "
            f"WHERE le.transaction_id=t.id AND {where}) ORDER BY t.date DESC,t.id DESC LIMIT ?", (*params, count))]
        if not ids:
            return []
        return self._grouped_statement_lines(f"{where} AND t.id IN ({','.join('?' for _ in ids)})", [*params, *ids])[-count:]

    def matched_statement_page(self, account_id: int | None, start: str, end: str, txn_ids: set[int],
                               page: int, page_size: int, show_val: bool) -> tuple[list[dict], int, int, list[int]]:
        """Read ordered row keys for counts and selection, then hydrate only the visible rows."""
        if not txn_ids:
            return [], 0, 1, []
        where, params = self._statement_filter(account_id, start, end, one_transfer_row=True)
        if not show_val:
            where += " AND t.type <> 'VAL'"
        keys = self.db.all(
            f"SELECT le.date,t.id,le.account_id FROM ledger_entries le {POSTED} WHERE {where}{self._STATEMENT_GROUP}",
            tuple(params))
        hits = [(r[0], r[1], r[2]) for r in reversed(keys) if r[1] in txn_ids]
        total = len(hits)
        page = min(max(page, 1), max(1, -(-total // page_size)))
        offset = (page - 1) * page_size
        visible = set(hits[offset:offset + page_size])
        ids = list(dict.fromkeys(key[1] for key in hits))
        if not visible:
            return [], total, page, ids
        visible_ids = sorted({key[1] for key in visible})
        marks = ",".join("?" for _ in visible_ids)
        lines = self._grouped_statement_lines(f"{where} AND t.id IN ({marks})", [*params, *visible_ids])
        rows = [r for r in reversed(lines) if (r["date"], r["txn_id"], r["account_id"]) in visible]
        return rows, total, page, ids

    def transaction_statement_lines(self, txn_ids: list[int]) -> list[dict]:
        """Only the cash rows for these IDs, in the same order as the register."""
        ids = sorted(set(txn_ids))
        rows = []
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            rows.extend(self._grouped_statement_lines(f"le.transaction_id IN ({marks}) AND {CASH_ONLY}", chunk))
        if len(ids) > 500:
            rows.sort(key=lambda row: (row["date"], row["txn_id"], row["account_id"]))
        return rows

    def _grouped_statement_lines(self, where, params, limit=-1, offset=0) -> list[dict]:
        rows = self.db.all(
            f"SELECT le.date, le.account_id, SUM(le.quantity_e6) AS quantity_e6, SUM(le.amount_e6) AS amount_e6,"
            f" SUM(le.amount_base_e6) AS amount_base_e6,"
            f" SUM(CASE WHEN {CATEGORISED} THEN le.amount_base_e6 END) AS flow_e6,"
            f" MAX(le.effect) AS effect, CASE WHEN COUNT(*)=1 THEN MAX(le.category_id) END AS category_id,"
            f" CASE WHEN COUNT(DISTINCT le.category_id)>1 THEN 'Split · ' || COUNT(DISTINCT le.category_id) || ' categories' ELSE MAX(le.memo) END AS memo,"
            f" t.id AS txn_id, t.ref, t.type, t.description, t.counterparty, t.notes,"
            f" (SELECT o.account_id FROM ledger_entries o WHERE o.transaction_id = t.id"
            f"  AND o.account_id != le.account_id LIMIT 1) AS other_account_id"
            f" FROM ledger_entries le {POSTED}"
            f" WHERE {where}{self._STATEMENT_GROUP} LIMIT ? OFFSET ?",
            (*params, limit, offset),
        )
        return [dict(r) for r in rows]

    def _statement_groups(self, account_id: int | None, date_from: str, date_to: str,
                          one_transfer_row: bool = False) -> tuple[str, list]:
        where, params = self._statement_filter(account_id, date_from, date_to, one_transfer_row)
        return (f"SELECT SUM(le.quantity_e6) AS q FROM ledger_entries le {POSTED}"
                f" WHERE {where}{self._STATEMENT_GROUP}"), params

    @request_cached
    def statement_count(self, account_id: int | None, date_from: str, date_to: str, one_transfer_row: bool = False) -> int:
        """How many register rows statement_lines would return."""
        grouped, params = self._statement_groups(account_id, date_from, date_to, one_transfer_row)
        return int(self.db.scalar(f"SELECT COUNT(*) FROM ({grouped})", tuple(params)))

    def statement_value_updates(self, account_id: int | None, date_from: str, date_to: str) -> int:
        """How many register rows are system revaluations (type VAL)."""
        where, params = self._statement_filter(account_id, date_from, date_to)
        return int(self.db.scalar(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM ledger_entries le {POSTED} WHERE {where} AND t.type='VAL'"
            f"{self._STATEMENT_GROUP})", tuple(params)))

    def statement_openings(self, account_id: int | None, date_from: str, date_to: str) -> int:
        """How many register rows are starting balances (type OPN)."""
        where, params = self._statement_filter(account_id, date_from, date_to)
        return int(self.db.scalar(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM ledger_entries le {POSTED} WHERE {where} AND t.type='OPN'"
            f"{self._STATEMENT_GROUP})", tuple(params)))

    def statement_movement(self, account_id: int | None, date_from: str, date_to: str, first: int) -> int:
        """The summed movement (_e6) of the oldest ``first`` register rows."""
        grouped, params = self._statement_groups(account_id, date_from, date_to)
        return int(self.db.scalar(f"SELECT COALESCE(SUM(q), 0) FROM ({grouped} LIMIT ?)", (*params, first)))

    @request_cached
    def _prices_of(self, asset_id: int) -> _PriceHistory:
        rows = self.db.all("SELECT price_e6, currency, date, source FROM price_history WHERE asset_id = ?", (asset_id,))
        return _PriceHistory(rows)

    def latest_price(self, asset_id: int, as_of: str) -> dict | None:
        if in_request():
            return self._prices_of(asset_id).latest(as_of)
        # Without request memoization only the most recent eligible day is needed.
        rows = self.db.all(
            "SELECT price_e6, currency, date, source FROM price_history WHERE asset_id=? AND date=("
            "SELECT MAX(date) FROM price_history WHERE asset_id=? AND date<=?)",
            (asset_id, asset_id, as_of))
        return dict(min(rows, key=lambda row: source_rank(row["source"]))) if rows else None

    @request_cached(deep=True)
    def _trade_prices_of(self, asset_id: int) -> list[dict]:
        """Every buy and sell price of one asset, newest first; read once per asset per request."""
        return [dict(row) for row in self.db.all(
            f"SELECT le.unit_price_e6 AS price_e6, le.date FROM ledger_entries le {POSTED}"
            " WHERE le.asset_id = ? AND t.type IN ('BUY', 'SEL') AND le.quantity_e6<>0 ORDER BY le.date DESC, t.id DESC",
            (asset_id,))]

    def latest_trade_price(self, asset_id: int, as_of: str) -> dict | None:
        """The price of the most recent buy or sell on or before the date."""
        row = next((price for price in self._trade_prices_of(asset_id) if price["date"] <= as_of), None)
        return dict(row) if row else None

    @request_cached(deep=True)
    def physical_items(self) -> dict[int, dict]:
        """All gold item metadata in one read for reports that value several items."""
        return {int(row["asset_id"]): dict(row) for row in self.db.all(
            "SELECT asset_id,net_gold_grams_e6,reference_asset_id,account_id,karat FROM physical_items")}

    @request_cached(deep=True)
    def growing_certificates(self) -> dict[int, dict]:
        """IV-12J3: the terms of every certificate whose interest stays with the bank until maturity (compound, or
        simple paid at maturity), by asset id, in one read: their value grows as that interest is earned."""
        return {int(row["asset_id"]): dict(row) for row in self.db.all(
            "SELECT cd.id,cd.asset_id,cd.start_date,cd.maturity_date,cd.principal_e6,cd.annual_rate,cd.interest_method,cd.payout_frequency,"
            "cd.compounding_frequency,a.currency FROM cd_certificates cd JOIN accounts a ON a.id=cd.account_id "
            "WHERE cd.interest_method='COMPOUND' OR cd.payout_frequency='AT_MATURITY'")}

    @request_cached(deep=True)
    def certificate_rates(self, certificate_id: int) -> list:
        """IV-12J4: a variable certificate's dated rate changes, oldest first: [(date, annual rate)]."""
        from datetime import date
        from decimal import Decimal
        return [(date.fromisoformat(row["effective_date"]), Decimal(row["annual_rate"])) for row in self.db.all(
            "SELECT effective_date,annual_rate FROM cd_rate_changes WHERE certificate_id=? ORDER BY effective_date",
            (certificate_id,))]

    def physical_item(self, asset_id: int) -> dict | None:
        """The gold item behind an asset, if it is one."""
        row = self.physical_items().get(asset_id)
        return {key: value for key, value in row.items() if key != "asset_id"} if row else None

    @request_cached(deep=True)
    def _item_values_of(self, asset_id: int) -> list[dict]:
        """Every typed value of one item, newest first; read once per item per request."""
        return [dict(row) for row in self.db.all(
            "SELECT date,quantity_e6,total_value_e6 FROM physical_item_valuations WHERE asset_id=? "
            "ORDER BY date DESC,id DESC", (asset_id,))]

    def manual_item_value(self, asset_id: int, as_of: str) -> dict | None:
        row = next((value for value in self._item_values_of(asset_id) if value["date"] <= as_of), None)
        return dict(row) if row else None

    @request_cached(deep=True)
    def gold_references(self) -> list[dict]:
        """The per-gram gold price references (18K, 21K, 24K), each with its purity: 21K first, then the purest."""
        rows = [dict(row) for row in self.db.all(
            "SELECT id, purity_e6 FROM financial_assets WHERE exposure='GOLD' AND unit='gram' AND purity_e6 IS NOT NULL "
            "AND active=1 AND (code LIKE 'GLD:%' OR code LIKE 'REF:GLD-%')")]
        return sorted(rows, key=lambda r: (r["purity_e6"] != 875000, -r["purity_e6"]))

    @request_cached
    def asset_purity(self, asset_id: int) -> int | None:
        return self.db.scalar("SELECT purity_e6 FROM financial_assets WHERE id=?", (asset_id,))

    def average_opening_cost(self, asset_id: int, as_of: str) -> dict | None:
        """Cost per unit of holdings entered as already owned — the last resort for a value."""
        row = self.db.one(
            f"SELECT SUM(le.amount_e6) AS amount, SUM(le.quantity_e6) AS qty, MAX(le.date) AS date"
            f" FROM ledger_entries le {POSTED} WHERE le.asset_id = ? AND le.date <= ? AND t.type = 'OPN'",
            (asset_id, as_of),
        )
        return dict(row) if row and row["qty"] else None

    @request_cached
    def certificate_class_id(self) -> int | None:
        return self.db.scalar("SELECT id FROM asset_classes WHERE code='DEPOSIT.CD'")

    @request_cached(deep=True)
    def _certificate_principals_of(self, asset_id: int) -> list[dict]:
        """Read principal entries once per asset, even when a page values several dates."""
        return [dict(row) for row in self.db.all(
            f"SELECT le.amount_e6 AS amount, le.quantity_e6 AS qty, le.date FROM ledger_entries le {POSTED}"
            " WHERE le.asset_id=? AND t.type IN ('BUY','OPN') AND le.quantity_e6>0", (asset_id,))]

    def certificate_principal(self, asset_id: int, as_of: str) -> dict | None:
        """Principal paid or brought in at opening, in the certificate's native currency. Quotes and
        redemption proceeds are never a new principal valuation."""
        rows = [row for row in self._certificate_principals_of(asset_id) if row["date"] <= as_of]
        if not rows:
            return None
        return {"amount": sum(row["amount"] for row in rows), "qty": sum(row["qty"] for row in rows),
                "date": max(row["date"] for row in rows)}

    @request_cached
    def _investment_lines(self) -> tuple[dict, ...]:
        """Every posted line of a non-cash asset and every dividend line, oldest first, read once: a chart of gains
        asks for them on many days."""
        return tuple(dict(row) for row in self.db.all(
            f"SELECT le.date, le.account_id, le.asset_id, le.quantity_e6, le.amount_e6, le.amount_base_e6, le.memo, le.owner_id,"
            f" le.effect, (SELECT is_cash FROM financial_assets WHERE id=le.asset_id) AS is_cash,"
            f" da.asset_id AS dividend_asset_id,"
            f" t.id AS txn_id, t.type, t.ref, t.description FROM ledger_entries le {POSTED} "
            "LEFT JOIN investment_dividend_assets da ON da.transaction_id=t.id "
            "WHERE le.asset_id NOT IN (SELECT id FROM financial_assets WHERE is_cash = 1) OR t.type = 'DIV'"
            " ORDER BY le.date, t.id, le.line_no"))

    def investment_lines(self, as_of: str, account_id: int | None = None) -> list[dict]:
        """Every posted line of a non-cash asset (and dividend lines), oldest first — for positions."""
        lines = self._investment_lines()
        return [dict(line) for line in lines[:bisect_right(lines, as_of, key=itemgetter("date"))]
                if account_id is None or line["account_id"] == account_id]

    def interest_from_banks(self, as_of: str) -> list[dict]:
        """Owned interest received outside investment accounts, with the payer's name, oldest first."""
        return [dict(r) for r in self.db.all(
            f"SELECT le.date, le.amount_base_e6, t.id AS txn_id, cp.name AS payer FROM ledger_entries le {POSTED} "
            "JOIN categories c ON c.id=le.category_id JOIN counterparties cp ON cp.id=t.counterparty_id "
            "JOIN accounts a ON a.id=le.account_id "
            "WHERE c.code='EXP.INVEST.INTEREST' AND le.effect='INFLOW' AND le.owner_id IS NULL AND le.date <= ? "
            "AND a.account_type IN ('BANK','CASH') ORDER BY le.date, t.id", (as_of,))]

    def certificate_lines(self, as_of: str) -> list[dict]:
        """Owned non-cash lines in certificate (DEPOSIT) accounts with the bank's name, oldest first."""
        return [dict(r) for r in self.db.all(
            f"SELECT le.date, le.account_id, le.asset_id, le.quantity_e6, le.amount_base_e6, a.institution FROM ledger_entries le {POSTED} "
            "JOIN accounts a ON a.id=le.account_id JOIN financial_assets fa ON fa.id=le.asset_id "
            "WHERE a.account_type='DEPOSIT' AND fa.is_cash=0 AND le.owner_id IS NULL AND le.date <= ? "
            "ORDER BY le.date, t.id, le.line_no", (as_of,))]

    def opening_total(self, start: str, end: str) -> int:
        """Owned opening balances and existing holdings recorded between two dates, in base e6."""
        return self.db.scalar(f"SELECT COALESCE(SUM(le.amount_base_e6),0) FROM ledger_entries le {POSTED} "
                              "WHERE t.type='OPN' AND le.owner_id IS NULL AND le.date BETWEEN ? AND ?",
                              (start, end)) or 0

    def holdings_opening_total(self, start: str, end: str) -> int:
        """Owned holdings recorded as already owned between two dates, in base e6: non-cash assets, and
        an other-asset account's value (a flat is held as its value, in cash units)."""
        return self.db.scalar(f"SELECT COALESCE(SUM(le.amount_base_e6),0) FROM ledger_entries le {POSTED} "
                              "JOIN financial_assets fa ON fa.id=le.asset_id JOIN accounts a ON a.id=le.account_id "
                              "WHERE t.type='OPN' AND le.owner_id IS NULL AND (fa.is_cash=0 OR a.account_type='OTHER_ASSET') "
                              "AND le.date BETWEEN ? AND ?",
                              (start, end)) or 0

    def opening_by_month(self, start: str, end: str) -> dict[str, int]:
        """Owned opening balances recorded between two dates, per yyyy-mm, in base e6."""
        rows = self.db.all(f"SELECT substr(le.date,1,7) AS month, SUM(le.amount_base_e6) AS amount_e6 "
                           f"FROM ledger_entries le {POSTED} WHERE t.type='OPN' AND le.owner_id IS NULL "
                           "AND le.date BETWEEN ? AND ? GROUP BY month", (start, end))
        return {row["month"]: row["amount_e6"] for row in rows}

    def opening_by_holding(self, start: str, end: str) -> list[dict]:
        """Owned opening balances recorded between two dates, per account and asset, in base e6."""
        return self.db.all(f"SELECT le.account_id, le.asset_id, SUM(le.amount_base_e6) AS amount_e6 "
                           f"FROM ledger_entries le {POSTED} WHERE t.type='OPN' AND le.owner_id IS NULL "
                           "AND le.date BETWEEN ? AND ? GROUP BY le.account_id, le.asset_id", (start, end))

    def has_income_or_spending(self) -> bool:
        return bool(self.db.scalar("SELECT 1 FROM transactions WHERE status='POSTED' AND type IN ('IN','OUT') LIMIT 1"))

    def first_entry_date(self) -> str | None:
        # Opening balances anchor an account; they are not activity for the All time view.
        return self.db.scalar(f"SELECT MIN(le.date) FROM ledger_entries le {POSTED} WHERE t.type<>'OPN'")

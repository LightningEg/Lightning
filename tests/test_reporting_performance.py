"""Guard the reporting hot paths against per-row metadata queries."""

from decimal import Decimal
from time import perf_counter


def _add_synthetic_transfers(c, accounts, count=319, sequence_start=0):
    """Add a compact, internally balanced 319-transfer read-load fixture."""
    cash_id = c.assets.cash_asset("EGP").id
    with c.db.transaction():
        for sequence in range(sequence_start, sequence_start + count):
            day = (sequence % 29) + 2  # after the opening position, within September
            date = f"2026-09-{day:02}"
            ref = f"PERF-{sequence:04}"
            cursor = c.db.execute(
                "INSERT INTO transactions(ref,type,date,description,status,source,created_at,updated_at) "
                "VALUES (?,'TRF',?,'Synthetic performance transfer','POSTED','MANUAL',?,?)",
                (ref, date, date + "T12:00:00", date + "T12:00:00"),
            )
            transaction_id = cursor.lastrowid
            for line_no, account_id, signed in (
                (1, accounts["cib"].id, -10_000_000),
                (2, accounts["thndr"].id, 10_000_000),
            ):
                c.db.execute(
                    "INSERT INTO ledger_entries(transaction_id,line_no,date,account_id,asset_id,quantity_e6,"
                    "unit_price_e6,amount_e6,fx_rate_e6,amount_base_e6,effect) "
                    "VALUES (?,?,?,?,?,?,1000000,?,?,?,'INTERNAL')",
                    (transaction_id, line_no, date, account_id, cash_id, signed, signed, 1_000_000, signed),
                )


def test_holdings_loads_metadata_in_batches_and_reflects_new_transactions(c, setup, monkeypatch):
    accounts, cats = setup
    counts = {"account_get": 0, "asset_get": 0, "class_get": 0}
    original_account_get = c.accounts.get
    original_asset_get = c.assets.get_asset
    original_class_get = c.assets.get_class

    def account_get(*args, **kwargs):
        counts["account_get"] += 1
        return original_account_get(*args, **kwargs)

    def asset_get(*args, **kwargs):
        counts["asset_get"] += 1
        return original_asset_get(*args, **kwargs)

    def class_get(*args, **kwargs):
        counts["class_get"] += 1
        return original_class_get(*args, **kwargs)

    monkeypatch.setattr(c.accounts, "get", account_get)
    monkeypatch.setattr(c.assets, "get_asset", asset_get)
    monkeypatch.setattr(c.assets, "get_class", class_get)

    earlier, _ = c.reporting.holdings("2026-09-30")
    assert counts == {"account_get": 0, "asset_get": 0, "class_get": 0}
    assert sum((row.value or Decimal(0) for row in earlier), Decimal(0)) == Decimal("56200")

    c.transactions.record_inflow("2026-10-01", accounts["cib"].id, "1200", cats["EXP.WORK.SALARY"].id)
    counts.update(account_get=0, asset_get=0, class_get=0)
    later, _ = c.reporting.holdings("2026-10-01")
    assert sum((row.value or Decimal(0) for row in later), Decimal(0)) == Decimal("57400")
    assert counts == {"account_get": 0, "asset_get": 0, "class_get": 0}


def test_investment_report_does_not_fetch_asset_metadata_per_ledger_row(c, setup, monkeypatch):
    accounts, _ = setup
    count = 0
    original_get = c.assets.get_asset

    def get_asset(*args, **kwargs):
        nonlocal count
        count += 1
        return original_get(*args, **kwargs)

    monkeypatch.setattr(c.assets, "get_asset", get_asset)
    from lightning.investments.report import build_investment_report

    def measure(end):
        statements = []
        c.db.conn.set_trace_callback(statements.append)
        start = perf_counter()
        result = build_investment_report(c.db, c.accounts, c.assets, c.reporting,
                                         "2026-09-01", end)
        elapsed = (perf_counter() - start) * 1000
        c.db.conn.set_trace_callback(None)
        selects = [sql for sql in statements if sql.lstrip().upper().startswith("SELECT")]
        return result, len(selects), elapsed

    before, _, _ = measure("2026-09-01")
    assert before["investment_cash"] == Decimal(0)
    _add_synthetic_transfers(c, accounts, 12)
    small, small_queries, small_ms = measure("2026-09-15")
    assert small["investment_cash"] == Decimal("120")
    count_before_load = count
    _add_synthetic_transfers(c, accounts, 307, sequence_start=12)
    after, after_queries, after_ms = measure("2026-09-30")
    assert after["investment_cash"] == Decimal("3190")
    assert count - count_before_load <= 3  # bounded by distinct holdings resolved for the final report
    assert after_queries == small_queries  # not proportional to ledger row count

    rows = c.db.all(
        "SELECT le.asset_id FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id "
        "WHERE t.status='POSTED' AND t.type<>'VAL' AND le.owner_id IS NULL AND le.date<='2026-09-30'")
    lookup_sql = []
    c.db.conn.set_trace_callback(lookup_sql.append)
    lookup_start = perf_counter()
    for row in rows:  # reproduce the removed one-get_asset-per-ledger-row behavior
        c.assets.get_asset(row["asset_id"])
    lookup_ms = (perf_counter() - lookup_start) * 1000
    c.db.conn.set_trace_callback(None)
    legacy_lookup_queries = sum(sql.lstrip().upper().startswith("SELECT") for sql in lookup_sql)
    assert legacy_lookup_queries == len(rows)
    print(f"investment_report SQL={small_queries}/{after_queries} "
          f"service_ms={small_ms:.1f}/{after_ms:.1f} (12/319 transfers); "
          f"former row lookup loop={legacy_lookup_queries} SQL, {lookup_ms:.1f}ms; "
          f"optimized total queries={after_queries}, former estimated total={after_queries - 1 + legacy_lookup_queries}")


# -- the request cache (lightning/core/memo.py) ---------------------------------------------------

def _select_count(c, action):
    statements = []
    c.db.conn.set_trace_callback(statements.append)
    try:
        result = action()
    finally:
        c.db.conn.set_trace_callback(None)
    return result, sum(sql.lstrip().upper().startswith("SELECT") for sql in statements)


def test_category_list_and_code_lookup_share_one_read_and_return_independent_rows(c):
    from lightning.core.memo import request_cache

    repo = c.categories.repo
    expected = repo.list()
    first = expected[0]

    def read_categories():
        repo.get_by_code(first.code).name = "Changed lookup"
        rows = repo.list()
        rows[0].name = "Changed list"
        rows.reverse()
        return repo.list()

    with request_cache(c.db):
        rows, reads = _select_count(c, read_categories)
        assert reads == 1 and rows == expected
        c.db.execute("UPDATE categories SET name=? WHERE id=?", ("Updated name", first.id))
        assert repo.list()[0].name == repo.get_by_code(first.code).name == "Updated name"


def test_a_request_reads_a_figure_once_and_forgets_it_after_a_write(c, setup):
    from lightning.core.memo import request_cache
    accounts, cats = setup
    with request_cache(c.db):
        first, first_reads = _select_count(c, lambda: c.reporting.net_worth("2026-10-01").total)
        again, again_reads = _select_count(c, lambda: c.reporting.net_worth("2026-10-01").total)
        assert first_reads > 0 and again_reads == 0 and again == first
        c.transactions.record_inflow("2026-10-01", accounts["cib"].id, "1200", cats["EXP.WORK.SALARY"].id)
        assert c.reporting.net_worth("2026-10-01").total == first + Decimal("1200")


def test_nothing_is_cached_inside_a_transaction_so_a_rollback_leaves_nothing_behind(c, setup):
    from lightning.core.memo import request_cache
    accounts, cats = setup
    with request_cache(c.db):
        before = c.reporting.net_worth("2026-10-01").total
        try:
            with c.db.transaction():
                c.transactions.record_inflow("2026-10-01", accounts["cib"].id, "500", cats["EXP.WORK.SALARY"].id)
                assert c.reporting.net_worth("2026-10-01").total == before + Decimal("500")
                raise RuntimeError("roll back")
        except RuntimeError:
            pass
        assert c.reporting.net_worth("2026-10-01").total == before


def test_a_caller_that_edits_a_cached_result_does_not_change_the_next_one(c, setup):
    from lightning.core.memo import request_cache
    with request_cache(c.db):
        rows, unvalued = c.reporting.holdings("2026-10-01")
        count = len(rows)
        rows.clear()
        unvalued.append("edited by a caller")
        again_rows, again_unvalued = c.reporting.holdings("2026-10-01")
        assert len(again_rows) == count and "edited by a caller" not in again_unvalued


def _years_of_history(c, years):
    """Ordinary activity before Mohab's 2026: salary, a cash withdrawal, 20 card and 10 cash payments a month."""
    import random
    rnd = random.Random(7)
    names = {account.name: account.id for account in c.accounts.list()}
    bank, wallet = names["CIB Payroll"], names["Cash wallet"]
    cats = {cat.code: cat.id for cat in c.categories.tree()}
    spend = [cats[code] for code in ("EXP.PERSONAL.FOOD", "EXP.PERSONAL.DINING", "EXP.PERSONAL.TRANSPORT",
                                     "EXP.PERSONAL.UTILITIES", "EXP.PERSONAL.SHOPPING")]
    with c.db.transaction():
        for year in range(2026 - years, 2026):
            for month in range(1, 13):
                day = lambda d: f"{year}-{month:02d}-{d:02d}"
                c.transactions.record_inflow(day(1), bank, "30000", cats["EXP.WORK.SALARY"], "Salary", "Employer")
                c.transactions.record_transfer(day(2), bank, wallet, "5000", "Cash")
                for _ in range(20):
                    c.transactions.record_outflow(day(rnd.randint(3, 28)), bank, str(rnd.randint(50, 900)),
                                                  rnd.choice(spend), "Card", rnd.choice(["Carrefour", "Uber"]))
                for _ in range(10):
                    c.transactions.record_outflow(day(rnd.randint(3, 28)), wallet, str(rnd.randint(20, 300)),
                                                  rnd.choice(spend[:3]), "Cash", "Kiosk")


# Pages, and the most SELECT statements each may run on Mohab's 2026 plus two earlier years
# (about 1,100 transactions). Before the request cache they ran 1,700 to 10,000; repeated
# figures (positions, ledger scans, month spending, category look-ups) must stay computed once.
# Tightened 2026-10-04 (bill payments, prices and gold items read once per request; register owners
# in one read; reserve suggestions check the amount first): the pages then ran 80 to 550, and each
# budget is about 1.3 times that.
PAGE_READ_BUDGET = {
    # 3X (2026-10-21): batch account positions and valuation inputs; no-op bill matching preserves the request cache.
    "/": 450,  # three years of history; tools/perf_check.py keeps the sample's 400-query limit
    # 3AC (2026-10-22): the budget's month view, plan summary, income average and cash flow are cached; Budget for
    # the month 92 reads, for all months 119 (was 334), Expense analysis 139.
    # NF-7AR (2026-11-14): /plan shows the Upcoming calendar (its month's payments and the first shortfall) instead of the
    # 30-day table, which it paid for with its own reads: 250 to 260.
    # 7T3 (2026-10-28): an account that plans pay from reads the dated forecast once for the day it goes below zero.
    # IV-12J3 (2026-11-14): one read of the certificates paid at maturity, whose value grows as they earn.
    # Owner, 2026-11-29: a cash or bank account shows its balance over time: its past month ends in one read, and
    # one for where its history starts (the chart's first month).
    # IV-12AQ (2026-12-03): on payday, until the month is planned, Budget leads with the payday step, whose cash-funding
    # preview pays for its own reads (this test's day is payday): 90 to 150. Any other day it adds three reads.
    "/accounts/1": 154, "/transactions": 110, "/budget?period=month": 165,
    "/budget?period=all": 160, "/plan": 260, "/investments": 175, "/birdview/expenses?period=all": 180,
}


def test_main_tabs_read_each_figure_once_and_show_the_same_pages_as_without_the_cache(c, monkeypatch):
    import contextlib
    import re
    from fastapi.testclient import TestClient
    import lightning.ui.web as web
    from lightning.samples import load_mohab_2026

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    _years_of_history(c, 2)
    app = web.create_app(c)
    nonce = re.compile(r'nonce="[^"]*"|name="submission" value="[0-9a-f]*"')  # per-render values
    with TestClient(app) as browser:
        for path in PAGE_READ_BUDGET:
            browser.get(path)  # settle anything a first visit records (matched bill payments)
        cached = {}
        for path, budget in PAGE_READ_BUDGET.items():
            statements = []
            original_conn = type(c.db).conn.fget

            def traced(db, _statements=statements):
                conn = original_conn(db)
                conn.set_trace_callback(_statements.append)
                return conn

            c.db.figures = None  # as after a save: nothing kept from the page before
            monkeypatch.setattr(type(c.db), "conn", property(traced))
            response = browser.get(path)
            monkeypatch.setattr(type(c.db), "conn", property(original_conn))
            c.db.conn.set_trace_callback(None)
            reads = sum(sql.lstrip().upper().startswith("SELECT") for sql in statements)
            assert response.status_code == 200, path
            assert reads <= budget, f"{path} ran {reads} SELECT statements (budget {budget})"
            cached[path] = nonce.sub("", response.text)
        monkeypatch.setattr(web, "request_cache", lambda _db, **_: contextlib.nullcontext())
        for path in PAGE_READ_BUDGET:
            assert nonce.sub("", browser.get(path).text) == cached[path], f"{path} differs without the cache"


# P4 (outside review, 2026-12-04): the phone's tabs had no budget, and Money crept from 228 reads (2026-11-10) to 480.
# Money's two counts now share one To-do list per request and its trend reads net worth only (2026-12-04): 480 to 378
# on the sample year (469 to 365 with this test's history). Python runs several times slower on a phone, so these hold
# each tab about a tenth above today's reads.
PHONE_READ_BUDGET = {"/": 260, "/money": 400, "/activity": 240, "/plan": 275, "/investments": 160, "/budget": 180}


def test_the_phone_tabs_stay_within_their_reads_and_match_the_pages_without_the_cache(c, monkeypatch):
    import contextlib
    import re
    from fastapi.testclient import TestClient
    import lightning.ui.web as web
    from lightning.samples import load_mohab_2026
    from lightning.ui.phone.router import mount_phone

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    _years_of_history(c, 2)
    inner = web.create_app(c)
    mount_phone(inner)

    async def app(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        return await inner(scope, receive, send)

    nonce = re.compile(r'nonce="[^"]*"|name="submission" value="[0-9a-f]*"')
    with TestClient(app) as phone:
        for path in PHONE_READ_BUDGET:
            phone.get(path)
        cached = {}
        for path, budget in PHONE_READ_BUDGET.items():
            statements = []
            original_conn = type(c.db).conn.fget

            def traced(db, _statements=statements):
                conn = original_conn(db)
                conn.set_trace_callback(_statements.append)
                return conn

            c.db.figures = None
            monkeypatch.setattr(type(c.db), "conn", property(traced))
            response = phone.get(path)
            monkeypatch.setattr(type(c.db), "conn", property(original_conn))
            c.db.conn.set_trace_callback(None)
            reads = sum(sql.lstrip().upper().startswith("SELECT") for sql in statements)
            assert response.status_code == 200, path
            assert reads <= budget, f"phone {path} ran {reads} SELECT statements (budget {budget})"
            cached[path] = nonce.sub("", response.text)
        monkeypatch.setattr(web, "request_cache", lambda _db, **_: contextlib.nullcontext())
        for path in PHONE_READ_BUDGET:
            assert nonce.sub("", phone.get(path).text) == cached[path], f"phone {path} differs without the cache"


def test_a_register_page_reads_only_its_rows_and_matches_the_full_register(c, monkeypatch):
    from lightning.samples import load_mohab_2026

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    _years_of_history(c, 1)
    for account_id in [account.id for account in c.accounts.list()] + [None]:
        for start, end in (("1900-01-01", "9999-12-31"), ("2026-03-01", "2026-08-31"), ("2030-01-01", "2030-12-31")):
            full = c.reporting.register(account_id, start, end)
            pages = max(1, -(-len(full) // 50))
            for asked in range(0, pages + 2):  # out-of-range pages are clamped
                rows, total, page = c.reporting.register_page(account_id, start, end, asked)
                expected_page = min(max(asked, 1), pages)
                assert (total, page) == (len(full), expected_page)
                assert rows == full[(expected_page - 1) * 50:expected_page * 50]  # running balances included
    lines = []
    original = c.reporting.q.statement_lines
    monkeypatch.setattr(c.reporting.q, "statement_lines",
                        lambda *args, **kwargs: lines.append(original(*args, **kwargs)) or lines[-1])
    c.reporting.register_page(1, "1900-01-01", "9999-12-31", 3)
    assert len(lines) == 1 and len(lines[0]) == 50  # read one page, not the whole history


def test_a_page_view_with_nothing_to_settle_writes_nothing(c, monkeypatch):
    """3AC: matching payments on a read used to open an empty write transaction, which emptied the request cache."""
    from fastapi.testclient import TestClient
    import lightning.ui.web as web
    from lightning.samples import load_mohab_2026

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    statements = []
    original_conn = type(c.db).conn.fget

    def traced(db):
        conn = original_conn(db)  # the page runs on the test client's thread, with its own connection
        conn.set_trace_callback(statements.append)
        return conn

    with TestClient(web.create_app(c)) as browser:
        for path in ("/", "/plan", "/plan/recurring", "/plan/loans"):
            browser.get(path)  # the first visit may settle a matched payment
            statements.clear()
            monkeypatch.setattr(type(c.db), "conn", property(traced))
            assert browser.get(path).status_code == 200
            monkeypatch.setattr(type(c.db), "conn", property(original_conn))
            writes = [sql for sql in statements if sql.lstrip().split(None, 1)[0].upper()
                      in {"BEGIN", "SAVEPOINT", "INSERT", "UPDATE", "DELETE", "REPLACE"}]
            assert writes == [], f"{path} wrote {writes[:3]}"


def test_arabic_pages_load_the_translation_table_as_one_cached_script(c):
    from fastapi.testclient import TestClient
    import lightning.ui.web as web

    c.settings.set("locale", "ar")
    with TestClient(web.create_app(c)) as browser:
        page = browser.get("/")
        script = browser.get(web.ARABIC_UI_SRC)
    assert web.ARABIC_UI_SRC in page.text and '"% a year"' not in page.text
    assert script.status_code == 200 and script.text.startswith("window.LIGHTNING_UI={")


def test_investment_report_reads_only_portfolio_transactions_and_is_unchanged():
    """IT-9L1: the narrower ledger read gives the same report as the old whole-ledger read, on the sample and the demo."""
    import re
    import tempfile
    from pathlib import Path
    import lightning.investments.report as report
    from lightning.bootstrap import build
    from lightning.demo import build_demo
    from lightning.samples import load_mohab_2026

    marker = re.compile(r"AND le\.transaction_id IN \(SELECT x\.transaction_id.*?\) ORDER BY", re.S)
    periods = [("2026-01-01", "2026-10-31"), ("2026-03-01", "2026-03-31"), ("2020-01-01", "2026-11-09"),
               ("2026-06-15", "2026-08-02"), ("2025-01-01", "2025-12-31")]
    for loader in (load_mohab_2026, build_demo):
        with tempfile.TemporaryDirectory() as folder:
            c = build(str(Path(folder) / "p.db"), backup_on_start=False)
            loader(c)
            original = c.db.all

            def old_read(sql, params=()):  # the query as it was: every posted line, no portfolio filter
                if "dividend_asset_id" in sql and "le.*" in sql:
                    sql, params = marker.sub("ORDER BY", sql), tuple(params)[:1]
                return original(sql, params)

            for start, end in periods:
                new = report.investment_period(c.db, c.accounts, c.assets, c.reporting, start, end)
                c.db.all = old_read
                try:
                    old = report.investment_period(c.db, c.accounts, c.assets, c.reporting, start, end)
                finally:
                    c.db.all = original
                assert repr(new) == repr(old), (loader.__name__, start, end)
            c.db.close()


def test_activity_list_reads_its_rows_together_and_renders_the_same_page(c, monkeypatch):
    """IT-9M: /activity read ten times per row (1,039 queries); now a few reads in all, the same HTML on PC and phone."""
    import re
    from fastapi.testclient import TestClient
    from lightning.samples import load_mohab_2026
    from lightning.ui.phone.router import mount_phone
    from lightning.ui.web import create_app
    from lightning.workflows.activity import ActivityReview

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    pc_app, phone_app = create_app(c), create_app(c)
    mount_phone(phone_app)
    nonce = re.compile(r'nonce="[^"]*"|name="csrf[^>]*>|\?v=[0-9a-f]+')

    def page(phone: bool) -> tuple[str, int]:
        async def asgi(scope, receive, send):
            if scope["type"] == "http" and phone:
                scope.setdefault("state", {})["phone"] = True
            return await (phone_app if phone else pc_app)(scope, receive, send)

        statements = []
        original_conn = type(c.db).conn.fget

        def traced(db):
            conn = original_conn(db)
            conn.set_trace_callback(statements.append)
            return conn

        client = TestClient(asgi, base_url="http://127.0.0.1")
        client.get("/activity")
        monkeypatch.setattr(type(c.db), "conn", property(traced))
        statements.clear()
        text = client.get("/activity").text
        monkeypatch.setattr(type(c.db), "conn", property(original_conn))
        c.db.conn.set_trace_callback(None)
        assert phone or text.count('compact-row') >= 50
        return nonce.sub("", text), sum(s.lstrip().upper().startswith("SELECT") for s in statements)

    new = {phone: page(phone) for phone in (False, True)}
    new_recent = ActivityReview.recent

    ids_of = lambda self, limit: [row["txn"].id for row in new_recent(self, limit)]
    monkeypatch.setattr(ActivityReview, "recent", lambda self, limit=100: [
        self.summary(i, include_choices=False) for i in ids_of(self, limit)])
    old = {phone: page(phone) for phone in (False, True)}
    for phone in (False, True):
        assert new[phone][0] == old[phone][0]
    assert new[False][1] < 400 and new[False][1] < old[False][1] / 3, (new[False][1], old[False][1])


def test_register_search_pages_preserve_each_visible_side_and_all_matching_ids(c, setup, monkeypatch):
    from lightning.database.currencies import CurrencyRegistry

    accounts, _ = setup
    bank = accounts["cib"].id
    CurrencyRegistry(c.db).register("USD")
    dollars = c.account_flows.open_account("Dollars", "BANK", "2026-09-01", "0", currency="USD",
                                          opening_balance_date="2026-09-01")
    conversion = c.transactions.record_conversion("2026-09-02", bank, dollars.id, "50", "1")
    _add_synthetic_transfers(c, accounts, 5)
    period = ("2026-09-01", "2026-09-30")
    hits = {row.txn_id for row in c.reporting.register(None, *period) if row.type == "TRF"} | {conversion.id}
    references = {account: c.reporting.register(account, *period, hits) for account in (None, bank, dollars.id)}
    assert sum(row.txn_id == conversion.id for row in references[None]) == 2

    build_rows = c.reporting._rows

    def build_one_page(lines, opening):
        assert len(lines) <= 1
        return build_rows(lines, opening)

    monkeypatch.setattr(c.reporting, "_rows", build_one_page)
    for account, expected in references.items():
        for page in range(1, len(expected) + 2):
            rows, total, current, ids = c.reporting.register_search_page(account, *period, hits, page, 1, False)
            assert total == len(expected)
            assert current == min(page, total)
            assert rows == expected[current - 1:current]
            assert ids == list(dict.fromkeys(row.txn_id for row in expected))
    assert c.reporting.register_search_page(None, *period, set(), 80, 50, True) == ([], 0, 1, [])


def test_a_page_works_out_the_work_claims_and_each_month_of_the_plan_once(c, monkeypatch):
    """Spending joined every work claim into each of its totals (23 times on one page), and Reserves built the same
    month's plan 173 times while it looked for a refill date (section 7, 2026-12-22)."""
    from collections import Counter
    from fastapi.testclient import TestClient
    import lightning.ui.web as web
    from lightning.samples import load_mohab_2026

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    plans, claims, summary, read = Counter(), [], c.budgets.plan_summary, c.db.all
    monkeypatch.setattr(c.budgets, "plan_summary", lambda *a, **k: (plans.update([str((a, k.get("estimate_month")))]), summary(*a, **k))[1])
    monkeypatch.setattr(c.db, "all", lambda sql, *a: (claims.append(sql) if "work_claim_line_totals" in sql else None, read(sql, *a))[1])
    with TestClient(web.create_app(c)) as browser:
        # The totals read the claims once, and so does what savings paid for; Budget and Reserves add three months' income.
        for path, reads in (("/birdview/expenses", 2), ("/budget", 5), ("/plan/reserves", 5)):
            browser.get(path)
            plans.clear(), claims.clear()
            c.db.figures = None
            assert browser.get(path).status_code == 200
            assert len(claims) <= reads, (path, len(claims))
    assert max(plans.values()) <= 4, plans.most_common(3)  # Reserves, the last page


def test_spending_for_a_long_period_reads_its_months_together(c, monkeypatch):
    """All time asked for every month one by one: ten years took 500 reads and two seconds."""
    from datetime import date, timedelta
    from lightning.core.memo import request_cache
    from lightning.samples import load_mohab_2026
    from lightning.ui.visuals import expense_analysis

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    _years_of_history(c, 6)
    last, first = date(2026, 10, 2), date(2020, 11, 5)
    by_month = c.reporting.spending_by_category_by_month(first, last)
    assert len(by_month) > 60
    for key in ("2020-11", "2023-02", "2026-06", "2026-10"):  # the end months clipped to the period
        start = max(first, date.fromisoformat(key + "-01"))
        end = min(last, (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
        assert by_month.get(key, []) == c.reporting.spending_by_category(start, end)

    def analyse():
        with request_cache(c.db):
            expense_analysis(c, first, last)
    assert _select_count(c, analyse)[1] < 130

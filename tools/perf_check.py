"""Time every main page and count its database queries, on a profile you choose.

    python tools/perf_check.py              # the sample household (about ten months, 300 rows)
    python tools/perf_check.py --demo       # the small demo household
    python tools/perf_check.py --slow 150   # flag pages slower than 150 ms (default 150) or over 400 queries
    python tools/perf_check.py --phone      # the phone app's pages (phone frame, folds load when opened)

    python tools/perf_check.py --search-payees 5000   # the search page and live results with a large directory
    python tools/perf_check.py --statement-rows 2500  # just the import summary, rows and next page; add --phone for mobile

Builds a temporary database (never real data), asks each page twice (the first call is cold, the second is what a
person feels), and prints one line per page: warm milliseconds, queries, and the query asked most often. Exit status 1
when a page is over a limit. Pure Python; no browser.
"""
from __future__ import annotations

import argparse
import collections
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PAGES = ("/", "/budget", "/plan", "/plan/recurring", "/plan/loans", "/plan/reserves", "/investments", "/investments/prices",
         "/accounts", "/accounts/1", "/transactions", "/birdview/expenses", "/financial-health", "/categories",
         "/counterparties", "/settings", "/money-from-others", "/checks", "/activity", "/needs-you", "/review",
         "/search?q=a", "/payday", "/zakat", "/reimbursements", "/spending/compare", "/reports")
PHONE_PAGES = ("/", "/budget", "/add/bills", "/activity", "/money", "/money/accounts", "/investments", "/plan")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="the small demo household instead of the sample year")
    parser.add_argument("--slow", type=int, default=150, help="milliseconds a warm page may take")
    parser.add_argument("--queries", type=int, default=400, help="queries a page may ask")
    parser.add_argument("--phone", action="store_true", help="render the pages as the phone app does")
    workload = parser.add_mutually_exclusive_group()
    workload.add_argument("--search-payees", type=int, help="measure search with this many additional synthetic payees")
    workload.add_argument("--statement-rows", type=int, help="measure the review of a synthetic statement of this size")
    args = parser.parse_args()
    if args.statement_rows is not None and args.statement_rows < 1:
        parser.error("--statement-rows must be positive")

    if args.search_payees is not None and args.search_payees < 1:
        parser.error("--search-payees must be positive")

    from fastapi.testclient import TestClient

    from lightning.bootstrap import build
    from lightning.ui.web import create_app

    with tempfile.TemporaryDirectory() as folder:
        container = build(str(Path(folder) / "perf.db"), backup_on_start=False)
        if args.demo:
            from lightning.demo import build_demo
            build_demo(container)
        else:
            from lightning.samples import load_mohab_2026
            load_mohab_2026(container)
        counts: collections.Counter = collections.Counter()
        for name in ("all", "one", "scalar", "execute"):
            original = getattr(container.db, name)

            def counted(sql, *a, _original=original, **k):
                counts[re.sub(r"\s+", " ", str(sql))[:90]] += 1
                return _original(sql, *a, **k)
            setattr(container.db, name, counted)
        app = create_app(container)
        pages = list(PAGES)
        if args.phone:  # the phone app's own screens (backend roadmap B6: profile phone latency)
            from lightning.ui.phone.router import mount_phone
            mount_phone(app)
            pages = list(PHONE_PAGES)
            inner = app

            async def app(scope, receive, send):
                if scope["type"] == "http":
                    scope.setdefault("state", {})["phone"] = True
                return await inner(scope, receive, send)
        else:
            biggest = container.db.one(  # the longest statement review: its cost grows with the rows
                "SELECT b.account_id, b.id FROM bank_import_batches b "
                "ORDER BY (SELECT COUNT(*) FROM bank_import_rows r WHERE r.batch_id=b.id) DESC, b.id LIMIT 1")
            if biggest:
                pages.append(f"/accounts/{biggest['account_id']}/import/{biggest['id']}")
        if args.statement_rows is not None:
            account = next(a for a in container.accounts.list(active_only=True) if a.account_type.value == "BANK")
            lines = ["Date,Amount,Counterparty,Notes"] + [
                f"2026-09-{i % 28 + 1:02d},-{i + 10},Merchant {i % 50},reference {i}"
                for i in range(args.statement_rows)]
            batch, _ = container.bank_imports.stage(account.id, "benchmark.csv", "\n".join(lines).encode())
            path = f"/accounts/{account.id}/import/{batch}"
            pages = [path, path + "?rows=all"]
        if args.search_payees:
            from lightning.counterparties import normalize
            with container.db.transaction():
                names = (f"Sample Store {i}" for i in range(args.search_payees))
                container.db.conn.executemany(
                    "INSERT INTO counterparties(name, normalized_name, created_at, updated_at) "
                    "VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)", ((name, normalize(name)) for name in names))
            pages = ["/search?q=store", "/search?q=food", "/search?q=150", "/search?q=احمد",
                     "/search?q=store&" + ("fragment=1" if args.phone else "format=json")]
        worst = 0
        # Entered as a context, every request runs on one thread, as the app's own server does. Without it each
        # request opened a new database connection, and every page looked about 20 ms slower than it is.
        with TestClient(app, base_url="http://127.0.0.1") as client:
            print(f"{'page':26}{'warm ms':>8}{'queries':>9}  most repeated query")
            for page in pages:
                client.get(page)
                counts.clear()
                start = time.perf_counter()
                reply = client.get(page)
                ms = (time.perf_counter() - start) * 1000
                if args.statement_rows and page.endswith("?rows=all"):
                    more = re.search(r'data-more-url="([^"]+)" data-next="(\d+)"', reply.text)
                    if more:
                        pages.append(f"{more[1]}?start={more[2]}")
                total = sum(counts.values())
                top = counts.most_common(1)
                flag = "  <-- slow" if ms > args.slow or total > args.queries else ""
                worst += bool(flag)
                note = f"{top[0][1]}x {top[0][0]}" if top else ""
                print(f"{page:26}{ms:8.0f}{total:9}  {note[:70]}{flag}" + ("" if reply.status_code == 200 else f"  HTTP {reply.status_code}"))
        return 1 if worst else 0


if __name__ == "__main__":
    sys.exit(main())

"""Run from the repo root with python issues/2-safe-for-real-money/r47-period-report/evidence/profile_report.py."""
import cProfile
import os
import pstats
import sys
from datetime import date
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from lightning.bootstrap import build
from lightning.core.memo import request_cache
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens.report import build as period_report
from lightning.ui.web import create_app
from tests.test_reporting_performance import _add_synthetic_transfers


def profile_household(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "100000")
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-01", "1000")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    txn = c.transactions.record_outflow("2026-09-15", bank.id, "31", food.id)
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    for transfers in (0, 3000):
        _add_synthetic_transfers(c, {"cib": bank, "thndr": broker}, transfers)
        for expense in (31, 42):
            c.transactions.update_money(txn.id, "2026-09-15", bank.id, str(expense), food.id)
            times = []
            for _ in range(6):
                start = perf_counter()
                page = client.get("/money/report?period=custom&date_from=2026-09-01&date_to=2026-09-30")
                times.append(1000 * (perf_counter() - start))
                screen = page.context["screen"]
                assert screen.change == screen.net == -expense and screen.money_out == expense
            print(f"{transfers} transfers, EGP {expense} expense, median {median(times[1:]):.1f} ms")
    with request_cache(c.db), cProfile.Profile() as profiler:
        period_report(c, date(2026, 11, 5), "custom", "2026-09-01", "2026-09-30")
    pstats.Stats(profiler).sort_stats("cumtime").print_stats(12)


if __name__ == "__main__":
    os.environ.update(LIGHTNING_TODAY="2026-11-05", LIGHTNING_PRICES_OFFLINE="1")
    with TemporaryDirectory() as directory:
        container = build(Path(directory) / "profile.db")
        try:
            profile_household(container)
        finally:
            container.db.close()

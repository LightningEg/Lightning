"""Reopen the period report after historical changes and check its numbers against postings."""
import html
import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ConflictError
from lightning.database.currencies import CurrencyRegistry
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.screens import visible_text


@pytest.fixture
def phone(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-05")
    app = create_app(c)
    mount_phone(app)
    return TestClient(app)


def report(phone, start, end):
    page = phone.get("/money/report", params={"period": "custom", "date_from": start, "date_to": end})
    assert page.status_code == 200
    # What a "?" opens is on the page too: the account and the day a missing rate belongs to (IV-11AM1).
    tips = html.unescape(" ".join(re.findall(r'data-tip="([^"]*)"', page.text)))
    return page.context["screen"], visible_text(page.text) + " " + tips


def test_first_day_month_boundary_and_ownership(c, phone):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-30", "1000")
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-30")
    fund = c.assets.create_investment("Index fund", "STOCK", "IDX")
    c.investments.add_holding(broker.id, fund.id, "10", "100", "2026-09-30")
    salary = c.categories.get_by_code("EXP.WORK.SALARY")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    c.transactions.record_inflow("2026-09-30", bank.id, "70", salary.id)
    receipt = c.transactions.record_in_account(bank.id, "2026-10-01", "400",
                                               c.categories.get_by_code("EXP.SYSTEM.CUSTODY").id)
    c.money_from_others.sync_transaction(receipt.id, receipt.date, "Dad", bank.id, Decimal(400))
    c.transactions.record_outflow("2026-10-01", bank.id, "25", food.id)
    c.assets.set_price(fund.id, "2026-10-02", "15")
    c.transactions.record_outflow("2026-10-02", bank.id, "5", food.id)
    for end, out, change in [("2026-09-30", 0, 70), ("2026-10-01", 25, 45), ("2026-10-02", 30, 90)]:
        s, page = report(phone, "2026-09-30", end)
        assert (s.start, s.end, s.money_in, s.money_out, s.change) == ("2026-09-30", end, 70, out, change)
        assert s.investing_result == (50 if end == "2026-10-02" else 0)
        if end == "2026-10-01":
            # IV-11Y (r56 F4): it sits behind the investing result's "?", so it is in the screen, not the visible text
            assert any("Index fund" in name for name in s.at_cost)
    assert c.reporting.account_balance(bank.id, "2026-10-01") == 1445
    assert c.position.at("2026-10-01").net_worth == 1145
    all_time = phone.get("/money/report?period=all").context["screen"]
    assert (all_time.start, all_time.change) == ("2026-09-30", 90)


@pytest.mark.parametrize("start,end", [("2026-10-19", "2026-10-02"), ("2026-09-31", "2026-10-01"),
                                       ("", "2026-10-01"), ("2026-12", "2026-12")])
def test_invalid_selection_explains_actual_visible_period(phone, start, end):
    s, page = report(phone, start, end)
    assert (s.key, s.start, s.end) == ("month", "2026-11-01", "2026-11-05")
    assert "Invalid date range. Showing this month." in page
    assert s.label == "2026-11"
    assert "1–5 Nov" in page


def test_expired_rate_only_suppresses_dependent_figures(c, phone):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-08-01", "50")
    c.account_flows.open_account("Dollar wallet", "CASH", "2026-08-01", "10", currency="USD")
    bank = c.account_flows.open_account("Bank", "BANK", "2026-08-01", "100")
    salary = c.categories.get_by_code("EXP.WORK.SALARY")
    c.transactions.record_inflow("2026-10-01", bank.id, "70", salary.id)
    c.fx.save("USD", "2026-10-02", "51")
    for end in ("2026-10-01", "2026-10-02"):
        s, page = report(phone, "2026-10-01", end)
        assert s.change is None and s.bridge is None
        assert (s.money_in, s.money_out, s.net, s.savings_rate, s.investing_result) == (70, 0, 70, 100, 0)
        assert "Dollar wallet" in page and "USD/EGP rate" in page
        assert ("ending position" if end == "2026-10-01" else "immediately before") in page
    c.fx.save("USD", "2026-09-30", "50")
    assert report(phone, "2026-10-01", "2026-10-02")[0].change == 80


def test_edits_void_and_import_retries_reconcile_on_reopen(c, phone):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-30", "1000")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")

    def check(october, november):
        for start, end, expected in [("2026-10-01", "2026-10-31", october), ("2026-11-01", "2026-11-05", november)]:
            signed = c.db.scalar(
                "SELECT COALESCE(SUM(le.amount_base_e6),0) FROM ledger_entries le "
                "JOIN transactions t ON t.id=le.transaction_id WHERE t.status='POSTED' "
                "AND le.account_id=? AND le.date BETWEEN ? AND ? AND le.effect='OUTFLOW' AND le.owner_id IS NULL",
                (bank.id, start, end))
            net = Decimal(signed) / 1_000_000
            s, _ = report(phone, start, end)
            assert net == -expected
            assert (s.money_in, s.money_out, s.net, s.change) == (0, -net, net, net)

    txn = c.transactions.record_outflow("2026-11-01", bank.id, "40", food.id)
    check(0, 40)
    c.transactions.update_money(txn.id, "2026-10-31", bank.id, "40", food.id)
    check(40, 0)
    c.transactions.update_money(txn.id, "2026-10-31", bank.id, "65", food.id)
    check(65, 0)
    c.transactions.void(txn.id)
    check(0, 0)
    data = b"Date,Counterparty,Amount,Reference\n2026-10-31,Shop,-19,R-123\n"
    for attempt in range(2):
        batch, _ = c.bank_imports.stage(bank.id, "statement.csv", data)
        row = c.bank_imports.preview(batch)[1][0]
        match = row["_default_match"]
        assert match == ("skip" if attempt else "new")
        decisions = {row["_import_row_id"]: {"category_id": food.id, "match": match}}
        result = c.bank_imports.confirm(batch, decisions)
        assert (result["posted"], result["duplicates"]) == ((0, 1) if attempt else (1, 0))
        check(19, 0)
        with pytest.raises(ConflictError):
            c.bank_imports.confirm(batch, decisions)
        check(19, 0)


@pytest.mark.parametrize("owned_dollars", ["0", "1"])
def test_expired_rate_for_custody_only_blocks_a_personal_exposure(c, phone, owned_dollars):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-08-01", "50")
    wallet = c.account_flows.open_account("Dollar wallet", "CASH", "2026-08-01", owned_dollars, currency="USD")
    category = c.categories.get_by_code("EXP.SYSTEM.CUSTODY")
    receipt = c.transactions.record_in_account(wallet.id, "2026-08-01", "20", category.id)
    c.money_from_others.sync_transaction(receipt.id, receipt.date, "Dad", wallet.id, Decimal(20))
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-30", "100")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    c.transactions.record_outflow("2026-10-01", bank.id, "25", food.id)
    s, _ = report(phone, "2026-10-01", "2026-10-02")
    assert (s.money_out, s.investing_result) == (25, 0)
    assert s.change == (-25 if owned_dollars == "0" else None)
    assert bool(s.valuation_details) == (owned_dollars == "1")


def test_foreign_holding_with_expired_rate_explains_unavailable_return(c, phone):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-08-01", "50")
    broker = c.account_flows.open_account("Dollar broker", "BROKERAGE", "2026-08-01", "100", currency="USD")
    asset = c.assets.create_investment("Dollar fund", "FUND.EQUITY", "USDLOT", currency="USD")
    c.investments.buy("2026-08-01", broker.id, asset.id, "10", "10")
    s, page = report(phone, "2026-10-01", "2026-10-01")
    assert s.change is None and s.investing_result is None
    assert (s.money_in, s.money_out) == (0, 0)
    assert "Investing result Add the dollar rate —" in page and "USD/EGP rate" in page and "Dollar broker" in page


def test_month_only_bookmarks_and_current_partial_month(phone):
    s, _ = report(phone, "2026-09", "2026-10")
    assert (s.start, s.end, s.period_notice) == ("2026-09-01", "2026-10-31", "")
    s, _ = report(phone, "2026-11-03", "2026-11-30")
    assert (s.start, s.end, s.period_notice) == ("2026-11-03", "2026-11-05", "")

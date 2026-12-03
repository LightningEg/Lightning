"""Portfolio boundaries verified from dated purchases, settlements and independent arithmetic."""
from decimal import Decimal

from lightning.database.currencies import CurrencyRegistry
from lightning.investments.report import explain_period, investment_period, reconcile_portfolio


def period(c, start, end):
    return investment_period(c.db, c.accounts, c.assets, c.reporting, start, end)


def test_certificate_only_portfolio_accrues_and_redeems(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "5000")
    cd = c.account_flows.open_account("Certificate", "DEPOSIT", "2026-09-01", "0", institution="Bank")
    cert, _ = c.deposits.purchase(cd.id, "Annual", "2026-09-01", "2026-10-01", "2027-09-01",
                                  "3650", "10", "SIMPLE", "AT_MATURITY", "MONTHLY", bank.id, bank.id)
    r = period(c, "2026-09-01", "2026-09-30")
    assert (r["value"], r["cost"], r["new_money"], r["result"]) == (3679, 3650, 3650, 29)
    c.deposits.redeem(cert.terms.id, "2026-10-01", "3680", bank.id)
    r = period(c, "2026-10-01", "2026-10-01")
    assert (r["value"], r["withdrawn"], r["realized"], r["result"]) == (0, 3680, 30, 1)
    assert reconcile_portfolio(c.investments, c.accounts, c.reporting, r, "2026-10-01", "2026-10-01")["recon_difference"] == 0


def test_closed_foreign_position_releases_price_and_fx_separately(c):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-01", "100", currency="USD")
    asset = c.assets.create_investment("Shares", "STOCK", "FOREIGN", currency="USD")
    c.investments.buy("2026-09-01", broker.id, asset.id, "10", "10")
    c.assets.set_price(asset.id, "2026-09-30", "12")
    c.fx.save("USD", "2026-09-30", "55")
    c.investments.sell("2026-10-01", broker.id, asset.id, "10", "12")
    r = period(c, "2026-10-01", "2026-10-01")
    explanation = explain_period(r, "2026-10-01", "2026-10-01")
    parts = {p["key"]: p["amount"] for p in explanation["parts"]}
    assert parts == {"price": -1100, "fx": -500, "sales": 1600, "income": 0}
    assert r["result"] == explanation["total"] == 0


def test_expired_fx_only_affects_endpoints_with_exposure(c):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-08-01", "50")
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2026-08-01", "100", currency="USD")
    asset = c.assets.create_investment("Shares", "STOCK", "DOLLAR", currency="USD")
    c.investments.buy("2026-08-01", broker.id, asset.id, "10", "10")
    c.fx.save("USD", "2026-10-02", "55")
    r = period(c, "2026-10-02", "2026-10-02")
    rec = reconcile_portfolio(c.investments, c.accounts, c.reporting, r, "2026-10-02", "2026-10-02")
    assert r["opening"]["investment_cash"] == 0
    assert rec["recon_opening"] is None and rec["recon_closing"] == 5500
    assert r["result"] is None and rec["recon_difference"] is None
    details = explain_period(r, "2026-10-02", "2026-10-02")
    assert any("2026-10-01" in item["reason"] for item in details["missing"])
    r = period(c, "2026-09-01", "2026-09-30")
    rec = reconcile_portfolio(c.investments, c.accounts, c.reporting, r, "2026-09-01", "2026-09-30")
    assert rec["recon_opening"] == Decimal(5000) and rec["recon_closing"] is None


def test_shared_holding_counts_each_owners_units_in_position_and_planner(c):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app

    broker = c.account_flows.open_account("Shared broker", "BROKERAGE", "2026-09-01", "100")
    asset = c.assets.create_investment("Shared fund", "FUND.EQUITY", "SHARED")
    c.investments.buy("2026-09-02", broker.id, asset.id, "5", "10")
    salary = c.categories.get_by_code("EXP.WORK.SALARY")
    for name, units in [("Ali", 3), ("Mona", 2)]:
        owner = c.counterparties.create(name)
        c.transactions.record_inflow("2026-09-02", broker.id, units * 10, salary.id, owner_id=owner)
        c.investments.buy("2026-09-02", broker.id, asset.id, units, "10", owner_id=owner)
    c.assets.set_price(asset.id, "2026-09-30", "12")
    rows, _ = c.position.owned_holdings("2026-09-30")
    h = next(row for row in rows if row.asset_id == asset.id)
    assert (h.quantity, h.value) == (5, 60)
    r = period(c, "2026-09-01", "2026-09-30")
    assert (r["cost"], r["value"], r["result"]) == (50, 60, 10)
    planner = TestClient(create_app(c)).get("/investments/planner")
    assert planner.status_code == 200
    assert sum(row["value"] for row in planner.context["rows"]) == 60


def test_closing_a_broker_keeps_historical_reconciliation(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "0")
    broker = c.account_flows.open_account("Former broker", "BROKERAGE", "2026-09-01", "1000")
    start, end = "2026-09-01", "2026-09-30"

    def historical_reconciliation():
        r = period(c, start, end)
        return reconcile_portfolio(c.investments, c.accounts, c.reporting, r, start, end)

    before = historical_reconciliation()
    assert (before["opening_adjustments"], before["recon_difference"]) == (1000, 0)
    c.transactions.record_transfer("2026-10-01", broker.id, bank.id, "1000")
    c.account_flows.deactivate(broker.id)
    assert historical_reconciliation() == before

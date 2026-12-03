"""Numerical regression cases from the portfolio return audit."""
from datetime import date
from decimal import Decimal as D

from lightning.investments.benchmark import BenchmarkShortfall, benchmark
from lightning.investments.report import investment_period, period_performance, reconcile_portfolio, results_by_asset
from tests.test_investments_lead_adds_up import _context


def stock(c, account, symbol, cost):
    asset = c.assets.create_investment(symbol, "STOCK", symbol)
    c.investments.buy_total("2026-01-02", account.id, asset.id, "1", str(cost))
    return asset


def test_regroup_and_coverage_follow_recorded_cost(c, monkeypatch):
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2025-01-01", "1000")
    asset = stock(c, broker, "AAA", 100)
    c.assets.set_price(asset.id, "2026-06-30", "120")
    c.assets.set_price(asset.id, "2026-12-31", "180")
    flat = c.account_flows.open_account("Flat", "OTHER_ASSET", "2025-01-01", "0")
    c.accounts.save_other_asset_value(flat, "2026-06-01", "900")
    for cost, gain, invested, covered in [("", 20, 100, 120), ("900", 20, 1000, 1020), ("600", 320, 700, 1020)]:
        c.accounts.save_other_asset_details(c.accounts.get(flat.id), "flat", "2025-03-01", cost, "")
        for view in ("class", "currency", "account", "security", "market"):
            ctx = _context(c, monkeypatch, "/investments?period=month&month=2026-06&view=" + view)
            assert ctx["value_spark"]["latest"] == 1020
            assert ctx["coverage"] == D(covered) * 100 / 1020
            groups = ctx["holding_groups"]
            assert sum(g["gain"] for g in groups) == gain
            assert sum(g["invested"] for g in groups) == invested


def test_break_even_sale_keeps_the_loss_since_opening(c):
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2025-01-01", "5000")
    a, b = stock(c, broker, "AAA", 1000), stock(c, broker, "BBB", 100)
    c.assets.set_price(a.id, "2026-01-31", "1200")
    c.assets.set_price(b.id, "2026-01-31", "100")
    c.investments.sell_total("2026-02-01", broker.id, a.id, "1", "1000")
    c.assets.set_price(b.id, "2026-02-28", "150")
    _, rows = results_by_asset(c.investments, c.money_from_others, c.reporting, "2026-01-31", "2026-02-28")
    assert [rows[x.id]["result"] for x in (a, b)] == [-200, 50]


def test_end_date_deposit_and_stale_mark(c):
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2025-01-01", "100")
    bank = c.account_flows.open_account("Bank", "BANK", "2025-01-01", "900")
    a = stock(c, broker, "AAA", 100)
    c.assets.set_price(a.id, "2026-01-31", "100")
    c.assets.set_price(a.id, "2026-02-28", "110")
    c.transactions.record_transfer("2026-02-28", bank.id, broker.id, "900")
    for end, expected in [("2026-02-28", 10), ("2026-03-01", None)]:
        start = "2026-02-01"
        r = investment_period(c.db, c.accounts, c.assets, c.reporting, start, end)
        r.update(reconcile_portfolio(c.investments, c.accounts, c.reporting, r, start, end))
        assert r["result"] == 10
        assert period_performance(c, r, "2026-01-31", end)[0] == expected


def test_unfunded_benchmark_reports_first_shortfall_even_if_replenished():
    flows = [("2025-01-01", D(-1000)), ("2026-01-01", D(1500)), ("2026-02-01", D(-1000))]
    result = benchmark(flows, D(300), "2027-01-01", [(date(2025, 1, 1), D(".10"))])
    assert isinstance(result, BenchmarkShortfall)
    assert result.day == date(2026, 1, 1) and result.shortfall.quantize(D(".01")) == 400


def test_daily_flow_convention_against_unit_prices(c, monkeypatch):
    """A contribution or redemption buys or sells units at the day's closing NAV."""
    from lightning.investments import report as reports
    opening_day, end = "2026-04-30", "2026-05-30"
    monkeypatch.setattr(c.reporting, "certificate_interest", lambda day: [])

    def snapshot(value):
        return {"holdings": [], "value": value, "investment_cash": D(0), "missing": [], "at_cost": []}

    count = 0
    for flow_day in (0, 1, 5, 15, 25, 29, 30):
        for flow in (-50, -20, 0, 50, 100, 900):
            for first in (-40, -10, 0, 10, 50):
                for second in (-40, -10, 0, 10, 50):
                    first_factor = 1 + D(first) / 100
                    second_factor = 1 + D(second) / 100
                    nav = first_factor if flow_day >= 7 else D(1)
                    if flow_day >= 22:
                        nav *= second_factor
                    units = 100 + D(flow) / nav
                    if units <= 0:
                        continue
                    # Day zero is the first morning, with no market move that day.
                    day = f"2026-05-{max(flow_day, 1):02d}"
                    close = units * first_factor * second_factor
                    state = snapshot(close)
                    state.update(opening=snapshot(D(100)), dated_flows={day: D(flow)}, recon_difference=D(0))
                    monkeypatch.setattr(reports, "build_investment_report", lambda *args: snapshot(units * nav))
                    rate, _ = reports.period_performance(c, state, opening_day, end)
                    assert abs(rate - (first_factor * second_factor - 1) * 100) < D("1e-20")
                    count += 1
    assert count == 1047

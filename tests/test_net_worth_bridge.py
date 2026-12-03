"""OV-3 and OV-8 (tab-by-tab review §4): why net worth changed, and net worth in dollars and 21K gold.

The bridge's parts always add up to the change; Market moves are the investment report's gains; the units divide by
the dated rate and gold price the app already stores. Both are worked out in lightning/planning/position.py."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from lightning.database.currencies import CurrencyRegistry
from lightning.investments.report import investment_period
from lightning.planning.position import net_worth_bridge
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.screens import visible_text

D = Decimal


def test_the_bridge_adds_up_and_leaves_other_as_the_rest():
    report = {"realized": D(500), "unrealized_change": D(1500)}
    bridge = net_worth_bridge(D(10000), D(7000), report)
    assert bridge == {"net_flow": D(7000), "market_moves": D(2000), "other_changes": D(1000), "change": D(10000)}
    assert net_worth_bridge(None, D(7000), report) is None  # an unknown change has no bridge
    assert net_worth_bridge(D(1), D(0), {"realized": D(0), "unrealized_change": None}) is None  # nor a missing price


def test_a_price_rise_is_a_market_move_and_spending_reduces_net_flow(c, setup, monkeypatch):
    """Salary 20,000 in, a 3,000 expense out, and shares bought
    at 100 that end the period at 120: change = net flow + market moves + other, to the pound."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-31")
    accounts, cats = setup
    share = c.assets.create_investment("Shares", "STOCK", "SHR")
    c.assets.set_price(share.id, "2026-09-25", "100")
    c.transactions.record_inflow("2026-09-25", accounts["thndr"].id, "1000", cats["EXP.WORK.SALARY"].id)
    c.investments.buy("2026-09-26", accounts["thndr"].id, share.id, "10", "100")
    c.transactions.record_inflow("2026-10-01", accounts["cib"].id, "20000", cats["EXP.WORK.SALARY"].id)
    c.transactions.record_outflow("2026-10-05", accounts["cib"].id, "3000", cats["EXP.PERSONAL.FOOD"].id)
    c.assets.set_price(share.id, "2026-10-20", "120")
    first, last = date(2026, 10, 1), date(2026, 10, 31)
    change, _ = c.position.change_in_net_worth(first, last)
    flow = c.reporting.cash_flow(first, last)
    report = investment_period(c.db, c.accounts, c.assets, c.reporting, "2026-10-01", "2026-10-31")
    bridge = net_worth_bridge(change, flow.net, report)
    assert bridge["net_flow"] == D(17000) and bridge["market_moves"] == D(200)
    assert bridge["net_flow"] + bridge["market_moves"] + bridge["other_changes"] == change
    assert bridge["other_changes"] == 0  # nothing else moved
    page = TestClient(create_app(c)).get("/?period=month&month=2026-10").text
    assert "Market moves" in page and "+200" in page and "Other changes" in page


def test_net_worth_in_dollars_and_21k_gold_uses_the_stored_dated_prices(c, setup):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    gold = c.assets.get_asset_by_code("REF:GLD-24K")
    c.assets.set_price(gold.id, "2026-09-01", "4800")  # 21K is 4,800 × 21/24 = 4,200 a gram
    units = {u["unit"]: u for u in c.position.in_other_units(D(84000), "2026-09-30",
                                                                c.zakat.gold_price_24k("2026-09-30"))}
    assert units["US dollars"]["value"] == D(1680) and units["US dollars"]["date"] == "2026-09-01"
    assert units["grams of 21K gold"]["value"] == D(20) and units["grams of 21K gold"]["price"] == D(4200)
    assert c.position.in_other_units(D(84000), "2026-09-30", None)[-1]["unit"] == "US dollars"  # no gold price: no gold


def test_no_rate_and_no_gold_price_show_no_units(c, setup):
    assert c.position.in_other_units(D(84000), "2026-09-30", c.zakat.gold_price_24k("2026-09-30")) == []


def october_report_pages(c):
    desktop = TestClient(create_app(c)).get("/?period=month&month=2026-10")
    app = create_app(c)
    mount_phone(app)
    phone = TestClient(app).get("/money/report?period=month")
    assert desktop.status_code == phone.status_code == 200
    return desktop, phone


def test_household_reconciles_after_each_posting_on_both_reports(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-31")
    first, end = "2026-10-01", "2026-10-31"
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "10000")
    wallet = c.account_flows.open_account("Wallet", "CASH", "2026-09-01", "200")
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-01", "1000")
    share = c.assets.create_investment("Shares", "STOCK", "SHR")
    c.assets.set_price(share.id, "2026-09-01", "100")
    c.investments.buy("2026-09-02", broker.id, share.id, "10", "100")
    person = c.counterparties.ensure_person("Omar")
    debt = c.people_money.account_for(person, "2026-09-03")
    c.transactions.record_transfer("2026-09-03", debt.id, bank.id, "700", "Borrowed")

    opening = c.position.at("2026-09-30")
    assert (opening.net_worth, opening.what_you_owe) == (11200, 700)

    def check(worth, net, market, other):
        assert c.position.at(end).net_worth == D(worth)
        change, reason = c.position.change_in_net_worth(first, end)
        assert reason == "" and change == D(worth) - 11200
        flow = c.reporting.cash_flow(first, end)
        report = investment_period(c.db, c.accounts, c.assets, c.reporting, first, end)
        bridge = net_worth_bridge(change, flow.net, report)
        assert (bridge["net_flow"], bridge["market_moves"], bridge["other_changes"]) == (D(net), D(market), D(other))

    check(11200, 0, 0, 0)
    salary = c.categories.get_by_code("EXP.WORK.SALARY")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    c.transactions.record_inflow(first, bank.id, "2000", salary.id)
    check(13200, 2000, 0, 0)
    c.transactions.record_outflow("2026-10-02", bank.id, "350", food.id)
    check(12850, 1650, 0, 0)
    c.transactions.record_transfer("2026-10-03", bank.id, wallet.id, "500")
    assert c.reporting.account_balance(bank.id, end) == 11850
    assert c.reporting.account_balance(wallet.id, end) == 700
    check(12850, 1650, 0, 0)
    c.assets.set_price(share.id, "2026-10-04", "120")
    check(13050, 1650, 200, 0)
    c.investments.sell("2026-10-05", broker.id, share.id, "4", "120")
    check(13050, 1650, 200, 0)
    sold = investment_period(c.db, c.accounts, c.assets, c.reporting, first, end)
    assert (sold["realized"], sold["unrealized_change"]) == (80, 120)
    c.transactions.record_transfer(end, bank.id, debt.id, "700", "Repaid")
    check(13050, 1650, 200, 0)
    assert c.position.at(end).what_you_owe == 0

    desktop, phone = october_report_pages(c)
    expected = {"change": D(1850), "net_flow": D(1650), "market_moves": D(200), "other_changes": D(0)}
    assert phone.context["screen"].bridge == expected
    assert desktop.context["bridge"] == expected
    assert "Change in net worth</th>" in desktop.text and "+1,850" in desktop.text
    assert "+1,850" in phone.text


def test_fractional_cash_flow_and_fx_revaluation_reconcile_on_both_pages(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-31")
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "100")
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    c.account_flows.open_account("Dollar wallet", "CASH", "2026-09-01", "1", currency="USD")
    salary = c.categories.get_by_code("EXP.WORK.SALARY")
    c.transactions.record_inflow("2026-10-01", bank.id, "10.40", salary.id)
    c.fx.save("USD", "2026-10-31", "51.45")

    assert c.position.at("2026-09-30").net_worth == 150
    assert c.position.at("2026-10-31").net_worth == D("161.85")
    desktop, phone = october_report_pages(c)
    expected = {"change": D("11.85"), "net_flow": D("10.40"), "market_moves": 0, "other_changes": D("1.45")}
    assert desktop.context["bridge"] == phone.context["screen"].bridge == expected
    rows = "Net flow +10 Market moves 0 Other changes +2"
    assert rows in visible_text(desktop.text.split('class="working-change"', 1)[1].split("</table>", 1)[0])
    assert rows in visible_text(phone.text.split('id="why-changed"', 1)[1])

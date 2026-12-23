"""The planner must count only the shares belonging to the profile owner."""
from fastapi.testclient import TestClient

from lightning.ui.web import create_app


def test_multiple_owners_of_one_security(c):
    day = "2026-09-30"
    broker = c.account_flows.open_account("Mixed", "BROKERAGE", day, "1000")
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    asset = c.assets.create_investment("Shared share", "STOCK", "SHARED")
    c.investments.buy(day, broker.id, asset.id, "1", "10")
    for name, units in [("Alice", "6"), ("Bob", "3")]:
        owner = c.counterparties.create(name)
        c.transactions.record_inflow(day, broker.id, "100", salary, owner_id=owner)
        c.investments.buy(day, broker.id, asset.id, units, "10", owner_id=owner)
    c.assets.set_price(asset.id, day, "10")
    p = c.position.at(day)
    with TestClient(create_app(c)) as client:
        planner = client.get("/investments/planner")
        assert planner.status_code == 200
        rows = planner.context["rows"]
    assert (p.net_worth, p.holdings_value, p.other_you_own, rows[0]["value"]) == (1000, 10, 0, 10)


def test_currency_cash_pool_excludes_a_foreign_property(c):
    from lightning.database.currencies import CurrencyRegistry

    day = "2026-12-31"
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", day, "50")
    c.account_flows.open_account("Bank", "BANK", day, "100", currency="USD")
    c.account_flows.open_account("Apartment", "OTHER_ASSET", day, "10000", currency="USD")
    position = c.reporting.fx_positions.position("USD", day, day)
    assert position.units == sum(row.owned for row in position.accounts) == 100
    assert position.value == position.cost == 5000
    assert c.position.at(day).net_worth == 505000

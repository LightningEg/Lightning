"""Investment events: a dividend with tax withheld, a broker fee, interest on broker cash, and moving
shares between brokers. Net-only dividends stay the simple default."""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ValidationError
from lightning.investments.report import investment_period
from lightning.ui.phone.screens import add_invest
from lightning.ui.web import create_app

D = Decimal
START, END = "2026-09-01", "2026-12-31"


@pytest.fixture
def inv(c, setup):
    accounts, _ = setup
    thndr = accounts["thndr"]
    second = c.account_flows.open_account("Second Broker", "BROKERAGE", "2026-09-01", "0", institution="Other")
    c.transactions.record_transfer("2026-09-02", accounts["cib"].id, thndr.id, "30000")
    comi = c.assets.create_investment("Commercial International Bank", "STOCK", "COMI")
    c.investments.buy("2026-09-03", thndr.id, comi.id, "100", "50")  # 5,000
    return c, thndr, second, comi


def report(c):
    return investment_period(c.db, c.accounts, c.assets, c.reporting, START, END)


def position(c, account, asset, day=END):
    return next(p for p in c.investments.portfolio(day, account.id).positions if p.asset_id == asset.id)


def cash(c, account, day=END):
    return c.reporting.account_balance(account.id, day)


def test_net_only_dividend_is_unchanged(inv):
    c, thndr, _, comi = inv
    before = cash(c, thndr)
    txn = c.investments.dividend("2026-10-01", thndr.id, comi.id, "200")
    assert len(txn.lines) == 1 and txn.lines[0].quantity == D("200")
    assert cash(c, thndr) == before + 200
    r = report(c)
    assert (r["dividends"], r["tax"], r["fees"]) == (D("200"), 0, 0)
    assert position(c, thndr, comi).dividend_tax == 0


def test_dividend_with_tax_posts_gross_tax_and_net(inv):
    c, thndr, _, comi = inv
    before = cash(c, thndr)
    base = report(c)["result"]
    txn = c.investments.dividend("2026-10-01", thndr.id, comi.id, "200", tax="20")
    assert sorted(line.quantity for line in txn.lines) == [D("-20"), D("200")]
    assert cash(c, thndr) == before + 180  # the net lands in cash
    assert c.db.scalar("SELECT asset_id FROM investment_dividend_assets WHERE transaction_id=?", (txn.id,)) == comi.id
    r = report(c)
    assert r["dividends"] == D("200") and r["tax"] == D("20")  # income is gross
    assert r["result"] - base == D("180")  # Net gain uses net
    p = position(c, thndr, comi)
    assert (p.dividends, p.dividend_tax, p.net_dividends) == (D("200"), D("20"), D("180"))
    assert p.total_return == (p.unrealized or 0) + D("180")
    # Tax is an investment cost: no household spending, no budget line
    flow = c.reporting.cash_flow(START, END)
    assert flow.personal_outflows == c.reporting.cash_flow(START, "2026-09-30").personal_outflows
    assert flow.investment_outflows >= D("20")
    assert c.categories.get_by_code("EXP.INVEST.TAX").family.value == "INVESTMENT"
    # Money added ignores the tax
    assert report(c)["net_money"] == base_money(c)


def base_money(c):
    return investment_period(c.db, c.accounts, c.assets, c.reporting, START, "2026-09-30")["net_money"]


def test_dividend_tax_must_be_less_than_the_dividend(inv):
    c, thndr, _, comi = inv
    with pytest.raises(ValidationError):
        c.investments.dividend("2026-10-01", thndr.id, comi.id, "200", tax="200")
    with pytest.raises(ValidationError):
        c.investments.dividend("2026-10-01", thndr.id, comi.id, "200", tax="-1")


def test_editing_a_taxed_dividend_keeps_the_tax(inv):
    c, thndr, _, comi = inv
    txn = c.investments.dividend("2026-10-01", thndr.id, comi.id, "200", tax="20")
    values = c.investments.values_of(txn.id)
    assert values["amount"] == D("200") and values["tax"] == D("20")
    c.investments.update(txn.id, account_id=thndr.id, asset_id=comi.id, amount="300", date="2026-10-01")
    r = report(c)
    assert (r["dividends"], r["tax"]) == (D("300"), D("20"))


def test_broker_fee_lowers_net_gain_and_is_not_spending(inv):
    c, thndr, _, comi = inv
    before_cash, base = cash(c, thndr), report(c)
    flow_before = c.reporting.cash_flow(START, END)
    c.investments.broker_fee("2026-10-05", thndr.id, "35")
    assert cash(c, thndr) == before_cash - 35
    r = report(c)
    assert r["fees"] == D("35") and r["result"] == base["result"] - 35
    assert r["net_money"] == base["net_money"]  # a cost, not money taken out
    flow = c.reporting.cash_flow(START, END)
    assert flow.personal_outflows == flow_before.personal_outflows
    assert flow.work_outflows == flow_before.work_outflows
    code = c.db.scalar("SELECT c.code FROM ledger_entries le JOIN categories c ON c.id=le.category_id "
                       "JOIN transactions t ON t.id=le.transaction_id WHERE t.date='2026-10-05'")
    assert code == "EXP.INVEST.FEES"
    assert c.categories.get_by_code(code).family.value == "INVESTMENT"
    with pytest.raises(ValidationError):
        c.investments.broker_fee("2026-10-05", thndr.id, "0")


def test_fee_and_interest_need_a_brokerage_account(inv, setup):
    c, *_ = inv
    accounts, _ = setup
    with pytest.raises(ValidationError):
        c.investments.broker_fee("2026-10-05", accounts["cib"].id, "5")
    with pytest.raises(ValidationError):
        c.investments.broker_interest("2026-10-05", accounts["cib"].id, "5")


def test_interest_on_broker_cash_counts_as_dividends_and_interest(inv):
    c, thndr, _, comi = inv
    before_cash, base = cash(c, thndr), report(c)
    c.investments.broker_interest("2026-10-06", thndr.id, "12.50")
    assert cash(c, thndr) == before_cash + D("12.50")
    r = report(c)
    assert r["dividends"] == base["dividends"] + D("12.50")
    assert r["result"] == base["result"] + D("12.50")
    assert r["net_money"] == base["net_money"]


def test_move_keeps_units_cost_and_net_gain(inv):
    c, thndr, second, comi = inv
    c.assets.set_price(comi.id, "2026-12-30", "60")
    c.investments.buy("2026-09-10", thndr.id, comi.id, "100", "70")  # average cost 60
    before = report(c)
    cost_before = position(c, thndr, comi).cost_basis
    cash_before = (cash(c, thndr), cash(c, second))
    txn = c.investments.move_units("2026-10-10", thndr.id, second.id, comi.id, "50")
    assert txn.type.value == "TRF" and len(txn.lines) == 2
    assert sum(line.amount_base for line in txn.lines) == 0
    assert (cash(c, thndr), cash(c, second)) == cash_before  # no cash moves
    src, dst = position(c, thndr, comi), position(c, second, comi)
    assert (src.quantity, dst.quantity) == (D("150"), D("50"))
    assert src.cost_basis + dst.cost_basis == cost_before
    assert dst.average_cost == src.average_cost == D("60")
    after = report(c)
    assert after["result"] == before["result"] and after["net_money"] == before["net_money"]
    assert after["realized"] == before["realized"]
    stock = {h["account"]: h["units"] for h in after["holdings"] if h.get("asset_id") == comi.id}
    assert stock == {thndr.label: D("150"), second.label: D("50")}
    assert sum(h["cost"] for h in after["holdings"]) == sum(h["cost"] for h in before["holdings"])
    # Everything can go; the source then holds nothing
    c.investments.move_units("2026-10-11", thndr.id, second.id, comi.id, "150")
    assert position(c, second, comi).quantity == D("200")
    assert not position(c, thndr, comi).is_open


def test_move_is_refused_when_it_cannot_be_right(inv, setup):
    c, thndr, second, comi = inv
    accounts, _ = setup
    with pytest.raises(ValidationError):
        c.investments.move_units("2026-10-10", thndr.id, second.id, comi.id, "101")  # holds 100
    with pytest.raises(ValidationError):
        c.investments.move_units("2026-10-10", thndr.id, thndr.id, comi.id, "1")
    with pytest.raises(ValidationError):
        c.investments.move_units("2026-10-10", thndr.id, accounts["cib"].id, comi.id, "1")  # not a broker
    c.currencies.register("USD")
    usd = c.account_flows.open_account("US Broker", "BROKERAGE", "2026-09-01", "0", currency="USD")
    with pytest.raises(ValidationError):
        c.investments.move_units("2026-10-10", thndr.id, usd.id, comi.id, "1")
    assert position(c, thndr, comi).quantity == D("100")


def test_entry_form_posts_each_event(inv):
    c, thndr, second, comi = inv
    client = TestClient(create_app(c), follow_redirects=False)
    page = client.get("/add/invest")   # the one form, which offers each of them
    offered = {name for r in add_invest.context(c, {})["rows"] for name in r["actions"] + r["rare"]}
    assert {"fee", "move"} <= offered and 'name="happened"' in page.text
    assert 'name="tax"' in page.text and second.label in page.text
    url = f"/accounts/{thndr.id}/investment-entry"
    key = f"asset:{comi.id}"

    net = client.post(url, data={"date": "2026-10-01", "instrument_key": key, "trade_action": "dividend",
                                 "total": "100"})
    assert net.status_code == 303 and report(c)["tax"] == 0
    taxed = client.post(url, data={"date": "2026-10-02", "instrument_key": key, "trade_action": "dividend",
                                   "total": "200", "tax_withheld": "20"})
    assert taxed.status_code == 303
    r = report(c)
    assert (r["dividends"], r["tax"]) == (D("300"), D("20"))

    fee = client.post(url, data={"date": "2026-10-03", "trade_action": "fee", "total": "15"})
    assert fee.status_code == 303 and report(c)["fees"] == D("15")
    interest = client.post(url, data={"date": "2026-10-04", "trade_action": "interest", "total": "8"})
    assert interest.status_code == 303 and report(c)["dividends"] == D("308")

    too_many = client.post(url, data={"date": "2026-10-05", "instrument_key": key, "trade_action": "move",
                                      "units": "500", "to_account_id": str(second.id)})
    assert too_many.status_code == 400
    no_target = client.post(url, data={"date": "2026-10-05", "instrument_key": key, "trade_action": "move",
                                       "units": "10"})
    assert no_target.status_code == 400
    moved = client.post(url, data={"date": "2026-10-05", "instrument_key": key, "trade_action": "move",
                                   "units": "40", "to_account_id": str(second.id)})
    assert moved.status_code == 303
    assert (position(c, thndr, comi).quantity, position(c, second, comi).quantity) == (D("60"), D("40"))
    assert client.get(f"/accounts/{second.id}").status_code == 200
    assert client.get(f"/investments/holding/{comi.id}?account={second.id}").status_code == 200
    assert client.get("/investments").status_code == 200
    assert client.get(f"/accounts/{thndr.id}").status_code == 200


def test_old_fifo_move_keeps_purchase_dates_and_basis_through_later_sale(inv):
    c, source, target, asset = inv
    for account in (source, target):
        c.accounts.set_cost_method(account.id, "fifo")
    c.investments.buy("2026-09-10", source.id, asset.id, 100, 70)
    c.investments.add_holding(target.id, asset.id, 10, 800, "2026-09-05")
    txn = c.investments.move_units("2026-09-15", source.id, target.id, asset.id, 110)
    assert sorted(line.amount for line in txn.lines) == [-5700, 5700]
    # Simulate the older average-cost writer which moved 110 x 60.
    with c.db.transaction():
        c.db.execute("UPDATE ledger_entries SET amount_e6=sign(quantity_e6)*6600000000, "
                     "amount_base_e6=sign(quantity_e6)*6600000000 WHERE transaction_id=?", (txn.id,))
    c.investments.sell("2026-09-16", target.id, asset.id, 105, 90)
    assert position(c, target, asset).realized == 105 * 90 - (100 * 50 + 5 * 80)
    assert position(c, source, asset).cost_basis == 6300
    assert position(c, target, asset).cost_basis == 5 * 80 + 10 * 70
    assert report(c)["realized"] == position(c, target, asset).realized
    c.assets.set_price(asset.id, "2026-09-30", 90)
    assert c.reevaluations.process_date("2026-09-30", "MONTH_END")
    assert c.db.scalar("SELECT e.return_base_e6 FROM reevaluation_entries e JOIN reevaluation_periods p "
                       "ON p.id=e.period_id WHERE p.reason='MONTH_END' AND p.date='2026-09-30' AND e.account_id=?",
                       (source.id,)) == (90*90 - 6300)*1_000_000


def test_internal_move_and_withholding_do_not_inflate_return_denominator(inv):
    c, source, target, asset = inv
    c.assets.set_price(asset.id, "2026-10-01", 60)
    c.investments.dividend("2026-10-01", source.id, asset.id, 100, tax=20)
    before = c.investments.portfolio("2026-10-01").display_return.percent
    assert before == (6000 - 5000 + 80) * D(100) / 5000
    c.investments.move_units("2026-10-02", source.id, target.id, asset.id, 40)
    after = c.investments.portfolio("2026-10-02")
    assert after.display_return.percent == before
    assert sum(h.owned_invested for h in after.positions if h.asset_id == asset.id) == 5000


def test_usd_move_keeps_original_fx_and_leaves_custody_alone(c):
    c.currencies.register("USD")
    a, b = [c.account_flows.open_account(n, "BROKERAGE", START, 0) for n in ("Sending", "Receiving")]
    c.accounts.set_cost_method(a.id, "fifo")
    src, dst = [c.accounts.add_pocket(account.id, "USD") for account in (a, b)]
    assert src.cost_method == "fifo"
    s = c.assets.create_investment("Foreign stock", "STOCK", "ZZZ", mic="XNAS", currency="USD")
    c.fx.save("USD", START, 50)
    c.investments.add_holding(src.id, s.id, 10, 1000, START)
    dad = c.counterparties.create("Dad")
    c.transactions.record_inflow("2026-09-02", src.id, 200, c.categories.get_by_code("EXP.WORK.SALARY").id, owner_id=dad)
    c.investments.buy("2026-09-02", src.id, s.id, 1, 200, owner_id=dad)
    c.fx.save("USD", "2026-09-03", 60)
    for units in (4, 6):
        txn = c.investments.move_units("2026-09-03", src.id, dst.id, s.id, units)
        assert [(line.amount, line.amount_base) for line in txn.lines] == [
            (-units * 100, -units * 5000), (units * 100, units * 5000)]
    assert position(c, src, s).owned_quantity == 0
    assert (position(c, src, s).quantity, position(c, src, s).cost_basis) == (1, 10000)
    assert (position(c, dst, s).quantity, position(c, dst, s).cost_basis) == (10, 50000)


def test_moving_part_of_a_holding_whose_cost_does_not_divide_evenly(inv):
    c, source, target, _ = inv
    asset = c.assets.create_investment("Third Share", "STOCK", "THRD")
    c.investments.buy_total("2026-09-05", source.id, asset.id, 3, 100)
    for day in ("2026-09-06", "2026-09-07", "2026-09-08"):  # 33.33 a share, and one piastre left over
        c.investments.move_units(day, source.id, target.id, asset.id, 1)
    assert position(c, target, asset).quantity == 3
    assert abs(position(c, target, asset).cost_basis - 100) < D("0.01")


def test_a_split_or_a_move_names_the_investment_never_a_payee(inv):
    c, source, target, asset = inv
    c.counterparties.create("Commercial International Bank Egypt")  # resembles the stock's own name
    before = c.db.scalar("SELECT COUNT(*) FROM counterparties")
    split = c.investments.bonus_or_split("2026-09-10", source.id, asset.id, 200)
    c.investments.move_units("2026-09-11", source.id, target.id, asset.id, 50)
    assert c.db.scalar("SELECT COUNT(*) FROM counterparties") == before
    assert c.transactions.get(split.id).counterparty == asset.name

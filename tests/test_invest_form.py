"""The buy and sell form (Mohamed, 2026-12-31): a sale starts from the units with whose they are in sight, and every case is there:
a new price, all value lost, a dividend paid to a bank or taken as units, more units from before, and a change of owner."""
from __future__ import annotations

from decimal import Decimal as D


from lightning.accounts.domain import AccountType
from lightning.reporting.valuation import Valuation
from lightning.ui.phone.screens import add_invest
from lightning.workflows import investment_value
from tests.test_update_value import DAY, _row, _save, held, phone  # noqa: F401,F811


def _units(c, asset, owner=None):
    return c.investments.holding_for_owner(c.broker, asset, DAY, owner)


def _cash(c, account=None):
    return c.reporting.account_balance(account or c.broker, DAY)


def _said(web, key, happened, **typed):
    return web.get("/add/invest/preview", params={"holding": key, "happened": happened, "date": DAY} | typed).json()


def test_one_row_says_what_you_hold_and_what_someone_else_holds(phone, held):  # noqa: F811
    row = next(r for r in add_invest.context(held, {})["rows"] if r["short"] == "COMI")
    assert [(p["name"], p["units"]) for p in row["people"]] == [("", D(120)), ("Nadia", D(200))] and row["value"] == D(320 * 110)
    page = phone.get("/add/invest").text
    assert "You 120 · Nadia 200" in page and page.count("<b>35,200") == 1


def test_units_first_the_money_comes_from_the_price_and_can_be_corrected(phone, held):  # noqa: F811
    c, key = held, _row(held, "COMI", "Nadia")["key"]
    told = _said(phone, key, "sell", counted="1", amount="50", fees="10")
    assert (told["total"], told["left"], told["fills"]["half"]["units"], told["fills"]["all"]) == ("5,490", "150 left", "100", {"units": "200", "money": "21,990"})
    assert told["gain"] == "+990 gained" and told["tone"] == "good"                     # 50 of hers cost 90 each
    before = _cash(c)
    # What the page showed is worked out again on saving, so a tap on Save before it arrives is safe.
    assert _save(phone, key, "sell", counted="1", amount="50", fees="10", total="1").status_code == 200
    assert _cash(c) - before == D(5490) and (_units(c, c.comi), _units(c, c.comi, c.nadia)) == (D(120), D(150))
    mine = _row(c, "COMI")["key"]
    assert _save(phone, mine, "sell", counted="1", amount="20", total="2,300", total_typed="1").status_code == 200
    assert _cash(c) - before == D(5490 + 2300) and _units(c, c.comi) == D(100)
    assert _said(phone, mine, "sell", counted="1", amount="500")["over"] is True
    assert _save(phone, mine, "sell", counted="1", amount="500").status_code == 400


def test_a_sale_with_no_price_asks_for_the_money(phone, held, monkeypatch):  # noqa: F811
    c = held
    asset = c.assets.create_investment("Private Co", "STOCK", "PRIV")
    c.investments.add_holding(c.broker, asset.id, "10", "500", "2026-05-06")
    monkeypatch.setattr(type(c.reporting), "value_of", lambda self, asset_id, quantity, as_of: Valuation(None, None, None, ""))
    key = f"asset:{asset.id}@{c.broker}"
    assert _said(phone, key, "sell", counted="1", amount="4")["total"] == ""
    monkeypatch.undo()
    monkeypatch.setattr(investment_value, "price_sale", lambda *a, **k: investment_value.Sale(D(10), D(6), None, None, None, None))
    assert "Enter the money you received." in _save(phone, key, "sell", counted="1", amount="4").text


def test_a_new_price_moves_no_money_and_records_no_entry(phone, held):  # noqa: F811
    c, row = held, _row(held, "COMI")
    count, before = c.db.scalar("SELECT COUNT(*) FROM transactions"), _cash(c)
    told = _said(phone, row["key"], "price", amount="100")
    assert (told["was"], told["change"], told["tone"]) == ("110.00", "−1,200", "bad")
    assert _save(phone, row["key"], "price", amount="100").status_code == 200
    assert _row(c, "COMI")["value"] == D(12000)
    assert (c.db.scalar("SELECT COUNT(*) FROM transactions"), _cash(c)) == (count, before)


def test_a_holding_that_lost_everything_is_a_loss_of_what_it_cost(phone, held):  # noqa: F811
    c, key, before = held, _row(held, "COMI")["key"], _cash(held)
    assert _said(phone, key, "lost", amount="120")["line"] == "−12,000 lost"
    assert _save(phone, key, "lost", amount="120").status_code == 200
    assert (_units(c, c.comi), _units(c, c.comi, c.nadia), _cash(c)) == (D(0), D(200), before)
    position = next(p for p in c.investments.portfolio(DAY).positions if p.asset_id == c.comi)
    assert position.owned_realized == D(-12000)
    txn = c.db.scalar("SELECT MAX(id) FROM transactions WHERE type='SEL'")
    assert c.investments.values_of(txn)["kind"] == "written_off"
    for page in (f"/transactions/{txn}", f"/investments/{txn}/edit", f"/accounts/{c.broker}", f"/accounts/{c.broker}?preset=all_time",
                 "/investments", f"/investments/holding/{c.comi}?account={c.broker}", "/transactions"):
        assert phone.get(page).status_code == 200, page
    c.transactions.void(txn)
    assert _units(c, c.comi) == D(120)


def test_a_dividend_goes_to_the_broker_a_bank_or_into_more_units(phone, held):  # noqa: F811
    c, key = held, _row(held, "COMI")["key"]
    bank = c.account_flows.open_account("Bank", AccountType.BANK.value, "2026-05-01", "0").id
    before = _cash(c)
    assert _save(phone, key, "dividend", amount="300", tax="15").status_code == 200
    assert _cash(c) - before == D(285)
    assert _save(phone, key, "dividend", amount="300", tax="15", cash_account_id=str(bank)).status_code == 200
    assert (_cash(c) - before, _cash(c, bank)) == (D(285), D(285))
    assert _save(phone, key, "dividend", amount="300", tax="15", cash_account_id="units", units="2").status_code == 200
    assert (_cash(c) - before, _units(c, c.comi)) == (D(285), D(122))
    assert "Enter how many units the dividend bought." in _save(phone, key, "dividend", amount="300", cash_account_id="units").text


def test_units_from_before_tracking_join_the_ones_already_there(phone, held):  # noqa: F811
    c = held
    before = _cash(c)
    for units, paid in (("30", "2000"), ("10", "700")):
        assert _save(phone, _row(c, "COMI", "Nadia")["key"], "own", units=units, amount=paid).status_code == 400   # hers alone offers no such thing
        assert _save(phone, _row(c, "Azimut Gold")["key"], "own", units=units, amount=paid).status_code == 200
    position = next(p for p in c.investments.portfolio(DAY).positions if p.asset_id == c.azg)
    assert (position.quantity, position.cost_basis, _cash(c)) == (D(340), D(8700), before)


def test_units_change_owner_from_the_same_form(phone, held):  # noqa: F811
    c = held
    assert _save(phone, _row(c, "COMI")["key"], "move", amount="20", to_owner="Baba").status_code == 200
    baba = c.counterparties.resolve("Baba")["id"]
    assert (_units(c, c.comi), _units(c, c.comi, baba)) == (D(100), D(20))
    assert _save(phone, _row(c, "COMI", "Baba")["key"], "move", amount="20", to_owner=add_invest.YOU).status_code == 200
    assert (_units(c, c.comi), _units(c, c.comi, baba)) == (D(120), D(0))


def test_what_only_someone_else_holds_can_be_bought_for_you(phone, held):  # noqa: F811
    c = held
    c.investments.hand_over(DAY, c.broker, c.comi, "120", c.nadia)
    row = next(r for r in add_invest.context(c, {})["rows"] if r["short"] == "COMI")
    you, nadia = row["people"]
    assert (you["name"], you["plain"], nadia["plain"]) == ("", "0", "320") and "sell" not in you["can"]
    assert _save(phone, you["key"], "buy", amount="550", units="5").status_code == 200
    assert (_units(c, c.comi), _units(c, c.comi, c.nadia)) == (D(5), D(320))


def test_opened_from_a_broker_it_lists_what_is_there_and_can_be_sold(phone, held):  # noqa: F811
    c = held
    other = c.account_flows.open_account("Other broker", "BROKERAGE", "2026-05-01", "5000").id
    asset = c.assets.create_investment("Elsewhere", "STOCK", "ELSE")
    c.investments.buy_total("2026-05-05", other, asset.id, "10", "100")
    names = {r["short"] for r in add_invest.context(c, {"at": str(c.broker), "happened": "sell"})["rows"]}
    assert names == {"Cloud Travel", "AZG", "COMI"}
    assert "Elsewhere" in {r["name"] for r in add_invest.context(c, {"happened": "sell"})["rows"]}
    assert f"at={c.broker}" in phone.get(f"/accounts/{c.broker}").text


def test_something_else_bought_at_a_broker_is_in_the_list(phone, held):  # noqa: F811
    c = held
    asset = c.assets.create_investment("Startup share", "OTHER", "START")
    c.investments.buy_total("2026-05-05", c.broker, asset.id, "1", "1000")
    row = _row(c, "Startup share")
    assert "sell" in row["actions"] and _save(phone, row["key"], "sell", counted="1", amount="1", total="1500", total_typed="1").status_code == 200


def test_the_form_is_arabic(phone, held):  # noqa: F811
    held.settings.set("locale", "ar")
    html = phone.get("/add/invest").text.split('data-add-sheet="invest"')[1].split("</section>")[0]
    for english in ("New price", "Split or", "Move broker", "Lost all", ">Half", "How much", " units", "Paid in another", "today "):
        assert english not in html, english
    told = _said(phone, _row(held, "COMI")["key"], "sell", counted="1", amount="20")
    assert not any(word in " ".join((told["gain"], told["each"], told["left"], told["line"])) for word in ("gained", "today", "left", "hold"))


def test_an_investment_added_by_hand_is_bought_in_the_same_form(phone, held):  # noqa: F811
    c = held
    asset = c.assets.create_investment("Neighbour's shop", "STOCK", "SHOP")
    found = phone.get("/add/invest/find", params={"q": "neighbour"}).json()["found"]
    assert [(f["name"], f["actions"]) for f in found] == [("Neighbour's shop", ["buy", "own"])]
    assert not [f for f in phone.get("/add/invest/find", params={"q": "price reference"}).json()["found"] if "reference" in f["name"]]
    page = phone.post("/investments/assets/new?then=buy", data={"name": "Cousin's shop", "class_code": "STOCK", "symbol": "COUS", "currency": "EGP"})
    made = next(a for a in c.assets.investments() if a.name == "Cousin's shop")
    assert page.url.path == "/add/invest" and f'value="asset:{made.id}@new"' in page.text
    assert _save(phone, found[0]["key"], "buy", amount="100", units="2", broker_id=str(c.broker)).status_code == 200
    assert _units(c, asset.id) == D(2)


def test_a_ticker_on_two_exchanges_stays_two_offers(c, monkeypatch):
    c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-01", "0")
    rows = [{"ticker": "ABCX", "name": "Alpha Corp", "class_code": "STOCK", "mic": "XCAI", "currency": "EGP"},
            {"ticker": "ABCX", "name": "Alpha Corp ADR", "class_code": "STOCK", "mic": "XNYS", "currency": "USD"}]
    monkeypatch.setattr(add_invest, "instruments", lambda: rows)
    assert [(f["key"], f["currency"]) for f in add_invest.find(c, "ABCX")["found"]] == [("catalog:ABCX@XCAI", "EGP"), ("catalog:ABCX@XNYS", "USD")]


def test_a_foreign_sale_is_counted_in_its_own_pocket(c):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    broker = c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-01", "0").id
    pocket = c.accounts.add_pocket(broker, "USD")
    c.fx.save("USD", DAY, "50")
    stock = c.assets.create_investment("Pocket stock", "STOCK", "PCKT", mic="XNAS", currency="USD")
    c.investments.add_holding(pocket.id, stock.id, 10, 100, DAY)
    c.assets.set_price(stock.id, DAY, "12")
    web, key = TestClient(create_app(c)), next(r for r in add_invest.context(c, {})["rows"] if r["short"] == "PCKT")["key"]
    told = _said(web, key, "sell", counted="1", amount="5", fees="2")
    assert told["total"] == "58" and told["left"] == "5 left" and _said(web, key, "sell", counted="1", amount="11")["over"] is True

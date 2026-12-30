"""What you hold for another person: a page of their own, and units already recorded handed over to them (owner, 2026-12-30:
a view of another person's holdings and what they own)."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from starlette.testclient import TestClient

from lightning.core.dates import fmt_date, today
from lightning.core.errors import ValidationError
from lightning.investments import owned
from lightning.ui.pc import mount_pc
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

OPEN = fmt_date(today() - timedelta(days=90))
FIRST = fmt_date(today() - timedelta(days=60))
SECOND = fmt_date(today() - timedelta(days=30))
NOW = fmt_date(today())


@pytest.fixture
def home(c):
    c.account_flows.open_account("Bank", "BANK", OPEN, "50000", institution="CIB")
    th = c.account_flows.open_account("Broker", "BROKERAGE", OPEN, "50000", institution="THNDR")
    bank = c.assets.create_investment("Commercial International Bank", "STOCK", "COMI", mic="XCAI")
    c.investments.buy_total(FIRST, th.id, bank.id, "100", "8000", None)
    c.investments.buy_total(SECOND, th.id, bank.id, "50", "5000", None)
    c.assets.set_price(bank.id, NOW, "120")
    c.th, c.bank, c.nadia = th, bank, c.counterparties.create("Nadia")
    return c


def client(c, phone=True):
    app = create_app(c)
    (mount_phone if phone else mount_pc)(app)

    @app.middleware("http")
    async def shape(request, call_next):
        request.state.phone = phone
        return await call_next(request)
    return TestClient(app, headers={"origin": "http://testserver"})


def theirs(c):
    return owned.held_for_others(c.reporting, c.investments, c.money_from_others, NOW)


def yours(c):
    return next(h for h in c.investments.portfolio(NOW).positions if h.asset_id == c.bank.id).owned_only()


def test_handing_over_moves_units_with_their_cost_and_no_cash(home):
    c = home
    cash, worth = c.reporting.account_balance(c.th.id, NOW), c.position.at(today()).net_worth
    c.investments.hand_over(NOW, c.th.id, c.bank.id, "60", c.nadia)
    person, = theirs(c)
    assert (person["owner"], person["value"], person["gain"]) == ("Nadia", D(7200), D(2000))  # 13,000 for 150: 5,200 for 60
    assert person["holdings"][0]["cost"].quantize(D("0.01")) == D(5200)
    assert (yours(c).quantity, yours(c).cost_basis) == (D(90), D(7800))
    assert c.reporting.account_balance(c.th.id, NOW) == cash
    assert c.position.at(today()).net_worth == worth - 7200
    whole = next(h for h in c.investments.portfolio(NOW).positions if h.asset_id == c.bank.id)
    assert (whole.cost_basis, whole.invested) == (D(13000), D(13000))  # the holding as a whole did not buy or sell
    c.investments.hand_over(NOW, c.th.id, c.bank.id, "60", None, c.nadia)  # and back
    assert not theirs(c) and yours(c).cost_basis == D(13000) and c.position.at(today()).net_worth == worth


def test_first_in_first_out_keeps_each_purchase(home):
    c = home
    c.accounts.db.execute("UPDATE accounts SET cost_method='fifo' WHERE id=?", (c.th.id,))
    c.investments.hand_over(NOW, c.th.id, c.bank.id, "120", c.nadia)
    assert theirs(c)[0]["holdings"][0]["cost"] == D(10000)  # 100 at 80, then 20 at 100
    assert yours(c).cost_basis == D(3000)


def test_dated_when_they_were_bought_the_gain_was_never_yours(home):
    c = home
    assert c.investments.held_since(c.th.id, c.bank.id, D(100)) == FIRST
    assert c.investments.held_since(c.th.id, c.bank.id, D(101)) == SECOND
    assert c.investments.held_since(c.th.id, c.bank.id, D(151)) is None
    c.investments.hand_over(FIRST, c.th.id, c.bank.id, "100", c.nadia)
    from lightning.investments.report import investment_period
    report = investment_period(c.db, c.accounts, c.assets, c.reporting, SECOND, NOW)
    assert report["result"] == D(1000)  # your 50: bought at 100, now 120
    assert theirs(c)[0]["gain"] == D(4000)


def test_no_more_than_is_held_and_nobody_twice(home):
    c = home
    for args in ((NOW, c.th.id, c.bank.id, "151", c.nadia), (NOW, c.th.id, c.bank.id, "10", None), (OPEN, c.th.id, c.bank.id, "10", c.nadia)):
        with pytest.raises(ValidationError):
            c.investments.hand_over(*args)
    assert not theirs(c)


def test_the_phone_shows_who_and_how_much(home):
    c = home
    c.investments.hand_over(FIRST, c.th.id, c.bank.id, "100", c.nadia)
    web = client(c)
    page = web.get("/investments").text
    assert "37,000 cash ready in Broker" in page
    assert f'href="/investments/for/{c.nadia}"' in page and "Held for others" in page
    person = web.get(f"/investments/for/{c.nadia}").text
    person = person.replace("\u2066", "").replace("\u2069", "")
    for words in ("12,000", "4,000 gained", "Not counted in what you own", "Buy for Nadia", "What Nadia holds", "paid 8,000", "Changed owner"):
        assert words in person, words
    assert f"/investments/for/{c.nadia}" in web.get("/money-from-others").text
    assert web.get("/investments/for/999", follow_redirects=False).status_code == 303


def test_add_opened_for_a_person_lists_theirs_first(home):
    c = home
    fawry = c.assets.create_investment("Fawry", "STOCK", "FWRY", mic="XCAI")
    c.investments.buy_total(SECOND, c.th.id, fawry.id, "100", "900", None)
    c.investments.hand_over(FIRST, c.th.id, c.bank.id, "100", c.nadia)
    from lightning.ui.phone.screens import add_invest
    held, other = add_invest.context(c, {"for_whom": "Nadia"})["rows"]
    assert (held["short"], held["plain"], held["owner"]) == ("COMI", "100", "Nadia")
    assert (other["short"], other["plain"], other["actions"]) == ("FWRY", "0", ["buy"])
    assert [r["short"] for r in add_invest.context(c, {"for_whom": "Nadia", "happened": "sell"})["rows"]] == ["COMI"]
    c.money_from_others.record(NOW, "Nadia", c.th.id, D(1000))
    web = client(c)
    saved = web.post("/add/invest", data={"holding": other["key"], "happened": "buy", "date": NOW, "amount": "500", "units": "50", "for_whom": "Nadia"}, follow_redirects=False)
    assert saved.status_code == 303, saved.text[-1500:]
    assert {h["units"] for h in theirs(c)[0]["holdings"]} == {D(100), D(50)}
    assert c.investments.holding_for_owner(c.th.id, fawry.id, NOW) == D(100)


@pytest.mark.parametrize("phone", (True, False))
def test_whose_is_it_hands_units_over(home, phone):
    c, web = home, client(home, phone)
    path = f"/investments/holding/{c.bank.id}/owner/{c.th.id}"
    assert path in web.get(f"/investments/holding/{c.bank.id}?account={c.th.id}").text
    assert "They belong to" in web.get(path).text
    assert "Only 150 units" in web.post(path, data={"units": "200", "to": "Nadia"}).text
    done = web.post(path, data={"units": "100", "to": "nadia"}, follow_redirects=False)
    assert done.headers["location"].startswith(f"/investments/for/{c.nadia}")
    assert c.investments.holding_for_owner(c.th.id, c.bank.id, FIRST, c.nadia) == D(100)  # theirs from the day they were bought
    assert "Nadia" in web.get(f"/investments/for/{c.nadia}").text
    web.post(path, data={"units": "100", "to": "You", "from": str(c.nadia)})
    assert yours(c).quantity == D(150)
    new = web.post(path, data={"units": "5", "to": "Karim Aziz"}, follow_redirects=False)
    assert new.status_code == 303 and theirs(c)[0]["owner"] == "Karim Aziz"


def test_cash_to_invest_is_never_under_more(home):
    c = home
    for name in ("Flat", "Car", "Land", "Boat"):
        c.account_flows.open_account(name, "OTHER_ASSET", OPEN, "900000")
    from lightning.ui.phone.screens import money
    also = money.build(c, today()).also
    assert also.more and "Broker" in [r.name for r in also.rows]


def test_the_pc_says_what_is_held_and_records_a_new_value(home):
    c, web = home, client(home, phone=False)
    fund = c.assets.create_investment("Cloud Travel", "FUND.CLOUD", "TRAVEL")
    c.investments.buy_total(SECOND, c.th.id, fund.id, "1000", "1000", None)
    asked = {"what": "sell", "account_id": c.th.id, "asset_id": c.bank.id, "date": NOW, "units": "40"}
    told = web.get("/investments/typed", params=asked).json()
    assert (told["line"], told["left"], told["all"], told["over"]) == ("You hold 150", "110 left", "150", False)
    assert web.get("/investments/typed", params=asked | {"units": "151"}).json()["over"]
    assert "Sell all" in web.get(f"/investments/new?kind=sell&account={c.th.id}&asset={c.bank.id}").text
    c.investments.hand_over(FIRST, c.th.id, c.bank.id, "100", c.nadia)
    row = web.get(f"/investments/new?kind=sell&owner={c.nadia}&account={c.th.id}&asset={c.bank.id}").text
    assert f'<option value="{c.nadia}" selected>' in row  # selling hers never means yours
    assert web.get("/investments/typed", params=asked | {"owner_id": c.nadia}).json()["line"] == "Nadia holds 100"
    assert "/investments/value?" in web.get(f"/investments/holding/{fund.id}?account={c.th.id}").text
    assert "Worth now" in web.get(f"/investments/value?account={c.th.id}&asset={fund.id}").text
    form = {"account_id": c.th.id, "asset_id": fund.id, "date": NOW, "amount": "1010.5", "submission": "a" * 32}
    for _ in range(2):  # a resent form records nothing more
        assert web.post("/investments/value", data=form, follow_redirects=False).status_code == 303
    assert c.investments.holding_for_owner(c.th.id, fund.id, NOW) == D("1010.5")
    assert web.post("/investments/value", data=form | {"amount": "x", "submission": "b" * 32}).status_code == 400

"""BT-12BE: a payment recorded from the bank's message, then the investment it bought, is one payment. The pair is
offered in To do, and answering it leaves the same net worth as the investment recorded alone."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.core.dates import fmt_date, today
from lightning.core.errors import ValidationError
from lightning.demo import build_demo
from lightning.transactions.duplicates import keep_both, possible_duplicates
from lightning.ui.web import create_app

SPENDING = "EXP.PERSONAL.SHOPPING"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-24")
    c = build(str(tmp_path / "home.db"), backup_on_start=False)
    build_demo(c)
    return c, {a.name: a.id for a in c.accounts.list()}


def _paid(c, bank, amount, who="BTC Gold"):
    return c.transactions.record_outflow(fmt_date(today()), bank, amount, c.categories.get_by_code(SPENDING).id, counterparty=who)


def _gold(c, ids, amount):
    bar = c.physical_items.create(ids["Gold at home"], "Bar 5 g", "Bar", "5", 24, c.assets.get_asset_by_code("REF:GLD-24K").id)
    return c.investments.buy_total(fmt_date(today()), ids["Gold at home"], bar, "1", amount, ids["CIB Payroll"], "", "0", True)


def _certificate(c, ids, amount):
    return c.deposits.purchase(ids["NBE CDs"], "Three-year", fmt_date(today()), None, "2029-12-24", amount, "18.75", "SIMPLE",
                               "MONTHLY", "MONTHLY", ids["CIB Payroll"], ids["CIB Payroll"], term_years="3")[1]


def _to_broker(c, ids, amount):
    return c.transactions.record_transfer(fmt_date(today()), ids["CIB Payroll"], ids["THNDR"], amount)


def _pairs(c):
    return possible_duplicates(c, today() - timedelta(days=10), today())


def _merge(c, keep, drop):
    return c.transactions.merge(keep, drop, c.transactions.merge_preview(keep, drop).fingerprint)


@pytest.mark.parametrize("invest", [_gold, _certificate, _to_broker])
def test_the_payment_first_then_the_investment_ends_as_the_investment_alone(home, invest):
    c, ids = home
    start = c.position.at(today()).net_worth
    alone = invest(c, ids, "20,000")
    right = c.position.at(today()).net_worth
    c.transactions.void(alone.id)
    assert c.position.at(today()).net_worth == start

    paid = _paid(c, ids["CIB Payroll"], "20,000")
    bought = invest(c, ids, "20,000")
    assert c.position.at(today()).net_worth == right - 20000  # counted twice until it is answered
    assert _pairs(c) == [(bought.id, paid.id)]
    kept = _merge(c, paid.id, bought.id)  # whichever is named first, the investment is the one kept
    assert kept.id == bought.id and c.transactions.get(paid.id).is_void
    assert c.position.at(today()).net_worth == right
    assert _pairs(c) == []


def test_cashing_in_a_certificate_whose_message_was_saved_first(home, monkeypatch):
    c, ids = home
    terms = c.deposits.list_certificates(ids["NBE CDs"])[0].terms
    monkeypatch.setenv("LIGHTNING_TODAY", "2027-10-05")
    before = c.position.at(today()).net_worth
    came = c.transactions.record_inflow("2027-10-05", ids["CIB Payroll"], str(terms.principal),
                                        c.categories.get_by_code("EXP.INVEST.INTEREST").id, counterparty="NBE")
    redeemed = c.deposits.redeem(terms.id, "2027-10-05", str(terms.principal), ids["CIB Payroll"])
    assert _pairs(c) == [(redeemed.id, came.id)]
    _merge(c, redeemed.id, came.id)
    assert c.position.at(today()).net_worth == before


def test_the_bank_line_moves_to_the_investment(home):
    c, ids = home
    batch, _ = c.bank_imports.stage(ids["CIB Payroll"], "s.csv", f"Date,Counterparty,Amount\n{fmt_date(today())},BTC GOLD,-20000\n".encode())
    row = c.bank_imports.preview(batch)[1][0]
    c.bank_imports.confirm(batch, {row["_import_row_id"]: {"match": "new", "category_id": str(c.categories.get_by_code(SPENDING).id),
                                                           "counterparty": "BTC GOLD"}})
    paid = c.db.scalar("SELECT transaction_id FROM bank_import_rows WHERE id=?", (row["_import_row_id"],))
    bought = _gold(c, ids, "20,000")
    assert _pairs(c) == [(bought.id, paid)]
    _merge(c, bought.id, paid)
    assert c.db.scalar("SELECT transaction_id FROM bank_import_rows WHERE id=?", (row["_import_row_id"],)) == bought.id


def test_two_real_payments_of_one_amount_stay_two(home):
    c, ids = home
    paid, bought = _paid(c, ids["CIB Payroll"], "10,000"), _gold(c, ids, "10,000")
    before = c.position.at(today()).net_worth
    keep_both(c, bought.id, paid.id, today())
    assert _pairs(c) == [] and c.position.at(today()).net_worth == before


def test_only_the_same_amount_from_the_same_account_is_offered(home):
    c, ids = home
    _paid(c, ids["CIB Payroll"], "10,001")
    _paid(c, ids["Cash wallet"], "10,000")
    c.transactions.record_transfer(fmt_date(today()), ids["CIB Payroll"], ids["Cash wallet"], "10,001")  # not to a broker
    _gold(c, ids, "10,000")
    assert _pairs(c) == []


def test_a_payment_a_bill_or_goal_uses_is_not_taken_over(home):
    c, ids = home
    paid = _paid(c, ids["CIB Payroll"], "10,000")
    bill = c.planning.create(kind="BILL", name="Gold club", amount="10,000", frequency="ONCE", start_date=fmt_date(today()),
                             account_id=ids["CIB Payroll"], category_id=c.categories.get_by_code(SPENDING).id)
    c.db.execute("INSERT INTO planned_payments(planned_item_id,due_date,status,transaction_id,created_at) VALUES(?,?,'PAID',?,'now')",
                 (getattr(bill, "id", bill), fmt_date(today()), paid.id))
    bought = _gold(c, ids, "10,000")
    assert _pairs(c) == []
    with pytest.raises(ValidationError, match="Unlink them first"):
        c.transactions.merge_preview(bought.id, paid.id)


# -- The question on Save ------------------------------------------------------------------------------------------
def _app(c):
    return TestClient(create_app(c))


def _asked(app, **values):
    return app.get("/transactions/same-payment", params=values).json()


def _add_gold(app, ids, amount, answer=None):
    form = {"kind": "Bar", "name": "5g bar", "weight": "5", "karat": "24", "pieces": "1", "total": amount, "workmanship": "0",
            "date": fmt_date(today()), "paid_from": str(ids["CIB Payroll"]), "notes": ""}
    return app.post("/investments/gold/new", data=form | ({"same_payment": answer} if answer else {}), follow_redirects=False)


def _balance(c, account_id):
    return c.reporting.account_balance(account_id, today())


def test_save_asks_about_the_payment_of_the_same_amount_from_the_same_account(home):
    c, ids = home
    cib, app = ids["CIB Payroll"], _app(c)
    ask = {"way": "buy", "account": cib, "amount": "20,000", "date": fmt_date(today())}
    assert _asked(app, **ask) == {}
    paid = _paid(c, cib, "20,000")
    found = _asked(app, **ask)
    assert found["id"] == paid.id and found["name"] == "BTC Gold" and found["account"] == "CIB Payroll"
    assert found["amount"].startswith("20,000") and found["day"]
    for other in ({"amount": "20,001"}, {"account": ids["Cash wallet"]}, {"way": "sell"}, {"way": "holding"}, {"owner": "Mona"},
                  {"date": fmt_date(today() - timedelta(days=4))}, {"amount": ""}, {"account": "owned"}, {"date": "soon"}):
        assert _asked(app, **ask | other) == {}, other
    assert _asked(app, **ask | {"date": fmt_date(today() - timedelta(days=3))})["id"] == paid.id


def test_yes_records_the_gold_in_place_of_the_payment_even_when_the_account_no_longer_has_the_cash(home):
    c, ids = home
    cib, app = ids["CIB Payroll"], _app(c)
    everything = _balance(c, cib)
    amount = str(everything - 100)
    paid = _paid(c, cib, amount)
    assert _balance(c, cib) == 100
    assert _add_gold(app, ids, amount).status_code == 400          # counted twice, it would not even be affordable
    assert _add_gold(app, ids, amount, f"same:{paid.id}").status_code == 303
    assert _balance(c, cib) == 100 and c.transactions.get(paid.id).is_void
    assert _pairs(c) == []


def test_no_keeps_both_and_to_do_does_not_ask_again(home):
    c, ids = home
    cib, app = ids["CIB Payroll"], _app(c)
    before = _balance(c, cib)
    paid = _paid(c, cib, "20,000")
    assert _add_gold(app, ids, "20,000", f"other:{paid.id}").status_code == 303
    assert _balance(c, cib) == before - 40000 and not c.transactions.get(paid.id).is_void
    assert _pairs(c) == []


def test_a_refused_save_leaves_the_payment_as_it_was(home):
    c, ids = home
    paid = _paid(c, ids["CIB Payroll"], "20,000")
    assert _add_gold(_app(c), ids, "19,000", f"same:{paid.id}").status_code == 400   # not the same money after all
    assert not c.transactions.get(paid.id).is_void
    assert _add_gold(_app(c), ids, "abc", f"same:{paid.id}").status_code == 400
    assert not c.transactions.get(paid.id).is_void


def test_certificate_forms_answer_too(home):
    c, ids = home
    cib, app = ids["CIB Payroll"], _app(c)
    paid = _paid(c, cib, "20,000", "NBE")
    before = _balance(c, cib)
    form = {"name": "Three-year", "start_date": fmt_date(today()), "maturity_date": "2029-12-24", "principal": "20,000",
            "annual_rate": "18.75", "interest_method": "SIMPLE", "payout_frequency": "MONTHLY", "compounding_frequency": "MONTHLY",
            "destination_account_id": str(cib), "funding_account_id": str(cib), "same_payment": f"same:{paid.id}"}
    assert app.post(f"/deposits/{ids['NBE CDs']}/purchase", data=form, follow_redirects=False).status_code == 303
    assert _balance(c, cib) == before and c.transactions.get(paid.id).is_void


def test_every_form_that_can_repeat_a_payment_asks(home):
    c, ids = home
    app = _app(c)
    gold = c.physical_items.create(ids["Gold at home"], "Bar 5 g", "Bar", "5", 24, c.assets.get_asset_by_code("REF:GLD-24K").id)
    assert gold
    for path in ("/investments/gold/new", f"/accounts/{ids['Gold at home']}", f"/deposits/{ids['NBE CDs']}?add=1",
                 "/investments/new?kind=buy", "/investments/new?kind=sell"):
        assert "data-same-payment=" in app.get(path).text, path
    assert "data-same-payment=" not in app.get("/investments/new?kind=dividend").text

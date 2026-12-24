"""The balance a person typed stays true when bank SMS older than it are saved (owner, 2026-12-22): the payment keeps its
own day and the starting balance moves back to before it."""
from datetime import datetime
from decimal import Decimal

import pytest

from lightning.bootstrap import build
from lightning.ui import sms_queue
from tests.payees import own_payee


def _message(shop, amount, day):
    return ("NBE", f"تم خصم {amount} EGP من بطاقة الخصم المباشر رقم 2093 عند {shop}                  Dow يوم {day:02}/10/26 "
                   "الساعه 11:13 المتاح 3512.40", datetime(2026, 10, 22, 12))


@pytest.fixture
def new(tmp_path):
    c = build(tmp_path / "new.db")
    account = c.account_flows.open_account("CIB Current", "BANK", "1900-01-01", "15000", opening_balance_date="2026-10-22")
    c.settings.set("sms_save_mode", "review")
    c.sms_imports.assign("2093", account.id)
    yield c, account.id
    c.db.close()


def _file(c, *messages):
    c.sms_imports.read(list(messages))
    for item in sms_queue.items(c):
        chosen = sms_queue.sheet(c, [item], item)["chips"][0]["id"]
        done = c.bank_imports.confirm(item["batch"]["batch_id"], {
            item["row"]["_import_row_id"]: sms_queue.decision(c, item, {"category": str(chosen)})})
        assert not done["errors"]


def _balance(c, account_id, on="2026-12-31"):
    return c.reporting.account_value(account_id, on)


def _shop(c, name):
    return c.db.scalar("SELECT id FROM transactions WHERE lower(counterparty)=lower(?) AND status='POSTED'", (name,))


def _start(c, account_id):
    opening = c.transactions.get(c.transactions.opening_txn_id(account_id))
    return opening.date, c.transactions.opening_balance(account_id)


def test_older_messages_move_the_start_and_leave_the_typed_balance(new):
    c, account = new
    _file(c, _message("TALABAT", "420.00", 5))
    assert _balance(c, account) == 15000 and _start(c, account) == ("2026-10-05", Decimal("15420"))
    # A second one, dated after the moved start but still before the day the balance was typed, and one the same day.
    _file(c, _message("KIOSK NOUR", "35.00", 12), _message("CILANTRO", "85.00", 5), _message("IKEA", "300.00", 2))
    assert _balance(c, account) == 15000 and _start(c, account) == ("2026-10-02", Decimal("15840"))
    assert _balance(c, account, "2026-10-05") == 15035
    # On or after the day it was typed, a payment is spent from it as always.
    _file(c, _message("ZOOBA", "100.00", 22))
    assert _balance(c, account) == 14900


def test_editing_deleting_and_restoring_an_older_one_keeps_it_too(new):
    c, account = new
    _file(c, _message("TALABAT", "420.00", 5), _message("IKEA", "300.00", 2))
    talabat = c.transactions.get(_shop(c, "TALABAT"))
    category = next(ln.category_id for ln in talabat.lines if ln.category_id)
    c.transactions.update_money(talabat.id, talabat.date, account, "500", category, counterparty="TALABAT")
    assert _balance(c, account) == 15000 and _start(c, account)[1] == 15800
    c.transactions.void(talabat.id)
    assert _balance(c, account) == 15000 and _start(c, account)[1] == 15300
    c.transactions.restore(talabat.id)
    assert _balance(c, account) == 15000 and _start(c, account)[1] == 15800
    c.transactions.delete_many([talabat.id, _shop(c, "IKEA")])
    assert _balance(c, account) == 15000 and _start(c, account) == ("2026-10-22", Decimal("15000"))


def test_older_salary_larger_than_the_balance_never_starts_below_zero_and_nothing_at_the_start_is_remembered(new):
    c, account = new
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    _file(c, _message("IKEA", "300.00", 2))
    paid = c.transactions.record_inflow("2026-10-03", account, "15300", salary)
    assert _balance(c, account) == 15000 and _start(c, account)[1] == 0
    c.transactions.set_opening_balance(account, Decimal("0"), _start(c, account)[0])   # the account saved again as it is
    _file(c, _message("TALABAT", "420.00", 5))
    assert _balance(c, account) == 15000 and _start(c, account)[1] == 420
    c.transactions.update_money(paid.id, "2026-10-03", account, "30000", salary)
    assert _balance(c, account) == 15000
    assert all(_balance(c, account, f"2026-10-{day:02}") >= 0 for day in range(3, 32))


def test_what_was_typed_before_is_kept_as_it_was_and_a_new_starting_balance_wins(new):
    c, account = new
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.transactions.record_refund("2026-10-10", account, "1000", food)         # history typed on purpose: the owner's rule 2E
    assert _balance(c, account) == 16000
    _file(c, _message("ZOOBA", "100.00", 23))                                 # a newer payment moves nothing
    assert _balance(c, account) == 15900 and _start(c, account) == ("2026-10-22", Decimal("15000"))
    c.transactions.void(_shop(c, "ZOOBA"))
    _file(c, _message("TALABAT", "420.00", 5))
    assert _balance(c, account) == 16000                                      # the SMS changes nothing it showed
    c.account_flows.update_account(account, "CIB main", "BANK", "1900-01-01", "15420", opening_balance_date=_start(c, account)[0])
    _file(c, _message("IKEA", "300.00", 2))
    assert _balance(c, account) == 16000                                      # renaming the account forgets nothing
    c.account_flows.update_account(account, "CIB main", "BANK", "1900-01-01", "9000", opening_balance_date="2026-10-20")
    assert _balance(c, account) == _balance(c, account, "2026-10-20") == 9000  # typed anew: this one is kept now


def test_an_account_with_no_starting_balance_is_what_its_messages_say(tmp_path):
    c = build(tmp_path / "none.db")
    account = c.account_flows.open_account("CIB Current", "BANK", "1900-01-01", "").id
    c.settings.set("sms_save_mode", "review")
    c.sms_imports.assign("2093", account)
    _file(c, _message("TALABAT", "420.00", 5))
    assert _balance(c, account) == -420
    c.db.close()


def test_a_payment_that_saved_itself_and_its_undo_keep_the_balance(new):
    c, account = new
    own_payee(c, "TALABAT", c.categories.get_by_code("EXP.PERSONAL.FOOD").id)
    c.settings.set("sms_save_mode", "classified")
    assert c.sms_imports.read([_message("TALABAT", "420.00", 5)])["saved"] == 1
    assert _balance(c, account) == 15000 and _start(c, account) == ("2026-10-05", Decimal("15420"))
    c.sms_imports.undo_saved(c.sms_imports.saved()[0]["ref"])
    assert _balance(c, account) == 15000 and _start(c, account) == ("2026-10-22", Decimal("15000"))


def test_the_apps_undo_puts_the_start_back(new, monkeypatch):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-31")
    c, account = new
    c.sms_imports.read([_message("TALABAT", "420.00", 5)])
    batch = sms_queue.items(c)[0]["batch"]["batch_id"]
    row = c.bank_imports.preview(batch)[1][0]
    app = create_app(c)

    @app.post("/test-file")
    async def file():
        food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
        item = sms_queue.items(c)[0]
        return c.bank_imports.confirm(batch, {row["_import_row_id"]: sms_queue.decision(c, item, {"category": str(food)})})

    @app.get("/test-undo-id")
    async def undo_id():
        return c.undo.available()["undo"]["id"]

    with TestClient(app) as client:
        assert not client.post("/test-file").json()["errors"]
        assert _start(c, account) == ("2026-10-05", Decimal("15420"))
        group = client.get("/test-undo-id").json()
        assert client.post("/history/undo", data={"group_id": group}, follow_redirects=False).status_code == 303
        assert _start(c, account) == ("2026-10-22", Decimal("15000")) and _balance(c, account) == 15000
        assert _shop(c, "TALABAT") is None

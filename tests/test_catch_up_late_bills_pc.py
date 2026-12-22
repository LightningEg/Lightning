"""IV-12AA5, IV-11AQ: with three or more late payments Cash planning offers one Catch up: every late bill on one page,
the paid ones ticked and saved in one press with one Undo. The ledger and Due before payday move by exactly the paid
ones (its "already late" part: a late payment is not in the figure itself)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal as D

from fastapi.testclient import TestClient

from lightning.planning.bill_state import late_payments
from lightning.ui.web import create_app

DAY = date(2026, 9, 30)


def _bank(c, account):
    return c.reporting.account_balance(account.id, DAY)


def test_ticked_late_bills_are_saved_together_and_move_by_the_paid_ones(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    accounts, cats = setup
    bank = accounts["cib"]
    bills = str(next(cat for code, cat in cats.items() if code.startswith("EXP")).id)
    c.planning.create(kind="INCOME", name="Salary", amount="20000", frequency="MONTHLY", start_date="2026-10-25",
                      account_id=str(bank.id))
    for name, amount, start in (("Electricity", "480", "2026-09-20"), ("Internet", "350", "2026-09-22"),
                                ("Water", "120", "2026-09-24")):
        c.planning.create(kind="BILL", name=name, amount=amount, frequency="MONTHLY", start_date=start,
                          account_id=str(bank.id), category_id=bills)
    with TestClient(create_app(c)) as client:
        _walk(c, client, bank)


def _walk(c, client, bank):
    plan = client.get("/plan").text
    needs = plan.split('<section class="needs"', 1)[1].split("</section>", 1)[0]
    assert "3 payments are late" in needs and 'href="/plan/catch-up"' in needs and "Mark paid" not in needs
    before_bank, before_due = _bank(c, bank), c.forecaster.forecast(DAY).payments_before_income_total
    late_before = c.planning.still_owed_in_base(late_payments(c.planning, DAY), DAY)

    page = client.get("/plan/catch-up").text
    assert "Did you pay these?" in page and "3 bills · 950 EGP" in page
    keys = {name: re.search(rf'value="(\d+:[\d-]+)" aria-label="Paid · {name}"', page).group(1)
            for name in ("Electricity", "Internet", "Water")}
    done = client.post("/plan/catch-up", data={"paid": [keys["Electricity"], keys["Water"]]})
    assert done.status_code == 200 and "2 bills marked paid." in done.text
    assert keys["Internet"] in done.text and keys["Water"] not in done.text        # what is left stays
    assert _bank(c, bank) == before_bank - D("600")
    # Due before payday's "already late" part moves by exactly the paid ones; payments not yet due stay as they were
    assert c.planning.still_owed_in_base(late_payments(c.planning, DAY), DAY) == late_before - D("600") == D("350")
    assert c.forecaster.forecast(DAY).payments_before_income_total == before_due
    again = client.post("/plan/catch-up", data={"paid": [keys["Water"]]})          # a second press changes nothing
    assert "Tick the bills you paid first." in again.text and _bank(c, bank) == before_bank - D("600")
    undo = re.search(r'action="/history/undo">.*?name="group_id" value="([^"]+)"', done.text, re.S)
    client.post("/history/undo", data={"group_id": undo.group(1)})
    assert _bank(c, bank) == before_bank                                           # one Undo takes back both


def test_a_payment_already_recorded_is_linked_and_never_recorded_twice(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    accounts, cats = setup
    bank, food = accounts["cib"], cats["EXP.PERSONAL.FOOD"]
    item = c.planning.create(kind="BILL", name="Internet", amount="350", frequency="MONTHLY", start_date="2026-09-22",
                             account_id=str(bank.id), category_id=str(food.id))
    c.transactions.record_outflow("2026-09-23", bank.id, "350", food.id)
    before = _bank(c, bank), c.db.scalar("SELECT COUNT(*) FROM transactions")
    client = TestClient(create_app(c))
    client.post("/plan/catch-up", data={"paid": [f"{getattr(item, 'id', item)}:2026-09-22"]})
    assert (_bank(c, bank), c.db.scalar("SELECT COUNT(*) FROM transactions")) == before
    assert not late_payments(c.planning, DAY)


def test_a_bill_that_needs_a_choice_has_no_tick_and_one_failure_saves_nothing(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    accounts, cats = setup
    bank, food = accounts["cib"], str(cats["EXP.PERSONAL.FOOD"].id)
    good = c.planning.create(kind="BILL", name="Water", amount="120", frequency="MONTHLY", start_date="2026-09-24",
                             account_id=str(bank.id), category_id=food)
    loose = c.planning.create(kind="BILL", name="Doorman", amount="200", frequency="MONTHLY", start_date="2026-09-25",
                              category_id=food)
    client = TestClient(create_app(c))
    page = client.get("/plan/catch-up").text
    assert 'aria-label="Paid · Water"' in page and 'aria-label="Paid · Doorman"' not in page
    assert 'aria-label="Open · Doorman"' in page
    before = _bank(c, bank)
    keys = [f"{getattr(good, 'id', good)}:2026-09-24", f"{getattr(loose, 'id', loose)}:2026-09-25"]
    answer = client.post("/plan/catch-up", data={"paid": keys})
    assert "Doorman: open it to choose how it was paid." in answer.text and _bank(c, bank) == before
    assert client.post("/plan/catch-up", data={"paid": ["999999:2026-09-24"]}).status_code == 200
    assert "not on the schedule" in client.post("/plan/catch-up", data={"paid": ["x"]}).text and _bank(c, bank) == before


def test_two_late_bills_keep_their_own_rows(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    accounts, _ = setup
    for name, start in (("Electricity", "2026-09-20"), ("Internet", "2026-09-22")):
        c.planning.create(kind="BILL", name=name, amount="100", frequency="MONTHLY", start_date=start,
                          account_id=str(accounts["cib"].id))
    plan = TestClient(create_app(c)).get("/plan").text
    needs = plan.split('<section class="needs"', 1)[1].split("</section>", 1)[0]
    assert "Electricity is late" in needs and "/plan/catch-up" not in needs


def test_the_catch_up_pages_are_arabic(c, setup, monkeypatch):
    from tests.test_arabic_no_english import _english
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    accounts, cats = setup
    bills = str(cats["EXP.PERSONAL.FOOD"].id)
    for name, start in (("Electricity", "2026-09-20"), ("Internet", "2026-09-22"), ("Water", "2026-09-24")):
        c.planning.create(kind="BILL", name=name, amount="100", frequency="MONTHLY", start_date=start,
                          account_id=str(accounts["cib"].id), category_id=bills)
    with TestClient(create_app(c)) as client:
        client.post("/settings/locale", data={"locale": "ar"})
        names = {"Electricity", "Internet", "Water", "CIB Current", "EGP"}
        main = client.get("/plan/catch-up").text.split("<main", 1)[1].split("</main>", 1)[0]
        assert not _english("<main" + main, names)
        assert "/plan/catch-up" in client.get("/plan").text


def test_the_phone_sends_it_to_its_own_catch_up(c, setup, monkeypatch):
    from lightning.ui.phone.router import mount_phone
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    app = create_app(c)
    mount_phone(app)

    async def phone_app(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    response = TestClient(phone_app).get("/plan/catch-up", follow_redirects=False)
    assert response.status_code in (302, 303) and response.headers["location"].startswith("/catch-up")

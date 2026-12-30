"""NF-12BF (owner, 2026-12-30): a new refund links itself only when the latest one to five purchases add up to it exactly and
nothing else does; everything else waits, already ticked when something fits."""
import shutil
from datetime import date
from decimal import Decimal

import pytest

from lightning.database import migrator
from lightning.database.connection import Database
from lightning.database.seed import seed
from tests.test_phone_capture import _phone

D = Decimal


@pytest.fixture
def shop(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id

    class Shop:
        def buys(self, *amounts, start=10, month="09"):
            return [c.transactions.record_outflow(f"2026-{month}-{day:02}", bank, amount, trip, counterparty="Uber").id
                    for day, amount in enumerate(amounts, start)]

        def refund(self, amount, day="2026-10-03"):
            return c.transactions.record_inflow(day, bank, amount, trip).id

        def look(self):
            return c.paybacks.match_new(date(2026, 10, 6))

        def linked(self, payment):
            return {row["expense_id"]: row["amount"] for row in c.paybacks.linked(payment)}
    Shop.bank, Shop.trip = bank, trip
    return Shop()


@pytest.mark.parametrize("amount,last", [("70", 1), ("100", 2), ("185", 3)])
def test_the_latest_purchases_that_add_up_are_linked_alone(c, shop, amount, last):
    ids = shop.buys("900", "85", "30", "70")
    paid = shop.refund(amount)
    assert shop.look() == [paid] and set(shop.linked(paid)) == set(ids[-last:])
    assert sum(shop.linked(paid).values()) == D(amount)
    assert shop.look() == []                                              # it looks once


@pytest.mark.parametrize("prices,amount,ticked", [
    (("320", "320", "50"), "320", 1),      # two rides at one price
    (("100", "60", "40"), "100", 2),       # the latest two, or the older one
    (("70", "500"), "70", 1),              # one exact purchase, but not the latest
    (("70", "500"), "69", 0),              # near is not a match
])
def test_anything_less_clear_waits_with_the_likeliest_ticked(c, shop, prices, amount, ticked):
    shop.buys(*prices)
    paid = shop.refund(amount)
    assert shop.look() == [] and shop.linked(paid) == {}
    assert len(c.paybacks.payment_preview(paid)["picked"]) == ticked
    assert [row["fits"] for row in c.paybacks.not_linked(date(2026, 10, 6))] == [ticked]
    assert c.paybacks.payment_preview(paid, [])["picked"] == []           # unticking them all stays so


def test_a_purchase_someone_owes_for_and_an_undone_link_are_left_to_the_person(c, shop):
    ids = shop.buys("70")
    c.reimbursements.create_claim(ids[0], "70")
    owed = shop.refund("70")
    assert shop.look() == [] and shop.linked(owed) == {}
    later = shop.buys("33", start=20)
    paid = shop.refund("33")
    assert shop.look() == [paid]
    assert c.undo.available()["undo"]["label"] == "Link money back to its expense"
    c.undo.replay()                                                       # Undo takes back the link, not the refund
    assert shop.linked(paid) == {} and c.transactions.get(paid) and shop.look() == []
    c.paybacks.set_links(paid, later)
    c.paybacks.set_links(paid, [])                                        # unlinked by hand: it stays unlinked
    assert shop.look() == [] and shop.linked(paid) == {}


def test_an_imported_history_is_only_suggested(c, shop):
    shop.buys("70", month="07")
    paid = shop.refund("70", "2026-07-20")
    assert shop.look() == [] and [row["fits"] for row in c.paybacks.not_linked(date(2026, 10, 6))] == [1]
    assert shop.linked(paid) == {}


@pytest.mark.parametrize("phone", [False, True])
def test_saving_a_refund_says_what_it_linked_and_undo_leaves_it_waiting(c, shop, phone):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    shop.buys("90", "70")
    client = _phone(c) if phone else TestClient(create_app(c))
    page = client.post(f"/accounts/{shop.bank}/transaction/new", data={"kind": "in", "date": "2026-10-05", "amount": "70",
                       "category_id": shop.trip, "submission_id": "refund-one", "return_to": "/reimbursements"})
    assert page.status_code == 200 and "Linked to Uber, 11 Sep" in page.text and "Linked for you" in page.text
    paid = c.paybacks.linked_for_you()[0]["payment_id"]
    page = client.post(f"/paybacks/{paid}/undo")
    assert "1 purchase fits exactly" in page.text and "Linked for you" not in page.text and shop.linked(paid) == {}
    c.settings.set("locale", "ar")
    assert "عملية شراء واحدة مظبوطة" in client.get("/reimbursements").text
    shop.buys("33.1", "44.2", start=20)
    shop.refund("77.3")
    assert shop.look() and "مشتريات" in client.get("/reimbursements").text and "purchases" not in client.get("/reimbursements").text.split("<main", 1)[1]


def test_money_back_from_before_the_upgrade_is_never_linked_by_itself(monkeypatch, tmp_path):
    old, bundled = tmp_path / "migrations_103", migrator.MIGRATIONS_DIR
    old.mkdir()
    for path in bundled.glob("*.sql"):
        if int(path.name[:4]) <= 103:
            shutil.copy(path, old / path.name)
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", old)
    db = Database(tmp_path / "old.db")
    try:
        migrator.migrate(db)
        seed(db)
        with db.transaction():
            for ref, kind in (("IN-1", "IN"), ("OUT-1", "OUT")):
                db.execute("INSERT INTO transactions(ref,type,date,status,created_at,updated_at) VALUES(?,?,'2026-10-01','POSTED','x','x')", (ref, kind))
        monkeypatch.setattr(migrator, "MIGRATIONS_DIR", bundled)
        assert migrator.migrate(db) == ["0104_refunds_find_their_purchases (APPLIED)"]
        assert [tuple(row) for row in db.all("SELECT t.ref,m.linked FROM refund_matches m JOIN transactions t ON t.id=m.payment_id")] == [("IN-1", 0)]
    finally:
        db.close()

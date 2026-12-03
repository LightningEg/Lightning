"""NF-12AR1 (owner, 2026-12-03): It was a one-off. A 25,000 fridge in Shopping is offered on Budget; two taps keep it
outside this month's plan and the averages (or pay it from a reserve), Budget's figures move by exactly that amount,
Spending still counts it, a refund of it stays outside too, the switch travels between devices and an older profile
upgrades to migration 0096 with its rows kept."""
from __future__ import annotations

import re
import shutil
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.database import migrator
from lightning.database.connection import Database
from lightning.database.seed import seed
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

TODAY, MONTH = date(2026, 10, 12), "2026-10"


def _client(c, phone=False):
    app = create_app(c)
    if not phone:
        return TestClient(app, follow_redirects=False)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone, follow_redirects=False)


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", str(TODAY))
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


def _fridge(c, amount=25000):
    shopping = c.categories.get_by_code("EXP.PERSONAL.SHOPPING") if hasattr(c.categories, "get_by_code") else None
    cid = shopping.id if shopping else c.db.scalar("SELECT id FROM categories WHERE name='Shopping'")
    txn = c.transactions.record_outflow(str(TODAY), 1, amount, cid, counterparty="B.TECH")
    return txn.id if hasattr(txn, "id") else txn


def _figures(c):
    e = c.forecaster.everyday(MONTH, TODAY)
    spent = sum(line["value"] for line in c.reporting.spending_lines(f"{MONTH}-01", f"{MONTH}-31"))
    return e.everyday_spent, e.left, spent


def test_keeping_a_fridge_outside_moves_budget_by_exactly_its_amount(mohab):
    fridge = _fridge(mohab)
    before = _figures(mohab)
    assert [row["transaction_id"] for row in mohab.budgets.large_purchases(MONTH, TODAY)] == [fridge]
    assert mohab.budgets.set_outside_plan(fridge, True) is True
    after = _figures(mohab)
    assert after[0] == before[0] - 25000 and after[1] == before[1] + 25000
    assert after[2] == before[2]  # Spending still counts it
    assert mohab.budgets.is_left_out(fridge)  # and the averages skip it
    assert mohab.budgets.large_purchases(MONTH, TODAY) == []  # no longer offered
    assert mohab.budgets.set_outside_plan(fridge, True) is False
    mohab.budgets.set_outside_plan(fridge, False)
    assert _figures(mohab) == before and not mohab.budgets.is_left_out(fridge)


def test_a_refund_of_a_purchase_kept_outside_stays_outside(mohab):
    fridge = _fridge(mohab)
    mohab.budgets.set_outside_plan(fridge, True)
    outside = _figures(mohab)
    mohab.refunds.record_refund(fridge, str(TODAY), Decimal("5000"))
    refunded = _figures(mohab)
    assert refunded[0] == outside[0] and refunded[1] == outside[1]  # the plan never counted it, nor its money back
    assert refunded[2] == outside[2] - 5000


def test_undo_brings_the_purchase_back_into_the_plan(mohab):
    fridge = _fridge(mohab)
    before = _figures(mohab)
    mohab.budgets.set_outside_plan(fridge, True)
    mohab.undo.replay()
    assert fridge not in mohab.budgets.outside_plan_ids() and _figures(mohab) == before


@pytest.mark.parametrize("phone", [False, True])
def test_two_taps_from_budget(mohab, phone):
    fridge = _fridge(mohab)
    client = _client(mohab, phone)
    page = client.get(f"/budget?month={MONTH}").text
    href = f"/budget/one-off?transaction_id={fridge}&amp;month={MONTH}"
    assert href in page and "It was a one-off" in page and "A 25,000 purchase in Shopping at B.TECH" in page
    sheet = client.get(href.replace("&amp;", "&")).text
    assert "Keep it outside this month’s plan" in sheet and "Use this reserve" not in sheet  # no reserve holds 25,000
    token = re.search(r'name="__session" value="([^"]*)"', sheet).group(1)
    done = client.post("/budget/outside-plan", data={"transaction_id": fridge, "month": MONTH, "outside": "1",
                                                     "__session": token})
    assert done.status_code == 303 and "Kept outside" in done.headers["location"].replace("%20", " ")
    assert fridge in mohab.budgets.outside_plan_ids()
    assert href not in client.get(f"/budget?month={MONTH}").text


def test_a_reserve_that_holds_enough_is_offered_first(mohab):
    purchase = _fridge(mohab, 5000)
    sheet = _client(mohab).get(f"/budget/one-off?transaction_id={purchase}&month={MONTH}").text
    assert "Pay it from Emergency Fund" in sheet and sheet.index("Use this reserve") < sheet.index("Keep it outside")
    assert "Pay it from Car insurance" not in sheet  # 4,500 cannot pay 5,000


@pytest.mark.parametrize("encrypted", [False, True])
def test_an_older_profile_upgrades_to_0096_and_keeps_its_rows(monkeypatch, tmp_path, encrypted):
    if encrypted:
        pytest.importorskip("sqlcipher3")
    old = tmp_path / "migrations_95"
    old.mkdir()
    for path in migrator.MIGRATIONS_DIR.glob("*.sql"):
        if int(path.name[:4]) <= 95:
            shutil.copy(path, old / path.name)
    bundled = migrator.MIGRATIONS_DIR
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", old)
    db = Database(tmp_path / "old.db", key=bytes(range(32)) if encrypted else None)
    try:
        migrator.migrate(db)
        seed(db)
        db.execute("INSERT INTO transactions(ref,type,date,status,description,created_at,updated_at) "
                   "VALUES('OUT-0001','OUT','2026-10-12','POSTED','Fridge','2026-10-12','2026-10-12')")
        before = [dict(r) for r in db.all("SELECT * FROM transactions")]
        monkeypatch.setattr(migrator, "MIGRATIONS_DIR", bundled)
        assert migrator.migrate(db)[0] == "0096_budget_outside_plan (APPLIED)"
        assert [dict(r) for r in db.all("SELECT * FROM transactions")] == before
        assert db.scalar("SELECT count(*) FROM budget_outside_plan") == 0
        txn = before[0]["id"]
        db.execute("INSERT INTO budget_outside_plan(transaction_id,created_at,updated_at) VALUES(?,?,?)",
                   (txn, "2026-12-03", "2026-12-03"))
        with pytest.raises(Exception):  # one row per transaction
            db.execute("INSERT INTO budget_outside_plan(transaction_id,created_at,updated_at) VALUES(?,?,?)",
                       (txn, "2026-12-03", "2026-12-03"))
        assert migrator.migrate(db) == []
        assert db.scalar("SELECT max(version) FROM schema_migrations") == migrator.BUNDLED_LATEST_VERSION
    finally:
        db.close()


# --------------------------------------------------------------------------- the journal: a replica's switch
from test_journal_finance import devices  # noqa: E402,F401
from test_journal_area_more import act, on_home  # noqa: E402
from test_journal_area_plans import account, category  # noqa: E402


def test_the_switch_travels_from_a_replica_to_the_home(devices):  # noqa: F811
    hd, pc = devices
    fridge = on_home(hd, lambda s: s.transactions.record_outflow(
        "2026-09-02", account(hd, "Bank").id, Decimal("900"), category(hd).id))
    pc.sync_with(hd.home)
    mine = pc.c.db.scalar("SELECT id FROM transactions WHERE ref=?", (fridge.ref,))
    act(hd, pc, lambda s: s.budgets.set_outside_plan(mine, True))
    assert mine in pc.c.budgets.outside_plan_ids() and fridge.id in hd.c.budgets.outside_plan_ids()
    act(hd, pc, lambda s: s.budgets.set_outside_plan(mine, False))
    assert not pc.c.budgets.outside_plan_ids() and not hd.c.budgets.outside_plan_ids()

"""Regression cases from the 2.4.2 financial accuracy review. Synthetic profiles only."""
from datetime import datetime
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ValidationError
from lightning.sms_imports import parse_sms
from lightning.ui.routes.sms import _enter_url
from lightning.ui.web import create_app
from tests.test_sms_imports import NBE_BUY, SAMPLES


@pytest.mark.parametrize("days,balances", [
    ("123", ("50000", "oops", "49970")),
    ("123", ("50000", "", "49970")),
    ("132", ("50000", "49970", "49980")),
    ("193", ("50000", "49970", "49980")),
])
def test_ambiguous_balance_file_never_stages(c, setup, days, balances):
    data = "Date,Balance\n" + "".join(f"2026-10-0{d},{b}\n" for d, b in zip(days, balances))
    with pytest.raises(ValidationError):
        c.bank_imports.stage(setup[0]["cib"].id, "sample.csv", data.encode(),
                             dict(amount_model="BALANCE", Date="Date", Balance="Balance"))
    assert not c.bank_imports.waiting_all()


def test_tag_scope_and_stale_preview(c, setup):
    bank, food = setup[0]["cib"], setup[1]["EXP.PERSONAL.FOOD"]
    tx = [c.transactions.record_outflow("2026-09-02", bank.id, "10", food.id, counterparty="Market", notes=n)
          for n in ("#trip", "#home")]
    client = TestClient(create_app(c))
    page = client.get(f"/accounts/{bank.id}?tag=trip")
    form = page.text.split('action="/transactions/find-replace"')[1].split("</form>")[0]
    data = dict(re.findall(r'type="hidden" name="(.*?)" value="(.*?)"', form))
    data.update(field="counterparty", find="Market", replace="Store")
    path = "/transactions/find-replace"
    plan = client.post(path + "/preview", data=data).json()
    assert plan["count"] == 1
    data["preview"] = plan["preview"]
    client.post(path, data=data | {"replace": "Wrong"})
    assert c.transactions.get(tx[0].id).counterparty == "Market"
    client.post(path, data=data)
    assert [c.transactions.get(t.id).counterparty for t in tx] == ["Store", "Market"]


def test_recovery_and_replace_reach_old_entries(c, setup):
    bank, food = setup[0]["cib"], setup[1]["EXP.PERSONAL.FOOD"]
    with c.db.transaction():
        deleted = c.transactions.record_outflow("2026-09-02", bank.id, "1", food.id)
        for _ in range(2001):
            c.transactions.record_outflow("2026-09-03", bank.id, "1", food.id, notes="older")
        c.transactions.void(deleted.id)
    client = TestClient(create_app(c))
    assert f"/{deleted.id}/restore" in client.get("/transactions/deleted").text
    plan = client.post("/transactions/find-replace/preview", data={"field": "notes", "find": "older"})
    assert plan.json()["count"] == 2001


def test_zero_bank_balance():
    assert parse_sms(NBE_BUY.replace("3512.40", "0.00")).balance == 0


def test_enter_one_identical_sms(c, setup):
    def read(hour):
        stamp = datetime(2026, 10, 5, hour)
        c.sms_imports.read([("NBE", SAMPLES["unreadable"][0], stamp, int(stamp.timestamp() * 1000))])

    read(10)
    read(11)
    first, second = c.sms_imports.unread()
    key = parse_qs(urlsplit(_enter_url(c, first)).query)["sms_fp"][0]
    assert key == first["id"]
    c.sms_imports.mark_seen(key)
    assert c.sms_imports.unread() == [second]
    read(12)
    assert len(c.sms_imports.unread()) == 2


@pytest.mark.parametrize("order", ["assign", "debit", "credit"])
def test_transfer_on_assignment_or_separate_reads(c, setup, order):
    nbe = c.account_flows.open_account("NBE Current", "BANK", "2026-09-01", "0", institution="NBE")
    sent = next(s for s in SAMPLES["samples"] if s["bank"] == "CIB" and s["kind"] == "transfer_out")
    arrived = ("تم إضافة تحويل لحظي لحسابكم رقم 6628 بمبلغ 2000.00 جم من MOHAB رقم مرجعي 4411 يوم 10-01 "
               "الساعة 11:06 للمزيد اتصل بـ 19623")
    messages = [("CIB", sent["text"], datetime(2026, 10, 1, 11, 6)),
                ("NBE", arrived, datetime(2026, 10, 1, 11, 7))]
    answers = {"4410": setup[0]["cib"].id, "6628": nbe.id}
    c.settings.set("sms_save_mode", "review")
    if order == "assign":
        c.sms_imports.read(messages)
        c.sms_imports.assign_many(answers)
    else:
        c.sms_imports.assign_many(answers)
        for message in (messages if order == "debit" else messages[::-1]):
            c.sms_imports.read([message])
    batch, = c.bank_imports.waiting_all()
    _, rows = c.bank_imports.preview(batch["batch_id"])
    assert rows[0]["_transfer_target"] == nbe.name
    assert len(c.sms_imports.unread()) == 1


def test_review_snapshot_is_isolated_and_invalidates(c, setup, monkeypatch):
    data = "Date,Amount,Counterparty\n" + "".join(f"2026-09-04,-{n},Shop {n}\n" for n in range(1, 101))
    key, _ = c.bank_imports.stage(setup[0]["cib"].id, "sample.csv", data.encode())
    calls = []
    original = c.bank_imports.review_rows

    def counted(batch):
        calls.append(batch)
        return original(batch)

    monkeypatch.setattr(c.bank_imports, "review_rows", counted)
    _, rows = c.bank_imports.review_page(key)
    rows[0]["Counterparty"] = "Changed"
    assert c.bank_imports.review_page(key)[1][0]["Counterparty"] == "Shop 1"
    assert calls == [key]
    c.counterparties.create("Shop 1")
    assert c.bank_imports.review_page(key)[1][0]["_counterparty_id"]
    assert calls == [key, key]


def test_export_batches_ids_and_keeps_order(c, setup, monkeypatch):
    bank, food = setup[0]["cib"], setup[1]["EXP.PERSONAL.FOOD"]
    ids = [c.transactions.record_outflow("2026-09-04", bank.id, str(n), food.id).id for n in range(1, 21)]
    calls = []
    original = c.transactions.get_many

    def read(keys):
        calls.append(keys)
        return original(keys)

    monkeypatch.setattr(c.transactions, "get_many", read)
    response = TestClient(create_app(c)).post("/exports/transactions", data={"txn_ids": ids[::-1]})
    assert response.status_code == 200
    assert calls == [ids]
    assert [int(line.split(",")[0]) for line in response.text.splitlines()[1:]] == ids


def test_deleted_pages_preserve_every_restore_action(c, setup):
    bank, food = setup[0]["cib"], setup[1]["EXP.PERSONAL.FOOD"]
    with c.db.transaction():
        ids = [c.transactions.record_outflow("2026-09-04", bank.id, "10", food.id).id for _ in range(101)]
        c.transactions.delete_many(ids)
    client = TestClient(create_app(c))
    prefix = "/transactions/deleted"
    first = client.get(prefix).text
    second = client.get(prefix + "?page=2").text
    assert prefix + "?page=2" in first and prefix + "?page=1" in second
    assert f"/{ids[0]}/restore" not in first and f"/{ids[0]}/restore" in second


def test_one_paste_only_suppresses_one_inbox_copy(c, setup):
    c.settings.set("sms_save_mode", "review")
    c.sms_imports.assign("2093", setup[0]["cib"].id)
    stamp = datetime(2026, 10, 6, 11, 14)
    c.sms_imports.read([("", NBE_BUY, stamp)])
    for received in (100, 100, 200, 300):
        c.sms_imports.read([("NBE", NBE_BUY, stamp, received)])
    assert sum(row["waiting"] for row in c.bank_imports.waiting_all()) == 3


def test_browser_loads_one_versioned_script_for_all_controls(c):
    from hashlib import sha256
    from lightning.ui.web import static_url

    client = TestClient(create_app(c))
    url = static_url("app.js")
    response = client.get(url)
    assert response.status_code == 200
    assert url.endswith(sha256(response.content).hexdigest()[:12])
    for name in ("bindMoneyFormat", "bindTargetSave", "bindReplacement", "initPopup", "initCommandBar"):
        assert response.text.count(f"function {name}(") == 1

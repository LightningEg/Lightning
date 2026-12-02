"""Dummy statement descriptors. Suggestion evidence is separate from a decision to post."""
import re
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from lightning.rules.import_suggestions import MERCHANTS
from lightning.ui.web import create_app


def stage(c, setup, names):
    account = setup[0]["cib"].id
    lines = ["Date,Amount,Counterparty,Reference"] + [
        f"2026-10-02,-{i+1}.25,{name},DUMMY{i}" for i, name in enumerate(names)]
    batch, _ = c.bank_imports.stage(account, "dummy.csv", "\n".join(lines).encode())
    return account, batch, c.bank_imports.preview(batch)[1]


@pytest.mark.parametrize("merchant,code,aliases", MERCHANTS)
def test_every_merchant_spelling_is_only_a_suggestion(c, setup, merchant, code, aliases):
    _, batch, rows = stage(c, setup, (merchant, *aliases))
    expected = c.categories.get_by_code("EXP.PERSONAL." + code).id
    assert all(r["_category_suggestion"]["id"] == expected and r["_category_suggestion"]["reason"] == "Known merchant"
               and not r["_ready"] and not r["_category_id"] for r in rows)
    assert c.bank_imports.summary(batch)["posted"] == 0 and not c.rules.list()


def test_keywords_and_false_friends(c, setup):
    names = ["Dummy Pharmacy", "صيدلية تجريبية", "OTP Uber 987654", "Transfer to Dummy Pharmacy",
             "تحويل إلى صيدلية", "WE", "Orange", "كريم", "Uberville", "Example Person", "pharmacyland"]
    _, _, rows = stage(c, setup, names)
    assert [r["_category_suggestion"]["reason"] for r in rows[:2]] == ["The word pharmacy", "The word صيدلية"]
    assert all("_category_suggestion" not in r for r in rows[2:])


def test_personal_evidence_before_dictionary(c, setup):
    a, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    c.transactions.record_outflow("2026-09-01", a["cib"].id, "44", food, counterparty="Uber BV")
    _, _, rows = stage(c, setup, ["UBER *TRIP"])
    assert rows[0]["_category_suggestion"]["id"] == food
    assert rows[0]["_category_suggestion"]["reason"] == "From your past filing"
    work = cats["EXP.WORK.SOFTWARE"].id
    c.rules.save({"counterparty_op": "is", "counterparty": "Uber", "category_id": str(work)})
    _, _, rows = stage(c, setup, ["UBER *TRIP"])
    assert rows[0]["_category_suggestion"]["id"] == work
    assert rows[0]["_category_suggestion"]["reason"] == "Matches your rule"


def test_conflicting_history_leaves_the_statement_name_unanswered(c, setup):
    accounts, cats = setup
    c.transactions.record_outflow("2026-09-01", accounts["cib"].id, "44", cats["EXP.PERSONAL.FOOD"].id,
                                  counterparty="Uber BV")
    transport = c.categories.get_by_code("EXP.PERSONAL.TRANSPORT").id
    c.transactions.record_outflow("2026-09-02", accounts["cib"].id, "44", transport,
                                  counterparty="Uber BV")
    _, _, rows = stage(c, setup, ["UBER *TRIP"])
    assert not rows[0].get("_category_suggestion") and not rows[0]["_ready"]


@pytest.mark.parametrize("phone", [False, True])
def test_group_choice_respects_row_exceptions_and_rule_saving_is_optional(c, setup, phone):
    from lightning.ui.phone.router import mount_phone

    app = create_app(c)
    if phone:
        c.settings.set("locale", "ar")
        mount_phone(app)

        @app.middleware("http")
        async def phone_frame(request, call_next):
            request.state.phone = True
            return await call_next(request)

    client = TestClient(app)
    account, batch, rows = stage(c, setup, ["Uber Trip", "Careem Ride", "Shell Station", "Vodafone Egypt", "Dummy Person"])
    url = f"/accounts/{account}/import/{batch}"
    ids = [r["_import_row_id"] for r in rows]
    summary = client.get(url).text
    details = client.get(url + "?rows=all").text
    assert ("الفئات المقترحة" if phone else "Suggested categories") in summary
    assert ("تاجر معروف" if phone else "Known merchant") in details
    transport, _utilities = re.findall(r'name="suggested_group" value="([a-f0-9]+)"', summary)
    individual = re.search(rf'name="suggestion_{ids[3]}".*?<option value="([a-f0-9]+)"', details, re.S)[1]
    rule_url = re.search(r'href="(/rules/new\?counterparty_op=is[^\"]+)"', details)[1].replace("&amp;", "&")
    rule = client.get(rule_url)
    assert rule.status_code == 200 and "Uber Trip" in rule.text and not c.rules.list()
    assert client.post(url + "/confirm", data={"view": "summary"}).status_code == 200
    assert c.bank_imports.summary(batch)["posted"] == 0
    assert client.post(url + "/confirm", data={"suggested_group": "0" * 64}).status_code == 409
    food = setup[1]["EXP.PERSONAL.FOOD"].id
    result = client.post(url + "/confirm", data={"suggested_group": transport, f"suggestion_{ids[1]}": "leave",
                                                f"category_{ids[2]}": str(food), f"suggestion_{ids[3]}": individual})
    assert result.status_code == 200 and "Some rows still need review" in result.text
    _, reviewed = c.bank_imports.preview(batch)
    assert [row["_status"] for row in reviewed] == ["POSTED", "REVIEW", "POSTED", "POSTED", "REVIEW"]
    entries = [c.transactions.get(row["_transaction_id"]) for row in reviewed if row["_status"] == "POSTED"]
    assert {entry.lines[0].category_id for entry in entries} == {
        food, c.categories.get_by_code("EXP.PERSONAL.TRANSPORT").id,
        c.categories.get_by_code("EXP.PERSONAL.UTILITIES").id}
    assert sum(row.amount for entry in entries for row in entry.lines if row.account_id == account) == Decimal("-8.75")
    assert not c.rules.list()

    past = c.transactions.record_outflow("2026-09-06", account, "20", food, counterparty="Uber Trip")
    rule_values = {key: values[0] for key, values in parse_qs(urlsplit(rule_url).query).items()}
    saved = client.post("/rules", data=rule_values, follow_redirects=False)
    assert saved.headers["location"].startswith("/rules/") and len(c.rules.list()) == 1
    assert c.transactions.get(past.id).lines[0].category_id == food
    past_page = client.get(saved.headers["location"])
    fingerprint = re.search(r'name="fingerprint" value="([^"]+)"', past_page.text)[1]
    apply_url = saved.headers["location"].split("?", 1)[0].replace("/past", "/apply")
    changed = client.post(apply_url, data={"fingerprint": fingerprint, "transaction_id": str(past.id)},
                          follow_redirects=False)
    assert c.transactions.get(past.id).lines[0].category_id == int(rule_values["category_id"])
    undo = parse_qs(urlsplit(changed.headers["location"]).query)["undo"][0]
    client.post("/rules/undo", data={"token": undo})
    assert c.transactions.get(past.id).lines[0].category_id == food


def test_large_first_statement_can_use_groups_across_pages(c, setup):
    names = ["Uber BV", "Talabat Egypt", "Carrefour Egypt", "Vodafone Egypt", "Dummy Pharmacy"]
    names += [f"Unknown Dummy Payee {i}" for i in range(15)]
    account, batch, rows = stage(c, setup, names * 16)
    assert len(rows) == 320 and all(not row["_ready"] for row in rows)
    assert c.bank_imports.summary(batch)["posted"] == 0
    client = TestClient(create_app(c))
    url = f"/accounts/{account}/import/{batch}"
    page = client.get(url + "?rows=all").text
    assert "Show more rows" in page
    selected = re.findall(r'name="suggested_group" value="([a-f0-9]+)"', page)
    assert len(selected) == 5
    assert client.post(url + "/confirm", data={"suggested_group": selected}).status_code == 200
    assert c.bank_imports.summary(batch)["posted"] == 80
    _, reviewed = c.bank_imports.preview(batch)
    assert sum(row["_status"] == "REVIEW" for row in reviewed) == 240


def test_folded_arabic_merchants_and_keywords_keep_transfer_and_otp_guards(c, setup):
    _, _, rows = stage(c, setup, ["فُودافـون", "صَيْدَلِيَّة المدينة", "حَوَالَة صَيْدَلِيَّة",
                                   "تحـويل صيدلية", "صيدلية CODE ١٢٣", "فودافونيات"])
    assert [row["_category_suggestion"]["id"] for row in rows[:2]] == [
        c.categories.get_by_code("EXP.PERSONAL." + code).id for code in ("UTILITIES", "HEALTH")]
    assert all(not row.get("_category_suggestion") for row in rows[2:])
    assert all(not row["_ready"] for row in rows)

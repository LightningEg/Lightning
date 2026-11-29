"""Dummy statement descriptors. Suggestion evidence is separate from a decision to post."""
import pytest

from lightning.rules.import_suggestions import MERCHANTS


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

"""NF-12AX: a new rule on the phone asks for the payee and the category; the rest waits under More options until it is used."""
from fastapi.testclient import TestClient

from lightning.ui.web import create_app


def _phone(c):
    app = create_app(c)

    async def phone(scope, receive, send):
        scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(phone)


def test_a_new_rule_asks_two_things_and_an_edited_one_shows_what_it_uses(c, setup):
    phone = _phone(c)
    food = setup[1]["EXP.PERSONAL.FOOD"].id
    page = phone.get("/rules/new").text
    head, more = page.split('id="rule-more"', 1)
    assert 'name="counterparty"' in head and 'name="category_id"' in head and 'name="amount_op"' not in head
    assert not more.lstrip().startswith("open") and all(f'name="{n}"' in more for n in (
        "name", "match", "counterparty_op", "amount_op", "amount", "amount_to", "notes", "account_id", "direction", "tag", "part_category_1"))
    plain = {"counterparty": "Vodafone", "counterparty_op": "contains", "category_id": food, "match": "all"}
    phone.post("/rules", data=plain)
    phone.post("/rules", data=plain | {"counterparty": "Talabat", "amount_op": "more", "amount": "500"})
    ids = [row["id"] for row in c.db.all("SELECT id FROM rules ORDER BY id")]
    forms = [phone.get(f"/rules/{i}/edit").text.split('id="rule-more"', 1)[1][:8].strip() for i in ids[-2:]]
    assert not forms[0].startswith("open") and forms[1].startswith("open")   # an amount in use is in view

"""NF-12AW: on the phone a goal is one row with its actions one tap away, and the payday plan is one list with one button."""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ValidationError
from lightning.ui.web import create_app


def _phone(c):
    app = create_app(c)

    async def phone(scope, receive, send):
        scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(phone)


@pytest.fixture
def goal(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-09-20")
    row = c.reserves.create("New laptop", "30000", due_date="2027-03-31")
    c.reserves.allocate(row["id"], "6000")
    return row["id"]


def test_a_goal_takes_more_money_changes_in_one_form_and_deletes(c, setup, goal):
    phone = _phone(c)
    page = phone.get("/plan/reserves").text
    assert page.count(f'id="reserve-{goal}"') == 1 and "Add money" in page and "I paid it" in page and "Change the goal" in page
    phone.post(f"/reserves/{goal}/allocate", data={"add": "1,500"})
    assert c.reserves.get(goal)["allocated"] == 7500
    assert "Enter an amount above zero." in phone.post(f"/reserves/{goal}/allocate", data={"add": "-5"}).text
    assert c.reserves.get(goal)["allocated"] == 7500
    phone.post(f"/reserves/{goal}/edit", data={"name": "Laptop", "target": "20000", "due_date": "2027-03-31",
                                             "recurrence": "NONE", "allocated": "5000", "planned_item_id": ""})
    changed = c.reserves.get(goal)
    assert (changed["name"], changed["target"], changed["allocated"]) == ("Laptop", 20000, 5000)
    spent = c.transactions.record_outflow("2026-09-19", setup[0]["cib"].id, "900", setup[1]["EXP.PERSONAL.FOOD"].id).id
    c.reserves.set_expense_link(goal, spent, "900")
    before = c.position.at().free_cash
    answer = phone.post(f"/reserves/{goal}/delete").text
    assert "Deleted Laptop" in answer and f'id="reserve-{goal}"' not in answer
    assert c.reserves.list_active() == c.reserves.list_completed() == []     # gone, and not among Payments made
    assert c.reserves.links_for_transaction(spent) == []                      # its payment can be linked to another goal
    assert c.position.at().free_cash == before + Decimal(4100)


def test_the_emergency_fund_cannot_be_deleted(c, setup):
    c.reserves.set_emergency_fund("100", "1000")
    fund = c.reserves.list_active()[0]
    with pytest.raises(ValidationError):
        c.reserves.remove(fund["id"])


def test_share_it_out_uses_the_typed_amounts_and_turns_funding_on_in_one_save(c, setup, goal):
    food = setup[1]["EXP.PERSONAL.FOOD"].id
    c.budgets.set_budget(food, "2026-09", "3000", schedule=c.schedules.view())
    phone = _phone(c)
    plan = c.funding.preview()
    assert not c.funding.enabled and "Turn it on" not in phone.get("/payday").text
    typed = {"fingerprint": plan["token"], f"category_{food}": "2000", f"reserve_{goal}": "500"}
    shown = phone.post("/payday/amounts", data=typed).text
    assert 'value="2000"' in shown and 'value="500"' in shown and c.db.scalar("SELECT count(*) FROM cash_funding") == 0
    own = c.funding.preview_with({str(food): "2000"}, {str(goal): "500"})["proposal"]
    assert (own["to_plan"], own["reserves"]) == (2000, 500)
    assert own["bills"] + own["to_plan"] + own["reserves"] + own["unassigned"] == own["available_before"]
    phone.post("/payday/apply", data=typed | {"turn_on": "1"})
    after = c.funding.preview()
    assert c.funding.enabled and c.reserves.get(goal)["allocated"] == 6500
    assert after["proposal"]["unassigned"] + after["proposal"]["to_plan"] + after["proposal"]["reserves"] == own["unassigned"]
    page = phone.get("/payday").text
    assert "Stop sharing out" in page


def test_an_amount_that_cannot_be_used_is_refused_and_says_why(c, setup, goal):
    phone = _phone(c)
    answer = phone.post("/payday/amounts", data={f"reserve_{goal}": "999999"})
    assert answer.status_code == 400 and "Reserve additions must fit the remaining goal." in answer.text

"""What the phone's plainer pages (IV-11AM) decide behind the drawing: gold already owned moves no cash, one row for
several accounts waiting on one rate, what claims still wait for, and a question for every data check."""
from datetime import date
from decimal import Decimal as D
import re

import pytest
from fastapi.testclient import TestClient

from lightning.core.dates import parse_date
from lightning.core.errors import LightningError
from lightning.database.currencies import CurrencyRegistry
from lightning.reimbursements import still_owed
from lightning.ui.phone.presenters.integrity import QUESTIONS
from lightning.ui.phone.presenters.needs_you import rows
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from lightning.workflows.review import ReviewInbox


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def framed(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(framed, follow_redirects=False)


@pytest.mark.parametrize("how,paid", [("owned", D(0)), ("buy", D("40000"))])
def test_gold_already_owned_leaves_the_account_alone(c, setup, how, paid):
    """The account field stays filled behind "I already own it"; only "I'm buying it now" may use it."""
    accounts, _ = setup
    before = c.reporting.account_balance(accounts["cib"].id)
    saved = _phone(c).post("/investments/gold/new", data={
        "kind": "Bar", "karat": "24", "name": "10g bar", "weight": "10", "pieces": "1", "total": "40000",
        "workmanship": "0", "date": "2026-09-05", "paid_how": how, "paid_from": str(accounts["cib"].id), "notes": ""})
    assert saved.status_code == 303, saved.text[:500]
    assert before - c.reporting.account_balance(accounts["cib"].id) == paid


def _missing(name: str, currency: str, identity: str) -> dict:
    return {"label": "Missing valuation", "detail": f"{name} — No {currency}/EGP rate within 7 days", "href": "/x",
            "priority": 1, "review_id": identity}


def test_accounts_waiting_for_one_rate_are_one_row_and_decided_together():
    found = rows([_missing("Dollar savings", "USD", "a"), _missing("Euro cash", "EUR", "b"),
                  _missing("Dollar brokerage", "USD", "c")])
    assert [(row["title"], row["names"], row["ids"]) for row in found] == [
        ("Add the dollar rate", ["Dollar savings", "Dollar brokerage"], ["a", "c"]),
        ("Add the {currency} rate", ["Euro cash"], ["b"])]


def test_a_decision_on_a_folded_row_saves_for_all_or_none(c, setup):
    accounts, _ = setup
    day = parse_date("2026-12-31")
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    for name in ("Dollar savings", "Dollar travel"):
        c.account_flows.open_account(name, "BANK", "2026-09-01", "100", currency="USD")
    inbox = ReviewInbox(c)
    waiting = [item for item in inbox.items(day) if item["label"] == "Missing valuation"]
    ids = [item["review_id"] for item in inbox.items(day) if item["label"] == "Missing valuation"]
    assert len(waiting) >= 2 and len(ids) == len(waiting)
    with pytest.raises(LightningError):
        inbox.decide_all([ids[0], "not-a-reminder"], "reviewed", day)
    left = [item for item in inbox.items(day) if item["label"] == "Missing valuation"]
    assert len(left) == len(ids)  # the good one was not saved on its own
    inbox.decide_all(ids, "reviewed", day)
    assert not [item for item in inbox.items(day) if item["label"] == "Missing valuation"]


def test_still_owed_adds_what_claims_wait_for(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    for amount, expected in (("100", "80"), ("50", "50")):
        expense = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, amount, food)
        c.reimbursements.create_claim(expense.id, expected)
    assert still_owed(c.reimbursements.list_claims()) == D(130)
    page = _phone(c).get("/reimbursements").text
    assert re.search(r"Still owed to you</h2><small>130</small>", page)


def test_every_data_check_is_asked_as_a_question(c, setup):
    names = {check.name for check in c.integrity.checks(date(2026, 9, 30))}
    assert names and names <= set(QUESTIONS), names - set(QUESTIONS)

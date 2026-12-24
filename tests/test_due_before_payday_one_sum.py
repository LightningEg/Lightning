"""IV-11AJ3 (owner, 2026-12-18): Due before payday is one sum everywhere, the gam'eya included.

A bill, a loan payment and a gam'eya instalment fall before payday. Phone Plan, Bills, Home's Pay a bill sheet, the
payday plan on both surfaces and the PC Cash planning card all show the same figure, the forecaster's
``due_before_payday``; the working's bills-only step is named Bills and loans, and the gam'eya is a row beside the
bills with its own link."""
from __future__ import annotations

import html as html_lib
import re
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.figures import label
from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

DAY = date(2026, 10, 6)


@pytest.fixture
def plan(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    bank = setup[0]["cib"]
    c.planning.create(kind="INCOME", name="ACME Egypt", amount="45000", frequency="MONTHLY", start_date="2026-10-25")
    c.planning.create(kind="BILL", name="Internet", amount="650", frequency="MONTHLY", start_date="2026-10-12")
    c.planning.create(kind="LOAN", name="Car loan", amount="2500", frequency="MONTHLY", start_date="2026-10-15",
                      payment_count="12", principal="30000")
    circle = c.account_flows.open_account("Family gam'eya", "GAMEYA", "2026-10-01", "0")
    c.gameya.save_terms(circle.id, organiser="Aunt Samia", members=10, installment="1000", first_date="2026-10-20",
                        my_turn=7, funding_account_id=bank.id, payout_account_id=bank.id)
    return c, circle


def _fig(html: str) -> str:
    return html_lib.unescape(" ".join(re.sub(r"<[^>]+>", " ", html).split()))


def test_the_sum_is_bills_and_loans_plus_the_gameya(plan):
    c, _ = plan
    f = c.forecaster.forecast(DAY)
    parts = dict(f.safe_to_spend_parts)
    assert -parts[label("bills_and_loans_before_payday")] == f.payments_before_income_total == Decimal("3150")
    assert -parts[GAMEYA_BEFORE_PAYDAY] == Decimal("1000")
    assert f.due_before_payday == Decimal("4150")
    assert label("payments_before_next_income") not in parts  # the working names its parts, not the sum


def test_every_page_shows_the_same_due_before_payday(plan):
    c, circle = plan
    app = create_app(c)
    pc = TestClient(create_app(c))
    mount_phone(app)
    phone = TestClient(app)
    want = "4,150"

    bills = _fig(phone.get("/money/bills").text)
    assert f"{label('payments_before_next_income')} {want}" in bills
    assert "Family gam'eya" in bills and "Gam'eya" in bills
    assert "Before payday 3 payments" in bills  # bill, loan and gam'eya; a group of only bills still says bills
    assert f'href="/gameya/{circle.id}?return_to=' in phone.get("/money/bills").text

    from test_phone_cash_planning import _phone
    plan_page = _fig(_phone(c).get("/plan").text)   # V2: Plan leads with it; its list is the next month's payments
    assert f"{label('payments_before_next_income')} {want}" in plan_page and "3 payments. They are covered." in plan_page
    assert "Family gam'eya" in plan_page

    assert f"{label('payments_before_next_income')} {want}" in _fig(pc.get("/payday").text)
    where = _fig(_phone(c).get("/payday").text.split('id="payday-bills"', 1)[1].split("</details>", 1)[0])  # NF-12AW: the Bills row
    assert f"Bills {want}" in where and "Internet" in where and "Gam'eya" in where

    cash = pc.get("/plan").text
    card = next(part for part in cash.split('class="kpi-card') if label("payments_before_next_income") in part)
    assert want in _fig(card) and "3 payments before payday" in _fig(card)
    assert _fig(card).count("Next: Internet") == 1
    assert label("bills_and_loans_before_payday") in _fig(cash)  # the working's step


def test_a_late_bill_is_in_the_sum_as_it_is_in_the_list(plan):
    """BT-12AZ (owner, 2026-12-22): Plan's list held late bills its total left out. Safe to spend never counted them twice."""
    c, circle = plan
    c.planning.create(kind="BILL", name="Rent", amount="12000", frequency="MONTHLY", start_date="2026-10-01")
    c.planning.create(kind="BILL", name="Electricity", amount="300", frequency="MONTHLY", start_date=DAY.isoformat())
    f = c.forecaster.forecast(DAY)
    assert f.payments_due_now_total == c.position.at(DAY).bills_due == Decimal("12300")
    assert f.due_before_payday == Decimal("16450") and f.still_to_come_before_payday == Decimal("4150")
    assert f.safe_to_spend == f.free_cash + sum(value for _, value in f.safe_to_spend_parts[1:])
    from test_phone_cash_planning import _phone
    app = create_app(c)
    pc = TestClient(create_app(c))
    mount_phone(app)
    phone = TestClient(app)
    page = _phone(c).get("/plan").text
    assert "16,450" in _fig(page) and "5 payments." in _fig(page) and "12,000 late." in _fig(page)   # due today is not late
    from lightning.ui.phone.screens import ahead
    coming = ahead.build(c, DAY)   # V2: the list looks a month ahead; what it holds before payday is the sum
    amounts = [row.amount for row in coming.rows if row.date < f.next_income_date]
    assert sum(amounts) == f.due_before_payday, amounts
    bills = _fig(phone.get("/money/bills").text)   # every payment behind "N more" is on the page it opens
    assert all(row.name in bills for row in coming.rows)
    for text in (phone.get("/money/bills").text, pc.get("/plan").text, pc.get("/payday").text):
        assert "16,450" in _fig(text)
    before = _fig(pc.get("/payday").text.split('id="before-payday-h"', 1)[1].split("</section>", 1)[0])
    assert "Rent" in before and "Electricity" in before and "Internet" in before and "Gam'eya 1,000" in before


def test_late_is_what_the_late_list_adds_up_to_and_each_bill_shows_what_is_still_owed(plan, setup):
    """BT-12AZ: a bill due today was called late, and a dollar bill read as pounds in the phone's Bills."""
    c, _ = plan
    phone_loan = c.planning.create(kind="LOAN", name="Phone", amount="12000", frequency="MONTHLY", start_date="2026-10-01",
                             payment_count="6", principal="72000",
                             category_id=str(c.categories.find_by_text("System categories › Loan payments").id))
    c.planning.create(kind="BILL", name="Electricity", amount="300", frequency="MONTHLY", start_date=DAY.isoformat())
    c.planning.record_payment(phone_loan, "2026-10-01", "2026-10-02", "2000", setup[0]["cib"].id)
    from test_phone_cash_planning import _phone
    phone = _phone(c)
    for path in ("/money/bills", "/plan"):
        text = _fig(phone.get(path).text)
        assert "10,000 late." in text and "10,300 late." not in text, path
    late = phone.get("/money/bills").text.split('id="late-heading"', 1)[1].split("</section>", 1)[0]
    assert "10,000" in _fig(late) and "12,000" not in _fig(late)

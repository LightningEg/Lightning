"""One total for the month's bills on Budget, Change budget and Recurring; the budget on Plan; five payments, then Other;
Keep waits for a change (owner, 2026-12-28)."""
import re
from datetime import date
from pathlib import Path

import pytest

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.screens import money
from lightning.workflows import everyday_budget
from lightning.workflows.month_bills import month_bills
from tests.test_phone_capture import _phone

DAY = date(2026, 10, 4)


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    c.budgets.choose_amount("2026-10", "USUAL", None, {}, False, schedule=c.schedules.view())
    yield c
    c.db.close()


def _words(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|[\u2066-\u2069]", " ", html))


def test_the_month_s_bills_are_one_total_on_every_page(mohab):
    """Bills and subscriptions, loans and the gam'eya: Budget had left the gam'eya out, Recurring spread the yearly course."""
    m = month_bills(mohab, "2026-10", DAY)
    assert (m.bills, m.loans, m.gameya, m.total, m.paid) == (13960, 4500, 2000, 20460, 0)
    assert everyday_budget.build(mohab, DAY).bills == m.total
    phone = _phone(mohab)
    assert re.search(r"Bills 0 paid 20,460", _words(phone.get("/budget").text))
    assert "Bills 20,460" in _words(phone.get("/budget/everyday").text)
    assert "Bills this month 20,460 EGP Bills 13,960 Loans 4,500 Gam&#39;eya 2,000" in _words(phone.get("/plan/recurring").text)


def test_a_bill_without_a_category_counts_and_one_outside_the_budget_leaves_the_budget_only(mohab):
    mohab.planning.create(kind="BILL", name="Club", amount="300", frequency="ONCE", start_date="2026-10-20")
    assert month_bills(mohab, "2026-10", DAY).total == 20760
    club = next(i for i in mohab.planning.items() if i.name == "Netflix").category_id
    mohab.settings.set("budget_one_off_exclusions", f"[{club}]")
    assert club in mohab.budgets.one_off_ids()
    assert month_bills(mohab, "2026-10", DAY).total < 20760
    assert month_bills(mohab, "2026-10", DAY, budget_only=False).total == 20760


def test_plan_shows_this_month_s_budget_and_leads_cash_with_its_lowest(mohab):
    page = _words(_phone(mohab).get("/plan").text)
    assert re.search(r"Budget left this month 15,891 .*?Everyday money 3,410 of 19,301 spent", page)   # the sample's limits, kept inside
    assert re.search(r"at its lowest, before payday 143,241 .*?143,241 on 28 Oct .*?3 Nov: 183,075", page)


def test_a_long_group_of_payments_keeps_five_and_adds_up_the_rest(mohab):
    first, rest, total = money.bills_page(mohab, DAY).listed("after")
    assert (len(first), len(rest)) == (5, 5) and total == sum(r["amount"] for r in rest) == 23170
    assert [r["date"] for r in (*first, *rest)] == sorted(r["date"] for r in (*first, *rest))
    page = _phone(mohab).get("/money/bills?return_to=/plan").text
    assert re.search(r'class="phone-tab is-chosen" href="/plan"', page)   # opened from Plan, Plan stays lit


def test_keep_waits_for_a_change(mohab):
    saved = everyday_budget.build(mohab, DAY)
    assert not saved.changed and everyday_budget.build(mohab, DAY, "PERCENT").changed
    assert everyday_budget.build(mohab, DAY, only=True).changed
    phone = _phone(mohab)
    assert "<div data-keep hidden>" in phone.get("/budget/everyday").text
    assert "<div data-keep>" in phone.get("/budget/everyday?mode=PERCENT").text


def test_the_small_buttons_do_not_borrow_the_pc_header_tools():
    """The PC draws Plan from the phone's template and pins .rv-tools to the header, so the row has a class of its own."""
    ui = Path(__file__).parents[1] / "lightning" / "ui"
    assert 'class="rv-links"' in (ui / "templates/phone/planning/plan.html").read_text(encoding="utf-8")
    assert "rv-tools" not in (ui / "static/river.css").read_text(encoding="utf-8")
    assert "rv-links" not in (ui / "static/river-pc.css").read_text(encoding="utf-8")


def test_the_pc_first_day_leads_with_the_money(tmp_path, monkeypatch):
    """Home after setup answers with Cash and banks on the PC too, never a count of steps (owner, 2026-12-28)."""
    from fastapi.testclient import TestClient
    from lightning.ui.pc import mount_pc
    from lightning.ui.web import create_app
    from tests.screens import said
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    from tests.test_swipe_box import build
    c = build(tmp_path / "t.db")
    try:
        c.account_flows.open_account("Bank", "BANK", "2026-09-01", "20000")
        app = create_app(c)
        mount_pc(app)
        home = said(TestClient(app).get("/").text)
        assert re.search(r"Cash and banks</p>.{0,400}20,000", home, re.S) and "Two quick things left" in home and "steps done" not in home
    finally:
        c.db.close()

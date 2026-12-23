"""3AY9: Budget, flexible first. The hero is everyday money, the list is flexible categories with left as the figure,
and bills and loans are one Fixed costs row that never moves the pace."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import budget as screen
from lightning.ui.web import create_app


@pytest.fixture
def mohab(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-12")
    load_mohab_2026(c)
    return c


def test_the_hero_is_everyday_money_and_agrees_with_the_pc(mohab):
    c = mohab
    s = screen.build(c, date(2026, 10, 12), "2026-10")
    e = c.forecaster.everyday("2026-10", date(2026, 10, 12))
    assert s.state == "current" and s.left == e.everyday_left
    assert s.pace_gap == e.everyday_spent - e.pace            # the PC's Everyday card says the same


def test_everyday_allowance_has_its_own_name_while_home_keeps_the_whole_plan(mohab):
    """BV-11L1: unpaid bills leave two valid figures, each under its own registry name."""
    from lightning.core.figures import FIGURES
    from lightning.ui.phone.screens import home
    from lightning.ui.web import _money

    day = date(2026, 10, 12)
    e = mohab.forecaster.everyday("2026-10", day)
    assert e.bills_to_pay > 0 and e.left != e.everyday_left
    assert home.build(mohab, day).left_in_plan == e.left
    assert screen.build(mohab, day).left == e.everyday_left
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    home_page = client.get("/home")
    budget_page = client.get("/budget/flexible")
    assert home_page.status_code == budget_page.status_code == 200
    assert '<details class="phone-sheet-row" open>' in client.get("/budget/flexible?breakdown=1").text
    assert 'Left in plan' not in home_page.text   # Home names neither: its ladder ends on Safe to spend (owner, 2026-11-25)
    assert f'>{FIGURES["everyday_left"].label} <span aria-hidden="true">' in budget_page.text  # NF-12AB4: the hero opens its working
    assert f'>{_money(e.everyday_left, places=0)}</span> <small>' in budget_page.text   # the figure fits its half of the hero
    # IV-12AN (owner, 2026-12-03): Budget leads with both figures at equal size, joined by the printed equation.
    assert budget_page.text.count('data-fig="left_in_plan"') == 1 and budget_page.text.count('data-fig="everyday_left"') == 1
    assert f'{_money(e.left, places=0)} − {_money(e.bills_to_pay, places=0)} bills still to pay = {_money(e.everyday_left, places=0)}' in budget_page.text
    assert client.post("/settings/locale", data={"locale": "ar"}, follow_redirects=False).status_code == 303
    assert 'المتبقي للصرف اليومي' in client.get("/budget/flexible").text
    assert 'المتبقي للصرف اليومي' not in client.get("/home").text   # owner, 2026-11-25: Home's ladder leaves Left for everyday to Budget


def test_fixed_costs_are_one_row_and_no_category_row_is_a_bill_or_loan(mohab):
    c = mohab
    s = screen.build(c, date(2026, 10, 12), "2026-10")
    view = c.budgets.month_view("2026-10", schedule=c.schedules.view())
    fixed = {l.category_id for sec in view.sections for l in sec.lines if l.from_loans or l.from_bills}
    assert s.fixed_count > 0 and s.fixed_planned > 0
    assert not fixed & {r.category_id for r in s.categories}
    assert [r.left for r in s.categories] == sorted(r.left for r in s.categories)   # least left first
    assert len(s.attention) <= screen.ATTENTION


def test_a_past_month_has_no_needs_attention(mohab):
    past = screen.build(mohab, date(2026, 11, 12), "2026-10")
    assert past.state == "past" and not past.attention


def test_a_profile_without_a_plan_gets_the_plan_step_not_a_figure(c):
    empty = screen.build(c, date(2026, 10, 12), "2026-10")
    assert empty.state == "no_plan" and empty.left is None and not empty.categories


def test_the_page_renders_in_the_phone_and_never_a_pc_template(mohab):
    app = create_app(mohab)
    mount_phone(app)
    page = TestClient(app).get("/budget/flexible").text
    assert "Personal" in page and "Fixed bills and savings" in page
    assert "<input" not in page.split('id="cats-heading"', 1)[1].split("</section>", 1)[0]
    assert TestClient(app).get("/budget/flexible?month=garbage").status_code == 200


def test_needs_attention_holds_no_finished_category_and_no_category_twice(mohab):
    """BV-11F: a category spent exactly to its plan is done, not a need; one in Needs attention is not listed again;
    and no row's figure is a lone zero."""
    for day in (date(2026, 10, 12), date(2026, 10, 28)):
        s = screen.build(mohab, day, "2026-10")
        assert all(r.left != 0 and r.state in ("over", "ahead") for r in s.attention)
        assert not {r.category_id for r in s.attention} & {r.category_id for r in s.categories}
        assert all(r.state == "done" for r in s.categories if r.left == 0 and r.limit > 0)


def test_a_category_spent_to_its_plan_reads_as_done_never_a_lone_zero(mohab, monkeypatch):
    app = create_app(mohab)
    mount_phone(app)
    s = screen.build(mohab, date(2026, 10, 12), "2026-10")
    page = TestClient(app).get("/budget/flexible").text
    for r in s.categories:
        if r.state == "done":
            assert f'is-done' in page
    assert '<bdi class="fig">0</bdi>' not in page and '<bdi class="fig">٠</bdi>' not in page


def test_the_month_bar_parts_add_to_the_plan_and_the_donut_to_its_total(mohab):
    s = screen.build(mohab, date(2026, 10, 12), "2026-10")
    e = mohab.forecaster.everyday("2026-10", date(2026, 10, 12))
    b = s.month_bar
    assert b["spent"] + b["left"] == e.everyday_plan and b["over"] == max(e.everyday_spent - e.everyday_plan, 0)
    assert abs(b["w_spent"] + b["w_left"] + b["w_over"] - 100) < 1e-6
    d = s.spend
    assert len(d["segments"]) <= 5 and d["total"] == sum(g["value"] for g in d["segments"])
    assert abs(sum(g["share"] for g in d["segments"]) - 100) < 1e-6
    assert d["total"] == e.everyday_spent        # BV-12O: fixed costs paid sit inside their categories, never added again
    assert not any(g.get("fixed") for g in d["segments"])


def test_the_month_bar_shows_over_plan_in_its_own_part():
    from decimal import Decimal
    b = screen.month_bar(Decimal(1000), Decimal(1300))
    assert (b["spent"], b["left"], b["over"]) == (1000, 0, 300)
    assert screen.month_bar(Decimal(0), Decimal(0)) is None


def test_the_plan_list_types_a_limit_beside_each_everyday_category_and_saves_it(mohab):
    """3AY9: Make or Edit plan opens /budget/plan, one field per everyday category under its group; a field posts to
    /budget/rule/{id}, and the older page's addresses (open_group, make) land on this list."""
    import re
    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    flexible = client.get("/budget?month=2026-10").text
    assert 'href="/budget/plan?month=2026-10"' in flexible and 'phone-budget-ring' not in flexible
    page = client.get("/budget/plan?month=2026-10").text
    forms = re.findall(r'<form class="phone-row phone-limit" method="post" action="/budget/rule/(\d+)" data-budget-rule id="limit-\1">', page)
    assert forms and page.count("<script") >= 1 and page.count("data-budget-rule]") == 1
    assert 'href="/budget/fill?month=2026-10"' in page and 'href="/budget?month=2026-10"' in page  # fill, and back
    for old in ("/budget?open_group=all&month=2026-10", "/budget?make=1&month=2026-10"):
        moved = client.get(old, follow_redirects=False)
        assert moved.status_code == 303 and moved.headers["location"] == "/budget/plan?month=2026-10"
    saved = client.post(f"/budget/rule/{forms[0]}", data={"month": "2026-10", "rule": "1234"}, headers={"X-Requested-With": "fetch"})
    assert saved.status_code == 204 and 'value="1234"' in client.get("/budget/plan?month=2026-10").text


def test_work_claim_uses_selected_month_even_without_a_plan(c, setup):
    account = setup[0]["cib"]
    work = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    expense = c.transactions.record_outflow("2026-09-15", account.id, "1000", work, description="Work trip")
    claim = c.reimbursements.create_work_claim(expense.id)
    receipt = c.transactions.record_inflow("2026-10-08", account.id, "400", work)
    c.reimbursements.link_receipt(claim["id"], receipt.id, "400")

    # September has a plan, while October has only transactions.
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.budgets.set_budget(food, "2026-09", "1200", only_this_month=True, schedule=c.schedules.view())
    assert c.budgets.has_plan("2026-09", schedule=c.schedules.view())
    assert not c.budgets.has_plan("2026-10", schedule=c.schedules.view())
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)

    september = client.get("/budget?month=2026-09")
    october = client.get("/budget?month=2026-10")
    assert september.status_code == october.status_code == 200
    assert "Owed at period end 1,000" in september.text
    assert "Owed at period end 600" in october.text
    assert "Paid back this period 400" in october.text
    assert september.text.count(f'/reimbursements#claim-{claim["id"]}') == 1
    assert 'aria-labelledby="work-heading"' not in september.text


def test_refund_after_carryover_uses_up_the_allowance(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    bank = accounts["cib"].id
    schedule = c.schedules.view()
    c.budgets.set_budget(food, "2026-10", "500", schedule=schedule)
    c.transactions.record_outflow("2026-10-29", bank, "1000", food)
    c.budgets.set_carryover("2026-11", {food: True}, schedule=schedule)
    c.transactions.record_refund("2026-11-02", bank, "125", food)
    budget = screen.build(c, date(2026, 11, 3), "2026-11")
    row = next(row for row in budget.categories if row.category_id == food)
    assert row.left == 125 and row.state == "ok"


def test_spending_ring_and_category_links_use_the_selected_month(mohab, monkeypatch):
    import re

    app = create_app(mohab)
    mount_phone(app)
    client = TestClient(app)
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-12")
    month = "2026-10"
    page = client.get(f"/budget?month={month}&view=spending").text
    figure = page.split('<figure class="phone-donut"', 1)[1].split("</figure>", 1)[0]
    offsets = [float(v) for v in re.findall(r'stroke-dashoffset="([^"]+)"', figure)]
    assert offsets[0] == 25 and offsets == sorted(offsets, reverse=True)
    links = re.findall(r'href="(/budget/category/\d+/sheet\?month=[^"]+)"', figure)
    assert links
    for link in links:
        assert link.endswith(month) and client.get(link).status_code == 200


def test_six_month_trend_keeps_refunds_below_zero_and_opens_the_biggest_day(c, setup):
    from decimal import Decimal

    bank = setup[0]["cib"].id
    food = setup[1]["EXP.PERSONAL.FOOD"].id
    c.budgets.set_budget(food, "2026-11", "500", schedule=c.schedules.view())
    c.transactions.record_outflow("2026-10-01", bank, "310", food, description="Earlier groceries")
    c.transactions.record_outflow("2026-11-03", bank, "50", food, description="Market basket")
    c.transactions.record_refund("2026-11-04", bank, "205", food)
    trend = screen.spending_trend(c, "2026-11", date(2026, 11, 30))
    assert trend["daily_usual"] == Decimal(10)
    assert trend["biggest"]["date"] == "2026-11-03"
    empty, positive, negative = trend["months"][-3:]
    assert empty["share"] == 0
    assert positive["base"] == pytest.approx(trend["zero"])
    assert positive["share"] + positive["base"] == pytest.approx(100)
    assert negative["base"] == 0 and negative["share"] == pytest.approx(trend["zero"])
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    page = client.get("/budget?month=2026-11&view=spending").text
    assert '/transactions?date_from=2026-11-03&amp;date_to=2026-11-03' in page
    register = client.get("/transactions?date_from=2026-11-03&date_to=2026-11-03")
    assert register.status_code == 200 and "Market basket" in register.text
    assert "Earlier groceries" not in register.text


def test_only_refunds_or_fully_refunded_days_have_no_biggest_spending_day(c, setup):
    bank = setup[0]["cib"].id
    food = setup[1]["EXP.PERSONAL.FOOD"].id
    c.transactions.record_outflow("2026-11-02", bank, "25", food)
    c.transactions.record_refund("2026-11-02", bank, "25", food)
    c.transactions.record_refund("2026-11-03", bank, "10", food)
    assert c.reporting.spending_pattern(["2026-11"], date(2026, 11, 30))["biggest"] is None


def test_the_personal_card_rows_add_up_to_its_header(mohab):
    """BV-12AP (r43 U2): the card lists each category's everyday part, so its rows add up to Everyday plan and
    Everyday spending, the figures its header names; a category that is all bills is left to Fixed bills and savings."""
    day = date(2026, 10, 12)
    s = screen.build(mohab, day, "2026-10")
    rows = list(s.attention) + list(s.categories)
    e = mohab.forecaster.everyday("2026-10", day)
    assert sum(r.limit for r in rows) == e.everyday_plan and sum(r.spent for r in rows) == e.everyday_spent
    assert "Housing & rent" not in {r.name for r in rows}
    app = create_app(mohab)
    mount_phone(app)
    page = TestClient(app).get("/budget/flexible").text
    assert " left</bdi>" in page   # each amount says left or over, as on the PC


def test_where_it_went_counts_a_subcategory_with_its_own_limit_once(c, setup, monkeypatch):
    """Food 700 of which Coffee 200, both with limits: the chart said 900 while the header said 700."""
    from datetime import date
    from lightning.ui.phone.screens import budget
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    bank, food = setup[0]["cib"].id, c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    coffee = c.categories.create(food, "Coffee").id
    c.budgets.save_month("2026-10", {food: "3000", coffee: "800"}, schedule=c.schedules.view())
    c.transactions.record_outflow("2026-10-12", bank, "500", food)
    c.transactions.record_outflow("2026-10-12", bank, "200", coffee)
    screen = budget.build(c, date(2026, 10, 20))
    slices = {s["label"]: s["value"] for s in screen.spend["segments"]}
    assert slices == {"Food & groceries": 500, "Coffee": 200}
    assert screen.spend["total"] == screen.everyday_spent == 700

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ValidationError
from lightning.ui.web import create_app
from tests.screens import said


@pytest.fixture
def b(c, setup):
    accounts, cats = setup
    g = c.categories.get_by_code
    ids = {k: g(k).id for k in ("EXP.PERSONAL", "EXP.PERSONAL.FOOD", "EXP.PERSONAL.TRANSPORT",
                                 "EXP.WORK", "EXP.WORK.SOFTWARE", "EXP.WORK.SALARY")}
    return c, accounts, ids


def line(view, code):
    return next(l for s in view.sections for l in s.lines if l.code == code)


def section(view, name):
    return next(s for s in view.sections if s.name == name)


def test_repeat_until_changed(b):
    c, _, ids = b
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-07", "6,000", schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-06", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget is None
    for m in ("2026-07", "2026-08", "2027-01"):
        assert line(c.budgets.month_view(m, schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("6000")
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "7000", schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-08", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("6000")
    assert line(c.budgets.month_view("2026-12", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("7000")
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-11", "", schedule=c.schedules.view())  # no budget from November
    assert line(c.budgets.month_view("2026-12", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget is None
    assert line(c.budgets.month_view("2026-10", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("7000")


def test_month_view_is_isolated_and_refreshes_after_a_limit_change(b):
    from lightning.core.memo import request_cache

    c, _, ids = b
    month, code = "2026-07", "EXP.PERSONAL.FOOD"
    with request_cache(c.db):
        schedule = c.schedules.view()
        c.budgets.set_budget(ids[code], month, "6000", schedule=schedule)
        view = c.budgets.month_view(month, schedule=schedule)
        line(view, code).budget = Decimal("1")
        assert line(c.budgets.month_view(month, schedule=schedule), code).budget == Decimal("6000")
        c.budgets.set_budget(ids[code], month, "7000", schedule=schedule)
        assert line(c.budgets.month_view(month, schedule=schedule), code).budget == Decimal("7000")


def test_this_month_only(b):
    c, _, ids = b
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-07", "6000", schedule=c.schedules.view())
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "9000", only_this_month=True, schedule=c.schedules.view())
    sep = line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD")
    assert sep.budget == Decimal("9000") and sep.one_off
    assert line(c.budgets.month_view("2026-10", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("6000")
    # setting it back to the repeating amount removes the override
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "6000", only_this_month=True, schedule=c.schedules.view())
    assert not line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").one_off
    # a one-off "no budget"
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "", only_this_month=True, schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget is None
    assert line(c.budgets.month_view("2026-10", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("6000")


def test_group_is_sum_of_categories_or_its_own_ceiling(b):
    c, _, ids = b
    c.budgets.save_month("2026-09", {ids["EXP.PERSONAL.FOOD"]: "6000", ids["EXP.PERSONAL.TRANSPORT"]: "2000"}, schedule=c.schedules.view())
    view = c.budgets.month_view("2026-09", schedule=c.schedules.view())
    assert line(view, "EXP.PERSONAL").budget == Decimal("8000") and line(view, "EXP.PERSONAL").direct is None
    c.budgets.set_budget(ids["EXP.PERSONAL"], "2026-09", "20000", schedule=c.schedules.view())
    view = c.budgets.month_view("2026-09", schedule=c.schedules.view())
    assert line(view, "EXP.PERSONAL").budget == Decimal("20000")
    assert section(view, "Personal").budget == Decimal("20000")  # categories are inside, not added on top
    assert not view.warnings
    c.budgets.set_budget(ids["EXP.PERSONAL"], "2026-09", "5000", schedule=c.schedules.view())
    assert "more than its budget" in c.budgets.month_view("2026-09", schedule=c.schedules.view()).warnings[0]


def test_actuals_roll_up_and_sections_are_separate(b):
    c, accounts, ids = b
    cib = accounts["cib"].id
    c.transactions.record_outflow("2026-09-05", cib, "1500", ids["EXP.PERSONAL.FOOD"])
    c.transactions.record_outflow("2026-09-06", cib, "300", ids["EXP.PERSONAL.TRANSPORT"])
    c.transactions.record_outflow("2026-09-07", cib, "899", ids["EXP.WORK.SOFTWARE"])
    c.transactions.record_outflow("2026-10-01", cib, "999", ids["EXP.PERSONAL.FOOD"])  # other month
    c.transactions.record_transfer("2026-09-08", cib, accounts["wallet"].id, "5000")  # never counts
    c.transactions.record_inflow("2026-09-25", cib, "42000", ids["EXP.WORK.SALARY"])
    c.budgets.save_month("2026-09", {ids["EXP.PERSONAL.FOOD"]: "1000", ids["EXP.WORK"]: "1500"}, schedule=c.schedules.view())
    view = c.budgets.month_view("2026-09", schedule=c.schedules.view())
    food = line(view, "EXP.PERSONAL.FOOD")
    assert food.actual == Decimal("1500") and food.remaining == Decimal("-500") and food.over
    assert line(view, "EXP.PERSONAL").actual == Decimal("1800")
    personal, work = section(view, "Personal"), section(view, "Work")
    assert (personal.budget, personal.actual) == (Decimal("1000"), Decimal("1800"))
    assert personal.unbudgeted == Decimal("300")  # transport has no budget on it or above it
    assert (work.budget, work.actual, work.unbudgeted) == (Decimal("1500"), Decimal("899"), Decimal("0"))
    assert line(view, "EXP.WORK.SOFTWARE").covered  # inside the Work budget
    assert view.income == Decimal("42000")
    assert (view.budget, view.actual) == (Decimal("2500"), Decimal("2699"))


def test_rules(b):
    c, _, ids = b
    with pytest.raises(ValidationError, match="money out"):
        c.budgets.set_budget(ids["EXP.WORK.SALARY"], "2026-09", "10", schedule=c.schedules.view())
    with pytest.raises(ValidationError, match="negative"):
        c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "-1", schedule=c.schedules.view())
    with pytest.raises(ValidationError):
        c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "1.234", schedule=c.schedules.view())
    with pytest.raises(ValidationError):
        c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-13", "1", schedule=c.schedules.view())
    assert c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "", schedule=c.schedules.view()) is False  # nothing to clear


def test_signed_carryover_and_dated_reset(b):
    c, accounts, ids = b
    food, wallet = ids["EXP.PERSONAL.FOOD"], accounts["cib"].id
    c.budgets.set_budget(food, "2026-08", "1000", schedule=c.schedules.view())
    c.transactions.record_outflow("2026-08-12", wallet, "3000", food)
    c.budgets.set_carryover("2026-09", {food: True}, schedule=c.schedules.view())
    sep = line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD")
    assert sep.opening_carryover == Decimal("-2000")
    assert sep.remaining == Decimal("-1000")
    assert not c.budgets.month_view("2026-09", schedule=c.schedules.view()).warnings
    c.budgets.reset_carryover(food, "2026-09", schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").opening_carryover == 0
    assert line(c.budgets.month_view("2026-10", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").opening_carryover == Decimal("1000")


def test_overspend_recovers_with_new_monthly_allowances_and_can_be_disabled(b):
    c, accounts, ids = b
    food, wallet = ids["EXP.PERSONAL.FOOD"], accounts["cib"].id
    c.budgets.set_budget(food, "2026-08", "1000", schedule=c.schedules.view())
    c.transactions.record_outflow("2026-08-12", wallet, "3000", food)
    c.budgets.set_carryover("2026-09", {food: True}, schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").remaining == Decimal("-1000")
    assert line(c.budgets.month_view("2026-10", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").opening_carryover == Decimal("-1000")
    c.budgets.set_carryover("2026-10", {food: False}, schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-11", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").opening_carryover == 0


def test_observed_month_average_and_percentage_income_basis(b):
    c, accounts, ids = b
    food, wallet = ids["EXP.PERSONAL.FOOD"], accounts["cib"].id
    salary = ids["EXP.WORK.SALARY"]
    c.transactions.record_outflow("2026-03-03", wallet, "3000", food)
    c.transactions.record_outflow("2026-06-03", wallet, "9000", food)
    c.budgets.set_budget(food, "2026-09", "", average_months=6, schedule=c.schedules.view())
    # NF-12AK1 (owner 2026-11-13): the profile records from March, so all six months count: 12,000 / 6.
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("2000")
    transport = ids["EXP.PERSONAL.TRANSPORT"]
    c.budgets.set_budget(transport, "2026-09", "", average_months=6, schedule=c.schedules.view())
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.TRANSPORT").budget is None
    assert c.budgets.budgeting_income("2026-09", schedule=c.schedules.view()) is None
    c.transactions.record_inflow("2026-03-25", wallet, "10000", salary)
    c.transactions.record_inflow("2026-06-25", wallet, "10000", salary)
    c.settings.set("budget_income_categories", f"[{salary}]")
    c.settings.set("budget_income_months", "6")
    assert c.budgets.budgeting_income("2026-09", schedule=c.schedules.view()) == Decimal("10000")
    c.budgets.set_income_percentage(food, "2026-09", "10")
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").budget == Decimal("1000")


def test_owned_refunds_reduce_spending_but_custody_is_excluded(b):
    c, accounts, ids = b
    food, wallet = ids["EXP.PERSONAL.FOOD"], accounts["cib"].id
    c.transactions.record_outflow("2026-09-02", wallet, "1000", food)
    c.transactions.record_refund("2026-09-04", wallet, "200", food)
    dad = c.counterparties.create("Dad")
    c.transactions.record_inflow("2026-09-04", wallet, "700", ids["EXP.WORK.SALARY"], owner_id=dad)
    c.transactions.record_outflow("2026-09-05", wallet, "700", food, owner_id=dad)
    assert line(c.budgets.month_view("2026-09", schedule=c.schedules.view()), "EXP.PERSONAL.FOOD").actual == Decimal("800")


def test_budget_page(c, b):
    c, accounts, ids = b
    client = TestClient(create_app(c))
    page = client.get("/budget?month=2026-09")
    assert page.status_code == 200 and "Personal" in page.text and "Work" in page.text
    r = client.post("/budget?month=2026-09", data={f"b_{ids['EXP.PERSONAL.FOOD']}": "6,000",
                                                   f"b_{ids['EXP.WORK']}": "1500"})
    assert said("Saved 2 budgets from 2026-09 onward") in r.text and 'value="6,000.00"' in r.text
    r = client.post("/budget?month=2026-09", data={f"b_{ids['EXP.PERSONAL.FOOD']}": "6,000.00"})
    assert "Nothing changed" in r.text
    r = client.post("/budget?month=2026-09", data={f"b_{ids['EXP.PERSONAL.FOOD']}": "abc"})
    assert r.status_code == 400 and "not a valid number" in r.text
    # Audit 12 (B2): the page reads; Edit plan (open_group) turns the inputs on.
    read, edit = client.get("/budget?month=2026-09").text, client.get("/budget?month=2026-09&open_group=all").text
    # IV-12AO (owner, 2026-12-03): Spending by group opens with Edit plan; the page reads the plan in Spent of plan
    assert 'value="6,000.00"' not in read and "budget-read-row" not in read and "of 6,000<" in read
    assert 'value="6,000.00"' in edit



def test_unplanned_month_does_not_call_its_limit_the_first(b):
    c, _, ids = b
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-10", "6000", schedule=c.schedules.view())
    page = TestClient(create_app(c)).get("/budget?period=month&month=2026-09")
    assert page.status_code == 200
    assert "Set spending limits for this month" in page.text
    assert "Set your first spending limit" not in page.text


def test_current_month_uses_full_month_limit_before_month_end(c, b, monkeypatch):
    _, _, ids = b
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-09-15")
    c.budgets.set_budget(ids["EXP.PERSONAL"], "2026-09", "6000", schedule=c.schedules.view())
    page = TestClient(create_app(c)).get("/budget?period=month&month=2026-09")
    assert page.status_code == 200
    assert page.text.count("6,000") >= 2  # headline and matching group limit


def test_a_budget_row_left_reads_as_the_rounded_figures_beside_it(c, b, monkeypatch):
    c, accounts, ids = b
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-09-15")
    c.budgets.set_budget(ids["EXP.PERSONAL.FOOD"], "2026-09", "671", schedule=c.schedules.view())
    c.transactions.record_outflow("2026-09-10", accounts["cib"].id, "633.50", ids["EXP.PERSONAL.FOOD"])
    page = TestClient(create_app(c)).get("/budget?period=month&month=2026-09").text
    assert ">37 left<" in page  # 671 − 634, not 37.50 rounded up to 38 (Spent of plan's row, IV-12AO)
    assert ">38 left<" not in page


def test_carryover_after_one_month_pause_uses_only_the_paused_month(b):
    c, accounts, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.budgets.set_budget(food, "2026-10", "1000", schedule=schedule)
    c.budgets.set_carryover("2026-11", {food: True}, schedule=schedule)
    c.budgets.set_carryover("2026-12", {food: False}, schedule=schedule)
    c.transactions.record_outflow("2026-12-31", accounts["cib"].id, "1200.25", food)
    c.budgets.set_carryover("2027-01", {food: True}, schedule=schedule)
    jan = line(c.budgets.month_view("2027-01", schedule=schedule), "EXP.PERSONAL.FOOD")
    assert jan.opening_carryover == Decimal("-200.25")


def test_first_carryover_includes_previous_month_only_limit(b):
    c, accounts, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.budgets.set_budget(food, "2026-12", "900", only_this_month=True, schedule=schedule)
    c.transactions.record_outflow("2026-12-31", accounts["cib"].id, "1050", food)
    c.budgets.set_budget(food, "2027-01", "1000", schedule=schedule)
    c.budgets.set_carryover("2027-01", {food: True}, schedule=schedule)
    assert line(c.budgets.month_view("2027-01", schedule=schedule), "EXP.PERSONAL.FOOD").opening_carryover == -150


def test_percentage_limit_carries_exact_closing_piastres(b):
    c, _, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.settings.set("budget_manual_monthly_income", "12345.67")
    c.budgets.set_income_percentage(food, "2026-12", "10")
    c.budgets.set_carryover("2027-01", {food: True}, schedule=schedule)
    jan = line(c.budgets.month_view("2027-01", schedule=schedule), "EXP.PERSONAL.FOOD")
    assert jan.opening_carryover == Decimal("1234.57")


def test_a_limit_outside_the_budget_leaves_the_groups_carryover_until_it_is_put_back(b):
    """Owner, 2026-12-23: a category outside the budget takes its limit out with its spending."""
    c, accounts, ids = b
    personal, food = ids["EXP.PERSONAL"], ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.budgets.set_one_off(food, True)
    c.budgets.save_month("2026-12", {personal: "2000", food: "1000"}, schedule=schedule)
    c.transactions.record_outflow("2026-12-29", accounts["cib"].id, "2250", food)
    c.budgets.set_carryover("2027-01", {personal: True, food: True}, schedule=schedule)

    def opening():
        jan = c.budgets.month_view("2027-01", schedule=schedule)
        return line(jan, "EXP.PERSONAL").opening_carryover, line(jan, "EXP.PERSONAL.FOOD").opening_carryover

    assert opening() == (2000, 0)
    c.budgets.set_one_off(food, False)
    assert opening() == (-250, -1250)


@pytest.mark.parametrize("phone", [False, True], ids=["pc", "phone"])
def test_category_sheet_shows_shortfall_when_carryover_exhausts_the_limit(b, phone):
    from tests.screens import visible_text

    c, accounts, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.budgets.set_budget(food, "2026-08", "1000", schedule=schedule)
    c.transactions.record_outflow("2026-08-20", accounts["cib"].id, "3000", food)
    c.budgets.set_carryover("2026-09", {food: True}, schedule=schedule)
    app = create_app(c)
    if phone:
        from lightning.ui.phone.router import mount_phone
        mount_phone(app)

    @app.middleware("http")
    async def frame(request, call_next):
        request.state.phone = phone
        return await call_next(request)

    client = TestClient(app)
    sheet = client.get(f"/budget/category/{food}/sheet?month=2026-09")
    assert sheet.status_code == 200
    expected = "1,000 EGP over" if phone else "1,000 over plan"
    assert expected in visible_text(sheet.text)
    assert "No limit for this category" not in sheet.text


def test_skipping_a_month_does_not_turn_off_future_carryovers(b):
    c, accounts, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.budgets.set_budget(food, "2026-10", "1000", schedule=schedule)
    c.budgets.set_carryover("2026-10", {food: True}, schedule=schedule)
    c.budgets.set_budget(food, "2026-11", "", only_this_month=True, schedule=schedule)
    c.transactions.record_outflow("2026-12-18", accounts["cib"].id, "1100", food)
    december = line(c.budgets.month_view("2026-12", schedule=schedule), "EXP.PERSONAL.FOOD")
    january = line(c.budgets.month_view("2027-01", schedule=schedule), "EXP.PERSONAL.FOOD")
    assert december.carryover_enabled and december.opening_carryover == 0
    assert january.opening_carryover == -100


def test_expense_is_covered_only_by_a_limit_that_includes_it(b):
    c, _, ids = b
    food, bus, personal = (ids[k] for k in ("EXP.PERSONAL.FOOD", "EXP.PERSONAL.TRANSPORT", "EXP.PERSONAL"))
    schedule = c.schedules.view()
    c.budgets.set_budget(food, "2026-12", "1000", schedule=schedule)
    assert c.budgets.plan_left(bus, "2026-12", schedule=schedule) is None
    c.budgets.set_budget(personal, "2026-12", "3000", schedule=schedule)
    assert c.budgets.plan_left(bus, "2026-12", schedule=schedule)["limit"] == 3000
    c.budgets.set_one_off(bus, True)
    assert c.budgets.plan_left(bus, "2026-12", schedule=schedule) is None
    c.budgets.set_budget(bus, "2026-12", "250", schedule=schedule)
    assert c.budgets.plan_left(bus, "2026-12", schedule=schedule) is None  # its own limit is outside with it
    c.budgets.set_one_off(bus, False)
    assert c.budgets.plan_left(bus, "2026-12", schedule=schedule)["limit"] == 250


def test_cover_offer_can_be_paid_from_the_donors_base_limit(b):
    from lightning.workflows.review import cover_from
    from lightning.ui.phone.screens import budget as phone_budget

    c, accounts, ids = b
    food, bus, software = (ids[k] for k in ("EXP.PERSONAL.FOOD", "EXP.PERSONAL.TRANSPORT", "EXP.WORK.SOFTWARE"))
    schedule = c.schedules.view()
    c.budgets.save_month("2026-10", {bus: "100", food: "1000", software: "200"}, schedule=schedule)
    c.budgets.set_carryover("2026-11", {bus: True}, schedule=schedule)
    c.transactions.record_outflow("2026-12-01", accounts["cib"].id, "1150", food)
    room = c.forecaster.everyday("2026-12", date(2026, 12, 2)).room
    assert room[bus] == 300 and room[software] == 200
    offer = cover_from(c, "2026-12", {"category_id": food, "over": Decimal(150)}, room)
    assert f"from={software}&" in offer["href"]
    rows = phone_budget.build(c, date(2026, 12, 2), "2026-12").changes
    assert [r["href"] for r in rows if r.get("overspend_id") == food] == [offer["href"]]
    c.budgets.move_room("2026-12", food, software, offer["amount"], True, schedule=schedule)
    assert c.budgets.plan_left(food, "2026-12", schedule=schedule)["left"] == 0


@pytest.mark.parametrize("only_this_month", [True, False])
def test_clear_a_salary_percentage_limit(b, only_this_month):
    c, _, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.settings.set("budget_manual_monthly_income", "15000")
    c.budgets.set_income_percentage(food, "2026-10", "10")
    c.budgets.set_budget(food, "2026-11", "", only_this_month, schedule=schedule)
    assert food not in c.budgets.amounts_for("2026-11", schedule=schedule)
    assert (food in c.budgets.amounts_for("2026-12", schedule=schedule)) == only_this_month


def test_month_only_salary_rule_can_match_the_old_rate_after_a_raise(b):
    c, _, ids = b
    food = ids["EXP.PERSONAL.FOOD"]
    schedule = c.schedules.view()
    c.settings.set("budget_manual_monthly_income", "15000")
    c.budgets.set_income_percentage(food, "2026-10", "10")
    c.budgets.set_income_percentage(food, "2026-11", "12")
    c.budgets.set_income_percentage(food, "2026-11", "10", only_this_month=True)
    assert c.budgets.amounts_for("2026-11", schedule=schedule)[food][0] == 1500
    assert c.budgets.amounts_for("2026-12", schedule=schedule)[food][0] == 1800


def test_choose_month_only_cover_with_partial_room_and_stale_offer(b, monkeypatch):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    from lightning.workflows.review import cover_from

    c, accounts, ids = b
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-05")
    food, shopping, bus = (ids[k] for k in ("EXP.PERSONAL.FOOD", "EXP.WORK.SOFTWARE", "EXP.PERSONAL.TRANSPORT"))
    schedule = c.schedules.view()
    c.budgets.save_month("2026-11", {food: "100", shopping: "80", bus: "35.25"}, schedule=schedule)
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "140.50", food)
    month = "2026-12"
    offer = cover_from(c, month, {"category_id": food, "over": Decimal("40.50")},
                       c.forecaster.everyday(month).room)
    assert offer["amount"] == Decimal("40.50")
    client = TestClient(create_app(c))
    page = client.get(offer["href"]).text
    assert f'value="{shopping}/40.50"' in page and f'value="{bus}/35.25"' in page
    assert 'name="scope" value="usual"' not in page
    data = {"month": month, "to": food, "cover_choice": f"{bus}/35.25"}
    client.post("/budget/move", data=data, follow_redirects=False)
    assert c.budgets.plan_left(food, month, schedule=schedule)["left"] == Decimal("-5.25")
    assert c.budgets.plan_left(bus, month, schedule=schedule)["limit"] == 0
    client.post("/budget/move", data={**data, "cover_choice": f"{shopping}/40.50"}, follow_redirects=False)
    assert c.budgets.plan_left(shopping, month, schedule=schedule)["limit"] == 80
    client.post("/budget/move", data={**data, "cover_choice": f"{shopping}/5.25"}, follow_redirects=False)
    assert c.budgets.plan_left(food, month, schedule=schedule)["left"] == 0
    assert c.budgets.plan_left(shopping, month, schedule=schedule)["limit"] == Decimal("74.75")
    assert c.budgets.plan_left(shopping, "2027-01", schedule=schedule)["limit"] == 80
    assert c.budgets.plan_left(food, "2027-01", schedule=schedule)["limit"] == 100


def test_month_only_cover_preserves_unpaid_bill_and_rechecks_donor_spending(b, monkeypatch):
    from lightning.core.errors import ValidationError

    c, accounts, ids = b
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-05")
    food, donor = ids["EXP.PERSONAL.FOOD"], ids["EXP.PERSONAL.TRANSPORT"]
    schedule = c.schedules.view()
    c.budgets.save_month("2026-12", {food: "100", donor: "150"}, schedule=schedule)
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "220", food)
    c.planning.create(kind="BILL", name="Travel pass", amount="100", frequency="ONCE",
                      start_date="2026-12-21", category_id=donor)
    [offer] = c.forecaster.overspend_options("2026-12", food)
    assert offer["amount"] == 50 and offer["uncovered"] == 70
    c.transactions.record_outflow("2026-12-05", accounts["cib"].id, "50", donor)
    assert c.forecaster.overspend_options("2026-12", food) == []
    with pytest.raises(ValidationError, match="budget changed"):
        c.forecaster.cover_overspend("2026-12", food, donor, offer["amount"])
    assert c.budgets.plan_left(food, "2026-12", schedule=schedule)["limit"] == 100
    assert c.budgets.plan_left(donor, "2026-12", schedule=schedule)["limit"] == 150


def test_cover_preserves_an_unspent_child_limit(b, monkeypatch):
    c, accounts, ids = b
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-05")
    food, donor = ids["EXP.PERSONAL.FOOD"], ids["EXP.PERSONAL.TRANSPORT"]
    child = c.categories.create(donor, "Train").id
    schedule = c.schedules.view()
    c.budgets.save_month("2026-12", {food: "100", donor: "150", child: "70"}, schedule=schedule)
    c.transactions.record_outflow("2026-12-01", accounts["cib"].id, "200", food)
    c.transactions.record_outflow("2026-12-02", accounts["cib"].id, "60", donor)
    [offer] = c.forecaster.overspend_options("2026-12", food)
    assert offer["id"] == donor and offer["amount"] == 20
    c.forecaster.cover_overspend("2026-12", food, donor, 20)
    assert c.budgets.plan_left(donor, "2026-12", schedule=schedule)["left"] == 70

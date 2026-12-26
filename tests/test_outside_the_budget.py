"""IV-12AH (#634, owner 2026-11-13): a category left out of the budget is called Outside the budget, Settings says its
subcategories go with it, the page says the spending still counts in Cash flow, and a limit for this month
only says so."""
from tests.screens import _ScreenClient, visible_text
from lightning.ui.web import create_app


def _client(c, locale="en"):
    client = _ScreenClient(create_app(c), "http://testserver")
    if locale != "en":
        client.post("/settings/locale", data={"locale": locale})
    return client


def test_outside_the_budget_names_its_scope_and_where_spending_stays(c, setup):
    accounts, _ = setup
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    eating_out = c.categories.get_by_code("EXP.PERSONAL.DINING")
    c.transactions.record_outflow("2026-11-03", accounts["cib"].id, "900", eating_out.id)
    c.budgets.set_budget(food.id, "2026-12", "900", schedule=c.schedules.view())  # limits set by hand keep the page of groups
    client = _client(c)
    text = visible_text(client.get("/budget?month=2026-12&open_group=all").text)
    assert "Leave outside the budget" in text and "One-off" not in text
    response = client.post("/budget/one-off", data={"category_id": eating_out.id, "month": "2026-12"})
    assert eating_out.id in c.budgets.one_off_ids()
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "400", eating_out.id)
    text = visible_text(client.get("/budget?month=2026-12").text)
    assert "400 EGP spent this month is outside the budget: it still counts in Cash flow and Spending." in text
    assert "Categories outside the budget" in visible_text(client.get("/settings?section=budget").text)
    assert food.id not in c.budgets.one_off_ids()


def test_settings_says_subcategories_go_with_it(c, setup):
    text = visible_text(_client(c).get("/settings?section=budget").text)
    assert "its subcategories go with it. Its spending still counts in Cash flow and Spending." in text


def test_a_limit_for_this_month_only_says_so(c, setup):
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    c.budgets.set_budget(food.id, "2026-12", "3000", only_this_month=True, schedule=c.schedules.view())
    text = visible_text(_client(c).get("/budget?month=2026-12&open_group=all").text)
    assert "This month only" in text
    assert "This month only" not in visible_text(_client(c).get("/budget?month=2027-01&open_group=all").text)


def test_arabic_names_it_too(c, setup):
    text = visible_text(_client(c, "ar").get("/categories").text)
    assert "بره الميزانية" in text and "مرة واحدة" not in text


def _plan(c, month="2026-12"):
    summary = c.budgets.plan_summary(month, schedule=c.schedules.view())
    return summary["planned"], summary["spent"], summary["left"]


def _food_and_transport(c, accounts):
    food, bus = (c.categories.get_by_code(code).id for code in ("EXP.PERSONAL.FOOD", "EXP.PERSONAL.TRANSPORT"))
    c.budgets.save_month("2026-12", {food: "1000", bus: "300"}, schedule=c.schedules.view())
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "400", food)
    c.transactions.record_outflow("2026-12-04", accounts["cib"].id, "100", bus)
    return food, bus


def test_a_limit_goes_outside_with_its_category_and_comes_back(c, setup):
    """Owner, 2026-12-23: Spent left the category out but Planned kept its limit, so Left in plan rose by 1,000."""
    food, _ = _food_and_transport(c, setup[0])
    client = _client(c)
    assert _plan(c) == (1300, 500, 800)
    client.post("/budget/one-off", data={"category_id": food, "month": "2026-12"})
    assert _plan(c) == (300, 100, 200)
    assert 'value="1000"' in client.get(f"/budget/category/{food}/edit?month=2026-12").text  # kept, and editable
    client.post("/budget/one-off", data={"category_id": food, "month": "2026-12", "action": "restore"})
    assert _plan(c) == (1300, 500, 800)


def test_a_group_outside_takes_its_subcategories_limits_and_estimates_with_it(c, setup):
    food, _ = _food_and_transport(c, setup[0])
    c.transactions.record_outflow("2026-11-04", setup[0]["cib"].id, "90",
                                  c.categories.get_by_code("EXP.PERSONAL.DINING").id)  # an estimate, no limit
    assert _plan(c)[0] == 1390
    c.budgets.set_one_off(c.categories.get_by_code("EXP.PERSONAL").id, True)
    assert _plan(c) == (0, 0, 0)
    assert not c.budgets.has_plan("2026-12", schedule=c.schedules.view())
    assert food not in c.budgets.first_plan_suggestions("2027-01")  # a first plan would write over the limit it keeps


def test_a_bill_in_a_category_outside_the_budget_is_not_planned(c, setup):
    bus = c.categories.get_by_code("EXP.PERSONAL.TRANSPORT").id
    c.planning.create(kind="BILL", name="Bus pass", amount="250", frequency="ONCE", start_date="2026-12-20",
                      category_id=bus, account_id=setup[0]["cib"].id)
    assert _plan(c)[0] == 250
    c.budgets.set_one_off(bus, True)
    assert _plan(c)[0] == 0
    assert c.forecaster.everyday("2026-12").everyday_plan == 0


def test_the_phones_plan_form_cannot_clear_a_limit_outside_the_budget(c, setup):
    from datetime import date
    from lightning.ui.phone.screens import budget as phone
    food, bus = _food_and_transport(c, setup[0])
    c.budgets.set_one_off(food, True)
    ids = {row.category_id for _, rows in phone.plan_list(c, "2026-12").groups for row in rows}
    assert bus in ids and food not in ids
    assert phone.build(c, date(2026, 12, 5), "2026-12")


def test_the_check_adds_up_with_a_subcategory_outside(c, setup):
    accounts, cats = setup
    party = c.categories.create(cats["EXP.PERSONAL.FOOD"].id, "Wedding party").id
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "400", party)
    c.budgets.set_one_off(party, True)
    check = next(k for k in c.integrity.checks("2026-12-31") if k.name == "Budget actual equals categorized spending")
    assert check.difference == 0, check


def test_the_check_and_the_notice_count_a_whole_group_outside_once(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"]
    party = c.categories.create(food.id, "Wedding party").id
    bus = c.categories.get_by_code("EXP.PERSONAL.TRANSPORT").id
    c.budgets.save_month("2026-12", {food.id: "1000", party: "500"}, schedule=c.schedules.view())
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "400", party)
    c.transactions.record_outflow("2026-12-04", accounts["cib"].id, "70", bus)
    for outside, amount in ((party, 400), (food.id, 400), (c.categories.get_by_code("EXP.PERSONAL").id, 470)):
        c.budgets.set_one_off(outside, True)
        view = c.budgets.month_view("2026-12", schedule=c.schedules.view())
        assert (view.one_off, view.actual) == (amount, 470 - amount)
        check = next(k for k in c.integrity.checks("2026-12-31") if k.name == "Budget actual equals categorized spending")
        assert check.difference == 0, check


def test_a_bill_outside_does_not_come_off_the_limit_above_it(c, setup, monkeypatch):
    from datetime import date
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-10")
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    party = c.categories.create(food, "Wedding party").id
    c.budgets.set_budget(food, "2026-12", "1000", schedule=c.schedules.view())
    c.budgets.set_one_off(party, True)
    c.planning.create(kind="BILL", name="Hall", amount="600", frequency="ONCE", start_date="2026-12-20",
                      category_id=party, account_id=accounts["cib"].id)
    everyday = c.forecaster.everyday("2026-12", date(2026, 12, 10))
    assert (everyday.everyday_plan, everyday.everyday_left, everyday.room[food]) == (1000, 1000, 1000)


def test_change_limit_shows_and_keeps_what_an_outside_category_holds(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    for month in ("09", "10", "11"):
        c.transactions.record_outflow(f"2026-{month}-05", accounts["cib"].id, "900", food)
    c.budgets.set_budget(food, "2026-12", "", average_months=3, schedule=c.schedules.view())
    client = _client(c)
    for outside in (False, True):
        c.budgets.set_one_off(food, outside)
        page = client.get(f"/budget/category/{food}/edit?month=2026-12").text
        assert "No limit yet" not in visible_text(page) and 'name="average"' in page
        client.post(f"/budget/rule/{food}", data={"month": "2026-12", "rule": "", "average": "1"})  # Save, nothing typed
        assert c.budgets.amounts_for("2026-12", schedule=c.schedules.view())[food][2] == 3
    client.post(f"/budget/rule/{food}", data={"month": "2026-12", "rule": ""})  # Stop tracking
    assert food not in c.budgets.amounts_for("2026-12", schedule=c.schedules.view())


def test_a_first_plan_never_offers_a_group_that_is_outside(c, setup):
    personal = c.categories.get_by_code("EXP.PERSONAL").id
    c.budgets.set_budget(personal, "2026-12", "8000", schedule=c.schedules.view())
    c.budgets.set_one_off(personal, True)
    page = _client(c).get("/budget?month=2026-11").text  # a past month with no plan
    form = page[page.index('action="/budget/setup'):]
    assert f'<option value="{personal}"' not in form[:form.index("</form>")]


def test_change_limit_leaves_out_what_a_reserve_paid(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    c.budgets.set_budget(food, "2026-12", "1000", schedule=c.schedules.view())
    reserve = c.reserves.create("Fridge", "1000")["id"]
    c.reserves.allocate(reserve, "1000")
    c.reserves.set_expense_link(reserve, c.transactions.record_outflow("2026-12-02", accounts["cib"].id, "1000", food).id, "1000")
    c.transactions.record_outflow("2026-12-03", accounts["cib"].id, "200", food)
    for outside in (False, True):
        c.budgets.set_one_off(food, outside)
        line = c.budgets.limit_line(food, "2026-12", schedule=c.schedules.view())
        assert (line.available, line.planned_actual, line.remaining) == (1000, 200, 800)


def test_payday_shares_cash_the_same_wherever_the_outside_category_sits(c, setup, monkeypatch):
    from datetime import date
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-10")
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    c.budgets.set_budget(food, "2026-12", "1000", schedule=c.schedules.view())
    party = c.categories.create(food, "Wedding party").id
    c.budgets.set_one_off(party, True)
    c.planning.create(kind="BILL", name="Hall", amount="600", frequency="ONCE", start_date="2026-12-10",
                      category_id=party, account_id=accounts["cib"].id)
    proposal = c.funding.preview(date(2026, 12, 10))["proposal"]
    assert (proposal["bills"], proposal["to_plan"]) == (600, 1000)

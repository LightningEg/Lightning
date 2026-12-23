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

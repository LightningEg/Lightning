from lightning.ui.routes.register import _budget_feedback


def test_saving_past_a_budget_says_over_not_a_negative_left(c, setup):
    accounts, _ = setup
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    c.budgets.set_budget(food.id, "2026-11", "1000", schedule=c.schedules.view())
    inside = c.transactions.record_outflow("2026-11-12", accounts["cib"].id, "400", food.id)
    assert "600 left this month" in _budget_feedback(c, inside)
    past = c.transactions.record_outflow("2026-11-13", accounts["cib"].id, "800", food.id)
    text = _budget_feedback(c, past)
    assert "200 over this month" in text and "-" not in text and "left" not in text


def test_unbudgeted_purchase_shows_the_remaining_monthly_plan(c, setup):
    accounts, cats = setup
    c.budgets.set_budget(cats["EXP.PERSONAL.FOOD"].id, "2026-12", "1000", schedule=c.schedules.view())
    transport = c.categories.get_by_code("EXP.PERSONAL.TRANSPORT")
    txn = c.transactions.record_outflow("2026-12-14", accounts["cib"].id, "300", transport.id)
    assert "Monthly plan: 700 left across all categories." in _budget_feedback(c, txn)

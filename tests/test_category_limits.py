"""A category's limit and the one suggestion at a time that offers it (owner, 2026-12-31, mockup C)."""
from __future__ import annotations

from datetime import date

import pytest
from starlette.testclient import TestClient
from test_one_number_budget import FOOD, SHOP, home, steady  # noqa: F401
from test_one_number_budget_phone import MONTH, _post, _words, phone  # noqa: F401

from lightning.core.dates import today
from lightning.ui.web import create_app
from lightning.workflows import category_limits, everyday_budget


@pytest.fixture
def pc(steady):  # noqa: F811
    return TestClient(create_app(steady.c), base_url="http://127.0.0.1")


def _worth(steady):  # noqa: F811
    return [row.category_id for row in category_limits.suggested(steady.c, MONTH, schedule=steady.view)]


def _rule(steady, cid):  # noqa: F811
    return steady.c.budgets.rules_by_hand(MONTH, schedule=steady.view)[cid]


def test_what_repeats_every_month_is_suggested_largest_first_with_its_reason_and_amounts(steady):  # noqa: F811
    food, shop = steady.cat(FOOD), steady.cat(SHOP)
    assert _worth(steady) == [food, shop]
    first = category_limits.suggested(steady.c, MONTH, schedule=steady.view)[0]
    assert [m.value for m in first.months] == [4000, 4000, 4000] and first.times == 1 and first.how == "average"
    assert {w.how: w.amount for w in first.ways}["average"] == 4000 and {w.how: w.amount for w in first.ways}["own"] == 4000
    assert first.own is None and not first.one_time


def test_a_category_missing_from_one_month_or_already_limited_is_not_suggested(steady):  # noqa: F811
    steady.spend("2026-11", TRANSPORT=900)
    assert steady.cat("TRANSPORT") not in _worth(steady)
    steady.c.budgets.set_budget(steady.cat(FOOD), MONTH, "3000", schedule=steady.view)
    assert _worth(steady) == [steady.cat(SHOP)]


@pytest.mark.parametrize("mode", ["", "USUAL"])
def test_one_tap_limits_it_and_skip_never_asks_again(steady, pc, mode):  # noqa: F811
    food, shop = steady.cat(FOOD), steady.cat(SHOP)
    if mode:
        _post(pc, "/budget/everyday", mode=mode)
    else:
        steady.c.budgets.set_budget(steady.cat("HEALTH"), MONTH, "300", schedule=steady.view)
    page = _words(pc.get("/budget").text)
    assert "Worth a limit" in page and "Every month, once" in page and "1 of 2" in page
    assert not steady.c.budgets.rules_by_hand(MONTH, schedule=steady.view).get(food)       # nothing before a tap
    _post(pc, f"/budget/everyday/category/{food}", how="average", months="3", answer="save")
    assert _rule(steady, food)[2] == 3 and _worth(steady) == [shop]
    _post(pc, f"/budget/everyday/category/{shop}", how="average", answer="skip")
    assert _worth(steady) == [] and shop not in steady.c.budgets.rules_by_hand(MONTH, schedule=steady.view)
    assert "Worth a limit" not in pc.get("/budget").text


def test_a_limit_can_be_a_share_of_income_for_every_month_or_this_one(steady, phone):  # noqa: F811
    food, url = steady.cat(FOOD), f"/budget/everyday/category/{steady.cat(FOOD)}"
    _post(phone, "/budget/everyday", mode="USUAL")
    _post(phone, url, how="percent", percent="10", answer="save")
    assert _rule(steady, food)[1] is False and _rule(steady, food)[3] == 10
    _post(phone, url, how="percent", percent="12", only="1", answer="save")
    assert _rule(steady, food)[1] is True and _rule(steady, food)[3] == 12
    _post(phone, url, answer="rest")
    assert food not in steady.c.budgets.rules_by_hand(MONTH, schedule=steady.view)


def test_a_six_month_average_stays_six_months(steady, pc):  # noqa: F811
    food = steady.cat(FOOD)
    _post(pc, "/budget/everyday", mode="USUAL")
    steady.c.budgets.set_budget(food, MONTH, "", average_months=6, schedule=steady.view)
    page = pc.get(f"/budget/everyday/category/{food}").text
    assert 'name="months" value="6"' in page and "My 6-month average" in page
    _post(pc, f"/budget/everyday/category/{food}", how="average", months="6", answer="save")
    assert _rule(steady, food)[2] == 6


def test_your_limits_and_everything_else_add_up_to_the_budget(steady, pc, phone):  # noqa: F811
    food = steady.cat(FOOD)
    steady.c.budgets.set_budget(food, MONTH, "3000", schedule=steady.view)
    _post(pc, "/budget/everyday", mode="USUAL")
    everyday = steady.c.forecaster.everyday(MONTH, today())
    mine = everyday_budget.your_limits(steady.c, MONTH, date.fromisoformat(str(today())), everyday)
    assert [row.category_id for row, *_ in mine.own] == [food] and mine.shared.limit == 2000
    assert sum(row.limit for row, *_ in mine.own) + mine.shared.limit == everyday.everyday_plan == 5000
    assert [row.category_id for row in mine.rest] == [steady.cat(SHOP)]
    for client in (pc, phone):
        page = _words(client.get("/budget").text)
        assert "Your limits" in page and "Everything else" in page and "one shared amount" in page


def test_planned_says_what_it_is_made_of_and_every_part_opens(steady, pc):  # noqa: F811
    steady.c.budgets.set_budget(steady.cat(FOOD), MONTH, "3000", schedule=steady.view)
    everyday = steady.c.forecaster.everyday(MONTH, today())
    rows = {row.name: row for row in everyday.left_working.rows}
    assert rows["Your usual, with no limit"].amount == everyday.estimated == 1000 and "Planned" not in rows
    assert everyday.left_working.adds_up and everyday.everyday_left_working().adds_up
    assert f"/budget?month={MONTH}&amp;open_group=all#groups" in pc.get("/budget").text
    assert "Spending by group" in pc.get(rows["Limits and bills"].href.split("#")[0]).text
    assert all(row.href.rstrip("/") != "/budget" for row in rows.values())


def test_the_first_budget_leaves_a_limit_for_this_month_only_as_it_was(steady, pc):  # noqa: F811
    """Its page sends every amount it shows. One set for this month alone became the limit of every month after it."""
    food, budgets = steady.cat(FOOD), steady.c.budgets
    budgets.set_budget(food, "2026-09", "4000", schedule=steady.view)
    budgets.set_budget(food, MONTH, "1500", True, schedule=steady.view)
    budgets.set_income_percentage(steady.cat(SHOP), MONTH, "10")
    before = {m: budgets.rules_by_hand(m, schedule=steady.view) for m in (MONTH, "2027-06")}
    shown = {f"a_{cid}": f"{amount.normalize():,f}" for cid, amount in budgets.one.own(MONTH, schedule=steady.view).items()}
    assert len(shown) == 2
    _post(pc, "/budget/everyday", mode="USUAL", **shown)
    assert budgets.one.rule(MONTH) and {m: budgets.rules_by_hand(m, schedule=steady.view) for m in before} == before
    assert before[MONTH][food][:2] == (1500, True) and before["2027-06"][food][:2] == (4000, False)

"""The budget that sets itself, on the PC (owner, 2026-12-26): the same choices as the phone's page, in the PC's cards."""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from test_one_number_budget import FOOD, SHOP, home, steady  # noqa: F401
from test_one_number_budget_phone import MONTH, _post, _words

from lightning.ui.web import create_app


@pytest.fixture
def pc(steady):  # noqa: F811
    return TestClient(create_app(steady.c), base_url="http://127.0.0.1")


def test_the_budget_is_offered_kept_and_then_shows_what_is_left(steady, pc):  # noqa: F811
    page = _words(pc.get("/budget").text)
    assert "Your budget is ready to keep." in page and "My usual 5,000 % of income" in page and "Keep this budget" in page
    assert _post(pc, "/budget/everyday", mode="USUAL").headers["location"].startswith("/budget?msg=")
    month = _words(pc.get("/budget").text)
    assert "Left this month 5,000" in month and "0 of 5,000 spent" in month and "Food &amp; groceries 0 of 4,000 4,000 left" in month
    assert "Edit plan" not in month
    assert pc.get("/budget?open_group=all", follow_redirects=False).headers["location"] == "/budget/everyday?edit=1"


def test_the_split_is_typed_over_and_a_month_can_differ(steady, pc):  # noqa: F811
    food, shop = steady.cat(FOOD), steady.cat(SHOP)
    page = pc.get(f"/budget/everyday?mode=USUAL&edit=1&a_{food}=4500").text
    assert f'name="a_{food}" value="4,500"' in page and f'name="a_{shop}" value="500"' in page
    _post(pc, "/budget/everyday", mode="USUAL", **{f"a_{food}": "4500"})
    _post(pc, "/budget/everyday", mode="FIXED", value="4800", only="1", **{f"a_{food}": "4500"})
    assert steady.budget().total == 4800 and steady.one.rule(MONTH).mode == "USUAL"
    assert "0 of 4,800 spent Back to 5,000 next month" in _words(pc.get("/budget").text)


def test_one_category_has_its_own_popup(steady, pc):  # noqa: F811
    food = steady.cat(FOOD)
    assert pc.get(f"/budget/everyday/category/{food}", follow_redirects=False).headers["location"] == "/budget/everyday"
    _post(pc, "/budget/everyday", mode="USUAL")
    page = _words(pc.get(f"/budget/everyday/category/{food}").text)
    assert "My average 4,000" in page and "This month only" in page and "Leave outside the budget" in page


def test_limits_set_one_by_one_keep_their_page_and_are_offered_the_switch(steady, pc):  # noqa: F811
    steady.c.budgets.set_budget(steady.cat(FOOD), MONTH, "4000", schedule=steady.view)
    page = _words(pc.get("/budget").text)
    assert "Spent of plan" in page and "Let the budget set itself" in page


def test_the_first_of_a_month_says_what_moved(steady, pc, monkeypatch):  # noqa: F811
    _post(pc, "/budget/everyday", mode="USUAL")
    monkeypatch.setenv("LIGHTNING_TODAY", "2027-01-01")
    page = _words(pc.get("/budget").text)
    assert "January is set." in page and "less than last month" in page and "What moved" in page
    assert _words(pc.get("/budget?month=2026-12").text).count("Was left") == 1

"""The budget that sets itself, on the phone (owner, 2026-12-26): a proposal to keep, three ways with their amounts, one
question on the first of a month, and one category's own amount."""
from __future__ import annotations

import re

import pytest
from test_one_number_budget import FOOD, SHOP, home, steady  # noqa: F401
from test_phone_cash_planning import _phone

MONTH = "2026-12"


def _post(client, url, **data):
    page = client.get("/budget/everyday").text
    token = re.search(r'name="__session" value="([^"]*)"', page).group(1)
    return client.post(url, data={**data, "__session": token}, follow_redirects=False)


def _words(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.split("<main", 1)[-1]).replace("\u2068", "").replace("\u2069", ""))


@pytest.fixture
def phone(steady):  # noqa: F811
    return _phone(steady.c)


def test_spending_offers_the_budget_and_two_taps_keep_it(steady, phone):  # noqa: F811
    page = _words(phone.get("/birdview/expenses").text)
    assert "Your budget is ready" in page and "5,000 a month" in page
    assert _post(phone, "/budget/everyday", mode="USUAL").headers["location"].startswith("/budget?msg=")
    assert steady.budget().total == 5000
    assert "Your budget is ready" not in _words(phone.get("/birdview/expenses").text)
    month = _words(phone.get("/budget").text)
    assert "Left this month" in month and "0 of 5,000 spent" in month and "Change budget" in month


def test_the_three_ways_show_their_amounts_and_nothing_is_saved_by_looking(steady, phone):  # noqa: F811
    page = _words(phone.get("/budget/everyday?mode=PERCENT&value=30").text)
    assert "My usual 5,000 % of income 6,000 Fixed amount 5,000" in page and "30% of 20,000, moves with your salary" in page
    fixed = _words(phone.get("/budget/everyday?mode=FIXED&value=7,000").text)
    assert "Everyday money 7,000 Left to save 13,000" in fixed and "Food & groceries" in fixed.replace("&amp;", "&")
    assert steady.one.rule(MONTH) is None


def test_more_than_the_income_says_by_how_much_and_offers_what_fits(steady, phone):  # noqa: F811
    page = _words(phone.get("/budget/everyday?mode=FIXED&value=23000").text)
    assert "Over your income 3,000" in page and "Make it 20,000" in page
    assert _post(phone, "/budget/everyday", mode="FIXED", value="23000").status_code == 303  # never blocked
    assert steady.budget().total == 23000


def test_a_percent_sign_or_commas_are_understood_and_a_wrong_amount_is_explained(steady, phone):  # noqa: F811
    _post(phone, "/budget/everyday", mode="PERCENT", value="10%")
    assert steady.budget().total == 2000
    _post(phone, "/budget/everyday", mode="FIXED", value="4,500")
    assert steady.budget().total == 4500
    assert "/budget/everyday?mode=PERCENT" in _post(phone, "/budget/everyday", mode="PERCENT", value="150").headers["location"]
    assert steady.budget().total == 4500


def test_a_new_profile_gets_one_choice_not_a_field_for_every_category(home):  # noqa: F811
    client = _phone(home.c)
    for url in ("/budget", "/budget/plan"):
        html = client.get(url).text
        assert "Ready on 1 Jan 2027" in _words(html) and not re.search(r'name="suggest_', html)
    assert "Add your salary" in client.get("/budget/everyday?mode=PERCENT").text
    assert _post(client, "/budget/everyday", mode="FIXED", value="8000").status_code == 303
    assert "0 of 8,000 spent" in _words(client.get("/budget").text)


def test_the_first_of_the_month_says_what_moved_and_asks_before_a_raise(steady, phone):  # noqa: F811
    steady.choose("USUAL")
    steady.spend("2026-12", day=20, FOOD=7000, SHOPPING=100)
    steady.on("2027-01-01")
    page = _words(phone.get("/budget").text)
    assert "January is set" in page and "300 less than last month" in page
    assert "Shopping goes down to 700" in page and "groceries wants 1,000 more" in page
    assert "groceries wants 1,000 more" in _words(phone.get("/birdview/expenses").text)
    _post(phone, "/budget/everyday/rise", category_id=steady.cat(FOOD), answer="keep")
    assert steady.split("2027-01")[FOOD] == 4000 and "wants" not in _words(phone.get("/budget").text)


def test_one_category_with_its_own_amount_the_rest_or_no_limit(steady, phone):  # noqa: F811
    steady.choose("FIXED", "6000")
    shop, url = steady.cat(SHOP), f"/budget/everyday/category/{steady.cat(SHOP)}"
    assert "With the rest" in phone.get(url).text
    _post(phone, url, how="own", amount="2,000")
    assert steady.split() == {FOOD: 4000} and steady.budget().total == 6000
    assert "Your own amount" in phone.get("/budget/everyday").text
    _post(phone, url, how="rest")
    assert steady.split() == {FOOD: 4800, SHOP: 1200}
    _post(phone, url, how="none")
    assert steady.split() == {FOOD: 6000} and shop in steady.c.budgets.one_off_ids()
    _post(phone, url, how="rest")
    assert steady.split() == {FOOD: 4800, SHOP: 1200}


def test_an_own_amount_beside_a_bill_is_the_everyday_part(steady, phone):  # noqa: F811
    steady.rent("300", category="TRANSPORT")
    steady.spend("2026-11", day=9, TRANSPORT=600)
    steady.choose("FIXED", "6000")
    transport = steady.cat("TRANSPORT")
    _post(phone, f"/budget/everyday/category/{transport}", how="own", amount="500")
    assert steady.one.everyday_of(MONTH, transport, schedule=steady.view) == 500
    assert steady.c.forecaster.everyday(MONTH).everyday_plan == 6000


def test_a_one_time_purchase_is_named_and_one_tap_counts_it(steady, phone):  # noqa: F811
    steady.spend("2026-11", day=12, SHOPPING=25000)
    page = phone.get("/budget/everyday").text
    assert "One-time purchases" in page and "Count it" in page
    _post(phone, "/budget/everyday/purchase", transaction_id=re.search(r'name="transaction_id" value="(\d+)"', page).group(1), counted="1")
    assert "Leave it out" in phone.get("/budget/everyday").text


def test_last_months_unpaid_rent_does_not_eat_this_months_budget(steady, phone):  # noqa: F811
    steady.rent("6000")
    steady.choose("FIXED", "5000")
    steady.on("2027-01-01")
    assert steady.c.forecaster.everyday("2027-01").everyday_left == 5000
    assert "Left in limits 5,000" in _words(phone.get("/birdview/expenses").text)


def test_limits_already_set_stay_and_can_switch(steady, phone):  # noqa: F811
    steady.c.budgets.set_budget(steady.cat(FOOD), MONTH, "3000", schedule=steady.view)
    page = _words(phone.get("/budget").text)
    assert "Edit limits" in page and "Let the budget set itself" in page
    assert "Your budget is ready" not in _words(phone.get("/birdview/expenses").text)


def test_the_filled_split_is_typed_over_before_it_is_kept(steady, phone):  # noqa: F811
    food, shop = steady.cat(FOOD), steady.cat(SHOP)
    assert "edit=1" in phone.get("/budget/everyday").text
    page = phone.get(f"/budget/everyday?mode=USUAL&edit=1&a_{food}=4500").text
    assert f'name="a_{food}" value="4,500"' in page and f'name="a_{shop}" value="500"' in page   # the rest makes room
    assert steady.one.rule(MONTH) is None
    _post(phone, "/budget/everyday", mode="USUAL", **{f"a_{food}": "4,500", f"a_{shop}": "500", f"s_{shop}": "500"})
    assert steady.budget().total == 5000 and steady.one.own(MONTH, schedule=steady.view) == {food: 4500}  # shop follows


def test_an_emptied_field_goes_back_with_the_rest(steady, phone):  # noqa: F811
    food = steady.cat(FOOD)
    _post(phone, "/budget/everyday", mode="USUAL", **{f"a_{food}": "4500"})
    _post(phone, "/budget/everyday", mode="USUAL", **{f"a_{food}": ""})
    assert steady.one.own(MONTH, schedule=steady.view) == {} and steady.budget().shares[food] == 4000


def test_a_change_for_this_month_only_says_what_it_goes_back_to(steady, phone):  # noqa: F811
    assert "This month only" not in _words(phone.get("/budget/everyday").text)    # nothing to go back to yet
    _post(phone, "/budget/everyday", mode="USUAL")
    page = _words(phone.get("/budget/everyday?mode=FIXED&value=3000&only=1").text)
    assert "Back to 5,000 next month" in page and "Keep it for December" in page
    assert "this month only" in _post(phone, "/budget/everyday", mode="FIXED", value="3000", only="1").headers["location"].replace("+", " ").replace("%20", " ")
    assert steady.budget().total == 3000 and steady.one.rule(MONTH).mode == "USUAL"
    assert "Back to 5,000 next month" in _words(phone.get("/budget").text)
    assert "Keep it for December" in _words(phone.get("/budget/everyday").text)   # changing it again stays this month's


def test_an_amount_for_this_month_can_be_kept_for_every_month(steady, phone):  # noqa: F811
    food = steady.cat(FOOD)
    _post(phone, "/budget/everyday", mode="USUAL")
    _post(phone, f"/budget/everyday/category/{food}", how="own", amount="4500", only="1")
    assert steady.one.own(MONTH, schedule=steady.view) == {food: 4500} and not steady.one.own("2027-01", schedule=steady.view)
    assert "Some amounts are for this month only" in _words(phone.get("/budget").text)
    _post(phone, "/budget/everyday", mode="USUAL", only="0", **{f"a_{food}": "4500"})
    assert steady.one.own("2027-01", schedule=steady.view) == {food: 4500}


def test_a_wrong_amount_in_the_split_is_explained_and_not_saved(steady, phone):  # noqa: F811
    food = steady.cat(FOOD)
    page = phone.get(f"/budget/everyday?mode=USUAL&edit=1&a_{food}=abc")
    assert page.status_code == 200 and "flash error" in page.text
    assert "/budget/everyday?" in _post(phone, "/budget/everyday", mode="USUAL", **{f"a_{food}": "abc"}).headers["location"]
    assert steady.one.rule(MONTH) is None

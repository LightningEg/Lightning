"""A budget that sets itself (owner, 2026-12-26): one everyday amount from the usual, a share of income or a fixed
amount; it renews by itself, comes down by itself, and never goes up without a yes."""
from __future__ import annotations

import shutil
import sqlite3
from datetime import date
from decimal import Decimal as D

import pytest
from test_journal_area_plans import same, status, uid
from test_journal_finance import devices, groups  # noqa: F401, F811

from lightning.bootstrap import build
from lightning.core.errors import ValidationError
from lightning.database import migrator
from lightning.database.connection import Database
from lightning.database.seed import seed

TODAY, MONTH = date(2026, 12, 2), "2026-12"
FOOD, SHOP, TRANSPORT = "FOOD", "SHOPPING", "TRANSPORT"


class Home:
    """A dummy household: 20,000 a month in, everyday spending typed per test."""

    def __init__(self, c, monkeypatch):
        self.c, self.one, self.env, self.day = c, c.budgets.one, monkeypatch, str(TODAY)
        self.bank = c.accounts.create("Bank", "BANK", "2026-01-01").id
        c.transactions.set_opening_balance(self.bank, D(500000), "2026-01-01")

    def cat(self, name):
        return self.c.categories.get_by_code(f"EXP.PERSONAL.{name}").id

    def on(self, day):
        """Time passes: nothing is recorded ahead of its day."""
        self.day = max(self.day, day)
        self.env.setenv("LIGHTNING_TODAY", self.day)

    def spend(self, month, day=10, **amounts):
        self.on(f"{month}-{day:02}")
        for name, amount in amounts.items():
            self.c.transactions.record_outflow(f"{month}-{day:02}", self.bank, amount, self.cat(name))

    def salary(self, *months, amount=20000):
        income = self.c.categories.get_by_code("EXP.WORK.SALARY").id
        for month in months:
            self.on(f"{month}-01")
            self.c.transactions.record_inflow(f"{month}-01", self.bank, amount, income)

    @property
    def view(self):
        return self.c.schedules.view()

    def choose(self, mode, value=None, month=MONTH):
        return self.c.budgets.choose_amount(month, mode, value, schedule=self.view)

    def budget(self, month=MONTH):
        return self.one.budget(month, schedule=self.view)

    def split(self, month=MONTH):
        return {self.c.categories.get(cid).code.rsplit(".", 1)[-1]: amount for cid, amount in self.budget(month).shares.items()}

    def asking(self, month):
        return {self.c.categories.get(cid).code.rsplit(".", 1)[-1]: share.usual
                for cid, share in self.one.asking(month, schedule=self.view).items()}

    def rent(self, amount="6000", category="HOUSING", payee=None, start="2026-01-05"):
        return self.c.planning.create(kind="BILL", name="Rent", amount=amount, frequency="MONTHLY", start_date=start,
                                      account_id=self.bank, category_id=self.cat(category), counterparty_id=payee)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", str(TODAY))
    home = Home(build(tmp_path / "t.db"), monkeypatch)
    yield home
    home.c.db.close()


@pytest.fixture
def steady(home):
    home.salary("2026-09", "2026-10", "2026-11")
    for month in ("2026-09", "2026-10", "2026-11"):
        home.spend(month, day=2, FOOD=4000, SHOPPING=1000)
    return home


# -------------------------------------------------------------- the three ways
def test_usual_is_the_average_of_the_last_three_completed_months(home):
    for month, food in (("2026-08", 9000), ("2026-09", 3000), ("2026-10", 4000), ("2026-11", 5000), ("2026-12", 700)):
        home.spend(month, day=1, FOOD=food)
    assert home.choose("USUAL").total == 4000 and home.split() == {FOOD: 4000}


def test_a_share_of_income_follows_the_income(steady):
    assert steady.choose("PERCENT", "30").total == 6000
    assert steady.split() == {FOOD: 4800, SHOP: 1200}
    for month in ("2026-12", "2027-01", "2027-02"):
        steady.salary(month, amount=30000)
    assert steady.budget("2027-03").total == 9000


def test_a_share_of_income_needs_an_income(home):
    home.spend("2026-11", day=1, FOOD=4000)
    assert "PERCENT" not in home.one.offers(MONTH, schedule=home.view)
    with pytest.raises(ValidationError):
        home.choose("PERCENT", "20")
    assert home.one.rule(MONTH) is None


def test_a_fixed_amount_stays_whatever_is_spent(steady):
    assert steady.choose("FIXED", "7000").total == 7000 and steady.split() == {FOOD: 5600, SHOP: 1400}
    steady.spend("2026-12", FOOD=20000)
    assert steady.budget("2027-01").total == 7000


@pytest.mark.parametrize(("mode", "value"), [("FIXED", "0"), ("FIXED", "-5"), ("FIXED", "999999999"), ("FIXED", "abc"),
                                             ("PERCENT", "101"), ("PERCENT", "0"), ("OFF", None), ("MAGIC", "3")])
def test_a_wrong_amount_is_refused_and_nothing_is_saved(steady, mode, value):
    with pytest.raises(ValidationError):
        steady.choose(mode, value)
    assert steady.one.rule(MONTH) is None


def test_the_split_adds_up_to_the_total_to_the_pound(steady):
    steady.spend("2026-11", day=3, TRANSPORT=333, HEALTH=777)
    for value in ("5001", "9999", "12345.67"):
        budget = steady.choose("FIXED", value)
        assert sum(budget.shares.values()) == budget.total == D(value)


def test_the_offers_start_near_the_usual(steady):
    offers = steady.one.offers(MONTH, schedule=steady.view)
    assert {mode: offer.total for mode, offer in offers.items()} == {"USUAL": 5000, "PERCENT": 5000, "FIXED": 5000}
    assert offers["PERCENT"].value == 25


# -------------------------------------------------------------- a new profile
def test_a_first_month_recorded_from_its_middle_is_not_a_usual(home):
    home.spend("2026-11", day=15, FOOD=4000)
    assert not home.one.ready(MONTH) and "USUAL" not in home.one.offers(MONTH, schedule=home.view)
    home.spend("2026-12", day=2, FOOD=3000)
    assert home.one.ready("2027-01") and home.one.usual("2027-01", schedule=home.view) == {home.cat(FOOD): 3000}


def test_a_fixed_amount_works_on_day_one_and_splits_itself_later(home):
    assert home.choose("FIXED", "8000").unsplit == 8000
    assert home.c.forecaster.everyday(MONTH).everyday_plan == 8000
    home.spend("2026-12", day=2, FOOD=3000, SHOPPING=1000)
    assert home.c.forecaster.everyday(MONTH).everyday_plan == 8000
    assert home.split("2027-01") == {FOOD: 6000, SHOP: 2000}


def test_a_usual_chosen_before_there_is_one_starts_with_the_first_month(home):
    assert home.choose("USUAL").total == 0
    home.spend("2026-12", day=2, FOOD=3000)
    assert home.budget("2027-01").total == 3000 and home.asking("2027-01") == {}


# -------------------------------------------------------------- the first of the month
def test_the_limit_comes_down_by_itself_and_goes_up_only_with_a_yes(steady):
    steady.choose("USUAL")
    steady.spend("2026-12", day=20, FOOD=7000, SHOPPING=100)  # food now averages 5,000 and shopping 700
    assert steady.split("2027-01") == {FOOD: 4000, SHOP: 700}
    assert {s.before for s in steady.one.moved("2027-01", schedule=steady.view).values()} == {D(1000)}
    assert steady.asking("2027-01") == {FOOD: 5000}
    assert steady.c.budgets.take_rise("2027-01", steady.cat(FOOD), True, schedule=steady.view) == 5000
    assert steady.budget("2027-01").total == 5700 and steady.asking("2027-01") == {}


def test_keep_is_remembered_until_it_rises_again(steady):
    steady.choose("USUAL")
    steady.spend("2026-12", day=20, FOOD=7000, SHOPPING=1000)
    assert steady.c.budgets.take_rise("2027-01", steady.cat(FOOD), False, schedule=steady.view) == 4000
    with pytest.raises(ValidationError):  # answered: a second tap changes nothing
        steady.c.budgets.take_rise("2027-01", steady.cat(FOOD), True, schedule=steady.view)
    steady.spend("2027-01", FOOD=4300, SHOPPING=1000)  # 5,100 on average: the rise already answered
    assert steady.split("2027-02")[FOOD] == 4000 and steady.asking("2027-02") == {}
    steady.spend("2027-02", FOOD=9000, SHOPPING=1000)  # 6,800 on average: a new rise
    assert steady.asking("2027-03") == {FOOD: 6800}


def test_overspending_a_tenth_every_month_never_moves_the_limit(steady):
    steady.choose("USUAL")
    for month in ("2026-12", "2027-01", "2027-02", "2027-03"):
        steady.spend(month, day=20, FOOD=4400, SHOPPING=1000)
    assert steady.split("2027-04") == {FOOD: 4000, SHOP: 1000} and steady.asking("2027-04") == {FOOD: 4400}


def test_a_small_change_moves_nothing(steady):
    steady.choose("USUAL")
    steady.spend("2026-12", day=20, FOOD=3500, SHOPPING=900)
    assert steady.split("2027-01") == {FOOD: 4000, SHOP: 1000}
    assert not steady.one.moved("2027-01", schedule=steady.view)


def test_reading_a_month_writes_nothing(steady):
    steady.choose("USUAL")
    steady.spend("2026-12", day=20, FOOD=7000)
    before = steady.c.db.conn.total_changes
    steady.budget("2027-06"), steady.asking("2027-06"), steady.c.forecaster.everyday("2027-06")
    assert steady.c.db.conn.total_changes == before


# -------------------------------------------------------------- a big purchase
def test_a_big_one_time_purchase_is_left_out_until_it_is_counted(steady):
    steady.spend("2026-11", day=12, SHOPPING=25000)
    [fridge] = steady.one.one_time(MONTH, schedule=steady.view)
    assert (fridge["amount"], fridge["counted"]) == (25000, False)
    assert steady.choose("USUAL").total == 5000
    assert steady.c.budgets.set_purchase_counted(fridge["transaction_id"], True, schedule=steady.view)
    assert not steady.c.budgets.set_purchase_counted(fridge["transaction_id"], True, schedule=steady.view)
    assert steady.choose("USUAL").total == 4000 + 9300
    assert steady.one.one_time(MONTH, schedule=steady.view)[0]["counted"]


def test_the_one_big_shop_of_a_category_with_regular_spending_is_ordinary(home):
    for month in ("2026-09", "2026-10", "2026-11"):
        home.spend(month, day=2, FOOD=4000, HEALTH=900)
    assert home.one.one_time(MONTH, schedule=home.view) == []


# -------------------------------------------------------------- bills
def test_bills_are_apart_and_never_counted_twice(steady):
    item = steady.rent()
    for month in ("2026-09", "2026-10", "2026-11"):  # paid by hand: nobody marked the bill
        steady.spend(month, day=5, HOUSING=6000)
    assert steady.choose("USUAL").total == 5000
    plan = steady.c.budgets.plan_summary(MONTH, schedule=steady.view)
    assert plan["planned"] == 11000 and steady.c.forecaster.everyday(MONTH).everyday_plan == 5000
    steady.on("2026-12-05")
    steady.c.planning.record_payment(item, "2026-12-05", "2026-12-05", "6000", steady.bank)
    steady.spend("2026-12", day=20, FOOD=4000, SHOPPING=1000)
    assert steady.budget("2027-01").total == 5000


def test_everyday_spending_beside_a_bill_in_one_category_is_kept(steady):
    steady.rent("300", category=TRANSPORT)
    for month in ("2026-09", "2026-10", "2026-11"):
        steady.spend(month, day=5, TRANSPORT=300)
        steady.spend(month, day=9, TRANSPORT=500)
    assert steady.choose("USUAL").shares[steady.cat(TRANSPORT)] == 500
    limits = steady.c.budgets.amounts_for(MONTH, schedule=steady.view)
    assert limits[steady.cat(TRANSPORT)][0] == 800  # a limit holds its bills, as one set by hand does


def test_safe_to_spend_moves_with_the_budget(steady):
    steady.choose("FIXED", "5000")
    safe = steady.c.forecaster.forecast().safe_to_spend
    steady.choose("FIXED", "6000")
    assert steady.c.forecaster.forecast().safe_to_spend == safe - 1000


# -------------------------------------------------------------- a category's own amount
def test_an_own_amount_comes_out_of_the_total_first(steady):
    steady.choose("FIXED", "6000")
    steady.c.budgets.set_budget(steady.cat(SHOP), MONTH, "2000", schedule=steady.view)
    assert steady.budget().total == 6000 and steady.split() == {FOOD: 4000}
    assert steady.c.forecaster.everyday(MONTH).everyday_plan == 6000
    steady.c.budgets.set_budget(steady.cat(SHOP), MONTH, "7000", schedule=steady.view)
    assert steady.budget().total == 7000  # more than the budget: the total says so


def test_a_category_with_its_own_amount_never_asks(steady):
    steady.choose("USUAL")
    steady.c.budgets.set_budget(steady.cat(FOOD), MONTH, "3000", schedule=steady.view)
    steady.spend("2026-12", day=20, FOOD=4500)
    steady.spend("2026-12", day=21, FOOD=4500, SHOPPING=1000)
    assert steady.asking("2027-01") == {} and steady.budget("2027-01").total == 5000
    assert steady.split("2027-01") == {SHOP: 2000}


# -------------------------------------------------------------- limits someone already set
def test_limits_set_before_move_into_the_budget_and_share_its_amount(steady):
    food, budgets = steady.cat(FOOD), steady.c.budgets
    budgets.set_budget(food, "2026-10", "2500", schedule=steady.view)
    assert budgets.amounts_for(MONTH, schedule=steady.view)[food][0] == 2500 and steady.budget() is None
    offered = steady.one.preview(MONTH, "USUAL", schedule=steady.view)
    steady.choose("USUAL")
    assert steady.budget().total == offered.total == 5000 and dict(steady.budget().shares) == dict(offered.shares)
    assert budgets.amounts_for(MONTH, schedule=steady.view)[food][0] == 2500
    assert budgets.amounts_for("2026-11", schedule=steady.view)[food][0] == 2500
    steady.c.undo.replay()
    assert budgets.amounts_for(MONTH, schedule=steady.view)[food][0] == 2500 and steady.one.rule(MONTH) is None


def test_stopping_ends_it_from_that_month(steady):
    steady.choose("USUAL")
    steady.c.budgets.stop_amount("2027-01")
    assert steady.budget("2027-01") is None and steady.budget().total == 5000


def test_a_later_choice_replaces_the_one_before(steady):
    steady.choose("USUAL")
    steady.choose("FIXED", "3000")
    assert steady.budget().total == 3000 and steady.budget("2027-05").total == 3000


# -------------------------------------------------------------- for this month only, and typed over
def test_a_budget_for_this_month_only_goes_back_by_itself(steady):
    steady.choose("USUAL")
    steady.c.budgets.choose_amount(MONTH, "FIXED", "3000", only_this_month=True, schedule=steady.view)
    assert steady.budget().total == 3000 and sum(steady.budget().shares.values()) == 3000
    assert steady.one.choice(MONTH).only and steady.one.every_month(MONTH, schedule=steady.view).total == 5000
    steady.spend("2026-12", day=28, FOOD=4000, SHOPPING=1000)
    assert steady.budget("2027-01").total == 5000 and steady.budget("2027-01").mode == "USUAL"
    steady.choose("USUAL")                                           # every month again: the one-month choice is gone
    assert steady.budget().total == 5000 and not steady.one.choice(MONTH).only


def test_this_month_only_needs_a_budget_to_go_back_to(steady):
    with pytest.raises(ValidationError):
        steady.c.budgets.choose_amount(MONTH, "FIXED", "3000", only_this_month=True, schedule=steady.view)
    assert steady.budget() is None


def test_typing_over_one_category_keeps_the_total_and_the_rest_makes_room(steady):
    food, shop = steady.cat(FOOD), steady.cat(SHOP)
    drawn = steady.one.preview(MONTH, "USUAL", None, {food: "4500"}, schedule=steady.view)
    assert (drawn.total, drawn.shares) == (5000, {shop: 500})        # before it is kept, as after
    steady.c.budgets.choose_amount(MONTH, "USUAL", None, {food: "4500"}, schedule=steady.view)
    assert steady.budget().total == 5000 and steady.budget().shares == {shop: 500}
    assert steady.one.own("2027-01", schedule=steady.view) == {food: 4500}   # it stays
    steady.c.budgets.choose_amount(MONTH, "USUAL", None, {food: None}, schedule=steady.view)
    assert steady.budget().shares == {food: 4000, shop: 1000}


def test_an_amount_typed_for_this_month_only_is_gone_next_month(steady):
    food = steady.cat(FOOD)
    steady.choose("USUAL")
    steady.c.budgets.choose_amount(MONTH, "USUAL", None, {food: "4500"}, only_this_month=True, schedule=steady.view)
    assert steady.one.own(MONTH, schedule=steady.view) == {food: 4500} and not steady.one.choice(MONTH).only
    steady.spend("2026-12", day=28, FOOD=4000, SHOPPING=1000)
    assert steady.one.own("2027-01", schedule=steady.view) == {} and steady.budget("2027-01").shares[food] == 4000


def test_a_typed_amount_leaves_the_bills_of_its_category_apart(steady):
    steady.rent("300", category=FOOD, start="2026-12-05")
    food = steady.cat(FOOD)
    steady.c.budgets.choose_amount(MONTH, "USUAL", None, {food: "4500"}, schedule=steady.view)
    assert steady.one.own(MONTH, schedule=steady.view) == {food: 4500}


def test_amounts_typed_above_the_total_raise_it(steady):
    steady.c.budgets.choose_amount(MONTH, "FIXED", "5000", {steady.cat(FOOD): "6000"}, schedule=steady.view)
    assert steady.budget().total == 6000 and not any(steady.budget().shares.values())


def test_keeping_the_choice_in_force_moves_no_limit(steady):
    steady.choose("USUAL")
    for month in ("2026-12", "2027-01", "2027-02"):
        steady.spend(month, day=28, FOOD=6000, SHOPPING=1000)
    asked = steady.asking("2027-03")
    steady.choose("USUAL", month="2027-03")
    assert asked and steady.asking("2027-03") == asked and steady.budget("2027-03").shares[steady.cat(FOOD)] == 4000


# -------------------------------------------------------------- other devices and older profiles
def test_this_month_only_and_typed_amounts_travel_between_devices(devices):  # noqa: F811
    hd, pc = devices
    food = pc.c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    pc.command("budgets.choose_amount", month="2026-09", mode="FIXED", value="4000", only_this_month=False, lines=[])
    pc.sync_with(hd.home)
    one = pc.command("budgets.choose_amount", month="2026-09", mode="FIXED", value="3000", only_this_month=True,
                     lines=[dict(category=uid(pc, "categories", food), amount="1200")])
    pc.sync_with(hd.home)
    assert status(hd, one) == dict(status="accepted", reason="accepted")
    view, there = hd.c.schedules.view(), hd.c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    assert hd.c.budgets.one.budget("2026-09", schedule=view).total == 3000
    assert hd.c.budgets.one.own("2026-09", schedule=view) == {there: 1200} and not hd.c.budgets.one.own("2026-10", schedule=view)
    assert hd.c.budgets.one.budget("2026-10", schedule=view).total == 4000
    same(hd, pc)


def test_the_choice_travels_between_devices(devices):  # noqa: F811
    hd, pc = devices
    food = uid(pc, "categories", pc.c.categories.get_by_code("EXP.PERSONAL.FOOD").id)
    choice = pc.command("budgets.choose_amount", month="2026-09", mode="FIXED", value="4000", only_this_month=False, lines=[])
    pc.sync_with(hd.home)
    assert status(hd, choice) == dict(status="accepted", reason="accepted")
    assert hd.c.budgets.one.budget("2026-09", schedule=hd.c.schedules.view()).total == 4000
    refused = pc.command("budgets.take_rise", month="2026-09", category_id=food, raise_it=True)
    stop = hd.command("budgets.stop_amount", month="2026-10")
    pc.sync_with(hd.home)
    assert status(hd, refused)["status"] != "accepted" and status(hd, stop)["status"] == "accepted"
    assert pc.c.budgets.one.budget("2026-10", schedule=pc.c.schedules.view()) is None
    same(hd, pc)


def test_an_older_profile_upgrades_to_0101_and_keeps_its_limits(monkeypatch, tmp_path):
    old = tmp_path / "migrations_100"
    old.mkdir()
    for path in migrator.MIGRATIONS_DIR.glob("*.sql"):
        if int(path.name[:4]) <= 100:
            shutil.copy(path, old / path.name)
    bundled = migrator.MIGRATIONS_DIR
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", old)
    db = Database(tmp_path / "old.db")
    try:
        migrator.migrate(db)
        seed(db)
        food = db.scalar("SELECT id FROM categories WHERE code='EXP.PERSONAL.FOOD'")
        db.execute("INSERT INTO budgets(category_id,month,amount_e6,created_at,updated_at) VALUES(?,?,?,?,?)",
                   (food, "2026-10", 2500_000000, "2026-10-01", "2026-10-01"))
        before = [dict(r) for r in db.all("SELECT * FROM budgets")]
        monkeypatch.setattr(migrator, "MIGRATIONS_DIR", bundled)
        assert migrator.migrate(db)[0] == "0101_one_number_budget (APPLIED)"
        assert [dict(r) for r in db.all("SELECT * FROM budgets")] == before
        assert db.scalar("SELECT count(*) FROM budget_rules") == 0
        with pytest.raises(Exception):  # an amount needs its value
            db.execute("INSERT INTO budget_rules(month,mode,created_at,updated_at) VALUES('2026-12','FIXED','x','x')")
        assert migrator.migrate(db) == []
    finally:
        db.close()


def test_a_page_after_any_write_reads_the_new_split(steady):
    """The split is kept between pages only while nothing changed, on this connection or another one."""
    c = steady.c
    c.budgets.choose_amount("2026-12", "USUAL", schedule=c.schedules.view())
    before = c.budgets.one.shares("2026-12", schedule=c.schedules.view())
    before.clear()                                              # a caller that edits its copy changes nobody else's
    kept = c.budgets.one.shares("2026-12", schedule=c.schedules.view())
    assert sum(s.amount for s in kept.values()) == D(5000)
    other = sqlite3.connect(c.db.path)
    other.execute("UPDATE budget_rule_limits SET amount_e6=amount_e6+1000000000")
    other.commit()
    other.close()
    assert sum(s.amount for s in c.budgets.one.shares("2026-12", schedule=c.schedules.view()).values()) == D(7000)
    c.db.execute("UPDATE budget_rule_limits SET amount_e6=amount_e6-1000000000")
    assert sum(s.amount for s in c.budgets.one.shares("2026-12", schedule=c.schedules.view()).values()) == D(5000)

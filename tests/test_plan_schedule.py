from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from lightning.core.memo import request_cache
from lightning.planning.schedule import describe
from lightning.planning.schedule_view import (
    PlanSchedule,
    ScheduleSource,
    reserve_goal_needs,
)


class FakeDB:
    def __init__(self):
        self.closed = False
        self.conn = MagicMock()
        self.conn.in_transaction = False
        self.conn.total_changes = 0


class FakeReserves:
    def __init__(self, items):
        self._items = items

    def list_active(self):
        return self._items


class FakePlanning:
    def loan_payments_by_category(self, month: str):
        return {
            "2026-11": {1: Decimal("250.00")},
            "2026-12": {3: Decimal("125.00")},
        }[month]

    def budget_fill_schedule(self, month: str):
        return {2: {"due": f"{month}-10", "amount": Decimal("75.00")}}

    def income_a_month(self):
        return Decimal("4500.00")


@pytest.mark.parametrize(
    ("as_of", "expected_amount"),
    [(date(2026, 11, 1), Decimal("400.00")), (date(2026, 12, 1), Decimal("800.00"))],
)
def test_reserve_goal_needs_calculation_and_filtering(as_of, expected_amount):
    reserves_data = [
        # Emergency funds are excluded from goal needs
        {
            "id": "res-1",
            "name": "Emergency Fund",
            "kind": "EMERGENCY",
            "due_date": "2026-12-01",
            "target": Decimal("2000.00"),
            "allocated": Decimal("500.00"),
        },
        # Planned items linked are excluded
        {
            "id": "res-2",
            "name": "Planned Goal",
            "kind": "GOAL",
            "planned_item_id": "plan-1",
            "due_date": "2026-12-01",
            "target": Decimal("1000.00"),
            "allocated": Decimal("0.00"),
        },
        # Reserves with no due date are excluded
        {
            "id": "res-3",
            "name": "Undated Reserve",
            "kind": "GOAL",
            "due_date": None,
            "target": Decimal("1000.00"),
            "allocated": Decimal("0.00"),
        },
        # Target reached or exceeded needs nothing more
        {
            "id": "res-4",
            "name": "Completed Goal",
            "kind": "GOAL",
            "due_date": "2026-12-01",
            "target": Decimal("1000.00"),
            "allocated": Decimal("1000.00"),
        },
        # Active goal needing funding
        {
            "id": "res-5",
            "name": "Car Goal",
            "kind": "GOAL",
            "due_date": "2026-12-15",
            "target": Decimal("1200.00"),
            "allocated": Decimal("400.00"),
        },
        # Goals due before the requested month are excluded.
        {
            "id": "res-6",
            "name": "Past Goal",
            "kind": "GOAL",
            "due_date": "2026-10-31",
            "target": Decimal("1000.00"),
            "allocated": Decimal("0.00"),
        },
        {
            "id": "res-7",
            "name": "Overfunded Goal",
            "kind": "GOAL",
            "due_date": "2026-12-01",
            "target": Decimal("1000.00"),
            "allocated": Decimal("1100.00"),
        },
    ]

    reserves = FakeReserves(reserves_data)
    # The contribution uses the as-of date, independently of the requested month.
    needs = reserve_goal_needs(reserves, month="2026-11", as_of=as_of)

    assert len(needs) == 1
    goal = needs[0]
    assert goal["id"] == "res-5"
    assert goal["name"] == "Car Goal"
    assert goal["missing"] == Decimal("800.00")
    assert goal["amount"] == expected_amount
    assert goal["due_date"] == "2026-12-15"


def test_plan_schedule_delegation_to_sources(monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-01")
    planning = FakePlanning()
    reserves = FakeReserves(
        [
            {
                "id": "res-car",
                "name": "Car Loan Reserve",
                "kind": "GOAL",
                "due_date": "2026-12-01",
                "target": Decimal("600.00"),
                "allocated": Decimal("0.00"),
            },
            # Keep source order, even when the next goal has an earlier due date.
            {
                "id": "res-trip",
                "name": "Trip Reserve",
                "kind": "GOAL",
                "due_date": "2026-11-30",
                "target": Decimal("120.00"),
                "allocated": Decimal("30.00"),
            },
        ]
    )

    schedule = PlanSchedule(planning, reserves)

    assert schedule.loans("2026-11") == {1: Decimal("250.00")}
    assert schedule.loans("2026-12") == {3: Decimal("125.00")}
    assert schedule.bills("2026-11") == {
        2: {"due": "2026-11-10", "amount": Decimal("75.00")}
    }
    assert schedule.bills("2026-12") == {
        2: {"due": "2026-12-10", "amount": Decimal("75.00")}
    }
    assert schedule.income() == Decimal("4500.00")

    car = {
        "id": "res-car",
        "name": "Car Loan Reserve",
        "missing": Decimal("600.00"),
        "amount": Decimal("300.00"),
        "due_date": "2026-12-01",
    }
    trip = {
        "id": "res-trip",
        "name": "Trip Reserve",
        "missing": Decimal("90.00"),
        "amount": Decimal("90.00"),
        "due_date": "2026-11-30",
    }
    assert schedule.goal_needs("2026-11") == [car, trip]
    assert schedule.goal_needs("2026-12") == [car]
    assert schedule.goal_needs("2027-01") == []


def test_reserve_goal_needs_rounding_across_year_boundary():
    reserves = FakeReserves(
        [
            {
                "id": "res-new-year",
                "name": "New Year Goal",
                "kind": "GOAL",
                "due_date": "2027-01-15",
                "target": Decimal("1000.00"),
                "allocated": Decimal("0.00"),
            }
        ]
    )

    needs = reserve_goal_needs(reserves, "2026-11", as_of=date(2026, 11, 1))
    assert needs == [
        {
            "id": "res-new-year",
            "name": "New Year Goal",
            "missing": Decimal("1000.00"),
            "amount": Decimal("333.33"),
            "due_date": "2027-01-15",
        }
    ]


def test_schedule_source_caching_per_request():
    db = FakeDB()
    planning = FakePlanning()
    reserves = FakeReserves([])
    source = ScheduleSource(planning, reserves)

    # Within an active request_cache scope, identical instance is returned
    with request_cache(db):
        view1 = source.view()
        view2 = source.view()
        assert isinstance(view1, PlanSchedule)
        assert view1 is view2
        assert view1.loans("2026-12") == {3: Decimal("125.00")}

        other_source = ScheduleSource(FakePlanning(), FakeReserves([]))
        other_view = other_source.view()
        assert other_view is not view1
        assert other_source.view() is other_view

    # A later request gets its own view, even with the same source and database.
    with request_cache(db):
        next_view = source.view()
        assert next_view is not view1
        assert source.view() is next_view

    # Outside the cache scope, memo decorator yields fresh instances
    view3 = source.view()
    view4 = source.view()
    assert isinstance(view3, PlanSchedule)
    assert isinstance(view4, PlanSchedule)
    assert view3 is not view4


def _monthly(c, **values):
    food = c.categories.get_by_code("EXP.PERSONAL.UTILITIES").id
    return dict(kind="BILL", name="Rent", amount="1000", frequency="MONTHLY", start_date="2026-05-05",
                category_id=food) | values


@pytest.mark.parametrize("start,paid", [
    ("2026-05-10", ["2026-05-10", "2026-06-10", "2026-07-10"]),
    ("2026-05-25", ["2026-05-25", "2026-06-25", "2026-07-25"]),
    ("2026-06-05", ["2026-06-05", "2026-07-05"]),  # it now starts a month later: May is off the schedule
    ("2026-04-28", ["2026-04-28", "2026-05-28", "2026-06-28"]),
])
def test_a_new_due_day_keeps_every_paid_month_paid(c, setup, monkeypatch, start, paid):
    """Rent moved from the 5th to the 10th: every month already paid was due again, and free cash fell by each."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-07-30")
    bank = setup[0]["cib"].id
    item = c.planning.create(**_monthly(c))
    for month in (5, 6, 7):
        c.planning.record_payment(item, f"2026-{month:02d}-05", f"2026-{month:02d}-05", "1000", bank)
    c.planning.update(item, **_monthly(c, start_date=start))
    shown = c.planning.payments(c.planning.get(item), "2026-07-30")
    assert [p.due_date for p in shown if p.status.value == "PAID"] == paid
    # The dates stay the ones a person acts on: opening one again finds it.
    c.planning.reopen(item, paid[-1])
    assert c.planning.payments(c.planning.get(item), "2026-07-30")[len(paid) - 1].status.value == "DUE"
    # Back to the first day: nothing is lost on the way.
    c.planning.update(item, **_monthly(c))
    assert sum(p.status.value == "PAID" for p in c.planning.payments(c.planning.get(item), "2026-07-30")) == 2


def test_a_loan_keeps_its_paid_part_paid_and_skipped_instalments_on_a_new_day(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-07-30")
    bank = setup[0]["cib"].id
    values = _monthly(c, kind="LOAN", name="Car", payment_count="6", principal="6000")
    item = c.planning.create(**values)
    c.planning.record_payment(item, "2026-05-05", "2026-05-05", "1000", bank)
    c.planning.skip(item, "2026-06-05")
    c.planning.record_payment(item, "2026-07-05", "2026-07-05", "400", bank)
    c.planning.record_payment(item, "2026-07-05", "2026-07-06", "100", bank)
    before = [(p.status, p.still_owed) for p in c.planning.payments(c.planning.get(item), "2999-12-31")]
    c.planning.update(item, **(values | {"start_date": "2026-05-07", "weekend_move": "after"}))
    after = c.planning.payments(c.planning.get(item), "2999-12-31")
    assert [(p.status, p.still_owed) for p in after] == before
    c.planning.update(item, **(values | {"start_date": "2026-05-07"}))
    assert [(p.status, p.still_owed) for p in c.planning.payments(c.planning.get(item), "2999-12-31")] == before


def test_a_quarterly_day_31_survives_a_save(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    item = c.planning.create(**_monthly(c, frequency="QUARTERLY", start_date="2026-08-31"))
    assert c.planning.start_after_paid(item) == "2026-11-30"
    c.planning.update(item, **_monthly(c, frequency="QUARTERLY", start_date="2026-11-30", name="Renamed"))
    saved = c.planning.get(item)
    assert [p.due_date for p in c.planning.payments(saved, "2027-06-30")] == ["2026-11-30", "2027-02-28", "2027-05-31"]
    assert describe(saved) == "Every 3 months on day 31"

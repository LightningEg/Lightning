"""The amounts on Target allocation are followed together, so they add up and land on the targets (owner, 2026-12-25: they were
each worked out alone, and doing all three overshot)."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from lightning.investments.report import allocation_plan, moves_to_targets

LOW, MEDIUM, HIGH = "Low risk", "Medium risk", "High risk"


def test_the_owners_screen_now_balances():
    held = {LOW: D(110376), MEDIUM: D(110295), HIGH: D(29730)}
    targets = {LOW: D(30), MEDIUM: D(30), HIGH: D(40)}
    moves = [r["adjust"] for r in allocation_plan(held, targets, [LOW, MEDIUM, HIGH])["rows"]]
    assert moves == [-35255, -35174, 70429]  # it said take out 50,365 and 50,250, and invest 117,384
    after = {b: held[b] + m for b, m in zip(held, moves)}
    assert sum(after.values()) == sum(held.values())
    assert all(abs(after[b] / sum(after.values()) * 100 - t) < D("0.01") for b, t in targets.items())


@pytest.mark.parametrize("held, targets", [
    ({LOW: D("100.50"), HIGH: D("0.49")}, {LOW: D(0), HIGH: D(100)}),              # a 0% target empties the level
    ({LOW: D("33.33"), MEDIUM: D("33.33"), HIGH: D("33.35")}, {LOW: D(20), MEDIUM: D(25), HIGH: D(55)}),
    ({LOW: D("12345678.91")}, {LOW: D("33.3"), MEDIUM: D("33.3"), HIGH: D("33.4")}),  # nothing held yet in two of them
    ({LOW: D("0.50"), MEDIUM: D("0.50")}, {HIGH: D(100)}),                         # less than a pound in each
    ({LOW: D(500), "Other": D(500)}, {LOW: D(100)}),                               # held with no target: 0%
])
def test_moves_add_up_to_zero_and_never_take_more_than_is_held(held, targets):
    moves = moves_to_targets(held, targets)
    assert moves and sum(moves.values()) == 0
    assert all(m == int(m) and held.get(b, D(0)) + m >= 0 for b, m in moves.items())
    total = sum(held.values())
    assert all(abs(held.get(b, D(0)) + m - targets.get(b, D(0)) * total / 100) <= len(moves) for b, m in moves.items())


def test_on_target_moves_nothing_and_there_is_no_amount_without_a_whole_plan():
    assert set(moves_to_targets({LOW: D(300), HIGH: D(700)}, {LOW: D(30), HIGH: D(70)}).values()) == {D(0)}
    assert moves_to_targets({}, {LOW: D(30), HIGH: D(70)}) == {}
    assert moves_to_targets({LOW: D(300)}, {LOW: D(30)}) == {}
    assert moves_to_targets({LOW: D(300)}, {}) == {}

"""Target allocation with no selling (owner, 2026-12-25: "a toggle of sell or no sell"): only new money goes in, spread across
the gaps or to the biggest gap first."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from lightning.investments.report import PLANNER_MODES, new_money_to_targets, split_new_money, suggest_contributions

LOW, MEDIUM, HIGH = "Low risk", "Medium risk", "High risk"
TARGETS = {LOW: D(30), MEDIUM: D(30), HIGH: D(40)}
OWNER = {LOW: D(110376), MEDIUM: D(110295), HIGH: D(29730)}
TWO_BEHIND = {LOW: D(137700), MEDIUM: D(65100), HIGH: D(47600)}


@pytest.mark.parametrize("mode", PLANNER_MODES)
def test_the_least_new_money_lands_on_every_target_and_one_less_does_not(mode):
    needed = new_money_to_targets(OWNER, TARGETS)
    assert needed == 117519
    done = split_new_money(OWNER, TARGETS, needed, mode)
    assert done["split"] == {MEDIUM: D(81), HIGH: D(117438)} and round(done["on_after"], 4) == 100
    assert split_new_money(OWNER, TARGETS, needed - 100, mode)["on_after"] < 100


def test_too_little_money_goes_only_to_what_is_behind_and_says_how_close_it_gets():
    for mode in PLANNER_MODES:  # one level behind: both ways are the same
        some = split_new_money(OWNER, TARGETS, D(10000), mode)
        assert some["split"] == {HIGH: D(10000)} and some["behind"] == [HIGH]
        assert (round(some["on_before"]), round(some["on_after"])) == (72, 75)
    spread, biggest = (split_new_money(TWO_BEHIND, TARGETS, D(10000), mode) for mode in PLANNER_MODES)
    assert spread["split"] == {MEDIUM: D(1871), HIGH: D(8129)} and biggest["split"] == {HIGH: D(10000)}
    assert spread["behind"] == biggest["behind"] == [MEDIUM, HIGH]
    assert all(sum(x["after"].values()) == pytest.approx(D(100)) for x in (spread, biggest))


def test_when_new_money_alone_cannot_do_it():
    assert new_money_to_targets({LOW: D(500), HIGH: D(500)}, {LOW: D(0), HIGH: D(100)}) is None  # a 0% target needs a sale
    assert new_money_to_targets({LOW: D(500), "Other": D(5)}, {LOW: D(100)}) is None             # held without a target
    assert new_money_to_targets(OWNER, {LOW: D(30)}) is None                                      # targets are not whole


def test_nothing_held_or_already_there_needs_nothing():
    assert new_money_to_targets({}, TARGETS) == 0
    assert new_money_to_targets({LOW: D(30), MEDIUM: D(30), HIGH: D(40)}, TARGETS) == 0
    first = split_new_money({}, TARGETS, D(1000), "prorata")
    assert first["split"] == {LOW: D(300), MEDIUM: D(300), HIGH: D(400)} and first["on_before"] is None and first["on_after"] == 100


@pytest.mark.parametrize("mode", PLANNER_MODES)
@pytest.mark.parametrize("amount", ["0.01", "0.05", "7", "333.33", "1000000"])
def test_every_split_adds_up_and_takes_nothing_out(mode, amount):
    for held in (OWNER, TWO_BEHIND, {HIGH: D("0.01")}):
        split = suggest_contributions(held, TARGETS, D(amount), mode)
        assert sum(split.values()) == D(amount) and all(x > 0 for x in split.values())
        whole = split_new_money(held, TARGETS, D(amount), mode)["split"]
        assert sum(whole.values()) == D(amount) and all(x > 0 for x in whole.values())

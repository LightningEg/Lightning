"""Target allocation on the phone (owner, 2026-12-25): level by level, with "a toggle of sell or no sell" and two ways to split
new money. Selling moves add up to zero; without selling nothing says to take money out."""
from __future__ import annotations

import re
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.core.errors import LightningError
from lightning.investments.report import allocation_plan
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import targets as screen
from lightning.ui.web import create_app
from tests.test_fewer_taps import _as_phone

LOW, MEDIUM, HIGH = "Low risk", "Medium risk", "High risk"
MIX = {LOW: D(30), MEDIUM: D(30), HIGH: D(40)}
OWNER = {LOW: 110376, MEDIUM: 110295, HIGH: 29730}
TWO_BEHIND = {LOW: 137700, MEDIUM: 65100, HIGH: 47600}


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        patch.setenv("LIGHTNING_TODAY", "2026-10-04")
        c = build(tmp_path_factory.mktemp("targets") / "t.db")
        load_mohab_2026(c)
        app = create_app(c)
        mount_phone(app)
        yield TestClient(_as_phone(app))
        c.db.close()


class Fake:
    """The settings and targets the screen reads, over a plan of plain values."""
    def __init__(self, held, targets, **settings):
        self.held, self.targets, self.saved = held, dict(targets), dict(settings)
        self.settings = self.investments = self

    def get(self, key, default=None):
        return self.saved.get(key, default)

    def set(self, key, value):
        self.saved[key] = value

    def target_weights(self):
        return dict(self.targets)

    def set_target_weight(self, name, share):
        self.targets[name] = share

    def clear_target_weight(self, name):
        self.targets.pop(name, None)


@pytest.fixture
def made(monkeypatch):
    def plan(c):
        built = allocation_plan({k: D(v) for k, v in c.held.items() if v}, c.targets, [LOW, MEDIUM, HIGH])
        for r in built["rows"]:
            r["holdings"] = [{"asset_id": i, "name": f"{r['name']} {i}", "value": D(1)} for i in range(7 if r["value"] else 0)]
        return built | {"counted": 7}
    monkeypatch.setattr(screen, "target_plan", plan)
    return Fake


def _moves(built):
    return [r["move"] for r in built["levels"]]


def test_can_sell_moves_what_is_owned_and_adds_up_to_zero(made):
    built = screen.build(made(OWNER, MIX))
    assert built["state"] == "sell" and sum(_moves(built)) == 0
    assert built["into"] == [HIGH] and built["out"] == [LOW, MEDIUM] and built["hero"] == built["levels"][2]["move"]


def test_no_selling_never_takes_out_and_says_what_it_needs(made):
    c = made(OWNER, MIX, investment_targets_sell="0")
    need = screen.build(c)
    assert need["state"] == "need" and need["hero"] == sum(_moves(need)) == 117519 and min(_moves(need)) == 0
    assert [r["then"] for r in need["levels"]] == [30, 30, 40] and need["on"][1] == 100
    some = screen.build(c, "10,000")
    assert some["state"] == "place" and _moves(some) == [0, 0, 10000] and some["on"] == (72, 75) and not some["modes"]


def test_the_two_ways_to_split_show_only_when_two_levels_are_behind(made):
    c = made(TWO_BEHIND, MIX, investment_targets_sell="0")
    assert not screen.build(c)["modes"]   # the full amount: both ways are the same
    assert screen.build(c, "10000")["modes"] and _moves(screen.build(c, "10000")) == [0, 1871, 8129]
    screen.remember(c, "", "fill_gaps")
    assert _moves(screen.build(c, "10000")) == [0, 0, 10000]
    screen.remember(c, "1", "nonsense")
    assert c.saved == {"investment_targets_sell": "1", "investment_planner_mode": "fill_gaps"}


@pytest.mark.parametrize("sell", ["1", "0"])
def test_the_other_states(made, sell):
    def state(held, targets, typed=""):
        return screen.build(made(held, targets, investment_targets_sell=sell), typed)["state"]
    assert state({}, MIX) == "empty" and state(OWNER, {}) == "unset" and state(OWNER, {LOW: D(30)}) == "unset"
    assert state({LOW: 30, MEDIUM: 30, HIGH: 40}, MIX) == "done"
    assert state(OWNER, {LOW: D(0), MEDIUM: D(0), HIGH: D(100)}) == ("sell" if sell == "1" else "stuck")


@pytest.mark.parametrize("typed", ["abc", "0", "-5", "0.4"])
def test_a_wrong_amount_is_said_not_used(made, typed):
    built = screen.build(made(OWNER, MIX, investment_targets_sell="0"), typed)
    assert built["error"] and built["state"] == "need"


def test_a_level_shows_five_then_other(made):
    r = screen.build(made(OWNER, MIX))["levels"][0]
    assert len(r["holdings"]) == 5 and r["rest"] == 2
    assert len(screen.level(made(OWNER, MIX), LOW)["holdings"]) == 7 and screen.level(made(OWNER, MIX), "Else") is None


@pytest.mark.parametrize("held, targets", [({}, {}), (OWNER, {}), (OWNER, MIX), (OWNER, {LOW: D(30)}),
                                           (OWNER, {LOW: D("33.3"), MEDIUM: D("33.3"), HIGH: D("33.4")}), (OWNER, {LOW: D(20), MEDIUM: D(20), HIGH: D(20)})])
def test_the_editor_always_opens_on_100(made, held, targets):
    rows = screen.editor(made(held, targets))["rows"]
    assert sum(D(r["share"]) for r in rows) == 100
    if sum(targets.values()) == 100:
        assert [D(r["share"]) for r in rows] == list(targets.values())


def test_saving_takes_all_three_or_none(made):
    c = made(OWNER, MIX)
    with pytest.raises(LightningError, match="100%"):
        screen.save(c, {"low": "50", "medium": "50", "high": "10"})
    assert c.targets == MIX
    screen.save(c, {"low": "0", "medium": "45.5", "high": "54.5"})
    assert list(c.targets.values()) == [D(0), D("45.5"), D("54.5")]
    screen.save(c, {"clear": "1"})
    assert c.targets == {}


def test_the_page_remembers_the_switch_and_never_says_take_out_without_selling(sample):
    page = lambda path="/investments/targets": sample.get(path).text.split("<main", 1)[1]  # noqa: E731
    token = re.search(r'name="__session" value="([^"]*)"', page()).group(1)
    post = lambda path, **data: sample.post(path, data={"__session": token, **data})  # noqa: E731
    saved = post("/investments/targets/all", low="30", medium="30", high="40")
    assert "Targets saved." in saved.text
    post("/investments/targets/view", sell="1")
    assert "put in" in page() and "move out" in page()
    post("/investments/targets/view", sell="0")
    assert "move out" not in page() and "New money to reach your targets" in page()
    assert "Your new money" in page("/investments/targets?amount=10000")
    post("/investments/targets/view", sell="1")
    assert "must add up to 100%" in post("/investments/targets/all", low="30", medium="30", high="30").text

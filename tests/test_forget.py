"""NF-12BG: Forget on To do, one row or a whole group (owner, 2026-12-30: "we always need a forget button")."""
import json
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from lightning.ui.i18n import translate
from lightning.workflows import todo
from lightning.workflows.review import FORGOTTEN, ReviewInbox, change_id

from tests.test_one_list import DAY, _client, sample  # noqa: F401  the sample year, on the same day


def _keys(rows):
    return {row.key for row in rows}


def test_forget_all_clears_a_group_in_one_save(sample):  # noqa: F811
    phone, before = _client(sample, True), todo.build(sample, DAY)
    group = next(g for g in before.idea_groups if len(g.rows) > 1)
    records = sample.db.scalar("SELECT COUNT(*) FROM transactions")
    page = phone.get("/todo").text
    assert f"Forget all {len(group.rows)}<" in page and "Forgotten" not in page
    after = phone.post("/todo/visibility", data={"action": "dismiss", "key": [r.key for r in group.rows], "back": "/todo"}).text
    assert f"Forgot {len(group.rows)} things" in after and "Bring back" in after
    now = todo.build(sample, DAY)
    assert _keys(now.dismissed) == _keys(group.rows) and _keys(now.rows) == _keys(before.rows) - _keys(group.rows)
    assert sample.db.scalar("SELECT COUNT(*) FROM transactions") == records


def test_one_undo_brings_the_whole_group_back(sample):  # noqa: F811  on one connection, as the app runs: the undo log is the connection's own
    before = todo.build(sample, DAY)
    group = next(g for g in before.idea_groups if len(g.rows) > 1)
    assert todo.set_dismissed(sample, DAY, [r.key for r in group.rows], True) == len(group.rows)
    sample.undo.replay()
    assert todo.build(sample, DAY) == before


def test_the_pc_forgets_a_group_too(sample):  # noqa: F811
    pc, before = _client(sample, False), todo.build(sample, DAY)
    group = next(g for g in before.review_groups if len(g.rows) > 1)
    assert f"Forget all {len(group.rows)}<" in pc.get("/todo").text
    after = pc.post("/todo/visibility", data={"action": "dismiss", "key": [r.key for r in group.rows]}).text
    assert "Forgotten" in after and _keys(todo.build(sample, DAY).dismissed) == _keys(group.rows)


def test_a_forgotten_bill_is_this_due_date_only_and_still_owed(sample):  # noqa: F811
    row = next(r for r in todo.build(sample, DAY).rows if r.kind == "bill")
    owed = sample.planning.what_you_owe(DAY).bills_due_items
    todo.set_dismissed(sample, DAY, row.key, True)
    assert sample.planning.what_you_owe(DAY).bills_due_items == owed
    assert replace(row, amount=Decimal(1)).key == row.key                       # part of it paid: still forgotten
    assert replace(row, href=row.href.replace("2026-1", "2027-1")).key != row.key   # the next one asks again


def test_an_idea_stays_forgotten_when_its_figures_and_month_change():
    idea = todo.TodoRow("other", "This month's plan", "Plan less", "/budget?month=2026-10", amount=Decimal(100), group="suggestion", review_id="a")
    assert replace(idea, amount=Decimal(300), href="/budget?month=2026-11", review_id="b").key == idea.key
    wrong = replace(idea, kind="prices", group="review")
    assert replace(wrong, review_id="b").key != wrong.key                       # a missing or old figure returns when it changes


def test_an_idea_that_goes_and_comes_back_is_still_forgotten(sample, monkeypatch):  # noqa: F811
    build = todo.build
    idea, other = [r for r in build(sample, DAY).ideas if not r.parts][:2]
    todo.set_dismissed(sample, DAY, idea.key, True)
    gone = lambda c, day: replace(build(c, day), dismissed=())  # noqa: E731
    monkeypatch.setattr(todo, "build", gone)
    todo.set_dismissed(sample, DAY, other.key, True)
    monkeypatch.setattr(todo, "build", build)
    assert {idea.key, other.key} <= _keys(build(sample, DAY).dismissed)


def test_what_comes_after_a_forgotten_message_is_counted_alone(c):
    day = date(2026, 10, 20)
    row = lambda rows: next(r for r in rows if r.when.endswith(("kept for you",)))  # noqa: E731
    keep = lambda *texts: c.settings.set("sms_unread", json.dumps([{"id": t, "text": f"{t} EGP 50", "reason": "x"} for t in texts]))  # noqa: E731
    keep("a", "b", "c")
    first = row(todo.build(c, day).rows)
    assert first.count == 3
    todo.set_dismissed(c, day, first.key, True)
    assert row(todo.build(c, day).dismissed).count == 3
    keep("b", "c", "d")                                                         # one was dealt with on its page, one arrived
    now = todo.build(c, day)
    assert (row(now.rows).count, row(now.dismissed).count) == (1, 2)
    assert not [i for i in ReviewInbox(c).items(day) if i.get("parts") and "3" in i["detail"]]
    todo.set_dismissed(c, day, row(now.dismissed).key, False)
    assert row(todo.build(c, day).rows).count == 3


def test_a_row_hidden_before_forget_stays_hidden_and_comes_back(sample):  # noqa: F811
    row = next(r for r in todo.build(sample, DAY).rows if r.key != r.was)
    sample.settings.set(FORGOTTEN, row.was)
    assert row in todo.build(sample, DAY).dismissed
    todo.set_dismissed(sample, DAY, row.key, False)
    assert row in todo.build(sample, DAY).rows and not sample.settings.get(FORGOTTEN)


def test_a_change_in_the_plan_is_known_without_its_figures():
    item = {"glance": {"name": "Groceries", "when": "over plan 2 months"}, "href": "/budget/move?month=2026-10&to=3&from=4&amount=100"}
    assert change_id(item) == change_id(dict(item, href="/budget/move?month=2026-10&to=3&from=9&amount=250"))
    assert change_id(item) != change_id(dict(item, href="/budget/move?month=2026-11&to=3&from=4&amount=100"))


@pytest.mark.parametrize("words", ["Forgot 1 thing", "Forgot 2 things", "Forgot 5 things", "Forgot 12 things", "It is back on the list"])
def test_the_message_is_arabic(words):
    said = translate(words, "ar")
    assert not any("a" <= letter.lower() <= "z" for letter in said)

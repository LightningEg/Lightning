"""NF-12AR2-4 (r43 F3, F4): Budget says where unused room goes (from Carryover), answers Can I afford this? on PC and
phone, and covers an overspend in one tap from the named suggestion, Other source opening every option."""
from __future__ import annotations

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app


def _client(c, phone=False):
    app = create_app(c)
    if not phone:
        return TestClient(app)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone)


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-12")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


@pytest.mark.parametrize("phone", [False, True])
def test_the_unspent_line_follows_the_carryover_setting(mohab, phone):
    # r58 P2: the phone says the rule in plain words; the PC keeps the full sentence.
    none, every, some = ((r"Unused money</bdi></b><small>Stays in your accounts", r"Unused money</bdi></b><small>Moves to next month",
                          r"\d+ categories move it to next month") if phone else
                         (r"stays in your accounts; next month starts from its plan",
                          r"carries into next month’s limits, and so does overspending", r"\d+ of \d+ categories carry unused room"))
    html = _client(mohab, phone).get("/budget").text
    assert re.search(none, html)
    assert ('href="/settings?section=budget">' if phone else 'href="/settings?section=budget">Change it<') in html
    tracked = mohab.budgets.amounts_for("2026-10", schedule=mohab.schedules.view())
    mohab.budgets.set_carryover("2026-10", {cid: True for cid in tracked}, schedule=mohab.schedules.view())
    assert re.search(every, _client(mohab, phone).get("/budget").text)
    first = next(iter(tracked))
    mohab.budgets.set_carryover("2026-10", {first: False}, schedule=mohab.schedules.view())
    assert re.search(some, _client(mohab, phone).get("/budget").text)


@pytest.mark.parametrize("phone", [False, True])
def test_can_i_afford_this_answers_on_budget(mohab, phone):
    browser = _client(mohab, phone)
    # V2 (2026-12-23): on the phone the question is asked on Home and Plan; Budget only shows an answer it was asked for
    assert ('class="budget-afford"' in browser.get("/budget").text) == (not phone) and "afford-answer" not in browser.get("/budget").text
    html = browser.get("/budget", params={"afford": "8000"}).text
    answer = html[html.index('class="afford-answer'):][:600]
    assert re.search(r"Yes\. You keep [\d,]+ safe to spend today\.", answer)    # one verdict, whole EGP
    link = ('href="/plan/scenarios?what=purchase&amp;purchase=8000&amp;return_to=%2Fbudget"' if phone   # IV-11X: Plan's what-if page
            else 'href="/plan?afford=8000#afford-h"')
    assert link in answer                                                       # date and account choices there
    assert "Type an amount above zero." in browser.get("/budget", params={"afford": "abc"}).text


def _overspend_eating_out(c):
    eating = c.db.scalar("SELECT id FROM categories WHERE name = ?", ("Eating out",))
    c.transactions.record_outflow("2026-10-11", 1, 3000, eating, counterparty="Talabat")


def test_an_overspend_is_covered_in_one_tap(mohab):
    _overspend_eating_out(mohab)
    browser = _client(mohab)
    html = browser.get("/budget").text
    row = html[html.index("Eating out is"):][:2500]
    form = row[row.index('<form method="post" action="/budget/move"'):row.index("</form>")]
    fields = dict(re.findall(r'name="([a-z_]+)" value="([^"]*)"', form))
    assert "Move" in form and "from" in form and fields["cover_choice"]
    assert "Other source" in row and "cover=1" in row                         # every option, one link away
    browser.post("/budget/move", data=fields)
    view = mohab.budgets.month_view("2026-10", schedule=mohab.schedules.view())
    eating = next(line for s in view.sections for line in s.lines if line.name == "Eating out")
    assert not eating.over
    assert "Eating out is" not in browser.get("/budget").text


def test_a_dismissed_overspend_stays_dismissed(mohab):
    """The one-tap action is not part of the row's identity, so an earlier dismissal still holds."""
    from lightning.workflows.review import ReviewInbox
    _overspend_eating_out(mohab)
    rows = [r for r in ReviewInbox(mohab).changes(date(2026, 10, 12)) if r.get("overspend_id")]
    assert rows and all("confirm" in r and "post" not in r for r in rows)

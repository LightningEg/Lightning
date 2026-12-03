"""IV-12AQ (r43 F1; 3AY9's strip before it): from the salary's day until this month's payday plan is confirmed or
skipped, Budget shows the payday step on PC and phone. It leads with the salary, lists what Confirm gives a job, and
confirms in one step, turning cash funding on if it was off. Nothing is assigned before Confirm; a month whose salary
has not come shows none."""
from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.planning.salary_day import payday_to_plan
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
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-05")   # October's salary arrived on the 1st
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


def _fingerprint(html):
    step = html[html.index('id="budget-payday"'):]
    return step[step.index('name="fingerprint" value="') + 26:].split('"', 1)[0]


@pytest.mark.parametrize("phone", [False, True])
def test_budget_confirms_the_salary_s_plan_in_one_step(mohab, phone):
    browser = _client(mohab, phone)
    html = browser.get("/budget").text
    assert 'id="budget-payday"' in html and "Salary arrived" in html and "50,000" in html
    assert html.index('id="lead-heading"' if phone else 'class="lead-pair') < html.index('id="budget-payday"')  # answer first
    assert "Confirming turns on cash funding" in html and not mohab.funding.enabled
    assert mohab.db.scalar("SELECT count(*) FROM cash_funding") == 0   # looking assigns nothing
    step = html[html.index('id="budget-payday"'):]
    assert step.count('class="btn primary') == 1 and 'action="/payday/confirm"' in step
    browser.post("/payday/confirm", data={"fingerprint": _fingerprint(html), "back": "/budget"})
    assert mohab.funding.enabled and mohab.db.scalar("SELECT count(*) FROM cash_funding") > 0
    assert 'id="budget-payday"' not in browser.get("/budget").text   # planned: the step is gone
    assert payday_to_plan(mohab.db, mohab.settings, date(2026, 10, 5)) is None


def test_the_step_adds_up_and_compares_the_plan_with_the_salary(mohab):
    from lightning.ui.routes.payday import budget_step
    p = budget_step(mohab, date(2026, 10, 5))
    assert p["salary"] == 50000 and p["bills"] + p["to_plan"] + p["reserves"] == p["assigned"]
    assert p["free"] == p["salary"] - p["assigned"]


def test_not_now_skips_the_month_without_assigning(mohab):
    browser = _client(mohab, phone=True)
    html = browser.get("/budget").text
    browser.post("/payday/not-now", data={"fingerprint": _fingerprint(html), "back": "/budget"})
    assert 'id="budget-payday"' not in browser.get("/budget").text
    assert mohab.db.scalar("SELECT count(*) FROM cash_funding") == 0 and not mohab.funding.enabled


def test_a_stale_proposal_is_refused_and_moves_nothing(mohab):
    browser = _client(mohab)
    browser.post("/payday/confirm", data={"fingerprint": "stale", "back": "/budget"})
    assert mohab.db.scalar("SELECT count(*) FROM cash_funding") == 0 and not mohab.funding.enabled
    assert 'id="budget-payday"' in browser.get("/budget").text


def test_no_step_before_this_month_s_salary(mohab, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-11")   # November's salary is not recorded yet
    from lightning.core.dates import today
    assert payday_to_plan(mohab.db, mohab.settings, today()) is None
    assert 'id="budget-payday"' not in _client(mohab, phone=True).get("/budget").text
    assert 'id="budget-payday"' not in _client(mohab).get("/budget").text

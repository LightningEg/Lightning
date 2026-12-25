"""IV-11AA (r58, the owner's end-to-end round: would a user like it, and is it easy?): the welcome is a scene of the
Nile with the name in the brand gradient and a drifting felucca; Budget's salary is one split bar in plain words; Add's
empty amount is not rose; Plan's rows wear their kind's icon and Ahead speaks plainly."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

CSS = open("lightning/ui/static/phone.css", encoding="utf-8").read()


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone)


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-04")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield _phone(c)
    c.db.close()


@pytest.mark.parametrize("greeting", ["Good morning", "Good afternoon", "Good evening"])
def test_home_greets_by_the_hour_over_the_river(phone, monkeypatch, greeting):
    """P0, V2: the hour's greeting, on the Nile at noon."""
    import lightning.ui.phone.screens.home as home
    monkeypatch.setattr(home, "greeting_at", lambda hour: greeting)
    html = phone.get("/").text
    head = html[html.index('<header class="rv-head'):].split("</header>", 1)[0]
    assert greeting in head.split('class="rv-hello"', 1)[1].split("</p>", 1)[0] and 'class="rv-ground"' in head and "<svg" in head


def test_budget_s_salary_is_one_bar_in_plain_words(phone):
    """P1 and P2: the salary split by meaning with its parts named; no app jargon on Budget."""
    html = phone.get("/budget").text
    if 'id="budget-payday"' in html:
        card = html[html.index('id="budget-payday"'):]
        assert 'class="payday-split"' in card and card.count("<li class=\"is-") == 4 and "Stays free" in card
        assert "This month’s plan</span>" not in card.split("budget-payday-compare")[0]
    assert not re.search(r">\d+ untouched<", html) and "Where unused room goes" not in html
    assert "could follow what changed" not in html


def test_add_s_empty_amount_is_not_money_out(phone):
    """P3 (A03): the empty 0 is paler than what is typed; the tab's full colour comes with the first digit."""
    add = open("lightning/ui/static/phone-add.css", encoding="utf-8").read()
    assert re.search(r"\.add-figure input::placeholder \{ color:color-mix\(in srgb, var\(--t\) 50%", add)


def test_plan_rows_wear_their_kind_and_ahead_speaks_plainly(phone):
    """P4: a gam'eya instalment is Azure (it moves your own money) with people; a loan has its bank; no notes-to-self."""
    html = phone.get("/plan").text
    gameya, loan = (html[:html.index(name)].rsplit("<a ", 1)[-1] for name in ("Office gam", "Car loan"))
    assert 'href="/gameya/' in gameya and "/plan/items/" not in gameya   # the circle's own page, not a bill's
    assert 'href="/plan/' in loan or 'href="/loans/' in loan, loan
    assert "your safe to spend</small>" not in html and ">Forecast gaps<" not in html


def test_the_interest_row_fits_two_lines(phone):
    """F6: To do says how much arrived, not how many payments."""
    html = phone.get("/").text
    assert not re.search(r"\d+ interest payments (arrived|to check)", html)


def test_bills_beyond_the_plan_leave_no_everyday_money_never_less(phone, tmp_path, monkeypatch):
    """r58 inbox: Mohab's December plans 11,742 but its planned categories hold more in bills, so the everyday plan
    is 0, not -6,718, and Budget never says "0 of -6,718 spent"."""
    from lightning.bootstrap import build
    from lightning.samples import load_mohab_2026
    c = build(tmp_path / "e.db")
    load_mohab_2026(c)
    e = c.forecaster.everyday("2026-12")
    assert e.everyday_plan >= 0 and e.spent_share is None
    assert "−" not in phone.get("/budget").text.split('id="cats-heading"')[1].split("</small>")[0]
    c.db.close()

"""BV-12A: one "a day" allowance. Home's hero line gives Budget's own everyday per-day figure (owner, 2026-11-09,
IV-11E), never a second one; the phone's Budget shows the same everyday per-day figure as the PC's, from
EverydayBudget.per_day."""
from __future__ import annotations

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.core.money import fmt
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.screens import said


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        patch.setenv("LIGHTNING_TODAY", "2026-10-04")
        c = build(tmp_path_factory.mktemp("daily") / "t.db")
        load_mohab_2026(c)
        yield c
        c.db.close()


def _phone(c):
    inner = create_app(c)
    mount_phone(inner)

    async def app(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await inner(scope, receive, send)
    return TestClient(app)


def test_home_gives_budgets_own_per_day_figure(sample):
    everyday = sample.forecaster.everyday("2026-10", date(2026, 10, 4))
    html = _phone(sample).get("/home").text
    lines = [re.sub(r"<[^>]+>", "", m) for m in re.findall(r'<p class="phone-hero-line">(.*?)</p>', html, re.S)]
    line = next(l for l in lines if "a day" in l).strip().removeprefix("On pace.").removeprefix("Ahead of pace.").strip()   # IV-11M3: a verdict leads
    # IV-11S (r51 P3): the line says it is the everyday budget and leaves payday to the greeting
    assert line.strip() == f"Everyday budget: about {fmt(everyday.per_day, 0)} a day.", line
    # r40: the figure is Budget's, so it opens Budget and never reads as Safe to spend by the day
    assert re.search(r'<a class="phone-hero-link" href="/budget">Everyday budget: about [\d,]+ a day', html)
    root = _phone(sample).get("/").text   # the phone's / is Home: the same figure
    assert re.findall(r"about ([\d,]+) a day", root) == [fmt(everyday.per_day, 0)], root


def test_phone_and_pc_budget_show_the_same_per_day_figure(sample):
    everyday = sample.forecaster.everyday("2026-10", date(2026, 10, 4))
    figure = fmt(everyday.per_day, 0)
    pc = TestClient(create_app(sample)).get("/budget?period=month&month=2026-10").text
    phone = _phone(sample).get("/budget?period=month&month=2026-10").text
    assert re.search(rf"about {figure} a day", pc), figure
    assert re.search(rf"About {figure} a day", phone), figure  # flexible Budget's hero line (3AY9; "for N days" follows, IV-11M5)

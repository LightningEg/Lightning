"""IV-11W (r55, the owner's Budget look round): Budget's exits come back to Budget; its phone pages show whole EGP;
spending is one colour and a warning reads as one; explanations sit behind "?"."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone)


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-05")   # October's salary arrived on the 1st: the payday step shows
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


def test_budget_s_exits_come_back_to_budget(mohab):
    """P1: Fixed bills, This month in detail and Change amounts say ‹ Budget, keep Budget chosen, no PC tabs."""
    phone = _phone(mohab)
    page = phone.get("/budget").text
    back = "return_to=/budget%3Fmonth%3D2026-10"
    assert f'href="/plan/recurring?{back}"' in page
    assert f"/birdview/expenses?period=month&amp;month=2026-10&amp;{back}" in page
    assert 'href="/payday?return_to=/budget"' in page
    plain = phone.get("/payday").text
    for url in ("/payday?return_to=%2Fbudget", f"/plan/recurring?{back}",
                f"/birdview/expenses?period=month&month=2026-10&{back}"):
        html = phone.get(url).text
        assert re.search(r'class="phone-back" href="/budget[^"]*"><svg[^>]*>.*?</svg><span>Budget</span>', html), url
        assert re.search(r'class="phone-tab is-chosen" href="/budget"', html), url
    # IV-11AJ1 (C03.3): the payday step is a flow, not a tab page, so it shows no tab row from anywhere
    assert "section-tabs" not in plain and "section-tabs" not in phone.get("/payday?return_to=%2Fbudget").text


def test_budget_s_phone_pages_show_whole_pounds(mohab):
    """P2 (A16): next month and Edit plan's Spent carry no .00."""
    phone = _phone(mohab)
    nxt = phone.get("/budget?month=2026-11").text
    assert "Income the plan counts" in nxt and not re.search(r"\d\.\d\d\b", re.sub(r"<[^>]+>", " ", nxt))
    plan = phone.get("/budget/plan?month=2026-10").text
    spent = re.findall(r"Spent ([\d,.]+)<", plan)
    assert spent and all("." not in s for s in spent)
    assert "<small>Loan payments</small>" not in nxt.split("Loan payments", 1)[-1][:40]


def test_spending_is_one_colour_and_a_warning_warns(mohab):
    """P3 (A03): a sheet's pace line warns when ahead of pace or over, and stays plain on pace."""
    phone = _phone(mohab)
    page = phone.get("/budget").text
    sheets = sorted(set(re.findall(r'href="(/budget/category/\d+/sheet\?month=2026-10)"', page)))
    checked = 0
    for url in sheets:
        html = phone.get(url).text
        if "phone-cat-note" not in html:
            continue
        checked += 1
        warns = "Ahead of pace" in html or "Over its limit" in html
        assert ("phone-cat-note is-bad" in html) == warns, url
    assert checked
    css = open("lightning/ui/static/phone.css", encoding="utf-8").read()
    assert ".category-page .category-sheet-bar i { display: block; height: 100%; border-radius: 5px; background: var(--tone-spend); }" in css


def test_budget_s_explanations_sit_behind_help(mohab):
    """P4 and P5: the rule for unused room is at the foot in plain words (r58 P2), the consent is four words, the payday sums
    fold away, and Fixed bills shows its total once."""
    phone = _phone(mohab)
    page = phone.get("/budget").text
    answers = page[page.index('class="budget-answers'):page.index("budget-afford")]
    assert "stays in your accounts" not in answers
    foot = page[page.index('class="phone-note budget-unspent"'):]   # r58 P2: the rule in plain words at the foot
    assert re.search(r"Unused money (stays in your accounts|moves to next month)|categories move unused money", foot[:400])
    assert 'href="/settings?section=budget">Change it<' in foot[:600]
    assert "Confirming turns on cash funding.</p>" not in page and "Confirming turns on cash funding. " in page
    assert not re.search(r"From Plan · [\d,]+ of ", page)
    payday = phone.get("/payday?return_to=%2Fbudget").text
    assert ">Where it goes" in payday and payday.count('class="relation-sum"') == 0   # NF-12AW: one list, its rows open

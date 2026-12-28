"""IV-11Z (r57, the owner's remaining pages round): Held for others and a gam'eya go back where they came from without
the PC's tabs; Reserves keeps its why behind "?" with Goals one card; Search suggests payees and matches whole amounts."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.demo import build_demo
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

BACK = r'class="phone-back" href="{href}"><svg[^>]*>.*?</svg><span>{label}</span>'


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    build_demo(c)
    app = create_app(c)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    yield c, TestClient(as_phone)
    c.db.close()


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_held_for_others_goes_back_without_pc_tabs(demo):
    """P1: from the Accounts list it says ‹ Accounts; opened directly ‹ Money; no PC tabs, no lone line, no 0 row."""
    _, phone = demo
    assert 'href="/money-from-others?return_to=/money"' in phone.get("/money").text   # its home; Accounts lists accounts only
    listed = phone.get("/money-from-others?return_to=%2Fmoney%2Faccounts").text
    assert re.search(BACK.format(href="/money/accounts", label="Accounts"), listed)
    direct = phone.get("/money-from-others").text
    assert re.search(BACK.format(href="/money", label="Money"), direct)
    for html in (listed, direct):
        assert "section-tabs" not in html and "No investments are held for others." not in html
        assert "Investment ownership history" not in html


def test_gameya_whole_pounds_and_back(demo):
    """P3: the instalment field is 2000, the money-moves note sits behind "?", Back follows return_to."""
    c, phone = demo
    gameya = next(a for a in c.accounts.list() if a.account_type.value == "GAMEYA")
    assert f'href="/gameya/{gameya.id}?return_to=%2Fmoney%2Faccounts"' in phone.get("/money/accounts").text
    html = phone.get(f"/gameya/{gameya.id}?return_to=%2Fmoney%2Faccounts").text
    assert re.search(BACK.format(href="/money/accounts", label="Accounts"), html)
    assert re.search(r'id="i-amount" name="amount" value="\d+"', html)
    assert "They are never income or spending.</p>" not in html
    assert "Gam&amp;#39;eya" not in html     # the title is escaped once


def test_reserves_why_behind_help_and_goals_one_card(demo):
    """P2: no lone explanation lines; Goals holds its own Add a goal and leads while there are none."""
    _, phone = demo
    html = phone.get("/plan/reserves").text
    assert "Your emergency target is more than the cash you own.</p>" not in html
    assert "Nothing yet. Add a reserve below" not in html
    goals = html.index(">Goals</h2>")
    assert goals < html.index("For when things go wrong")
    assert html.index('id="add-reserve"') > goals and ">Add a goal<" in html


def test_search_suggests_payees_and_matches_whole_amounts(demo):
    """P4 and P5: before typing, four payees and All pages folded; 500 is not found inside 45,000."""
    _, phone = demo
    empty = phone.get("/search").text
    assert 'id="search-suggest"' in empty and len(re.findall(r'href="/search\?q=[^"]+"', empty)) == 4
    assert '<details class="phone-more phone-section search-all-pages"><summary>All pages</summary>' in empty
    assert "Nothing matches “500”." in phone.get("/search?q=500").text
    assert "3,250.75" in phone.get("/search?q=3250.7").text and "3,250.75" in phone.get("/search?q=3251").text

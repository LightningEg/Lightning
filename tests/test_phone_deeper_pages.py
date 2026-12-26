"""IV-11Y (r56, the owner's deeper pages round): Investments, Financial health, Zakat and the money report say each
thing once, tone bars by meaning, and every page they open has a way back without the PC's tabs."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

BACK = r'class="phone-back" href="{href}"><svg[^>]*>.*?</svg><span>{label}</span>'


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
    client = _phone(c)
    client.services = c
    yield client
    c.db.close()


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_investments_is_shorter_and_answer_first(phone):
    """P1: month names on the chart, no zero parts, the why behind "?", no horizon of one Unassigned bar, no PC note."""
    waiting = phone.get("/investments").text   # IV-11AL2: the sample's dollar rate is too old, so the header says what to add
    assert "Add the dollar rate" in waiting and "What changed this month?" not in waiting
    phone.services.fx.save("USD", "2026-12-01", "50")   # with it, the result and its working come back by themselves
    html = phone.get("/investments?return_to=%2Fmoney").text
    assert "Add the dollar rate" not in html
    gained = html.split('id="gained-heading"', 1)[1].split("</section>", 1)[0]
    chart = gained.split('class="rv-axis"', 1)[1]
    assert re.search(r">(January|February|March|April|May|June|July|August|September|October|November|December)<", chart[:200])
    assert "What changed this month?" in gained
    changed = phone.get("/investments/changed").text   # its own page (owner, 2026-12-26)
    assert not re.search(r'<bdi class="fig">[+−-]?0</bdi>', changed)
    assert "Prices missing:" not in html and "These prices are old" not in _text(changed)
    assert "Rebalancing and the planner are best on your PC." not in html
    assert "Intended horizon" not in html          # every holding is Unassigned in the sample
    css = open("lightning/ui/static/phone.css", encoding="utf-8").read()
    assert "html.phone .phone-appbar .phone-back:not(#_) { flex-shrink: 20; }" in css


def test_financial_health_tones_by_meaning_and_says_it_once(phone):
    """P2 (A03): bars wear their tone; what needs you is in the hero once; the Reserves/Limits tabs stay off from Money."""
    html = phone.get("/financial-health?return_to=%2Fmoney").text
    assert 'id="hn-head"' not in html
    assert _text(html).count("Emergency fund is outside your limit") <= 1
    assert re.search(r'health-meter-track" aria-hidden="true"><i class="tone-over"', html)
    assert "section-tabs" not in html
    css = open("lightning/ui/static/phone.css", encoding="utf-8").read()
    assert ".phone-bar-track.health-meter-track i { background: var(--tone); }" in css


def test_zakat_shows_its_answer_once_and_goes_back_to_money(phone):
    """P3: no zero parts, Zakat due not twice, Back to Money and no PC tabs when opened directly."""
    html = phone.get("/zakat").text
    assert re.search(BACK.format(href="/money", label="Money"), html)
    assert ">Held for others<" not in html
    counts = html[html.index('id="zakat-counts-head"'):]
    assert not re.search(r"<b[^>]*>0</b>", counts.split("</section>")[0])


def test_report_names_its_savings_rate_period(phone):
    """P4: no orphan holdings line; the savings rate carries its dates."""
    html = phone.get("/money/report?period=last_month").text
    assert '<p class="phone-sheet-sub">Holdings valued at cost' not in html
    if "Savings rate" in html:
        assert re.search(r"Savings rate<small>[^<]+</small>", html)


def test_small_faults_on_the_one_tap_pages(phone):
    """P5: Dividends opened as a page goes back to Investments; a quiet account shows no wells of 0."""
    html = phone.get("/investments/report-detail?kind=dividends&from=2026-01-01&to=2026-12-04").text
    assert re.search(BACK.format(href="/investments", label="Investments"), html)
    assert ">Currencies<" not in html.split("<main", 1)[-1].split("phone-tabbar")[0]
    assert 'class="phone-form phone-section phone-price-form"' in phone.get("/investments/prices").text


def test_see_them_lists_the_income_the_card_adds_up(tmp_path, monkeypatch):
    """r56 inbox: a certificate's interest arrives as income in the interest category; Income collected
    counts it, so its *See them* lists it too, and the rows add up to the card."""
    from decimal import Decimal

    from lightning.demo import build_demo
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-04")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "d.db")
    build_demo(c)
    rows = c.investments.report_transactions("dividends", "2026-01-01", "2026-12-04")
    assert rows and {r["counterparty"] for r in rows} == {"NBE"}
    total = sum(Decimal(r["amount_base_e6"]) for r in rows) / 1_000_000
    page = TestClient(create_app(c)).get("/investments").text   # the PC's card; the phone keeps the list behind it (V2)
    assert f"{round(total):,}" in _text(page).split("Income collected (dividends and interest)", 1)[1][:400]
    detail = _phone(c).get("/investments/report-detail?kind=dividends&from=2026-01-01&to=2026-12-04").text
    assert "No matching posted transactions." not in detail
    c.db.close()

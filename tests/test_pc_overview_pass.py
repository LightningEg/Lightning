"""IV-11AC (r60, the owner's PC Overview round): every PC page's header is a soft band whose headline is the page's
answer, its first figure marked for the vivid gradient; the period control is the month alone, with All time, This
year and Custom inside its picker; Ask AI is its sparkle. The Overview greets you by name over the Nile scene, its KPI
cards never repeat the header's month, Next 7 days leads with what is due, and lines that say nothing are gone."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c, TestClient(create_app(c))
    c.db.close()


def _topbar(html: str) -> str:
    start = html.index('<div class="topbar">')
    return html[start:html.index('<div class="actions page-controls">', start)]


def test_the_header_headline_is_the_answer_with_its_first_figure_marked(pc):
    _, client = pc
    for path in ("/", "/birdview/expenses", "/budget", "/plan"):
        head = _topbar(client.get(path).text)
        status = re.search(r'<p class="page-status[^"]*">(.*?)</p>', head, re.S).group(1)
        assert status.count('class="status-fig"') == 1, (path, status)  # one figure, the answer's first
    css = (ROOT / "lightning/ui/static/style.css").read_text(encoding="utf-8")
    assert ".main > .topbar .status-fig { background:var(--status-fig)" in css
    assert "border-radius:24px" in css.split("/* r60 (owner, 2026-12-05): the PC page header is a soft brand band")[1][:1200]


def test_the_period_is_the_month_alone_and_the_other_periods_live_in_its_picker(pc):
    _, client = pc
    html = client.get("/").text
    control = html[html.index('<form class="site-period-control"'):html.index("</form>", html.index('<form class="site-period-control"'))]
    assert control.count("data-month-face") == 1 and "data-month-shift" in control
    choices = re.findall(r'<button type="submit" name="period" value="(\w+)" class="period-button period-choice[^"]*" data-period-choice hidden>', control)
    assert choices == ["all", "ytd", "custom"]  # present for the picker, never shown as a track
    ytd = client.get("/?period=ytd").text
    face = re.search(r'data-month-face[^>]*>(.*?)<svg', ytd).group(1)
    assert face == "This year" and "data-month-shift" not in ytd[ytd.index('<form class="site-period-control"'):ytd.index("</form>", ytd.index('<form class="site-period-control"'))]
    js = (ROOT / "lightning/ui/static/app.js").read_text(encoding="utf-8")
    assert 'row.className = "month-popup-periods"' in js and "[data-period-choice]" in js


def test_the_overview_greets_you_over_the_nile_scene(pc):
    c, client = pc
    c.settings.set("display_name", "Mohab")
    head = _topbar(client.get("/").text)
    assert "pc-welcome-scene is-" in head and '<g class="boat">' in head
    assert re.search(r'<h1>Overview</h1><p class="page-hello">Good (morning|afternoon|evening), <b><bdi>Mohab</bdi></b></p>', head)
    assert "pc-welcome-scene" not in _topbar(client.get("/budget").text)  # the Overview's own moment


def test_overview_cards_never_repeat_the_month_and_week_leads_with_what_is_due(pc):
    _, client = pc
    html = client.get("/").text
    row = html[html.index('class="kpi-row'):html.index("</section>", html.index('class="kpi-row'))]
    chips = re.findall(r'<span class="kc-chip[^"]*">(?:<svg.*?</svg>)?([^<]*)</span>', row)
    assert not [chip for chip in chips if re.search(r"(October|September) 20\d\d", chip)], chips
    assert "on September 2026 (" not in row
    week = re.findall(r'class="overview-static-row week-row( is-paid)?"', html)
    if week:
        paid = [bool(flag) for flag in week]
        assert paid == sorted(paid), paid  # every due row before every paid one


def test_lines_that_say_nothing_are_gone(pc):
    _, client = pc
    html = client.get("/").text
    assert "In grams of 21K gold" not in html and 'class="lead-line"' not in html
    assert not re.search(r"Bills due</span><b>0</b>", html)  # a zero row says nothing

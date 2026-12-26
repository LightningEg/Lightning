"""V2 on the PC (owner, 2026-12-23): the five main pages are the phone's own pages in the PC's frame (lightning/ui/pc.py);
every older page stays one tap away in the side menu, and a figure says the same on the page and on its detail."""
from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient

from lightning.ui.sections import PC_SECTIONS, SECTIONS
from lightning.ui.web import create_app

MAIN = ("/", "/birdview/expenses", "/plan", "/money", "/investments")
FIG = re.compile(r'data-fig="([a-z_]+)"[^>]*>(.*?)</', re.S)


@pytest.fixture(scope="module")
def pc(tmp_path_factory):
    from lightning.bootstrap import build
    from lightning.samples import load_mohab_2026
    from lightning.ui.pc import mount_pc
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_TODAY", "2026-10-20")
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        c = build(tmp_path_factory.mktemp("pc") / "pc.db")
        load_mohab_2026(c)
        app = create_app(c)
        mount_pc(app)
        yield TestClient(app)
        c.db.close()


def _figures(page: str) -> dict[str, str]:
    return {key: re.sub(r"<[^>]+>|EGP|\s+", "", html.unescape(value)).replace("−", "-") for key, value in FIG.findall(page)}


@pytest.mark.parametrize("path", MAIN)
def test_a_main_page_is_the_shared_page_in_the_pc_frame(pc, path):
    page = pc.get(path)
    assert page.status_code == 200
    assert 'class="rv-head' in page.text and "rv-wide" in page.text, "the answer on its sky, edge to edge"
    assert 'class="side"' in page.text and "phone-tabbar" not in page.text, "the PC's side menu, never the phone's tabs"
    assert '-wide' not in re.sub(r"rv-wide", "", page.text) and 'viewBox="0 0 1208 160"' in page.text, "the wide drawing"


@pytest.mark.parametrize("path", MAIN)
def test_every_link_on_a_main_page_opens(pc, path):
    links = {html.unescape(x) for x in re.findall(r'href="(/[^"#]*)', pc.get(path).text) if not x.startswith("/static")}
    broken = [link for link in sorted(links) if pc.get(link).status_code >= 400]
    assert not broken


def test_what_changed_shows_its_charts_side_by_side(pc):
    """The phone swipes between them; the PC has the room, so the three are sheets of their own (owner, 2026-12-26)."""
    page = pc.get("/investments/changed?period=month&month=2026-09").text
    assert re.findall(r'<h2 id="(\w+)-heading"', page)[:3] == ["why", "which", "lines"] and "rv-swipe" not in page
    links = {html.unescape(x) for x in re.findall(r'href="(/investments[^"#]*)', page)}
    assert any("/changed/list" in x for x in links) and not [x for x in links if pc.get(x).status_code >= 400]


def test_the_side_menu_reaches_every_older_page():
    """Nothing is hidden by the move: each tab of the older menu is in the new one, plus the four pages in tables."""
    old = {t.href for s in SECTIONS for t in s.tabs}
    new = {t.href for s in PC_SECTIONS for t in s.tabs}
    assert old <= new
    assert {"/overview", "/birdview/expenses/detail", "/plan/forecast", "/investments/holdings", "/money"} <= new
    assert [s.label for s in PC_SECTIONS] == ["Home", "Spending", "Plan", "Money", "Investments", "Activity", "Settings"]


def test_every_tab_opens_and_lights_its_place_in_the_menu(pc):
    pc.app.state.container.zakat.set_enabled(True) if hasattr(pc.app.state.container.zakat, "set_enabled") else None
    for section in PC_SECTIONS:
        for tab in section.tabs:
            if tab.key == "zakat":
                continue
            page = pc.get(tab.href)
            assert page.status_code == 200, tab.href
            menu = page.text[page.text.index('<nav class="nav"'):page.text.index("</nav>")]
            assert re.search(r'class="active"[^>]*aria-current="page"[^>]*>.*?<span>' + re.escape(section.label), menu, re.S), tab.href


def test_a_figure_agrees_with_its_page_in_tables(pc):
    pairs = (("/", "/plan/forecast", "safe_to_spend"), ("/money", "/overview?period=month", "net_worth"))
    for main, detail, key in pairs:
        a, b = _figures(pc.get(main).text), _figures(pc.get(detail).text)
        assert a[key] == b[key], (main, detail, key)


def test_home_is_today_and_a_period_opens_the_month_report(pc):
    moved = pc.get("/?period=month&month=2026-08", follow_redirects=False)
    assert moved.status_code in (303, 307) and moved.headers["location"].startswith("/overview?")
    report = pc.get("/overview?period=month&month=2026-08")
    assert "Month report" in report.text and 'action="/overview"' in report.text, "its period control stays on the report"
    again = pc.get("/")   # the month picked on the report never moves Home
    assert again.status_code == 200 and "Everyday money" in again.text


def test_the_pages_in_tables_keep_their_period_control(pc):
    for path in ("/birdview/expenses/detail", "/investments/holdings"):
        assert f'action="{path}"' in pc.get(path + "?period=month").text


def test_the_shared_pages_addresses_have_a_pc_answer(pc):
    for path, to in (("/home", "/"), ("/money/accounts", "/accounts"), ("/money/bills", "/plan/upcoming"),
                     ("/money/report", "/overview"), ("/catch-up", "/plan/catch-up")):
        moved = pc.get(path, follow_redirects=False)
        assert moved.headers["location"] == to


def test_a_new_profile_opens_on_the_welcome_page(tmp_path):
    from lightning.bootstrap import build
    from lightning.ui.pc import mount_pc
    c = build(tmp_path / "empty.db")
    app = create_app(c)
    mount_pc(app)
    client = TestClient(app)
    assert "rv-wide" not in client.get("/").text
    for path in MAIN[1:]:
        assert client.get(path).status_code == 200, path


def test_arabic_has_no_english_in_the_menu_or_the_main_pages(pc):
    c = pc.app.state.container
    c.settings.set("locale", "ar")
    try:
        for path in MAIN:
            page = pc.get(path).text
            assert 'dir="rtl"' in page
            menu = re.sub(r"<[^>]+>", " ", page[page.index('<nav class="nav"'):page.index("</nav>")])
            assert not re.findall(r"[A-Za-z]{3,}", menu), path
    finally:
        c.settings.set("locale", "en")

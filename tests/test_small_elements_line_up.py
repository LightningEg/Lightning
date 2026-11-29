"""Owner, 2026-11-28: small elements line up. Each test pins one fix from the small-elements pass on Mohab's sample:
Accounts' figure columns, the Prices total column, Watch's colour on Limits, the pace chart's axis, the Settings Help
buttons on the PC and the icon on every phone Settings row."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


def _pc(c):
    return TestClient(create_app(c))


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone)


def test_every_account_group_uses_the_same_figure_columns(mohab):
    page = _pc(mohab).get("/accounts").text
    heads = re.findall(r'<div class="account-group-cols([^"]*)"', page)
    assert len(heads) == 1, heads   # the columns are named once for the whole card (owner, 2026-11-29), so no group differs
    rows = set(re.findall(r'<a class="account-row([^"]*)"', page))
    assert len({r.replace(" is-void", "") for r in rows}) == 1, rows   # every group's rows use those same columns


def test_the_prices_total_column_is_right_aligned_like_its_header(mohab):
    page = _pc(mohab).get("/investments/prices").text
    assert re.search(r"<td class=\"num\" data-label=\"Total value\">", page)


def test_watch_on_limits_is_not_coloured_good(mohab):
    page = _pc(mohab).get("/financial-health").text
    for row in re.findall(r'<summary id="health-[^"]+" class="health-row ([^"]*)">.*?</summary>', page, re.S):
        assert row.strip() in ("health-outside", "health-within", "health-watch", ""), row
    css = open("lightning/ui/static/style.css", encoding="utf-8").read()
    assert ".health-watch .health-status{color:var(--ink-2)}" in css


def test_today_near_a_month_end_takes_that_ends_place_on_the_pace_axis(mohab):
    page = _pc(mohab).get("/budget?period=month&month=2026-10").text   # 2 Oct: today sits at the start
    axis = re.search(r'<div class="pace-x">(.*?)</div>', page, re.S)
    assert axis, "the pace chart draws its axis"
    labels = re.findall(r"<span[^>]*>([^<]*)</span>", axis.group(1))
    assert "Today" in labels and labels[0] == "" and labels[-1] == "31", labels   # never "1" under "Today" (nor "Today30")


def test_the_settings_help_rows_all_say_open(mohab):
    page = _pc(mohab).get("/settings").text
    privacy = page.split('id="privacy-notice"', 1)[1].split("</div></div>", 1)[0]
    assert ">Open</a>" in privacy and "Read the privacy notice" not in privacy


def test_every_phone_settings_list_row_has_its_icon(mohab):
    page = _phone(mohab).get("/settings").text
    lists = re.findall(r'<div class="phone-rows is-list">(.*?)\n  </div>', page, re.S)
    assert lists
    for block in lists:
        for cls in re.findall(r'<(?:a|div|form)[^>]* class="(phone-row[^"]*)"', block):
            assert "has-chip" in cls, cls


# Round 2 (other widths, the phone by eye).

def test_the_register_fits_its_card_from_a_1280px_window():
    css = open("lightning/ui/static/style.css", encoding="utf-8").read()
    assert not re.search(r"\.register-rows \{ min-width:(9[0-9]{2}|1[0-9]{3})px", css)   # 1120 and 980 hid Amount at 1280


def test_phone_headline_figures_are_whole_pounds(mohab):
    gold = next(a for a in mohab.accounts.list() if a.name == "Gold at home")
    page = _phone(mohab).get(f"/accounts/{gold.id}").text
    lead = page.split('class="phone-lead"', 1)[1].split("</div>", 1)[0]
    assert ".00" not in lead and re.search(r">[\d,]+ <small>", lead), lead


def test_category_paths_never_head_a_row_or_an_answer(mohab):
    fill = _phone(mohab).get("/budget/fill?month=2026-10").text
    visible = re.sub(r'aria-label="[^"]*"', "", fill)   # a screen reader still hears the whole path
    assert "Personal › " not in visible
    search = _phone(mohab).get("/search?q=food").text
    assert "Personal › Food" not in search and "Food &amp; groceries" in search


def test_the_budget_settings_sentence_stays_one_sentence(mohab):
    page = _phone(mohab).get("/settings?section=budget").text
    assert re.search(r'<span>Plan with the income in <a href="/plan/recurring">Recurring</a> instead of the average</span>', page)


def test_phone_choice_groups_are_not_boxed_and_titles_keep_their_words():
    css = open("lightning/ui/static/phone.css", encoding="utf-8").read()
    assert "fieldset:not(.planner-mode) { border: 0;" in css
    assert ".phone-appbar-title { overflow-wrap: normal; word-break: normal; min-width: min-content; }" in css

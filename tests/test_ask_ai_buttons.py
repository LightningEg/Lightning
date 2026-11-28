"""Ask AI in the header (owner, 2026-11-28): one button on every analysis tab, before the gear, opening a window set to
the tab's question and the page's dates; Copy all gives one paste with the question, Lightning's words, the figures and
the person's own categories, payees, bills and accounts. The phone has the same button, with Share."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.i18n import ARABIC_UI
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from lightning.workflows.ask_ai import PAGE_PRESETS, PRESETS

TABS = {"/": "review", "/birdview/expenses": "spending", "/budget": "budget", "/plan": "plan",
        "/plan/recurring": "plan", "/investments": "invest", "/accounts": "networth"}


@pytest.fixture
def sample(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    load_mohab_2026(c)
    return c


def test_every_tab_with_a_question_has_one_button_before_the_gear_set_to_its_question(sample):
    assert set(TABS.values()) <= set(PRESETS) and set(PAGE_PRESETS.values()) <= set(PRESETS)
    client = TestClient(create_app(sample))
    for url, preset in TABS.items():
        page = client.get(url).text
        assert page.count("data-ask-open") == 1, url
        assert re.search(rf'<option value="{preset}" selected>', page), url
        controls = page.split('class="actions page-controls"', 1)[1]
        assert "data-ask-open" in controls, url
        if "section-gear" in controls:
            assert controls.index("data-ask-open") < controls.index("section-gear"), url


def test_inner_pages_and_tabs_without_a_question_have_no_button(sample):
    client = TestClient(create_app(sample))
    for url in ("/counterparties", "/categories", "/transactions", "/settings", "/plan/loans"):
        assert "data-ask-open" not in client.get(url).text, url


def test_the_window_carries_the_pages_dates_so_the_brief_matches_the_screen(sample):
    page = TestClient(create_app(sample)).get("/birdview/expenses?period=month&month=2026-09").text
    window = page.split("<dialog class=\"review-dialog ask-ai-dialog\"", 1)[1].split("</dialog>", 1)[0]
    assert 'name="period" value="month"' in window and 'name="month" value="2026-09"' in window
    assert "data-ask-copy" in window and "Copy all" in window and "data-ask-save" in window


def test_one_paste_holds_the_question_the_figures_and_the_persons_own_setup(sample):
    client = TestClient(create_app(sample))
    text = client.post("/settings/ask-ai", data={"period": "month", "month": "2026-10", "preset": "plan",
                                                 "size": "standard"}).text
    heads = re.findall(r"^## (.+)$", text, re.M)
    assert heads[0] == "Your task: Can I afford it before payday"
    for head in ("The numbers", "What you own on 2026-10-04", "Right now", "Your categories", "Your payees",
                 "Bills, instalments and income you scheduled", "Transactions"):
        assert head in heads, head
    assert "| Carrefour | 1 |" in text and "Food & groceries" in text        # a payee with its count and learned category
    assert "| Landlord | Bill | 12,000 | Monthly on day 3 |" in text
    assert "Money held for others" not in text.split("## Your categories", 1)[1].split("## ", 1)[0]  # no system rows


def test_hidden_names_reach_the_setup_sections_too(sample):
    text = TestClient(create_app(sample)).post("/settings/ask-ai", data={
        "period": "month", "month": "2026-10", "preset": "plan", "size": "full", "hide_names": "1"}).text
    for real in ("Carrefour", "Landlord", "ACME Egypt", "Uncle Hassan", "CIB Payroll"):
        assert real not in text, real
    assert "Bill 1" in text and "Payee 1" in text


def test_the_budget_question_explains_the_plans_own_words(sample):
    text = TestClient(create_app(sample)).post("/settings/ask-ai", data={
        "period": "month", "month": "2026-10", "preset": "budget", "size": "digest"}).text
    words = text.split("## Lightning's words", 1)[1].split("## The numbers", 1)[0]
    for word in ("**Pace**", "**Held for**", "**Carryover**", "**Everyday spending**"):
        assert word in words


def test_the_phone_has_the_button_with_share_and_its_settings_page_works(sample):
    app = create_app(sample)
    mount_phone(app)
    client = TestClient(app)
    home = client.get("/").text
    assert "data-ask-open" in home and "data-ask-share" in home
    page = client.get("/settings/ask-ai").text
    assert "data-ask-copy" in page and "works best on your PC" not in page


def test_every_new_line_has_an_arabic_string():
    for line in ("Ask AI", "Ask AI about this page", "Copy all", "Send to an app", "More choices", "Close",
                 "One paste for the AI tool you use: your question, Lightning’s words, these dates’ figures, your categories, payees, bills and accounts. Lightning sends nothing.",
                 "Shared. Paste or send it in your AI app.", *(PRESETS[k][0] for k in ("plan", "invest"))):
        assert re.search(r"[؀-ۿ]", ARABIC_UI.get(line, "")), line

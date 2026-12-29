"""Ask AI in the header (owner, 2026-11-28 and 2026-12-29): one button on every analysis tab, before the gear, opening a
window that asks what about and when, set to the tab's topic and the page's dates. The phone has the same button, with Share."""
from __future__ import annotations

import re
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

TABS = {"/": "everything", "/birdview/expenses": "spending", "/budget": "budget", "/plan": "payday",
        "/plan/recurring": "payday", "/investments": "investments", "/accounts": "accounts"}


@pytest.fixture
def sample(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    load_mohab_2026(c)
    return c


def chosen(page: str) -> dict[str, str]:
    """What the window opens on: {topic, other, when}."""
    window = page.split('<dialog class="review-dialog ask-ai-dialog"', 1)[1].split("</dialog>", 1)[0]
    return dict(re.findall(r'<input type="radio" name="(\w+)" value="([^"]+)" checked>', window))


def test_every_tab_with_a_topic_has_one_button_before_the_gear_set_to_it(sample):
    client = TestClient(create_app(sample))
    for url, topic in TABS.items():
        page = client.get(url).text
        assert page.count("data-ask-open") == 1, url
        picked = chosen(page)
        assert (picked["other"] if picked["topic"] == "other" else picked["topic"]) == topic, url
        controls = page.split('class="actions page-controls"', 1)[1]
        assert "data-ask-open" in controls, url
        if "section-gear" in controls:
            assert controls.index("data-ask-open") < controls.index("section-gear"), url


def test_inner_pages_and_tabs_without_a_topic_have_no_button(sample):
    client = TestClient(create_app(sample))
    for url in ("/counterparties", "/categories", "/transactions", "/settings", "/plan/loans"):
        assert "data-ask-open" not in client.get(url).text, url


def test_the_window_opens_on_the_pages_dates_and_on_the_year_when_the_page_has_none(sample):
    client = TestClient(create_app(sample))
    for asked, when in (("", "2026"), ("?period=month&month=2026-09", "2026-09"), ("?period=all", "all"), ("?period=ytd", "2026"),
                        ("?period=month&month=2026-05", "other"), ("?period=custom&date_from=2026-03&date_to=2026-06", "other")):
        assert chosen(client.get("/birdview/expenses" + asked).text)["when"] == when, asked
    page = client.get("/birdview/expenses?period=month&month=2026-05").text
    assert re.search(r'name="date_from" value="2026-05" data-max-month', page) and re.search(r'name="date_to" value="2026-05" data-max-month', page)


@pytest.mark.parametrize("asked, name", [
    ({"topic": "spending", "when": "2026-09"}, "2026-09-01-to-2026-09-30"),
    ({"topic": "everything", "when": "2026"}, "2026-01-01-to-2026-10-04"),
    ({"topic": "other", "other": "budget", "when": "other", "date_from": "2026-03", "date_to": "2026-06"}, "2026-03-01-to-2026-06-30"),
    ({"topic": "other", "other": "payday", "when": "2026"}, "2026-10-01-to-2026-10-04"),      # until payday is always about now
])
def test_each_choice_gives_one_excel_file_for_its_dates(sample, asked, name):
    answer = TestClient(create_app(sample)).post("/settings/ask-ai", data=asked | {"hide": "1"})
    assert answer.status_code == 200 and name in answer.headers["content-disposition"] and answer.headers["cache-control"] == "no-store"
    assert openpyxl.load_workbook(BytesIO(answer.content)).sheetnames[0] == "Start here"


def test_a_january_window_offers_the_year_that_ended(sample, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2027-01-05")
    client = TestClient(create_app(sample))
    assert chosen(client.get("/birdview/expenses").text)["when"] == "2026"
    answer = client.post("/settings/ask-ai", data={"topic": "spending", "when": "2026"})
    assert "2026-01-01-to-2026-12-31" in answer.headers["content-disposition"]


def test_a_missing_question_is_said_in_the_apps_language(sample):
    client = TestClient(create_app(sample))
    asked = {"topic": "other", "other": "own", "when": "2026"}
    assert (client.post("/settings/ask-ai", data=asked).status_code, client.post("/settings/ask-ai", data=asked).text) == (400, "Write your question first.")
    sample.settings.set("locale", "ar")
    assert client.post("/settings/ask-ai", data=asked).text == "اكتب سؤالك الأول."


def test_payees_and_notes_are_hidden_unless_the_person_switches_it_off(sample):
    client = TestClient(create_app(sample))
    page = client.get("/birdview/expenses").text
    assert re.search(r'name="hide" value="1" checked', page)
    def names(**more):
        book = openpyxl.load_workbook(BytesIO(client.post("/settings/ask-ai", data={"topic": "everything", "when": "2026"} | more).content))
        return " ".join(str(value) for sheet in book for row in sheet.iter_rows(values_only=True) for value in row if value)
    hidden, shown = names(hide="1"), names()
    for real in ("Carrefour", "Landlord", "ACME Egypt", "Uncle Hassan", "CIB Payroll"):
        assert real not in hidden and real in shown, real


def test_the_phone_shares_and_the_pc_saves(sample):
    app = create_app(sample)
    assert "data-ask-share" not in TestClient(app).get("/settings/ask-ai").text
    phone = create_app(sample)
    mount_phone(phone)

    @phone.middleware("http")
    async def on_the_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    client = TestClient(phone)
    assert "data-ask-open" in client.get("/").text and "data-ask-share" in client.get("/").text
    page = client.get("/settings/ask-ai").text
    assert "data-ask-share" in page and "data-ask-save" in page and "data-ask-sent" in page

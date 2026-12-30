"""Settings on the phone (IV-11V, r54): the pages Settings opens come back to it, one card for you, a figure on each
Your setup row instead of words, Your data says each thing once, and fields that match the look. These tests read the
pages as the phone serves them; the looks themselves are in the r54 evidence."""
from __future__ import annotations

import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from lightning.ui.web import create_app


@pytest.fixture
def phone(c) -> TestClient:
    from lightning.ui.phone.router import mount_phone
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def use_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    return TestClient(app)


def _text(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def _back(html: str) -> tuple[str, str]:
    found = re.search(r'<a class="phone-back" href="([^"]+)">.*?<span>([^<]+)</span>', html, re.S)
    return (unescape(found.group(1)), found.group(2)) if found else ("", "")


def test_settings_pages_come_back_to_settings(phone):
    """r54 P1: every page Settings opens says "‹ Settings" and goes back there, with Money still chosen; Import has
    that Back and none of the PC's section tabs."""
    page = phone.get("/settings").text
    for path in ("/categories", "/counterparties", "/rules", "/checks", "/sms", "/import", "/exports/import"):
        assert f'href="{path}?return_to=%2Fsettings"' in page, path
    for path in ("/categories", "/counterparties", "/rules", "/checks", "/sms", "/import"):
        html = phone.get(f"{path}?return_to=%2Fsettings").text
        assert _back(html) == ("/settings", "Settings"), path
        assert re.search(r'class="phone-tab is-chosen" href="/money"', html), path
    assert "section-tabs" not in phone.get("/import?return_to=%2Fsettings").text
    assert _back(phone.get("/settings?section=currencies").text) == ("/settings", "Settings")


def test_one_card_for_you_and_the_version_once(phone):
    """r54 P2: the name Home greets you by is changed inside the profile card; the version shows only in About."""
    page = phone.get("/settings").text
    card = page[page.index('class="phone-profile-card"'):page.index("</section>", page.index('class="phone-profile-card"'))]
    assert 'action="/settings/name"' in card and "Change name" in card
    assert "phone-name-label" not in page  # the separate name card is gone
    version = re.search(r"About Lightning (v[\d.]+)", _text(page)).group(1)
    assert _text(page).count(version) == 1 and version not in _text(card)


def test_setup_rows_carry_their_figure_and_no_line_repeats_its_rows(phone, c):
    """r54 P3: Payees, Rules, Data checks and Categories show their figure; subtitles that list their rows are gone."""
    text = _text(phone.get("/settings").text)
    payees = len(c.counterparties.list_all())
    assert f"Payees {payees}" in text and "Rules None yet" in text
    assert re.search(r"Data checks (All \d+ pass|\d+ of \d+ pass|\d+ to look at|1 to look at)", text)
    assert f"Categories {len(c.categories.pickable())}" in text
    for gone in ("Theme, language, privacy", "Categories, rules and checks", "Privacy, version, your data",
                 "Who can open Lightning", "The words Lightning uses, in plain language"):
        assert gone not in text


def test_your_data_says_each_thing_once(phone):
    """r54 P4: the backup's state is on Back up now, not on Export everything; the two imports say what they bring in;
    Recovery key is part of Password and fingerprint, not a second row to the same page."""
    page = phone.get("/settings").text
    text = _text(page)
    assert "No backup yet" not in text and "Bring in a Lightning copy" in text and "Bring in a statement" in text
    assert "Recovery key" not in text.replace("Password, recovery key, lock", "")


def test_import_your_data_has_its_own_file_button(phone, c):
    """r54 P5: Import your data uses Lightning's own (translated) file button, with the chosen file's name under it."""
    html = phone.get("/exports/import?return_to=%2Fsettings").text
    if 'name="workbook"' not in html:
        pytest.skip("this profile is not empty: the workbook upload is not offered")
    assert 'data-file-pick' in html and "Choose your workbook" in html and "No file chosen" in html


def test_copy_prompt_works_on_the_phone(phone):
    """The Copy button is dead without its script: the phone's frame once left it out, on every page with a prompt."""
    html = phone.get("/exports/import").text
    assert "data-ai-copy" in html and "ai-handoff.js" in html
    copy = phone.get("/exports/import/copy").text
    assert 'name="workbook"' in copy and '<a class="phone-back" href="/exports/import">' in copy

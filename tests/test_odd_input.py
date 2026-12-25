"""Odd but possible input found by trying every form (2026-12-24): a page never breaks on it."""
from __future__ import annotations

from fastapi.testclient import TestClient

from lightning.ui.i18n import translate
from lightning.ui.web import create_app


def test_braces_in_a_typed_name_stay_as_typed():
    for locale in ("en", "ar"):
        for typed in ("Car {2027}", "{}", "{x.y}", "50% {"):
            assert translate(typed + " matures", locale, name="NBE").startswith(typed)
    assert translate("{name} matures", name="NBE") == "NBE matures"


def test_home_shows_a_certificate_whose_name_has_braces(c, setup):
    accounts, _ = setup
    c.deposits.purchase(
        accounts["cd"].id, name="Car {2027}", start_date="2026-09-01", lockup_end_date="2026-12-28",
        maturity_date="2027-01-05", principal="1000", annual_rate="22", interest_method="SIMPLE",
        payout_frequency="MONTHLY", compounding_frequency="MONTHLY",
        destination_account_id=accounts["cib"].id, funding_account_id=accounts["cib"].id)
    client = TestClient(create_app(c))
    for page in ("/", "/overview", "/todo"):
        assert client.get(page).status_code == 200, page
    assert "Car {2027}" in client.get("/todo").text


def test_a_refill_amount_that_is_no_number_is_ignored(c, setup):
    accounts, cats = setup
    c.transactions.record_outflow("2026-11-10", accounts["cib"].id, "2000", cats["EXP.PERSONAL.FOOD"].id)
    c.reserves.set_emergency_fund("5000", "100")
    client = TestClient(create_app(c))
    assert "refill_amount" in client.get("/reserves").text
    for typed in ("nan", "inf", "-5", "abc", "1e9"):
        assert client.get("/reserves", params={"refill_amount": typed}).status_code == 200, typed


def test_no_translated_text_shows_an_html_code():
    """`tr` output is escaped when drawn, so a text written with "&amp;" shows those letters on the button."""
    from pathlib import Path
    import re

    pages = Path(__file__).parents[1] / "lightning/ui/templates"
    coded = [f"{page.name}: {text}" for page in pages.rglob("*.html")
             for text in re.findall(r"""\{\{\s*["']([^"'{}]*&(?:amp|lt|gt|quot);[^"'{}]*)["']\s*\|\s*tr\(""", page.read_text("utf-8"))]
    assert coded == []

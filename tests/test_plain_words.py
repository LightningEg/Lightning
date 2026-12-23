"""Words people read (BT-11AS): an Arabic screen leaves a person's own note alone, reads its own sentences whole, and no
screen shows a stored code or an internal reference where a name exists."""
from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient

from lightning.core.figures import FIGURES
from lightning.ui import i18n
from lightning.ui.web import create_app

NOTES = ("Mom took back part of her savings", "Dinner of friends", "Paid by Karim", "Pay Ali on 5 Nov", "Add milk",
         "Mom left", "Lunch over at Zara", "Paid Karim", "Since my birthday", "in cash", "due to Karim", "Value of the old car")

SENTENCES = (
    "Main bank matches your bank on 2026-10-05.",
    "Lightning is 80.00 EGP below your bank, within the 100.00 that counts as small (1% of the balance, at least 100).",
    "Lightning is 800.00 EGP above your bank, more than the 100.00 that counts as small. A row is probably missing, doubled or mistyped.",
    "One balance adjustment on 2026-10-05 makes them match. It is filed under Adjustment, outside your budget, so it does not read as a purchase, and you can edit or delete it later like any row.",
    "3 posted · 2 linked to entries you already had · 1 skipped · 0 duplicates.",
    "Refunds took 1,200 off money out: Groceries 700, Transport 500", "The 3 months before, then now",
    "Most on 5 Oct · 1,200 · nothing spent on 3 of 20 days", "2 of 6 months kept money · best 2026-09 · +1,200",
    "Tracked · 1 category", "Not tracked · 3 categories · 1,200 expected", "includes +200 carryover",
    "Missing from this total: 2 asset valuations.", "· locked until 2027-01-01", "· at cost", "· worst −3%",
    f"Exposure 1,000 · {FIGURES['realized_gain'].label} in the period +20 · {FIGURES['dividends_and_interest'].label} in the period 30",
    "Record a holding to see its value, result and allocation.", "1,200 EGP of brokerage cash is ready.",
    "Still in cash, not linked to a holding: 1 dividend.", "· Source: Yahoo", "12 prices to 2026-10-31",
    "These month-end checkpoints are waiting for a price. Get prices asks the sources again; or enter each price below. Its account return is then added to your transactions.",
    "These month-end checkpoints are waiting for a price. Get prices asks the sources again; they failed the last 3 times, so you can use the shared prices instead, or enter each price below. Its account return is then added to your transactions.",
    "3 price inputs needed.", "EGP in all", "Last 6 months · 5 months with spending", "Last 6 months · 5 completed months",
    "The duplicate will be voided and point to OUT-2026-10-05-001. Its imported source records and safe unique plan or reserve links move to the kept entry. The duplicate’s cash effect is removed once; no new payment is posted.",
    "Split the total across categories. The amounts must add up to 1,200.00 EGP. Refunds should be entered as money in under the original expense category.",
    "This rule would change 3 past transactions", "OUT-2026-10-05-001 · Enter to save · Esc to cancel · right-click for more",
    "Loan · payment 3 of 12", "Monthly · paid from Main bank · borrowed 50,000 EGP", "Record and mark received", "Record and mark paid",
    "Review reserve target for Rent", "· due 2026-10-05", "· 200 spent · 300 still set aside", "Your data, on this phone",
    "No USD exchange rate to EGP is available on 2026-10-05. Add a rate to value 100 USD for Netflix.",
    "Undid the import: deleted 1 entry. You can restore them from history.", "Saved 2 prices. Your holdings are valued with them.",
    "Rule saved and 1 past transaction refiled.", "Applied 3 budgets for 2026-10 only.", "Updated carryover for 1 budget line.",
    "Started a fresh database. Your old one is kept as lightning-old.db.", "Matched 1 bank receipt; 2.50 remains expected.",
    "Import discarded: 3 rows from october.csv were not posted.", "Karim is now marked as a person.", "Merged Karim into Karim Adel.",
    "Main bank is still where Rent pays or is paid from. Choose another account there first, then deactivate it.",
    "2,500 on 5 Oct", "Instalment 4 of 10", "Payday · in 12 days", "Next payment 1 Nov · Maturity 1 Jan 2029")

NAMES = re.compile(r"Lightning|EGP|USD|OUT-[\d-]+|Main bank|Yahoo|Netflix|Rent|Karim Adel|Karim|lightning-old\.db|october\.csv|Enter|Esc")


def _arabic(text: str) -> str:
    return html.unescape(i18n._translate_piece(html.escape(text, quote=False)))


@pytest.mark.parametrize("note", NOTES)
def test_an_arabic_screen_leaves_a_persons_own_note_as_typed(note):
    assert _arabic(note) == note


@pytest.mark.parametrize("sentence", SENTENCES)
def test_a_finished_sentence_is_read_whole_in_arabic(sentence):
    left = re.findall(r"[A-Za-z]{3,}", NAMES.sub("", _arabic(sentence)))
    left = [word for word in left if word not in {"Jan", "Oct", "Nov"}]  # dates are written by the day filter
    assert not left, _arabic(sentence)


def test_a_payment_shows_names_never_stored_codes(c, setup):
    accounts, cats = setup
    paid = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, "100", cats["EXP.PERSONAL.FOOD"].id)
    page = TestClient(create_app(c)).get(f"/transactions/{paid.id}").text
    assert "EXP.PERSONAL.FOOD" not in page and "CASH:EGP" not in page


def test_a_claim_names_the_purchase_and_the_money_that_came_back(c, setup):
    accounts, cats = setup
    paid = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, "100", cats["EXP.PERSONAL.FOOD"].id, "Zooba")
    c.reimbursements.create_claim(paid.id, "80")
    back = c.transactions.record_inflow("2026-09-12", accounts["cib"].id, "30", cats["EXP.PERSONAL.FOOD"].id, "Karim")
    claim = c.reimbursements.list_claims()[0]
    c.reimbursements.link_receipt(claim["id"], back.id, "30")
    page = TestClient(create_app(c)).get("/reimbursements").text
    words = re.sub(r"<[^>]+>", " ", page.split("<main", 1)[-1])
    assert "Zooba" in words and "Karim" in words
    assert paid.ref not in words and back.ref not in words


def test_what_a_route_words_itself_is_in_the_persons_language(c, setup):
    """``ui_locale`` knows the language only while a page is drawn, so a route that asked it always got English."""
    c.settings.set("locale", "ar")
    client = TestClient(create_app(c))
    refused = client.post("/reserves", data={"name": "", "target": "x"}, headers={"X-Requested-With": "fetch"})
    assert refused.status_code == 400 and re.search("[\u0600-\u06ff]", refused.text)
    accounts, _ = setup
    from lightning.ui.web import saved_locale

    class Asked:
        app = client.app

    assert saved_locale(Asked) == "ar"
    c.settings.set("locale", "en")
    assert saved_locale(Asked) == "en"

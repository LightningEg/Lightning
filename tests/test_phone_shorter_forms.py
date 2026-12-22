"""NF-12AV (owner, 2026-12-22): a phone form asks only what is needed; the rest waits under More options. No field is lost,
and a field that already has a value, or an error, stays on the page."""
import re

import pytest
from test_phone_capture import _phone, month  # noqa: F401

BILL = {"kind", "name", "amount", "category_id", "frequency", "start_date"}
RARE = {"interval_count", "end_date", "account_id", "counterparty", "notes",
        "match_window_days", "match_tolerance_pct", "weekend_move"}


def _fields(html, sheet):
    """(names on the page, names in the More options sheet) of the form that holds the sheet."""
    at = html.index(f'id="{sheet}"')
    form = html[html.rindex("<form", 0, at):html.index("</form>", at)]
    start = form.index(f'id="{sheet}"')
    end = form.index("</details>", start)
    names = lambda part: re.findall(r'<(?:input|select|textarea)[^>]*? name="([a-z_]+)"', part)  # noqa: E731
    page, folded = names(form[:start] + form[end:]), names(form[start:end])
    single = [n for n in page + folded if n not in ("kind", "karat", "weekend_move", "past_due", "paid_how")]
    assert len(single) == len(set(single)), "a field is in the form twice"
    return set(page) - {"back", "submission", "__session"}, set(folded)


def test_a_new_bill_asks_six_things_and_keeps_the_rest_one_tap_away(c, setup):
    html = _phone(c).get("/plan/items/new?kind=BILL").text
    page, folded = _fields(html, "plan-matching")
    assert page == BILL | {"past_due"} and folded == RARE
    assert re.search(r'<div class="plan-past-due" data-past-due data-today="[\d-]+" hidden', html)  # only a passed date asks


def test_a_new_loan_asks_how_many_payments_are_left(c, setup):
    page, folded = _fields(_phone(c).get("/plan/items/new?kind=LOAN").text, "plan-matching")
    assert page == BILL | {"payment_count", "notes"}  # notes rides along unseen, as before
    assert {"principal", "interest_rate", "rate_kind", "interval_count", "account_id", "counterparty"} <= folded


def test_a_field_with_a_value_stays_on_the_page_when_editing(c, setup):
    accounts, cats = setup
    item = c.planning.create(kind="BILL", name="WE Internet", amount="650", frequency="MONTHLY", start_date="2026-10-02",
                             end_date="2027-10-02", account_id=str(accounts["cib"].id), interval_count="2",
                             category_id=str(cats["EXP.PERSONAL.FOOD"].id))
    page, folded = _fields(_phone(c).get(f"/plan/items/{item}/edit").text, "plan-matching")
    assert {"interval_count", "end_date", "account_id"} <= page and {"counterparty", "notes"} <= folded


def test_an_error_in_a_folded_field_is_on_the_page(c, setup):
    _, cats = setup
    phone = _phone(c)
    form = {"kind": "BILL", "name": "WE Internet", "amount": "650", "frequency": "MONTHLY", "start_date": "2026-10-02",
            "interval_count": "0", "category_id": str(cats["EXP.PERSONAL.FOOD"].id), "match_window_days": "7",
            "match_tolerance_pct": "10", "weekend_move": "none", "back": "/plan/recurring"}
    r = phone.post("/plan/items", data=form)
    assert r.status_code == 400
    assert "interval_count" in _fields(r.text, "plan-matching")[0]


def test_gold_and_a_certificate_keep_the_rare_fields_under_more_options(c, setup):
    phone = _phone(c)
    page, folded = _fields(phone.get("/investments/gold/new").text, "gold-more")
    assert page == {"kind", "karat", "weight", "name", "paid_how", "paid_from", "total"}
    assert folded == {"pieces", "workmanship", "date", "notes"}
    html = phone.post("/investments/certificate", data={"bank": "QNB"}).text  # lands on the new portfolio's page
    page, folded = _fields(html, "certificate-more")
    assert folded == {"lockup_end_date", "interest_method", "compounding_frequency"}
    assert {"name", "start_date", "principal", "annual_rate", "maturity_date", "destination_account_id"} <= page
    assert '<p class="muted">The purchase is recorded' not in html and 'data-tip="The purchase is recorded' in html


@pytest.mark.parametrize("where", ["/plan/items/new?kind=BILL", "/investments/gold/new"])
def test_the_pc_forms_are_as_they_were(c, setup, where):
    from fastapi.testclient import TestClient

    from lightning.ui.web import create_app
    html = TestClient(create_app(c)).get(where).text
    assert "gold-more" not in html and "data-past-due" not in html

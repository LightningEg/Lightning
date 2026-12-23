"""A year typed as "26", a number no record has, or an amount that is no number is refused where it is entered.

Each of these was saved, or answered with "Something went wrong", before: a payment dated 0026 moved the balance and no
page listed it, and a certificate maturing in 9999 kept Home from opening again.
"""
from __future__ import annotations

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.core.dates import FIRST_YEAR, LAST_YEAR, entry_date
from lightning.core.errors import ValidationError
from lightning.samples import load_mohab_2026
from lightning.ui.i18n import translate
from lightning.ui.web import create_app

TOO_BIG = "99999999999999999999"  # past SQLite's integers


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_TODAY", "2026-10-02")
        c = build(tmp_path_factory.mktemp("range") / "t.db", backup_on_start=False)
        load_mohab_2026(c)
        with TestClient(create_app(c), follow_redirects=False) as client:
            yield c, client
        c.db.close()


# ── dates ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["0026-12-20", "1899-12-31", "3000-01-01", "9999-12-31"])
def test_an_entry_date_needs_a_full_year(text):
    with pytest.raises(ValidationError) as refused:
        entry_date(text, "start_date")
    assert refused.value.field == "start_date"
    assert translate(refused.value.message, "ar") != refused.value.message


def test_an_entry_date_reads_what_parse_date_reads():
    assert entry_date("31/01/2026") == entry_date("2026-01-31") == date(2026, 1, 31)
    assert entry_date("20/12/26") == date(2026, 12, 20)
    assert entry_date(f"{FIRST_YEAR}-01-01").year == FIRST_YEAR and entry_date(f"{LAST_YEAR}-12-31").year == LAST_YEAR


def test_a_payment_dated_in_the_year_26_moves_no_balance(c, setup):
    accounts, cats = setup
    bank, food = accounts["cib"], cats["EXP.PERSONAL.FOOD"]
    before = c.reporting.account_balance(bank.id, "2026-12-31")
    with pytest.raises(ValidationError, match="year in full"):
        c.transactions.record_outflow("0026-12-20", bank.id, "50", food.id)
    with pytest.raises(ValidationError, match="year in full"):
        c.accounts.create("Old", "BANK", "0026-01-01")
    assert c.reporting.account_balance(bank.id, "2026-12-31") == before


def test_home_opens_all_time_on_a_profile_that_already_holds_such_a_payment(c, setup):
    accounts, cats = setup
    paid = c.transactions.record_outflow("2026-10-01", accounts["cib"].id, "50", cats["EXP.PERSONAL.FOOD"].id)
    with c.db.transaction():
        c.db.execute("UPDATE transactions SET date='0026-10-01' WHERE id=?", (paid.id,))
        c.db.execute("UPDATE ledger_entries SET date='0026-10-01' WHERE transaction_id=?", (paid.id,))
    assert TestClient(create_app(c)).get("/?period=all").status_code == 200


def _plan(c, accounts, cats, **values):
    return c.planning.create(**({"name": "Rent", "amount": "100", "kind": "BILL", "category_id": cats["EXP.PERSONAL.FOOD"].id,
                                 "frequency": "MONTHLY", "interval_count": "1", "start_date": "2026-10-01",
                                 "account_id": accounts["cib"].id} | values))


@pytest.mark.parametrize("field, value", [("start_date", "0001-01-01"), ("start_date", "9999-12-31"), ("end_date", "9999-12-31")])
def test_a_planned_payment_stays_in_the_years_its_schedule_can_reach(c, setup, field, value):
    with pytest.raises(ValidationError, match="year in full") as refused:
        _plan(c, *setup, **{field: value})
    assert refused.value.field == field


@pytest.mark.parametrize("borrowed", ["0", "-5"])
def test_an_amount_borrowed_is_above_zero_or_empty(c, setup, borrowed):
    with pytest.raises(ValidationError, match="amount borrowed above zero") as refused:
        _plan(c, *setup, kind="LOAN", payment_count="12", principal=borrowed)
    assert refused.value.field == "principal"
    assert translate(refused.value.message, "ar") != refused.value.message
    assert _plan(c, *setup, kind="LOAN", payment_count="12", principal="")


@pytest.mark.parametrize("maturity", ["9999-12-31", "2126-10-02"])
def test_a_certificate_matures_within_a_hundred_years(sample, maturity):
    c, client = sample
    terms = c.deposits.open_certificates()[0].terms
    held = len(c.deposits.open_certificates())
    with pytest.raises(ValidationError) as refused:
        c.deposits.purchase(terms.account_id, "Far", "2026-10-01", "2026-10-01", maturity, "1000", "10", terms.interest_method,
                            terms.payout_frequency, "MONTHLY", terms.destination_account_id, terms.destination_account_id)
    assert refused.value.field == "maturity_date"
    assert len(c.deposits.open_certificates()) == held and client.get("/").status_code == 200


# ── a scheduled payment's address ────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("due", ["abc", "", "9999-12-31", "0001-01-01", "2026-10-99"])
def test_a_payment_that_is_not_on_the_schedule_says_so(sample, due):
    c, client = sample
    item = next(i for i in c.planning.items() if i.category_id and i.kind.value == "BILL")
    reply = client.get(f"/plan/items/{item.id}/pay", params={"due": due})
    assert reply.status_code == 303 and "not%20on%20the%20schedule" in reply.headers["location"]
    entries = c.db.scalar("SELECT COUNT(*) FROM transactions")
    for outcome in ("record", "link", "skip", "reopen"):
        reply = client.post(f"/plan/items/{item.id}/pay", data={
            "due": due, "outcome": outcome, "amount": "10", "date_paid": "2026-10-01", "account_id": "1", "transaction_id": "1"})
        assert reply.status_code == 303, outcome
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == entries


# ── numbers and choices no page offers ───────────────────────────────────────────────────────────────────
def test_a_record_number_too_large_to_store_is_no_failure(sample):
    c, client = sample
    account = c.accounts.list(active_only=True)[0].id
    for method, path, data in (
            ("GET", f"/transactions?category={TOO_BIG}", None),
            ("POST", "/investments/new?kind=buy", {"account_id": TOO_BIG, "date": "2026-10-01"}),
            ("POST", f"/accounts/{account}/ownership/new", {"mode": "assign", "date": "2026-10-01", "amount": "5",
                                                          "from_owner_id": TOO_BIG, "to_owner_id": TOO_BIG})):
        reply = client.request(method, path, data=data)
        assert reply.status_code < 500, path
        assert "Traceback" not in reply.text


def test_a_plain_refusal_names_the_problem(sample):
    _, client = sample
    reply = client.post("/setup/guide", data={"action": "nope"})
    assert reply.status_code == 422 and "Choose whether to show or dismiss the setup guide." in reply.text


def test_a_missing_estimate_date_changes_nothing(sample):
    c, client = sample
    link = c.db.scalar("SELECT id FROM reimbursement_receipts ORDER BY id LIMIT 1")
    c.reimbursements.set_estimate_date(link, "2026-09-15")
    reply = client.post(f"/reimbursements/receipts/{link}/estimate-date", data={})
    assert reply.status_code == 400 and "That request was not complete." in reply.text
    assert c.db.scalar("SELECT estimate_date_override FROM reimbursement_receipts WHERE id=?", (link,)) == "2026-09-15"


@pytest.mark.parametrize("field, value", [("amount", "nan"), ("amount", "1e400"), ("category", "abc"), ("category", "1.5"),
                                          ("category", TOO_BIG), ("counterparty_pick", "counterparty:abc")])
def test_an_unreadable_answer_keeps_the_import_review_open(c, setup, field, value):
    account = setup[0]["cib"]
    batch, _ = c.bank_imports.stage(account.id, "september.csv", b"Date,Amount,Counterparty,Notes\n2026-09-20,-40,Shop,\n")
    client = TestClient(create_app(c))
    page = f"/accounts/{account.id}/import/{batch}"
    row = re.search(r'name="amount_(\d+)"', client.get(page + "?rows=all").text)[1]
    answer = {f"amount_{row}": "-40", f"date_{row}": "2026-09-20", f"counterparty_{row}": "Shop",
              f"category_{row}": str(setup[1]["EXP.PERSONAL.FOOD"].id)} | {f"{field}_{row}": value}
    reply = client.post(page + "/confirm", data=answer)
    assert reply.status_code in (200, 400) and f'name="amount_{row}"' in reply.text
    assert c.db.scalar("SELECT status FROM bank_import_rows WHERE id=?", (row,)) == "REVIEW"


def test_a_loan_choice_that_is_no_number_is_refused(sample):
    c, client = sample
    home = c.accounts.create("Flat", "OTHER_ASSET", "2026-01-01")
    reply = client.post(f"/accounts/{home.id}/details", data={"kind": "flat", "loan_item_id": "1.5"})
    assert reply.status_code == 303 and "Choose%20one%20of%20your%20loans" in reply.headers["location"]


# ── links ────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_pc_budget_sends_bills_to_a_page_the_pc_has(sample):
    _, client = sample
    page = client.get("/budget?month=2026-10").text
    assert "Bills to pay" in page and "/money/bills" not in page


def test_recurring_figures_lead_to_the_list_below_them(sample):
    _, client = sample
    page = client.get("/plan/recurring").text
    for anchor in re.findall(r'href="#(recurring-[a-z]+)"', page):
        assert f'id="{anchor}"' in page, anchor
    assert 'href="#recurring-list"' in page


# ── what a crawl of every page and form found (2026-12-22) ─────────────────────────────────────────────────
@pytest.mark.parametrize("address", ["/transactions?month=abc&date_from=x&date_to=y", "/transactions?month=1.5&preset=nope",
                                     "/transactions?month=2026-13&preset=custom"])
def test_a_month_that_is_no_month_opens_the_phones_register(c, setup, address):
    """Something else in the address skipped the month's own check, and the stepper failed counting from it."""
    from lightning.ui.phone.router import mount_phone
    inner = create_app(c)
    mount_phone(inner)

    async def phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await inner(scope, receive, send)
    with TestClient(phone, follow_redirects=False) as client:
        page = client.get(address)
    assert page.status_code == 200 and ("Use the month format" in page.text or "is not a valid month" in page.text)


def test_checking_an_account_on_the_first_day_there_is(sample):
    c, client = sample
    account = c.accounts.list()[0].id
    assert client.get(f"/accounts/{account}/reconcile?date=0001-01-01&balance=5").status_code == 200


def test_a_name_with_a_hidden_character_still_makes_the_import_workbook(c, setup):
    """Excel refuses control characters, so one pasted into a category's name stopped the template for good."""
    from io import BytesIO
    from openpyxl import load_workbook
    from lightning.workflows.starter_workbook import starter_workbook

    c.categories.create(c.categories.get_by_code("EXP.PERSONAL.FOOD").id, "Bak\x0bery")
    names = {row[0].value for row in load_workbook(BytesIO(starter_workbook(c)))["Lists"]["E1:E200"]}
    assert "Bakery" in names

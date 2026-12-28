"""What the phone's plainer pages (IV-11AM) decide behind the drawing: gold already owned moves no cash, one row for
several accounts waiting on one rate, what claims still wait for, and a question for every data check."""
from datetime import date
from decimal import Decimal as D
from html.parser import HTMLParser
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lightning.core.dates import parse_date
from lightning.core.errors import LightningError
from lightning.database.currencies import CurrencyRegistry
from lightning.planning.bill_state import CatchUp
from lightning.reimbursements import still_owed
from lightning.ui.phone.presenters import forecast_gaps
from lightning.ui.phone.presenters.asset_list import asset_groups
from lightning.ui.phone.presenters.integrity import QUESTIONS
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from lightning.workflows.review import ReviewInbox
from lightning.workflows.todo import todo_rows


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def framed(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(framed, follow_redirects=False)


@pytest.mark.parametrize("how,paid", [("owned", D(0)), ("buy", D("40000"))])
def test_gold_already_owned_leaves_the_account_alone(c, setup, how, paid):
    """The account field stays filled behind "I already own it"; only "I'm buying it now" may use it."""
    accounts, _ = setup
    before = c.reporting.account_balance(accounts["cib"].id)
    saved = _phone(c).post("/investments/gold/new", data={
        "kind": "Bar", "karat": "24", "name": "10g bar", "weight": "10", "pieces": "1", "total": "40000",
        "workmanship": "0", "date": "2026-09-05", "paid_how": how, "paid_from": str(accounts["cib"].id), "notes": ""})
    assert saved.status_code == 303, saved.text[:500]
    assert before - c.reporting.account_balance(accounts["cib"].id) == paid


def _missing(name: str, currency: str, identity: str) -> dict:
    return {"label": "Missing valuation", "detail": f"{name} — No {currency}/EGP rate within 7 days", "href": "/x",
            "priority": 1, "review_id": identity}


def test_accounts_waiting_for_one_rate_are_one_row_naming_them(c, setup):
    found = todo_rows(c, date(2026, 12, 31), [], [
        _missing("Dollar savings", "USD", "a"), _missing("Euro cash", "EUR", "b"), _missing("Dollar brokerage", "USD", "c")],
        CatchUp(None, 0, False))
    assert [(row.subject, row.since, row.currency, row.action) for row in found] == [
        ("Add the dollar rate", "Dollar savings, Dollar brokerage", "USD", "Add"),
        ("Add the {currency} rate", "Euro cash", "EUR", "Add")]


def test_a_decision_on_a_folded_row_saves_for_all_or_none(c, setup):
    accounts, _ = setup
    day = parse_date("2026-12-31")
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    for name in ("Dollar savings", "Dollar travel"):
        c.account_flows.open_account(name, "BANK", "2026-09-01", "100", currency="USD")
    inbox = ReviewInbox(c)
    waiting = [item for item in inbox.items(day) if item["label"] == "Missing valuation"]
    ids = [item["review_id"] for item in inbox.items(day) if item["label"] == "Missing valuation"]
    assert len(waiting) >= 2 and len(ids) == len(waiting)
    with pytest.raises(LightningError):
        inbox.decide_all([ids[0], "not-a-reminder"], "reviewed", day)
    left = [item for item in inbox.items(day) if item["label"] == "Missing valuation"]
    assert len(left) == len(ids)  # the good one was not saved on its own
    inbox.decide_all(ids, "reviewed", day)
    assert not [item for item in inbox.items(day) if item["label"] == "Missing valuation"]


def test_still_owed_adds_what_claims_wait_for(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    for amount, expected in (("100", "80"), ("50", "50")):
        expense = c.transactions.record_outflow("2026-09-10", accounts["cib"].id, amount, food)
        c.reimbursements.create_claim(expense.id, expected)
    assert still_owed(c.reimbursements.list_claims()) == D(130)
    page = _phone(c).get("/reimbursements").text
    assert re.search(r"Still owed to you</h2><small>130</small>", page)


def test_every_data_check_is_asked_as_a_question(c, setup):
    names = {check.name for check in c.integrity.checks(date(2026, 9, 30))}
    assert names and names <= set(QUESTIONS), names - set(QUESTIONS)


# ---------------------------------------------------------------- round two (IV-11AN)

def test_every_saved_rate_stays_reachable_and_a_currency_names_its_accounts(c, setup):
    CurrencyRegistry(c.db).register("USD")
    for month in range(1, 7):
        c.fx.save("USD", f"2026-0{month}-01", f"5{month}.25")
    c.account_flows.open_account("Dollar savings", "BANK", "2026-06-01", "100", currency="USD")
    phone = _phone(c)
    rates = phone.get("/settings?section=currencies&tab=rates").text
    first, rest = rates.split('<details class="icon-fold more-rows">')
    assert [f"5{m}.25" in first for m in (6, 5, 4, 3, 2, 1)] == [True] * 4 + [False] * 2
    assert "See all 6 rates" in rest and "52.25" in rest and "51.25" in rest
    mine = phone.get("/settings?section=currencies").text.split("data-currency-mine")[1].split("</section>")[0]
    assert "Your main currency" in mine and "Make main" in mine and "Dollar savings" in mine


def test_the_nisab_bar_is_worked_out_from_the_same_figures(c, setup):
    c.zakat.set_enabled(True)
    c.zakat.save_settings("", "1000000", False, False)
    found = c.zakat.assess()
    page = _phone(c).get("/zakat").text
    width = re.search(r'class="row-meter"[^>]*><i style="width:([\d.]+)%', page).group(1)
    assert D(width) == round(min(found.zakatable_wealth / found.nisab, D(1)) * 100, 1)


@pytest.mark.parametrize("path,data", [
    ("/accounts/{bank}/ownership/new", {"mode": "expense", "amount": "400", "to_owner_id": "", "category_id": ""}),
    ("/accounts/{bank}/convert", {"sent": "10", "received": "1"})])
def test_a_refused_form_says_why_once_and_keeps_the_choice(c, setup, path, data):
    """The phone's frame and the page both printed the error, one above the other."""
    accounts, _ = setup
    page = _phone(c).post(path.format(bank=accounts["cib"].id), data={"date": "2026-09-05"} | data)
    assert page.status_code == 400
    assert page.text.count('class="flash error"') == 1
    if "mode" in data:
        assert re.search(r'name="mode" value="expense" checked', page.text)


def test_what_if_shows_a_comparison_only_once_something_changes(c, setup):
    accounts, _ = setup
    phone = _phone(c)
    empty = phone.get("/plan/scenarios").text
    assert "What if I…" in empty and 'id="scn-result"' not in empty


def test_a_refused_password_change_comes_back_with_its_own_form_open(tmp_path):
    from lightning.runtime.app import profile_app
    from lightning.runtime.devices import Devices
    from lightning.runtime.http import Credentials
    from test_profile_app import create, token
    cfg = Credentials("http://127.0.0.1:9868")
    app = profile_app(cfg, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as client:
        client.get("/__launch", params={"code": cfg.launch_code})
        create(client)
        page = client.get("/profiles")
        forms = re.findall(r'<details class="phone-sheet-row" id="([\w-]+)"( open)?', page.text)
        assert forms == [("password", ""), ("question", ""), ("new-recovery", "")]
        refused = client.post("/profiles/password", data={
            "csrf": token(page.text), "proof": "not the answer", "password": "Another long one 9", "confirm": "Another long one 9"})
        assert re.findall(r'<details class="phone-sheet-row" id="([\w-]+)"( open)?', refused.text)[0] == ("password", " open")
        assert "Lock Lightning" in refused.text


class _Fields(HTMLParser):
    """What a browser would send from the form posting to `action`, as (name, value) pairs."""

    def __init__(self, action: str):
        super().__init__()
        self.action, self.inside, self.pairs = action, False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.inside = a.get("action") == self.action
        if not self.inside or tag != "input" or not a.get("name"):
            return
        if a.get("type") not in ("checkbox", "radio") or "checked" in a:
            self.pairs.append((a["name"], a.get("value") or ""))

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


def _send_as_shown(client, page: str, action: str):
    fields = _Fields(action)
    fields.feed(client.get(page).text)
    data: dict[str, list[str]] = {}
    for name, value in fields.pairs:
        data.setdefault(name, []).append(value)
    assert data, action
    return client.post(action, data=data)


def test_saving_budget_settings_untouched_changes_nothing(c, setup):
    """IV-11AO4: the categories sit behind their row and the choices are switches now; every value still goes along."""
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.settings.set("budget_income_months", "6")
    c.settings.set("budget_manual_monthly_income", "31000")
    c.settings.set("budget_one_off_exclusions", f"[{food}]")
    c.settings.set("budget_carryover_global", "1")
    c.budgets.set_emergency_basis("income")
    phone = _phone(c)
    keys = ("budget_income_months", "budget_manual_monthly_income", "budget_one_off_exclusions", "budget_carryover_global",
            "emergency_fund_basis")
    before = {key: c.settings.get(key) for key in keys}, c.budgets.emergency_basis()
    page = phone.get("/settings?section=budget").text
    assert "1 left out" in page and 'id="outside-the-budget"' in page
    assert _send_as_shown(phone, "/settings?section=budget", "/budget/settings/full").status_code == 303
    assert ({key: c.settings.get(key) for key in keys}, c.budgets.emergency_basis()) == before


def test_saving_zakat_settings_untouched_changes_nothing(c, setup):
    c.zakat.set_enabled(True)
    phone = _phone(c)
    phone.post("/zakat/settings", data={"zakat_day": "2027-03-01", "nisab_basis": "gold", "typed_silver": "50",
                                        "typed_nisab": "90000", "count_worn_gold": "1"})
    before = c.zakat.settings()
    assert before.typed_silver == D("50") and before.count_worn_gold and not before.deduct_debts_due
    # The silver price is out of sight while gold is the basis; it is still sent, so it is not lost.
    assert _send_as_shown(phone, "/settings?section=zakat", "/zakat/settings").status_code == 303
    assert c.zakat.settings() == before


def test_a_payment_keeps_every_action_in_one_list(c, setup):
    accounts, _ = setup
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    paid = c.transactions.record_outflow("2026-09-05", accounts["cib"].id, "300", food, description="Groceries")
    page = _phone(c).get(f"/transactions/{paid.id}").text
    more = page.split("Do more with it", 1)[1].split("</section>", 1)[0]
    for action in (f"/reimbursements?expense_id={paid.id}", f"/plan/from-transaction/{paid.id}", f"pick={paid.id}",
                   f"/activity/{paid.id}/apply", f"/transactions/{paid.id}/refund", f"/transactions/{paid.id}/estimate-date"):
        assert action in more, action
    assert page.count("300") and "Delete" in page and "Edit" in page


def test_investments_are_grouped_by_kind_and_none_is_lost():
    def row(name, code):
        return {"name": name, "class": SimpleNamespace(code=code) if code else None}
    rows_ = [row("COMI", "STOCK.EGX"), row("Azimut", "FUND.MONEY"), row("Fawry", "STOCK"), row("Bar", "GOLD"),
             row("Coin", "SILVER"), row("Old one", ""), row("Bond", "BOND.GOV")]
    groups = asset_groups(rows_)
    assert [(g["title"], [r["name"] for r in g["rows"]]) for g in groups] == [
        ("Stocks", ["COMI", "Fawry"]), ("Funds", ["Azimut"]), ("Gold and silver", ["Bar", "Coin"]),
        ("Other", ["Old one", "Bond"])]


def test_forecast_gaps_say_whether_something_is_left_out_or_only_old(c, setup):
    CurrencyRegistry(c.db).register("USD")
    note = lambda kind: SimpleNamespace(kind=kind)  # noqa: E731
    assert forecast_gaps.present(None, c, {"notes": [note("stale_rate")]})["left_out"] is False
    shown = forecast_gaps.present(None, c, {"notes": [note("stale_rate"), note("no_rate")]})
    assert shown["left_out"] is True and shown["currency_names"]["USD"] == "US Dollar"


def test_the_statement_text_choice_is_sent_from_its_own_sheet(c, setup):
    accounts, _ = setup
    page = _phone(c).get(f"/accounts/{accounts['cib'].id}/import").text
    form = page.split('id="statement-form"', 1)[1].split("</form>", 1)[0]
    assert "encoding" not in form
    assert re.search(r'<select[^>]*(name="encoding"[^>]*form="statement-form"|form="statement-form"[^>]*name="encoding")', page)


@pytest.mark.parametrize("cash", [True, False])
def test_adjust_balance_asks_about_cash_in_hand_not_a_bank(c, setup, cash):
    accounts, _ = setup
    account = c.account_flows.open_account("Pocket money", "CASH_AT_HAND", "2026-09-01", "100") if cash else accounts["cib"]
    page = _phone(c).get(f"/accounts/{account.id}/reconcile").text
    assert ("Count your cash" in page) is cash and ("your bank" in page) is not cash

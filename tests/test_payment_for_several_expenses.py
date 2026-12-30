"""NF-12AT (owner, 2026-12-22): one payment can pay back several expenses. The proof is an equivalence: a company's 834
for two trips must give every figure the same as two payments, 524 and 310, each linked to its own trip."""
import json
from decimal import Decimal
from shutil import copy2

import pytest

from lightning.bootstrap import build
from lightning.core.dates import parse_month
from lightning.core.errors import ValidationError
from lightning.database import migrator

D = Decimal
MONTHS = ("2026-08", "2026-09", "2026-10", "2026-11")


def _profile(path):
    c = build(path)
    bank = c.account_flows.open_account("Bank", "BANK", "2026-07-01", "50000").id
    trip = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    c.transactions.record_outflow("2026-08-03", bank, "90", trip)  # history before the window
    first = c.transactions.record_outflow("2026-09-19", bank, "310", trip, counterparty="Uber").id
    second = c.transactions.record_outflow("2026-09-27", bank, "524", trip, counterparty="Uber").id
    return c, bank, trip, first, second


def _figures(c, trip):
    months = [parse_month(m) for m in MONTHS]
    return json.dumps({
        "estimate": [c.budgets.estimate_spending(*m).get(trip, D(0)) for m in months],
        "plan": [c.budgets.plan_funded_spending(*m).get(trip, D(0)) for m in months],
        "owned": [c.budgets.owned_spending(*m).get(trip, D(0)) for m in months],
        "spent": [sum((row["value"] for row in c.reporting.spending_lines(*m)), D(0)) for m in months],
        "flow": [(c.reporting.cash_flow(*m).inflows, c.reporting.cash_flow(*m).outflows) for m in months],
        "work": [sorted((r["owed"], r["excluded"], r["repaid"], r["refunded"]) for r in c.reimbursements.work_period(*m))
                 for m in months],
        "back": c.reimbursements.expected_back([trip], "2026-09-01", "2026-09-30"),
        "claims": sorted((x["expected"], x["received"], x["merchant_refund"], x["outstanding"], x["issues"])
                         for x in c.reimbursements.list_claims()),
        "reserves": [(r["spent"], r["effective_allocated"]) for r in c.reserves.list_active()],
        "recovered": [(r["paid"], r["returned"]) for r in c.reimbursements.category_recoveries(parse_month("2026-11")[1])],
    }, default=str, sort_keys=True)


def _nothing(c, *_):
    pass


def _claims(c, first, second):
    c.reimbursements.create_claim(first, "310")
    c.reimbursements.create_claim(second, "524")


def _one_claim(c, first, second):
    c.reimbursements.create_claim(second, "524")


def _work(c, first, second):
    c.reimbursements.create_work_claim(first)
    c.reimbursements.create_work_claim(second)


def _reserve(c, first, second):
    pot = c.reserves.create("Trips", "600")["id"]
    c.reserves.allocate(pot, "600")
    c.reserves.set_expense_link(pot, first, "310")
    c.reserves.set_expense_link(pot, second, "200")


def _outside_and_reserve(c, first, second):
    _reserve(c, first, second)
    c.budgets.set_outside_plan(first, True)


def _left_out(c, first, second):
    c.budgets.set_left_out(first, True)


def _moved(c, first, second):
    c.budgets.set_estimate_date(first, "2026-08-20")


CASES = [_nothing, _claims, _one_claim, _work, _reserve, _outside_and_reserve, _left_out, _moved]


@pytest.mark.parametrize("prepare", CASES, ids=lambda f: f.__name__.strip("_"))
@pytest.mark.parametrize("later", [False, True], ids=["before", "after"])
def test_one_shared_payment_equals_two_payments(tmp_path, prepare, later):
    """`later`: the claim, reserve or choice is made after the money was linked, not before."""
    figures = []
    for name, parts in (("one", ["834"]), ("two", ["310", "524"])):
        c, bank, trip, first, second = _profile(tmp_path / f"{name}.db")
        try:
            if not later:
                prepare(c, first, second)
            paid = [c.transactions.record_inflow("2026-10-03", bank, amount, trip, counterparty="ACME").id for amount in parts]
            if len(paid) == 1:
                links = c.paybacks.set_links(paid[0], [second, first])
                assert [(x["expense_id"], x["amount"]) for x in links] == [(first, D("310")), (second, D("524"))]
            else:
                c.paybacks.set_links(paid[0], [first])
                c.paybacks.set_links(paid[1], [second])
            if later and prepare in (_claims, _one_claim, _work):
                with pytest.raises(ValidationError):  # nothing is left to claim once the money came back
                    prepare(c, first, second)
            elif later:
                prepare(c, first, second)
            figures.append(_figures(c, trip))
        finally:
            c.db.close()
    assert figures[0] == figures[1]


def test_an_edit_that_lowers_the_payment_never_counts_more_than_it(c, setup):
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    first = c.transactions.record_outflow("2026-09-19", bank, "310", trip).id
    second = c.transactions.record_outflow("2026-09-27", bank, "524", trip).id
    paid = c.transactions.record_inflow("2026-10-03", bank, "834", trip).id
    c.paybacks.set_links(paid, [first, second])
    c.transactions.update_in_account(paid, account_id=bank, date="2026-10-03", amount=D("400"), category_id=trip)
    assert [x["amount"] for x in c.paybacks.linked(paid)] == [D("310"), D("90")]
    assert c.budgets.estimate_spending(*parse_month("2026-09"))[trip] == D("434")


def test_the_list_offers_only_what_is_not_paid_back(c, setup):
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    old = c.transactions.record_outflow("2026-01-05", bank, "50", trip).id
    lunch = c.transactions.record_outflow("2026-09-20", bank, "75", food).id
    first = c.transactions.record_outflow("2026-09-19", bank, "310", trip).id
    second = c.transactions.record_outflow("2026-09-27", bank, "524", trip).id
    later = c.transactions.record_outflow("2026-10-09", bank, "60", trip).id
    offered = [(x["id"], x["left"]) for x in c.paybacks.choices(trip, "2026-10-03")]
    assert offered == [(second, D("524")), (first, D("310"))]  # not lunch, the old trip or the one after
    paid = c.transactions.record_inflow("2026-10-03", bank, "400", trip).id
    assert [x["id"] for x in c.paybacks.not_linked(parse_month("2026-10")[1])] == [paid]
    c.paybacks.set_links(paid, [first, second])
    assert [(x["id"], x["left"]) for x in c.paybacks.choices(trip, "2026-10-03")] == [(second, D("434"))]
    assert [(x["id"], x["chosen"]) for x in c.paybacks.choices(trip, "2026-10-03", paid)] == [(second, True), (first, True)]
    assert c.paybacks.not_linked(parse_month("2026-10")[1]) == []
    for wrong in (old, lunch, later, paid):
        with pytest.raises(ValidationError):
            c.paybacks.set_links(paid, [first, wrong])
    assert len(c.paybacks.linked(paid)) == 2  # a refused choice changes nothing


def test_money_used_up_is_refused_and_unticking_all_forgets(c, setup):
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    first = c.transactions.record_outflow("2026-09-19", bank, "310", trip).id
    second = c.transactions.record_outflow("2026-09-27", bank, "524", trip).id
    paid = c.transactions.record_inflow("2026-10-03", bank, "310", trip).id
    with pytest.raises(ValidationError, match="used up"):
        c.paybacks.set_links(paid, [first, second])
    c.paybacks.set_links(paid, [first])
    link = c.paybacks.linked(paid)[0]["link_id"]
    c.refunds.set_estimate_date(link, "2026-08-31")
    c.paybacks.set_links(paid, [first])  # the same choice keeps the date chosen for it
    assert c.db.scalar("SELECT estimate_date_override FROM refund_links") == "2026-08-31"
    assert c.paybacks.set_links(paid, []) == [] and c.paybacks.linked(paid) == []


def test_someone_who_owes_you_owes_less_when_the_money_is_linked(c, setup):
    bank, food = setup[0]["cib"].id, c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    dinner = c.transactions.record_outflow("2026-10-04", bank, "1200", food).id
    claim = c.reimbursements.create_claim(dinner, "600")
    paid = c.transactions.record_inflow("2026-10-06", bank, "200", food).id
    assert c.paybacks.choices(food, "2026-10-06")[0]["left"] == D("600")  # what they owe, not the whole dinner
    c.paybacks.set_links(paid, [dinner])
    assert c.reimbursements.list_claims()[0]["outstanding"] == D("400")
    c.paybacks.set_links(paid, [])
    assert c.reimbursements.list_claims()[0]["outstanding"] == claim["outstanding"] == D("600")


def test_an_older_profile_keeps_every_link_and_figure(tmp_path, monkeypatch):
    previous = tmp_path / "schema97"
    previous.mkdir()
    for file in migrator.MIGRATIONS_DIR.glob("*.sql"):
        if int(file.name[:4]) <= 97:
            copy2(file, previous)
    path = tmp_path / "family.db"
    with monkeypatch.context() as old:
        old.setattr(migrator, "MIGRATIONS_DIR", previous)
        c, bank, trip, first, second = _profile(path)
        try:
            refund = c.transactions.record_inflow("2026-10-03", bank, "310", trip).id
            receipt = c.transactions.record_inflow("2026-10-04", bank, "200", trip).id
            c.db.execute("INSERT INTO reimbursement_claims(id,expense_id,expected_e6,created_at,updated_at) "
                         "VALUES (7,?,524000000,'x','x')", (second,))
            c.db.execute("INSERT INTO refund_links VALUES (5,?,?,310000000,'a','b','2026-08-30')", (refund, first))
            c.db.execute("INSERT INTO reimbursement_receipts VALUES (9,7,?,200000000,'c','d',NULL)", (receipt,))
            links = [tuple(r) for t in ("refund_links", "reimbursement_receipts", "ledger_entries")
                     for r in c.db.all(f"SELECT * FROM {t} ORDER BY id")]
        finally:
            c.db.close()
    c = build(path)
    try:
        assert [tuple(r) for t in ("refund_links", "reimbursement_receipts", "ledger_entries")
                for r in c.db.all(f"SELECT * FROM {t} ORDER BY id")] == links
        assert c.db.all("PRAGMA foreign_key_check") == [] and migrator.migrate(c.db) == []
        assert c.db.scalar("SELECT COUNT(*) FROM sqlite_master WHERE name LIKE '%_before'") == 0
        assert c.reimbursements.list_claims()[0]["outstanding"] == D("324")
        assert c.budgets.estimate_spending(*parse_month("2026-09"))[trip] == D("634")  # 834 less the 200 receipt
    finally:
        c.db.close()


@pytest.mark.parametrize("phone", [True, False], ids=["phone", "pc"])
def test_money_back_after_the_month_no_longer_muddies_the_spending_screens(c, setup, phone, monkeypatch):
    """The reason for the link (owner, 2026-12-22): September trips paid back in October. Every spending figure counts
    the money on its effective date, in September; cash keeps the day it arrived."""
    import re

    from tests.test_phone_plain_pages import _phone
    from tests.test_refund_links import _client

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-31")
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    for month in ("2026-08", "2026-09", "2026-10"):
        c.transactions.record_outflow(f"{month}-05", bank, "1000", food, counterparty="Seoudi")
    first = c.transactions.record_outflow("2026-09-19", bank, "310", trip, counterparty="Uber").id
    second = c.transactions.record_outflow("2026-09-27", bank, "524", trip, counterparty="Uber").id
    paid = c.transactions.record_inflow("2026-10-03", bank, "834", trip, counterparty="ACME").id
    client, r = _phone(c) if phone else _client(c, False), c.reporting
    sep, oct_ = parse_month("2026-09"), parse_month("2026-10")

    def lead(month):
        page = client.get(f"/birdview/expenses?period=month&month={month}").text
        main = re.sub(r"<[^>]+>", " ", page[page.index("<main"):])
        return re.search(r"(-?[\d,]+)\s+EGP" if phone else r"You spent(?:\s+so far)?\s+(-?[\d,]+)", main).group(1)   # V2: the phone's answer leads the page

    def spent(period):
        return (r.cash_flow(*period).spent, sum(g.value for g in r.spending_by_category(*period)),
                sum(x["value"] for x in r.spending_lines(*period)), sum(c.budgets.owned_spending(*period).values()),
                sum(c.budgets.estimate_spending(*period).values()), sum(x["amount"] for x in r.spending_calendar(*period)),
                sum(v["spent"] for v in r.flows_by_date(*period).values()),
                sum(v["spending"] for v in r.flows_by_date(*period).values()),
                sum(sum(v.values()) for v in r.money_out_by_category_by_day(*period).values()))

    cash = [(r.cash_flow(*m).inflows, r.cash_flow(*m).outflows, r.cash_flow(*m).net) for m in (sep, oct_)]
    balance = r.account_balance(bank, "2026-10-31")
    assert (lead("2026-09"), lead("2026-10")) == ("1,834", "166")  # muddy: October looks almost free
    c.paybacks.set_links(paid, [first, second])
    assert set(spent(sep)) == set(spent(oct_)) == {D("1000")}
    assert (lead("2026-09"), lead("2026-10")) == ("1,000", "1,000")
    assert r.spending_by_counterparty(*sep) == r.spending_by_counterparty(*oct_) == [("Seoudi", D("1000"))]
    assert [(r.cash_flow(*m).inflows, r.cash_flow(*m).outflows, r.cash_flow(*m).net) for m in (sep, oct_)] == cash
    assert r.account_balance(bank, "2026-10-31") == balance


def test_income_in_an_expense_category_links_what_it_pays_back_in_the_same_save(c, setup, monkeypatch):
    """Add > Income > Transportation (owner, 2026-12-22): the list holds only unpaid expenses of that category, the
    server says the button's words, and one Save records the money and its links."""
    import re

    from tests.test_phone_plain_pages import _phone

    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-31")
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    uber = c.transactions.record_outflow("2026-09-27", bank, "524", trip, counterparty="Uber").id
    bus = c.transactions.record_outflow("2026-09-19", bank, "70", trip, counterparty="Microbus").id
    lunch = c.transactions.record_outflow("2026-09-20", bank, "90", food, counterparty="Seoudi").id
    phone = _phone(c)

    def choices(**query):
        return phone.get("/paybacks/choices", params={"category_id": trip, "date": "2026-10-03", **query}).text

    page = choices()
    assert f'value="{uber}"' in page and f'value="{bus}"' in page and f'value="{lunch}"' not in page
    assert "Link Uber, 524" in choices(amount="524", pays_back=uber)
    assert "Link 2 expenses, 560" in choices(amount="560", pays_back=[uber, bus])
    assert "data-pays-choices" not in choices(date="not a date")
    assert "data-pays-choices" not in choices(category_id=c.categories.get_by_code("INC.UNACCOUNTED").id)
    url = f"/accounts/{bank}/transaction/new"
    form = phone.get(url, params={"kind": "in"}).text
    assert 'data-pays-back="/paybacks/choices" hidden' in form                    # without the script the row stays away
    entry = {"kind": "in", "date": "2026-10-03", "amount": "594", "category_id": str(trip), "counterparty": "ACME",
             "return_to": "/home", "pays_back": [str(uber), str(bus)],
             "submission": re.search(r'name="submission" value="([^"]*)"', form).group(1)}
    refused = phone.post(url, data={**entry, "pays_back": [str(lunch)]}, follow_redirects=False)
    assert refused.status_code == 400 and f'name="pays_back" value="{lunch}"' in refused.text
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")                       # refused whole: nothing was saved
    for _ in range(2):                                                               # sent twice, saved once
        assert phone.post(url, data=entry, follow_redirects=False).status_code == 303
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 1
    paid = c.db.scalar("SELECT MAX(id) FROM transactions")
    assert [(x["expense_id"], x["amount"]) for x in c.paybacks.linked(paid)] == [(bus, D("70")), (uber, D("524"))]
    touched = phone.get(f"/transactions/{paid}").text
    assert f"/transactions/{uber}" in touched and f"/transactions/{bus}" in touched and f"/paybacks/{paid}" in touched
    listed = phone.get("/reimbursements").text
    assert "2 linked" in listed and "Link money back" not in listed
    assert phone.post(f"/paybacks/{paid}", data={"pays_back": str(uber)}, follow_redirects=False).status_code == 400
    assert len(c.paybacks.linked(paid)) == 2                                         # half a request changes nothing
    assert phone.post(f"/paybacks/{paid}", data={"sent": "1"}, follow_redirects=False).status_code == 303
    assert not c.paybacks.linked(paid) and "1 not linked" in phone.get("/reimbursements").text


def test_the_page_never_sends_the_person_to_another_site():
    from lightning.ui.routes.paybacks import safe_return
    assert safe_return("/reimbursements#x") == "/reimbursements#x"
    for bad in ("https://example.com", "//example.com", "/\\example.com", "javascript:1", "", None):
        assert safe_return(bad) == "/reimbursements", bad


def test_the_pc_offers_the_same_expenses_and_the_claim_form_opens_from_its_button(c, setup):
    """The owner's choice for the PC (2026-12-22): Money in lists what it pays back; Reimbursements starts with what needs linking."""
    from fastapi.testclient import TestClient

    from lightning.ui.web import create_app
    bank = setup[0]["cib"].id
    trip = setup[1]["EXP.PERSONAL.FOOD"].id
    first = c.transactions.record_outflow("2026-09-19", bank, "70", trip, counterparty="Microbus").id
    second = c.transactions.record_outflow("2026-09-27", bank, "524", trip, counterparty="Uber").id
    pc = TestClient(create_app(c))
    url = f"/accounts/{bank}/transaction/new"
    form = pc.get(url, params={"kind": "in"}).text
    assert 'data-pays-back="/paybacks/choices"' in form and "pays-back.js" in form
    sent = pc.post(url, data={"kind": "in", "date": "2026-10-03", "amount": "594", "category_id": trip, "counterparty": "ACME",
                              "pays_back": [first, second], "return_to": "/reimbursements"}).text
    assert "Paid back" in sent and "Link money back" not in sent and "Microbus" in sent and "Uber" in sent
    assert {row["expense_id"] for row in c.paybacks.came_back()} == {first, second}
    assert 'id="new-claim-title"' not in sent and 'id="new-claim-title"' in pc.get("/reimbursements?new=1").text


def test_a_refund_corrected_to_less_takes_the_rest_back_from_the_reserve(tmp_path):
    """800 of a 1,000 purchase came back to the reserve that paid it; the refund was really 300. The reserve kept 800,
    the refund list said 800, and the category's month lost 500 of spending."""
    c, bank, trip, first, _ = _profile(tmp_path / "p.db")
    try:
        october = parse_month("2026-10")
        laptop = c.transactions.record_outflow("2026-10-02", bank, "1000", trip).id
        reserve = c.reserves.create("Laptop", "5000")["id"]
        c.reserves.allocate(reserve, "5000")
        c.reserves.set_expense_link(reserve, laptop, "1000")
        refund = c.transactions.record_inflow("2026-10-05", bank, "800", trip).id
        c.paybacks.set_links(refund, [laptop])
        assert c.reserves.get(reserve)["spent"] == D("200")

        c.transactions.update_in_account(refund, account_id=bank, date="2026-10-05", amount=D("300"), category_id=trip)

        assert c.reserves.get(reserve)["spent"] == c.budgets.owned_spending(*october)[trip] == D("700")
        assert c.budgets.plan_funded_spending(*october)[trip] == 0
        assert [x["amount"] for x in c.paybacks.came_back()] == [x["amount"] for x in c.refunds.refunds_of(laptop)] == [D("300")]
        c.transactions.void(refund)
        assert c.paybacks.came_back() == [] and c.reserves.get(reserve)["spent"] == D("1000")
    finally:
        c.db.close()


def test_what_a_claim_still_expects_follows_its_purchase_and_its_receipts(tmp_path):
    """Expected back sat in the month of posting while the purchase counted in the month chosen for it (Yours −524),
    and a receipt corrected to less still counted in full."""
    c, bank, trip, _, second = _profile(tmp_path / "p.db")
    try:
        c.reimbursements.create_claim(second, "524")
        c.budgets.set_estimate_date(second, "2026-10-01")
        september, october = parse_month("2026-09"), parse_month("2026-10")
        back = lambda month: c.reimbursements.expected_back([trip], *month)
        assert (back(september), back(october)) == (0, D("524"))
        receipt = c.transactions.record_inflow("2026-10-04", bank, "500", trip).id
        c.paybacks.set_links(receipt, [second])
        assert back(october) == D("24")
        c.transactions.update_in_account(receipt, account_id=bank, date="2026-10-04", amount=D("100"), category_id=trip)
        assert back(october) == c.reimbursements.list_claims()[0]["outstanding"] == c.refunds.room_for_refund(second)["left"] == D("424")
    finally:
        c.db.close()


def test_a_saved_link_survives_a_long_list_of_newer_expenses(tmp_path):
    c, bank, trip, first, _ = _profile(tmp_path / "p.db")
    try:
        payment = c.transactions.record_inflow("2026-10-20", bank, "310", trip).id
        c.paybacks.set_links(payment, [first])
        for day in range(1, 21):
            for _ in range(4):
                c.transactions.record_outflow(f"2026-10-{day:02}", bank, "50", trip)
        assert [x["expense_id"] for x in c.paybacks.set_links(payment, [first])] == [first]
    finally:
        c.db.close()


# ------------------------------------------------------------------ what is left to pick (NF-12BE)
def _rides(c, setup, *amounts, back="1000"):
    bank, trip = setup[0]["cib"].id, c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    ids = [c.transactions.record_outflow(f"2026-09-{day:02}", bank, amount, trip).id for day, amount in enumerate(amounts, 10)]
    return ids, c.transactions.record_inflow("2026-10-03", bank, back, trip).id


def test_the_balance_follows_each_tick_and_never_passes_the_payment(c, setup):
    (a, b, big, late), paid = _rides(c, setup, "300", "450", "400", "120")
    one = c.paybacks.payment_preview(paid, [a])
    assert (one["covered"], one["remaining"], one["full"], one["percent"]) == (D(300), D(700), False, 30)
    assert not any(row["off"] for row in one["rows"])
    full = c.paybacks.payment_preview(paid, [a, b, big])
    assert [row["part"] for row in full["picked"]] == [D(300), D(450), D(250)] and full["remaining"] == 0 and full["full"]
    assert [row["id"] for row in full["rows"] if row["off"]] == [late]
    over = c.paybacks.payment_preview(paid, [a, b, big, late])          # a tick that finds nothing left is dropped
    assert [row["id"] for row in over["picked"]] == [a, b, big] and over["covered"] == D(1000)
    with pytest.raises(ValidationError, match="used up"):               # and saving refuses it too
        c.paybacks.set_links(paid, [a, b, big, late])


def test_the_last_tick_is_the_one_paid_in_part_and_reopens_so(c, setup):
    (a, b, big), paid = _rides(c, setup, "300", "450", "400")
    c.paybacks.set_links(paid, [big, b, a])                             # the oldest was ticked last
    assert {x["expense_id"]: x["amount"] for x in c.paybacks.linked(paid)} == {a: D(150), b: D(450), big: D(400)}
    again = c.paybacks.payment_preview(paid)
    assert {row["id"]: row["part"] for row in again["picked"]} == {a: D(150), b: D(450), big: D(400)}


def test_five_rows_then_other_which_opens_when_a_tick_is_inside(c, setup):
    ids, paid = _rides(c, setup, *["100"] * 8)
    closed = c.paybacks.payment_preview(paid, [ids[-1]])
    assert (len(closed["rows"]), len(closed["other"]), closed["other_picked"]) == (5, 3, False)
    assert c.paybacks.payment_preview(paid, [ids[0]])["other_picked"]


def test_the_sheet_shows_what_is_left_and_names_a_nameless_purchase(c, setup):
    from tests.test_phone_capture import _phone
    (a, b, big), paid = _rides(c, setup, "300", "450", "400")
    phone = _phone(c)
    page = phone.get(f"/paybacks/{paid}").text
    assert "1,000 left to pick" in page and "OUT-2026" not in page and "Transportation" in page
    drawn = phone.get(f"/paybacks/{paid}/choices?pays_back={a}").text
    assert "700 left to pick" in drawn and 'data-save="Save with 700 left"' in drawn
    drawn = phone.get(f"/paybacks/{paid}/choices?pays_back={a}&pays_back={b}&pays_back={big}").text
    assert "All 1,000 matched" in drawn and "of 400" in drawn
    phone.post(f"/paybacks/{paid}", data={"sent": "1", "pays_back": [a, b, big], "pays_order": f"{big},{b}", "return_to": "/reimbursements"})
    assert {x["expense_id"]: x["amount"] for x in c.paybacks.linked(paid)} == {a: D(150), b: D(450), big: D(400)}

"""Things show where they belong, and a list offers only what can be saved (workflow round, 2026-12-22): trade boxes,
transfers and payments name no account or investment the save refuses; archiving a category or hiding an investment
still in use strands nothing; every page lights up its own section."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lightning.core.dates import fmt_date, today
from lightning.core.errors import ValidationError
from lightning.planning.schedule import describe
from lightning.ui.i18n import translate
from lightning.ui.phone.screens import add_invest
from lightning.ui.sections import for_request
from lightning.ui.web import create_app


@pytest.fixture
def client(c):
    return TestClient(create_app(c), base_url="http://127.0.0.1", follow_redirects=False)


@pytest.fixture
def own(c):
    day = f"{today().year}-01-01"
    bank = c.account_flows.open_account("CIB", "BANK", day, "50000")
    broker = c.account_flows.open_account("THNDR", "BROKERAGE", day, "50000")
    home = c.account_flows.open_account("Gold at home", "PHYSICAL_ASSET", day, "0")
    flat = c.account_flows.open_account("Flat", "OTHER_ASSET", day, "0")
    comi = c.assets.create_investment("Commercial International Bank", "STOCK", "COMI")
    c.investments.buy_total(day, broker.id, comi.id, "10", "900")
    reference = c.assets.get_asset_by_code("REF:GLD-24K")
    c.assets.set_price(reference.id, day, "5000")
    ring = c.physical_items.create(home.id, "Ring", "Ring", "4", 18, reference.id)
    return SimpleNamespace(day=day, bank=bank, broker=broker, home=home, flat=flat, comi=comi, ring=ring)


def options(page: str, name: str) -> str:
    return re.search(rf'<select[^>]*name="{name}".*?</select>', page, re.S).group(0)


def test_the_buy_form_offers_only_what_can_be_held(c, own):
    """Shares at a broker; never a price reference, nor anything in a flat's account."""
    def listed(account):
        return {row["name"] for row in add_invest.context(c, {"at": str(account.id)})["rows"] if row["kind"] != "cash"}

    assert listed(own.broker) == {own.comi.name} and listed(own.flat) == set()
    assert not [row for row in add_invest.find(c, "gold price reference")["found"] if "price reference" in row["name"]]


def test_a_price_reference_is_never_listed_as_something_you_can_own(client, own):
    for url in ("/investments/new?kind=buy", "/investments/assets"):
        page = client.get(url).text
        assert own.comi.name in page and "price reference" not in page, url
    assert "18K gold price reference" in client.get("/investments/prices").text  # its price is still typed there


def test_a_hidden_holding_can_still_be_priced_and_sold_until_it_is_gone(c, client, own):
    c.assets.update_investment(own.comi.id, own.comi.name, active=False)
    assert own.comi.name in client.get("/investments/prices").text
    assert own.comi.name in client.get("/investments/new?kind=sell").text
    c.investments.sell_total(fmt_date(today()), own.broker.id, own.comi.id, "10", "950")
    assert own.comi.name not in client.get("/investments/prices").text
    with pytest.raises(ValidationError, match="is hidden. Show it in lists"):
        c.investments.buy_total(fmt_date(today()), own.broker.id, own.comi.id, "1", "95")


@pytest.mark.parametrize("kind", ["BILL", "LOAN"])
def test_a_bill_or_loan_is_still_paid_after_its_category_is_archived(c, own, kind):
    category = c.categories.get_by_code("EXP.PERSONAL.UTILITIES" if kind == "BILL" else "EXP.SYSTEM.LOANS")
    due = fmt_date(today())
    item = c.planning.create(kind=kind, name="Owed", amount="500", frequency="MONTHLY", start_date=due,
                             category_id=str(category.id), account_id=str(own.bank.id),
                             **({"payment_count": "12"} if kind == "LOAN" else {}))
    assert c.categories.delete_or_archive(category.id) is True
    c.planning.record_payment(item, due, due, "500", own.bank.id)
    assert c.reporting.account_balance(own.bank.id) == 49500
    with pytest.raises(ValidationError, match=f"^{category.name} is archived. Turn it on in Categories first"):
        c.transactions.record_outflow(due, own.bank.id, "5", category.id)  # a new entry still may not use it


def test_payments_transfers_and_gold_name_only_accounts_that_work(c, client, own):
    c.currencies.register("USD")
    c.fx.save("USD", own.day, "50")
    dollars = c.account_flows.open_account("Dollar savings", "BANK", own.day, "0", currency="USD")
    c.account_flows.open_account("Certificates", "DEPOSIT", own.day, "0", institution="NBE")
    due = fmt_date(today())
    bill = c.planning.create(kind="BILL", name="Rent", amount="500", frequency="MONTHLY", start_date=due, account_id=str(own.bank.id),
                             category_id=str(c.categories.get_by_code("EXP.PERSONAL.HOUSING").id))
    pay = options(client.get(f"/plan/items/{bill}/pay?due={due}").text, "account_id")
    assert "CIB" in pay and dollars.name not in pay
    gold = options(client.get("/investments/gold/new").text, "paid_from")
    assert "CIB" in gold and dollars.name not in gold
    move = options(client.get(f"/accounts/{own.bank.id}/transaction/new?kind=transfer").text, "to_account_id")
    assert "THNDR" in move and "Certificates" not in move


@pytest.mark.parametrize("path, query, section, tab", [
    ("/gameya/3", {}, "accounts", "accounts"),
    ("/todo", {}, "overview", "summary"),
    ("/tags/eid", {}, "accounts", "transactions"),
    ("/accounts/3/import/7", {}, "accounts", "import"),
    ("/accounts/3/broker-import", {}, "accounts", "import"),
    ("/accounts/3", {}, "accounts", "accounts"),
    ("/investments/gold/new", {}, "investments", "holdings"),
    ("/investments/certificate", {}, "investments", "holdings"),
    ("/plan/catch-up", {}, "plan", "plan"),
    ("/plan/items/new", {"kind": "BILL"}, "plan", "recurring"),
    ("/plan/items/new", {"kind": "LOAN"}, "plan", "loans"),
    ("/plan/items/4/early-payment", {}, "plan", "loans"),
])
def test_every_page_lights_up_the_tab_it_belongs_to(path, query, section, tab):
    request = SimpleNamespace(url=SimpleNamespace(path=path), query_params=query, app=SimpleNamespace(state=SimpleNamespace()))
    here = for_request(request)
    assert (here["section"].key, here["tab"].key) == (section, tab)


@pytest.mark.parametrize("frequency, every, english, arabic", [
    ("YEARLY", 1, "Yearly on 15 Nov", "سنويًا يوم 15 نوفمبر"),
    ("YEARLY", 2, "Every 2 years on 15 Nov", "كل سنتين يوم 15 نوفمبر"),
    ("MONTHLY", 1, "Monthly on day 15", "شهريًا يوم 15"),
    ("WEEKLY", 2, "Every 2 weeks from 2026-11-15", "كل أسبوعين من 2026-11-15"),
])
def test_a_schedule_reads_in_words_in_both_languages(c, own, frequency, every, english, arabic):
    item = c.planning.get(c.planning.create(
        kind="BILL", name="Club", amount="500", frequency=frequency, interval_count=str(every), start_date="2026-11-15",
        weekend_move="BEFORE", account_id=str(own.bank.id),
        category_id=str(c.categories.get_by_code("EXP.PERSONAL.UTILITIES").id)))
    assert describe(item) == english + " · Previous working day if on a weekend or holiday"
    assert translate(describe(item), "ar") == arabic + " · ولو جه في إجازة، يوم الشغل اللي قبله"


def test_a_plan_name_with_a_nul_character_is_kept_without_it(c, own):
    category = str(c.categories.get_by_code("EXP.PERSONAL.UTILITIES").id)
    values = dict(kind="BILL", amount="5", frequency="MONTHLY", start_date="2026-11-15", category_id=category)
    assert c.planning.get(c.planning.create(name="Wat\x00er", **values)).name == "Water"
    with pytest.raises(ValidationError):
        c.planning.create(name="\x00", **values)


def test_saving_a_form_unchanged_changes_nothing(c, client, own):
    """A certificate keeps its type, an income category keeps its paid-back setting (both were lost on Save)."""
    certificate = c.assets.create_certificate_asset("NBE 3-year")
    page = client.get(f"/investments/assets/{certificate.id}/edit").text
    assert options(page, "class_code").count("<option") == 1 and "Fund ·" not in options(page, "class_code")
    code = c.assets.get_class(certificate.asset_class_id).code
    saved = client.post(f"/investments/assets/{certificate.id}/edit",
                        data={"name": "NBE certificate", "class_code": code, "active": "1", "symbol": certificate.ticker})
    now = c.assets.get_asset(certificate.id)
    assert saved.status_code == 303
    assert (now.name, now.asset_class_id, now.exposure) == ("NBE certificate", certificate.asset_class_id, certificate.exposure)
    with pytest.raises(ValidationError):
        c.assets.update_investment(certificate.id, "NBE", "STOCK")

    salary = c.categories.get_by_code("EXP.WORK.SALARY")
    client.post(f"/categories/{salary.id}/edit", data={"name": salary.name, "code": salary.code})
    assert c.categories.get(salary.id).default_reimbursable == salary.default_reimbursable is True


def test_a_certificate_purchase_is_edited_on_the_certificates_own_page(c, client, own):
    saver = c.account_flows.open_account("Certificates", "DEPOSIT", own.day, "0", institution="NBE")
    year = int(own.day[:4])
    c.deposits.purchase(saver.id, "NBE 3-year", own.day, f"{year}-06-30", f"{year + 3}-01-01", "10000", "22",
                        "SIMPLE", "MONTHLY", None, own.bank.id, own.bank.id)
    bought = c.db.scalar("SELECT id FROM transactions WHERE type='BUY' ORDER BY id DESC LIMIT 1")
    answer = client.get(f"/investments/{bought}/edit")
    assert answer.status_code == 303 and answer.headers["location"].startswith(f"/deposits/{saver.id}?")


def test_a_count_of_one_reads_as_one_in_any_sentence():
    assert translate("{n} accounts, and all of it is yours.", n=1) == "1 account, and all of it is yours."
    assert translate("Late · {n} days", n="1") == "Late · 1 day"
    assert translate("{n} of {m} months", n=1, m=12) == "1 of 12 months"
    assert translate("{n} days", n=21) == "21 days" and translate("{n} months", n="1.1") == "1.1 months"


def test_a_new_phone_profile_can_add_its_first_transaction_from_activity(c):
    from lightning.ui.phone.router import mount_phone
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def as_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    phone = TestClient(app, base_url="http://127.0.0.1")
    links = set(re.findall(r'href="([^"]*add-transaction[^"]*)"', phone.get("/activity").text))
    assert links and all(phone.get(link).status_code == 200 for link in links)


def test_an_old_entry_is_edited_refunded_and_split_after_its_category_is_archived(c, client, own):
    food, dining = (c.categories.get_by_code(f"EXP.PERSONAL.{code}") for code in ("FOOD", "DINING"))
    spent = c.transactions.record_outflow(own.day, own.bank.id, "100", food.id)
    back = c.transactions.record_refund(own.day, own.bank.id, "20", food.id)
    bill = c.planning.create(kind="BILL", name="Club", amount="5", frequency="MONTHLY", start_date=own.day,
                             category_id=str(food.id), account_id=str(own.bank.id))
    assert c.categories.delete_or_archive(food.id)
    for url in (f"/transactions/{spent.id}/edit-popup", f"/transactions/{back.id}/edit-popup", f"/plan/items/{bill}/edit"):
        assert re.search(rf'value="{food.id}"[^>]*selected', options(client.get(url).text, "category_id")), url
    new = options(client.get(f"/accounts/{own.bank.id}/transaction/new?kind=outflow").text, "category_id")
    assert f'value="{food.id}"' not in new  # a new entry does not offer it
    c.transactions.update_money(spent.id, own.day, own.bank.id, "90", food.id)
    c.transactions.update_refund(back.id, own.day, own.bank.id, "10", food.id)
    c.refunds.record_refund(spent.id, own.day, "5")
    c.transactions.update_expense_split(spent.id, [(food.id, "50"), (dining.id, "40")])
    with pytest.raises(ValidationError, match="is archived"):
        c.transactions.update_refund(c.transactions.record_refund(own.day, own.bank.id, "1", dining.id).id,
                                     own.day, own.bank.id, "1", food.id)


def test_a_category_lightning_files_entries_under_is_archived_never_deleted(c, own):
    """Dividends, fees and zakat find theirs by code: deleting an unused one stopped every dividend from saving."""
    tax = c.categories.get_by_code("EXP.INVEST.TAX")
    assert c.categories.delete_or_archive(tax.id) is True
    assert c.categories.get_by_code("EXP.INVEST.TAX").active is False
    with pytest.raises(ValidationError, match="code is fixed"):
        c.categories.update(tax.id, tax.name, "EXP.INVEST.WITHHELD")
    mine = c.categories.create(tax.parent_id, "Broker gifts")
    assert c.categories.delete_or_archive(mine.id) is False  # one you added and never used is really deleted

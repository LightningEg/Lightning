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
from lightning.ui.routes.register import _trade_choices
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


def test_a_trade_box_offers_only_what_its_account_can_hold(c, own):
    def offered(account):
        return {row["name"] for row in _trade_choices(c, account, [])}

    broker = offered(own.broker)
    assert own.comi.name in broker and len(broker) > 100
    assert not {n for n in broker if "price reference" in n} and "Ring" not in broker
    assert offered(own.home) == {"Ring"}
    assert offered(own.flat) == set()  # shares are held at a broker, never in a flat's account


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
    c.account_flows.open_account("Certificates", "DEPOSIT", own.day, "0")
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
    ("/needs-you", {}, "overview", "summary"),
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

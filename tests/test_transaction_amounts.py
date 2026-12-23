"""Exact native bank differences and owned cash flow on the phone."""
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ValidationError
from lightning.database.currencies import CurrencyRegistry
from lightning.ui.web import create_app


def test_bank_check_preserves_fils(c):
    from test_phone_capture import _phone

    day = "2026-09-30"
    CurrencyRegistry(c.db).register("KWD")
    c.fx.save("KWD", day, "160")
    bank = c.account_flows.open_account("Dinars", "BANK", day, "100", currency="KWD")
    assert c.reconciliation.balance(bank.id, day) == D("100")
    for client in (TestClient(create_app(c)), _phone(c)):
        with client:
            page = client.get(f"/accounts/{bank.id}/reconcile?date={day}&balance=100.001")
            assert page.status_code == 200
            assert "100.000" in page.text and "100.001" in page.text and "+0.001" in page.text
            assert "Post adjustment" not in page.text
            assert "up to two decimal places" in page.text
    with pytest.raises(ValidationError, match="two decimal places"):
        c.reconciliation.adjust(bank.id, day, D("100.001"))
    assert c.reconciliation.balance(bank.id, day) == D("100")


def test_phone_day_net_excludes_others_and_counts_conversion_fee(c):
    from test_phone_capture import _phone

    day = "2026-09-30"
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", day, "50")
    bank = c.account_flows.open_account("Bank", "BANK", day, "10000")
    usd = c.account_flows.open_account("Dollars", "BANK", day, "0", currency="USD")
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    owner = c.counterparties.create("Someone")
    c.transactions.record_inflow(day, bank.id, "2000", salary, owner_id=owner)
    c.transactions.record_inflow(day, bank.id, "100", salary)
    c.transactions.record_conversion(day, bank.id, usd.id, "500", "10", fee="5")
    assert c.reporting.register_flows(bank.id, day, day) == (100, 5)
    with _phone(c) as client:
        page = client.get(f"/accounts/{bank.id}")
        net = page.text.split('class="phone-day-net">')[1].split("</span>")[0]
        assert net == "+95"
        c.transactions.record_inflow(day, usd.id, "2", salary)
        foreign = client.get(f"/accounts/{usd.id}?month=2026-09")
        net = foreign.text.split('class="phone-day-net">')[1].split("</span>")[0]
        assert net == "+100 EGP"


def test_currency_conversion_amount_column_matches_account_currency(c):
    from tests.screens import visible_text

    day = "2026-12-31"
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", day, "50")
    bank = c.account_flows.open_account("Bank", "BANK", day, "10000")
    usd = c.account_flows.open_account("Dollars", "BANK", day, "0", currency="USD")
    c.transactions.record_conversion(day, bank.id, usd.id, "500", "10")
    with TestClient(create_app(c)) as client:
        page = client.get(f"/accounts/{usd.id}")
        text = visible_text(page.text)
        assert "Amount (USD)" in text
        assert "+10 ≈ +500 EGP" in text


@pytest.mark.parametrize("fresh", [True, False])
def test_foreign_account_ownership_matches_native_balance(c, fresh):
    from test_phone_capture import _phone
    from tests.screens import visible_text

    day = "2026-09-30"
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", day, "50")
    if fresh:
        c.fx.save("USD", "2026-12-31", "50")
    bank = c.account_flows.open_account("Shared", "BANK", day, "8000", currency="USD")
    c.transactions.record_inflow(day, bank.id, "2000", c.categories.get_by_code("EXP.WORK.SALARY").id,
                                 owner_id=c.counterparties.create("Someone"))
    for client in (TestClient(create_app(c)), _phone(c)):
        with client:
            page = client.get(f"/accounts/{bank.id}")
            text = visible_text(page.text)
            assert "10,000 USD" in text and "8,000 USD" in text and "2,000 USD" in text


def test_phone_daily_net_stays_whole_across_pages_and_search(c):
    from test_phone_capture import _phone

    bank = c.account_flows.open_account("Bank", "BANK", "2026-12-01", "10000")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    for _ in range(52):
        c.transactions.record_outflow("2026-12-31", bank.id, "1", food, counterparty="Lunch")
    c.transactions.record_outflow("2026-12-31", bank.id, "8", food, counterparty="Dinner")
    with _phone(c) as client:
        for query, expected in [("", "−60"), ("Lunch", "−52")]:
            for number in (1, 2):
                page = client.get(f"/accounts/{bank.id}", params={"q": query, "page": number, "page_size": 50})
                assert page.status_code == 200
                net = page.text.split('class="phone-day-net">')[1].split("</span>")[0]
                assert net == expected


def test_conversion_fee_belongs_only_to_sending_account_in_search(c):
    day = "2026-12-31"
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", day, "50")
    bank = c.account_flows.open_account("Bank", "BANK", day, "10000")
    usd = c.account_flows.open_account("Dollars", "BANK", day, "0", currency="USD")
    c.transactions.record_conversion(day, bank.id, usd.id, "500", "10", fee="5", notes="ExchangeDesk")
    with TestClient(create_app(c)) as client:
        for path, fee in [(f"/accounts/{bank.id}", 5), (f"/accounts/{usd.id}", 0), ("/transactions", 5)]:
            page = client.get(path, params={"q": "ExchangeDesk"})
            assert page.status_code == 200 and page.context["rows"]
            assert page.context["matched_flows"] == (0, fee)

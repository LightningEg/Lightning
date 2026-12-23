"""Settings data checks should detect even a one-piastre discrepancy."""
from datetime import date
from decimal import Decimal as D


def test_cash_check_detects_one_piaster_without_changing_the_ledger(c, monkeypatch):
    day = date(2026, 12, 31)
    bank = c.account_flows.open_account("Bank", "BANK", day.isoformat(), "10000").id
    fund = c.reserves.create("Savings", "2000")["id"]
    c.reserves.allocate(fund, "1999.99")

    def check():
        return next(item for item in c.integrity.checks(day) if item.name == "Free cash matches your entries")

    original = c.reporting.owned_liquid_cash
    result = check()
    assert result.status == "PASS"
    assert result.actual == D("8000.01")
    with monkeypatch.context() as patch:
        patch.setattr(c.reporting, "owned_liquid_cash", lambda as_of: original(as_of) + D("0.01"))
        mismatch = check()
        assert mismatch.status == "ISSUE"
        assert mismatch.difference == D("0.01")
    assert check().status == "PASS"
    assert c.reconciliation.balance(bank, day.isoformat()) == 10000


def test_missing_rate_does_not_certify_unvalued_spendable_cash(c):
    from lightning.database.currencies import CurrencyRegistry

    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    bank = c.account_flows.open_account("Dollars", "BANK", "2026-09-01", "100", currency="USD")
    c.accounts.set_spendable(bank.id, True)

    def check():
        return next(item for item in c.integrity.checks("2026-12-31") if item.name == "Free cash matches your entries")

    assert check().status == "INCOMPLETE"
    c.fx.save("USD", "2026-12-31", "51")
    result = check()
    assert result.status == "PASS"
    assert result.actual == result.expected == 5100

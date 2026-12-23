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

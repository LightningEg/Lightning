"""Run from the project root with PYTHONPATH=. ; uses a fresh SQLite file per scenario."""
import os
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from lightning.core.errors import ValidationError
from lightning.bootstrap import build
from lightning.database.currencies import CurrencyRegistry
from lightning.investments.broker_import import BrokerImport, read_ibkr

os.environ.update(LIGHTNING_TODAY="2026-09-30", LIGHTNING_PRICES_OFFLINE="1")


def broker(c, name, amount):
    return c.account_flows.open_account(name, "BROKERAGE", "2026-09-01", amount)


def stock(c, symbol):
    return c.assets.create_investment(symbol, "STOCK", symbol)


def transfer(c):
    a, b = broker(c, "A", "5000"), broker(c, "B", "0")
    c.accounts.set_cost_method(a.id, "fifo")
    s = stock(c, "AAA")
    for day, price in [("02", "100"), ("03", "200")]:
        c.investments.buy("2026-09-" + day, a.id, s.id, "10", price)
    c.investments.move_units("2026-09-04", a.id, b.id, s.id, "10")
    assert {p.account_label: p.cost_basis for p in c.investments.portfolio("2026-09-04").open} == {"A": 2000, "B": 1000}
    print("FIFO cost after move", [(p.account_label, p.cost_basis) for p in c.investments.portfolio("2026-09-04").open])


def checkpoint(c):
    a = broker(c, "A", "5000")
    x, y = stock(c, "XXX"), stock(c, "YYY")
    for s in (x, y):
        c.investments.buy("2026-09-02", a.id, s.id, "10", "100")
    c.assets.set_price(y.id, "2026-09-30", "120")
    c.investments.sell("2026-09-30", a.id, x.id, "1", "110")
    c.reevaluations.process_due()
    print("September checkpoints", [tuple(r) for r in c.db.all(
        "SELECT p.reason,a.name,e.return_base_e6/1000000.0 FROM reevaluation_periods p "
        "JOIN reevaluation_entries e ON e.period_id=p.id JOIN financial_assets a ON a.id=e.asset_id")])


def statements(c):
    first, second = broker(c, "A", "2000"), broker(c, "B", "2000")
    parser = BrokerImport(c)
    raw = (b"Trades,Header,Asset Category,Symbol,Currency,Quantity,Proceeds,Comm in EGP,Date/Time\n"
           b"Trades,Data,Stocks,AAA,EGP,10,-1000,0,2026-09-02\n")
    statement = read_ibkr(raw)
    for a in (first, second):
        assert parser.post(a.id, statement).count("posted") == 1
        assert parser.post(a.id, statement).count("imported") == 1
    empty = read_ibkr(b"Statement,Header,Field Name,Field Value\nStatement,Data,Period,September 30 2026\n")
    print("no statement positions, existing ledger holding", parser.check_positions(first.id, empty))
    withholding = read_ibkr(b"Withholding Tax,Header,Currency,Date,Description,Amount\n"
                            b"Withholding Tax,Data,EGP,2026-09-04,AAA(TEST),-15\n")
    print("unmatched withholding rows retained", len(withholding.events))
    multi = read_ibkr(raw.replace(b"Comm in EGP", b"Comm in USD").replace(b"1000,0,2026-09-02", b"500,2,2026-09-05"))
    for attempt in (1, 2):
        if attempt == 2:
            CurrencyRegistry(c.db).register("USD")
            c.fx.save("USD", "2026-09-05", "50")
            pocket = c.accounts.pocket_for(first, "USD", create=True)
            c.transactions.record_inflow("2026-09-05", pocket.id, "10", c.categories.get_by_code("EXP.WORK.SALARY").id)
        print("foreign commission attempt", attempt, [(r.status, r.message) for r in parser.post(first.id, multi).rows])


    assert c.reporting.account_balance(pocket.id, "2026-09-05") == 8
    print("USD cash after retry, expected 8", c.reporting.account_balance(pocket.id, "2026-09-05"))


def trade_matrix(c):
    # Two purchases and a sale with both total-entry fee conventions.
    cases = 0
    for method in ("average", "fifo"):
        for fee in (0, 6):
            for included in (False, True):
                for sold in (4, 12, 20):
                    a = broker(c, f"Broker {cases}", "10000")
                    c.accounts.set_cost_method(a.id, method)
                    s = stock(c, f"T{cases}")
                    for day, gross in (("02", 1000), ("03", 2000)):
                        c.investments.buy_total("2026-09-" + day, a.id, s.id, "10", str(gross + (fee if included else 0)),
                                                fees=str(fee), fees_included=included)
                    gross_sale = sold * 175
                    c.investments.sell_total("2026-09-04", a.id, s.id, str(sold), str(gross_sale - (fee if included else 0)),
                                             fees=str(fee), fees_included=included)
                    basis = D(3000 + 2 * fee)
                    removed = (sold * basis / 20 if method == "average" else
                               min(10, sold) * D(1000 + fee) / 10 + max(0, sold-10) * D(2000 + fee) / 10)
                    h = c.investments.portfolio("2026-09-04", a.id).positions[0]
                    assert (h.quantity, h.cost_basis, h.realized) == (20-sold, basis-removed, gross_sale-fee-removed)
                    assert c.reporting.account_balance(a.id, "2026-09-04") == 10000 - basis + gross_sale - fee
                    cases += 1
    print("buy/sell cash, units, remaining cost and realized gain matched", cases, "of", cases)


def currency_transfer(c):
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-09-01", "50")
    a, b = broker(c, "A", "0"), broker(c, "B", "0")
    c.accounts.set_cost_method(a.id, "fifo")
    src = c.accounts.add_pocket(a.id, "USD")
    dst = c.accounts.add_pocket(b.id, "USD")
    print("FIFO broker, new pocket method", a.name, c.accounts.get(a.id).cost_method, src.cost_method)
    asset = c.assets.create_investment("Shares", "STOCK", "AAA", mic="XNAS", currency="USD")
    c.investments.add_holding(src.id, asset.id, "10", "1000", "2026-09-02")
    c.investments.move_units("2026-09-03", src.id, dst.id, asset.id, "10")
    h = c.investments.portfolio("2026-09-03", dst.id).open[0]
    assert h.cost_basis == 50000 and src.cost_method == "fifo"
    print("USD 1000 opening cost moved at 50 EGP/USD, destination base cost", h.cost_basis)


def change_listing(c):
    a = c.assets.create_investment("Shares", "STOCK", "AAA", mic="XCAI")
    try:
        c.assets.update_investment(a.id, a.name, mic="XNAS")
    except ValidationError:
        assert c.assets.get_asset(a.id).mic == "XCAI"
    else:
        raise AssertionError("accepted a cross-currency listing edit")


def corrected_terms(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "5000")
    a = c.account_flows.open_account("CDs", "DEPOSIT", "2026-09-01", "0", institution="Bank")
    cd, _ = c.deposits.purchase(a.id, "CD", "2026-09-01", "2026-09-01", "2027-09-01", "3650",
                                "10", "SIMPLE", "AT_MATURITY", "MONTHLY", bank.id, bank.id)
    for rate in (10, 20):
        if rate == 20:
            c.deposits.update_certificate(cd.terms.id, name="CD", lockup_end_date="2026-09-01",
                maturity_date="2027-09-01", annual_rate="20", interest_method="SIMPLE",
                payout_frequency="AT_MATURITY", compounding_frequency="MONTHLY", destination_account_id=bank.id)
        c.reevaluations.process_due()
        saved = c.db.scalar("SELECT value_base_e6 FROM reevaluation_entries WHERE asset_id=?", (cd.terms.asset_id,))
        assert D(saved) / 1000000 == (3679 if rate == 10 else 3708)
        print("CD rate, holdings value, saved checkpoint", rate,
              c.investments.portfolio("2026-09-30", a.id).open[0].value, D(saved) / 1000000)


if __name__ == "__main__":
    for scenario in (trade_matrix, transfer, checkpoint, statements, currency_transfer, change_listing, corrected_terms):
        with TemporaryDirectory() as tmp:
            c = build(Path(tmp) / "audit.db")
            try:
                scenario(c)
            finally:
                c.db.close()

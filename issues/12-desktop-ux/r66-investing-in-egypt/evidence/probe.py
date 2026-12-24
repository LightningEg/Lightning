"""r66's probes: disposable demo profiles, dummy data only. Prints what the services answer.

Run from anywhere in a checkout: python issues/12-desktop-ux/r66-investing-in-egypt/evidence/probe.py
Another checkout (a pull request's worktree): R66_ROOT=/path/to/it python .../probe.py
"""
import csv
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(os.environ.get("R66_ROOT") or next(p for p in Path(__file__).resolve().parents if (p / "lightning" / "bootstrap.py").exists()))
sys.path.insert(0, str(ROOT))
os.environ["LIGHTNING_PRICES_OFFLINE"] = "1"
os.environ.setdefault("LIGHTNING_TODAY", "2026-12-24")

from lightning.assets import catalog  # noqa: E402
from lightning.assets.risk import default_risk  # noqa: E402
from lightning.bootstrap import build  # noqa: E402
from lightning.core.dates import fmt_date, today  # noqa: E402
from lightning.core.errors import LightningError  # noqa: E402
from lightning.demo import build_demo  # noqa: E402


def household(demo=True):
    c = build(str(Path(tempfile.mkdtemp()) / "probe.db"), backup_on_start=False)
    if demo:
        build_demo(c)
    return c, {a.name: a for a in c.accounts.list()}


DAY = fmt_date(today())


def gold(c, acc):
    bar = c.physical_items.create(acc["Gold at home"].id, "Bar 5 g", "Bar", "5", 24, c.assets.get_asset_by_code("REF:GLD-24K").id)
    return c.investments.buy_total(DAY, acc["Gold at home"].id, bar, "1", "30,000", acc["CIB Payroll"].id, "", "0", True)


def f1_payment_and_gold():
    c, acc = household()
    gold(c, acc)
    right = c.position.at(today()).net_worth
    c, acc = household()
    paid = c.transactions.record_outflow(DAY, acc["CIB Payroll"].id, "30,000", c.categories.get_by_code("EXP.PERSONAL.SHOPPING").id, counterparty="BTC Gold")
    bought = gold(c, acc)
    both = c.position.at(today()).net_worth
    print(f"F1 the bank message first, then the gold: net worth {both:,.0f}, right figure {right:,.0f}, short by {right - both:,.0f}")
    try:
        c.transactions.merge_preview(bought.id, paid.id)
        print("   merge offered")
    except LightningError as exc:
        print("   merge refused:", exc)
    c, acc = household()
    bought = gold(c, acc)
    batch, _ = c.bank_imports.stage(acc["CIB Payroll"].id, "s.csv", f"Date,Counterparty,Amount\n{DAY},BTC GOLD,-30000\n".encode())
    row = c.bank_imports.preview(batch)[1][0]
    print("   the gold first, then the bank's line: linked to it by default:", row["_default_match"] == f"link:{bought.id}")


def f4_f6_f8_f9_catalogue():
    rows = list(csv.DictReader(open(ROOT / "lightning/assets/egx_instruments.csv", encoding="utf-8-sig")))
    funds = [r for r in rows if r["kind"] == "Fund"]
    print("F4 names with Arabic letters:", sum(any("\u0600" <= ch <= "\u06ff" for ch in r["name"]) for r in rows), "of", len(rows))
    for ticker in ("BYA", "BCU"):
        row = next(r for r in funds if r["ticker"] == ticker)
        print("F6", ticker, row["name"], row["class_code"], "->", default_risk(row["class_code"]))
    print("F8, F9 funds:", len(funds), dict(Counter(r["class_code"] for r in funds)), "| linked to a price number:", len(catalog.fund_links()))


def f2_buy_from_the_bank():
    c, acc = household()
    share = next(a for a in c.assets.investments() if a.code == "STK:COMI")
    try:
        c.investments.buy_total(DAY, acc["THNDR"].id, share.id, "50", "5,000", acc["CIB Payroll"].id, "", "0", True)
        print("F2 bought")
    except LightningError as exc:
        print("F2 a share paid from the bank:", exc)


def f5_certificate():
    c, acc = household()
    cib = acc["CIB Payroll"].id
    c.deposits.purchase(acc["NBE CDs"].id, "Three-year", DAY, None, "2029-12-24", "20,000", "18.75", "SIMPLE", "MONTHLY", "MONTHLY", cib, cib, term_years="3")
    terms = c.deposits.list_certificates(acc["NBE CDs"].id)[-1].terms
    print("F5 certificate bought", terms.start_date, "matures", terms.maturity_date, "| earliest withdrawal saved as", terms.lockup_end_date)


def f3_new_add_screen():
    try:
        from lightning.ui.phone.screens import add_invest
    except ImportError:
        print("F3 this build has no Invest tab in Add (pull request 958)")
        return
    c, _ = household(demo=False)
    print("F3 no broker yet:", {q: len(add_invest.find(c, q)) for q in ("COMI", "AZG", "gold")})
    c, _ = household()
    print("   with a broker:", {q: [r["short"] for r in add_invest.find(c, q)][:3] for q in ("AZG", "ذهب", "بلتون", "التجاري الدولي", "Osoul")})


def f7_monthly_goal():
    c, _ = household()
    before = c.forecaster.forecast(today()).safe_to_spend
    c.settings.set("investment_monthly_goal", "10000")
    after = c.forecaster.forecast(today()).safe_to_spend
    print(f"F7 Safe to spend before and after 'Invest this every month' with 10,000: {before:,.0f}, {after:,.0f}")


for probe in (f1_payment_and_gold, f2_buy_from_the_bank, f3_new_add_screen, f4_f6_f8_f9_catalogue, f5_certificate, f7_monthly_goal):
    probe()

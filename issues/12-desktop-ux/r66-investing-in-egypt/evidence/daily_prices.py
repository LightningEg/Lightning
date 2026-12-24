"""r66, "Risk first": a year of daily closes through the app's own price reader, and what month-ends alone would say.

Needs the network (query1.finance.yahoo.com). Public prices only; nothing about a person is read or sent.
Run from anywhere in a checkout: python issues/12-desktop-ux/r66-investing-in-egypt/evidence/daily_prices.py
"""
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lightning" / "bootstrap.py").exists())))

from lightning.market.http import Polite  # noqa: E402
from lightning.market.sources import yahoo  # noqa: E402

SINCE = (date.today() - timedelta(days=364)).isoformat()
OUNCE = Decimal("31.1034768")


def biggest_fall(closes):
    """The most lost from a high to a later low: (share lost, day of the high, day of the low)."""
    peak, peak_day, worst = None, "", (Decimal(0), "", "")
    for day, close in closes:
        if peak is None or close > peak:
            peak, peak_day = close, day
        worst = min(worst, (close / peak - 1, peak_day, day))
    return worst


def tell(name, closes):
    year = [(day, close) for day, close in closes if day >= SINCE]
    month_ends = list({day[:7]: (day, close) for day, close in year}.values())
    low, high, (last_day, last) = min(c for _, c in year), max(c for _, c in year), year[-1]
    fall, start, end = biggest_fall(year)
    print(f"{name}: {last:,.2f} on {last_day}, year {low:,.2f} to {high:,.2f}, {(1 - last / high) * 100:.1f}% below its high, "
          f"biggest fall {-fall * 100:.1f}% ({start} to {end}), from month-ends {-biggest_fall(month_ends)[0] * 100:.1f}%")


session = Polite()
for ticker in ("COMI", "FWRY"):
    tell(ticker, [(q.date, q.close) for q in yahoo.fetch_history(session, f"EG:{ticker}", "2y")])
dollar = [(q.date, q.close) for q in yahoo.fetch_history(session, "USD/EGP", "2y")]
gold = []
for q in yahoo.fetch_history(session, "XAU/USD", "2y"):
    known = [rate for day, rate in dollar if day <= q.date]
    if known:
        gold.append((q.date, q.close / OUNCE * known[-1] * 21 / 24))
tell("Gold, 21K a gram in EGP, world price", gold)

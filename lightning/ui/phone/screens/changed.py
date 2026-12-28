"""What changed in your investments (owner, 2026-12-26: "Should be its own page with charts not a block of text"; the swipe
box was picked from two mockups). Did I gain or lose, why, which ones, and how the start became the end, all for the one
period in the header. The sums are lightning/investments/report.py's."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlencode

from lightning.core.dates import fmt_date, today
from lightning.core.errors import LightningError
from lightning.core.money import ZERO, quantize
from lightning.investments.report import (contribution_breakdown, explain_period, gain_on_invested, invested_scope, investment_period,
                                          period_performance, ranked_with_other, reconcile_portfolio, results_by_asset, start_to_end)
from lightning.ui import river
from lightning.ui import status as page_status
from lightning.ui.periods import parse_period

NAMES = {"price": "Prices moved", "fx": "Exchange rates", "sales": "Sold at a gain", "income": "Interest and dividends",
         "added": "You added", "out": "You took out", "owned": "You already had, added now", "cash_rate": "Exchange rate on your cash"}
LIST_NOTES = {"price": "how much each price moved it", "fx": "how much the exchange rate moved it", "all": "gain or loss of each one"}


def _period(c, query):
    try:
        return parse_period(query, today(), c.reporting.first_activity_date()), ""
    except LightningError as exc:
        return parse_period({}, today()), exc.message


def _query(period, **more) -> str:
    month = period.start_text[:7]
    dates = {"date_from": month, "date_to": period.end_text[:7]} if period.key == "custom" else {}
    return urlencode({"period": period.key, **({"month": month} if period.key == "month" else dates), **more})


def _shows(amount) -> bool:
    """A figure that would read 0 in whole pounds is not worth a bar."""
    return bool(amount) and quantize(amount, 0) != ZERO


def _read(c, period) -> dict:
    start, end = period.start_text, period.end_text
    before = fmt_date(period.start - timedelta(days=1))   # not money: dates
    scope = invested_scope(c.accounts, c.assets)   # the same total as Investments and Money: no flat, no savings circle
    report = investment_period(c.db, c.accounts, c.assets, c.reporting, start, end, scope)
    report.update(reconcile_portfolio(c.investments, c.accounts, c.reporting, report, start, end))
    _, by_asset = results_by_asset(c.investments, c.money_from_others, c.reporting, before, end)
    by_asset = {key: row for key, row in by_asset.items() if key not in scope.left_out}
    contributors, remainder = contribution_breakdown(by_asset, report["result"])
    held = {h.asset_id for h in c.investments.portfolio(end).open}   # only what is still held has a page to open
    tail = "?" + urlencode({"date": end, "start": start})
    opens = lambda asset: f"/investments/holding/{asset}{tail}" if asset in held else ""  # noqa: E731
    which = [{"name": r["label"], "amount": r["result"], "href": opens(r["asset_id"])} for r in contributors]
    if remainder:
        which.append({"name": "", "amount": remainder, "href": ""})   # costs no single investment caused
    return {"report": report, "before": before, "which": [r for r in which if _shows(r["amount"])], "opens": opens,
            "explain": explain_period(report, start, end)}


def _bars(rows: list[dict], running: bool = False) -> dict:
    drawn = river.spans([r["amount"] for r in rows], running)
    return {**drawn, "rows": [{**r, **bar} for r, bar in zip(rows, drawn["bars"], strict=True)]}


def build(c, query) -> dict:
    """``state``: empty (nothing was ever invested), waiting (a price or a rate is missing), still (nothing moved), or moved."""
    period, error = _period(c, query)
    found = _read(c, period)
    report, explain, current = found["report"], found["explain"], period.end >= today()
    result, link = report["result"], lambda part: "/investments/changed/list?" + _query(period, part=part)
    lines = start_to_end(report)
    held = bool(report["holdings"] or report["opening"]["holdings"] or any(line["amount"] for line in lines))
    parts = [{"name": NAMES[p["key"]] if p["amount"] > ZERO or p["key"] != "sales" else "Sold at a loss", "amount": p["amount"],
              "note": "after tax and fees" if p["key"] == "income" and len(p["rows"]) > 1 else "",
              "href": p.get("href") or (p["rows"][0]["href"] if p["key"] == "income" and len(p["rows"]) == 1 else link(p["key"])),
              "popup": bool(p.get("href") or p["key"] == "income" and len(p["rows"]) == 1)}
             for p in explain["parts"] if _shows(p["amount"])]
    state = "waiting" if result is None else "moved" if _shows(result) or parts else "still" if held else "empty"
    top, rest = ranked_with_other(found["which"]) if state == "moved" else ([], None)
    growth, bench = (period_performance(c, report, found["before"], period.end_text) if state == "moved" else (None, None))
    share = growth if growth is not None else gain_on_invested(report)
    gap = getattr(bench, "gap", None)
    paid_only = not _shows(report["withdrawn"])   # nothing was taken out: only a certificate's interest left, to the bank
    between = [{**line, "name": "Interest paid to your bank" if line["key"] == "out" and paid_only else NAMES.get(line["key"], ""),
                "note": "with {amt} interest paid to your bank" if line["key"] == "out" and not paid_only and _shows(report["recon_paid_out"]) else ""}
               for line in lines[1:-1] if _shows(line["amount"])]
    why = _bars([*parts, {"amount": -result}], running=True) if state == "moved" and parts else None   # down to zero: You gained's own bar
    total_bar = why["rows"].pop() if why else None
    return {"state": state, "period": period, "error": error, "current": current, "result": result, "loss": state == "moved" and result < ZERO,
            "share": abs(share) if share is not None and abs(share) >= 0.05 else None, "bench": gap if gap and _shows(gap) else None,
            "gap": page_status.result_gap(explain["missing"], period.key, current) if result is None else None,
            "why": why, "total_bar": total_bar,
            "which": _bars(top) if top else None, "rest": rest, "rest_count": len(found["which"]) - len(top),   # not money: a count
            "all_link": link("all"), "lines": {"start": lines[0]["amount"], "end": lines[-1]["amount"], **_bars(between)} if lines and held else None,
            "paid_out": report["recon_paid_out"], "added": explain["new_money"], "withdrawn": explain["withdrawn"], "money_href": explain["money_href"],
            "stale": [r["name"] for r in explain["stale"]], "at_cost": list(dict.fromkeys(r["asset"] for r in explain["at_cost"]))}


def listed(c, query) -> dict | None:
    part = str(query.get("part", ""))
    period, _ = _period(c, query)
    found = _read(c, period)
    if part == "all":
        rows, total = found["which"], found["report"]["result"]
    else:
        chosen = next((p for p in found["explain"]["parts"] if p["key"] == part and p["rows"]), None)
        if chosen is None:
            return None
        rows = [{"name": r["name"], "amount": r["amount"], "href": r.get("href") or found["opens"](r.get("asset_id")),
                 "popup": bool(r.get("href"))} for r in chosen["rows"] if _shows(r["amount"])]
        total = chosen["amount"]
    if not rows or total is None:
        return None
    rows, _ = ranked_with_other(rows, len(rows))
    return {"title": NAMES.get(part, "Which ones"), "note": LIST_NOTES.get(part, ""), "translate": part == "income", "total": total, "period": period,
            "bars": _bars(rows), "back": "/investments/changed?" + _query(period)}

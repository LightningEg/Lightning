"""Traceable, owner-scoped investment report derived from posted ledger entries."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_DOWN, Decimal

from lightning.accounts.domain import INVESTMENT_ACCOUNT_TYPES, AccountType
from lightning.core.memo import request_cached
from lightning.core.money import ZERO, from_e6

from .lots import LotLine, build_lots, lot_type, replay_transfers
from .owned import counts_as_invested


@dataclass(frozen=True)
class Scope:
    """What "invested" means on Investments and Money: brokers with their cash, certificates and deposits, gold and other
    things bought to grow. A flat, a car or a savings circle is yours too, but it is not in that total."""
    accounts: tuple[int, ...]
    cash_accounts: frozenset[int]  # where a balance is investing money: brokers and deposits
    left_out: frozenset[int]  # assets that are not investing (a flat, a car)
    cash_assets: frozenset[int]

    def holds(self, account_id: int, asset_id: int) -> bool:
        if asset_id in self.cash_assets:
            return account_id in self.cash_accounts
        return account_id in self.accounts and asset_id not in self.left_out


def invested_scope(accounts, assets) -> Scope:
    held = [a for a in accounts.list(active_only=False)
            if a.account_type in INVESTMENT_ACCOUNT_TYPES or a.account_type == AccountType.DEPOSIT]
    listed = assets.list_assets()
    return Scope(tuple(a.id for a in held),
                 frozenset(a.id for a in held if a.account_type in (AccountType.BROKERAGE, AccountType.DEPOSIT)),
                 frozenset(a.id for a in listed if not a.is_cash and not counts_as_invested(assets.get_class(a.asset_class_id).code)),
                 frozenset(a.id for a in listed if a.is_cash))


def investment_period(db, accounts, assets, reporting, start: str, end: str, scope: Scope | None = None):
    """The investment report for a period, with its Result.

    Change in unrealized gain = Unrealized gain at the end − Unrealized gain the day before the start.
    Result = Realized gain + Change in unrealized gain + Dividends and interest − Tax withheld − Broker fees
    (None if a price is missing). Dividends and interest are gross; tax withheld and broker fees are costs.
    ``scope`` (invested_scope) leaves out what you own but did not invest, and stays with the report.
    """
    from datetime import date, timedelta
    closing = build_investment_report(db, accounts, assets, reporting, start, end, scope)
    before = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
    opening = build_investment_report(db, accounts, assets, reporting, start, before, scope)
    change = (None if closing["unrealized"] is None or opening["unrealized"] is None
              else closing["unrealized"] - opening["unrealized"])
    closing["unrealized_change"] = change
    closing["result"] = None if change is None else (closing["realized"] + change + closing["dividends"]
                                                      - closing["tax"] - closing["fees"])
    closing["opening"], closing["scope"] = opening, scope
    return closing


def explain_period(report: dict, start: str, end: str, stale_days: int = 45) -> dict:
    """NF-3AZ9: what changed in a period, as the parts of its Result and the rows behind each.

    Parts: price change on what you hold, exchange-rate change, gain from sales, income (dividends and interest, less
    tax withheld and broker fees). They add to Result exactly when no price is missing; a missing price makes the
    total unavailable and is listed, as is a price older than ``stale_days``. New money is shown beside, never inside, the
    result. Nothing here is advice: it reads the same report the Investments page already shows."""
    from datetime import date, timedelta
    opening = report.get("opening") or {}
    before = {(h.get("account_id"), h.get("asset_id"), h["account"]): h for h in opening.get("holdings", [])}
    price_rows, fx_rows = [], []
    seen = set()
    for h in report["holdings"]:
        key = (h.get("account_id"), h.get("asset_id"), h["account"])
        seen.add(key)
        if h["unrealized"] is None:
            continue
        old = before.get(key)
        old_unreal = old["unrealized"] if old and old["unrealized"] is not None else ZERO
        delta = h["unrealized"] - old_unreal
        fx_delta = ZERO
        if h.get("fx_part") is not None:
            fx_delta = h["fx_part"] - (old["fx_part"] if old and old.get("fx_part") is not None else ZERO)
            fx_rows.append({"name": h["asset"], "amount": fx_delta, "asset_id": h.get("asset_id"), "account_id": h.get("account_id")})
        price_rows.append({"name": h["asset"], "amount": delta - fx_delta, "asset_id": h.get("asset_id"),
                           "account_id": h.get("account_id")})
    for key, h in before.items():
        if key in seen or h["unrealized"] is None:
            continue
        detail_row = {"name": h["asset"], "asset_id": h.get("asset_id"), "account_id": h.get("account_id")}
        opening_fx = h.get("fx_part") or ZERO
        fx_rows.append({**detail_row, "amount": -opening_fx})
        price_rows.append({**detail_row, "amount": opening_fx - h["unrealized"]})
    price_rows = [r for r in price_rows if r["amount"]]
    fx_rows = [r for r in fx_rows if r["amount"]]
    detail = f"/investments/report-detail?from={start}&to={end}&kind="
    income_rows = [{"name": "Dividends and interest", "amount": report["dividends"], "href": detail + "dividends"}]
    if report["tax"]:
        income_rows.append({"name": "Tax withheld", "amount": -report["tax"], "href": detail + "dividends"})
    if report["fees"]:
        income_rows.append({"name": "Broker fees", "amount": -report["fees"], "href": detail + "flows"})
    known = report.get("unrealized_change") is not None
    parts = [
        {"key": "price", "amount": sum((r["amount"] for r in price_rows), ZERO), "rows": price_rows},
        {"key": "fx", "amount": sum((r["amount"] for r in fx_rows), ZERO), "rows": fx_rows},
        {"key": "sales", "amount": report["realized"], "rows": [], "href": detail + "sales"},
        {"key": "income", "amount": sum((r["amount"] for r in income_rows), ZERO), "rows": income_rows},
    ]
    limit = (date.fromisoformat(end) - timedelta(days=stale_days)).isoformat()
    stale = [{"name": h["asset"], "price_date": h["price_date"]} for h in report["holdings"]
             if h.get("price_source") not in ("BALANCE", "COST") and not h.get("certificate")
             and h.get("price_date") and h["price_date"] < limit]
    return {"parts": parts, "total": sum((p["amount"] for p in parts), ZERO) if known else None,
            "result": report.get("result"), "new_money": report["new_money"], "withdrawn": report["withdrawn"],
            "missing": opening.get("missing", []) + report.get("missing", []), "at_cost": report.get("at_cost", []), "stale": stale,
            "money_href": detail + "flows" + ("&only=invested" if report.get("scope") else ""), "start": start, "end": end}


def reconcile_portfolio(investments, accounts, reporting, report: dict, start: str, end: str) -> dict:
    """The portfolio reconciliation for a period: closing value (holdings + investment cash) against opening value
    + Money added + Result + opening balances entered in the period - certificate interest paid to the bank
    - the exchange-rate revaluation of investment cash.

    Cash held in another currency (a dollar brokerage) moves in profile currency with the rate while no posting
    touches it. That move is not an investment result, so it is its own line: `recon_cash_revaluation` = the
    change in the cash's value less what the period's postings moved in. Every figure is None when a price or
    rate is missing."""
    opening = report["opening"]

    def portfolio_value(snapshot):
        if snapshot["value"] is None or snapshot["investment_cash"] is None:
            return None
        return snapshot["value"] + snapshot["investment_cash"]

    out = {"recon_opening": portfolio_value(opening), "recon_closing": portfolio_value(report)}
    scope = report.get("scope")
    portfolio_types = INVESTMENT_ACCOUNT_TYPES | {AccountType.DEPOSIT, AccountType.GAMEYA}
    invest_ids = [a.id for a in accounts.list(active_only=False) if a.account_type in portfolio_types]
    out["opening_adjustments"] = investments.opening_adjustments(scope.accounts if scope else invest_ids, start, end, scope)
    out["recon_result"] = report["result"]
    # A certificate's interest is its return (inside Result) but lands on the bank, outside the portfolio.
    paid_out = sum((paid["amount"] for paid in reporting.certificate_interest(end) if paid["date"] >= start), ZERO)
    out["recon_paid_out"] = paid_out
    out["recon_cash_revaluation"] = (
        report["investment_cash"] - opening["investment_cash"] - report["cash_flow_base"]
        if opening["investment_cash"] is not None and report["investment_cash"] is not None else None)
    out["recon_difference"] = (
        out["recon_closing"] - out["recon_opening"] - report["net_money"] - out["recon_result"]
        - out["opening_adjustments"] + paid_out - out["recon_cash_revaluation"]
        if None not in (out["recon_opening"], out["recon_closing"], out["recon_result"],
                        out["recon_cash_revaluation"]) else None)
    return out


def start_to_end(report: dict) -> list[dict]:
    """The reconciliation as the lines a person reads, start to end: the first and the last are what the investments were
    worth, and the lines between add up from one to the other. [] while a price or a rate is missing. ``report`` holds
    ``reconcile_portfolio``'s figures. Certificate interest that landed on a bank left with the money taken out."""
    if report["recon_difference"] is None:
        return []
    between = [("owned", report["opening_adjustments"]), ("added", report["new_money"]),
               ("out", -(report["withdrawn"] + report["recon_paid_out"])), ("result", report["recon_result"]),
               ("cash_rate", report["recon_cash_revaluation"] + report["recon_difference"])]
    return [{"key": "start", "amount": report["recon_opening"]}, *({"key": k, "amount": v} for k, v in between if v),
            {"key": "end", "amount": report["recon_closing"]}]


def gain_on_invested(report: dict) -> Decimal | None:
    """The period's result as a percentage of everything that was invested in it: the value at the start, what was already
    owned and entered since, and the new money. Money taken out is not taken off, so selling most of it cannot inflate it."""
    if report["recon_opening"] is None:
        return None
    return period_growth(report["result"], report["recon_opening"] + report["opening_adjustments"], report["new_money"])


def ranked_with_other(rows: list[dict], shown: int = 5) -> tuple[list[dict], Decimal | None]:
    """The rows that moved most, and what the rest come to together (None when nothing is left out)."""
    ranked = sorted(rows, key=lambda r: -abs(r["amount"]))
    rest = ranked[shown:]
    return ranked[:shown], sum((r["amount"] for r in rest), ZERO) if rest else None


def period_growth(result: Decimal | None, opening_value: Decimal | None, money_added: Decimal) -> Decimal | None:
    """Growth = Net gain or loss ÷ (Portfolio value at the start + Money added), as a percentage.
    None when the result is unavailable or nothing was invested."""
    if result is None or opening_value is None:
        return None
    base = opening_value + money_added
    return result / base * 100 if base > ZERO else None


def period_performance(c, report, before: str, end: str):
    """Link close-to-close portfolio returns. Flows dated on a day settle at its close.

    The boundary includes brokerage cash and distributions paid out to a bank.
    Require dated marks for traded assets and FX, including at each external flow.
    """
    from .benchmark import SETTING_KEY, benchmark, parse_history

    def mark(snapshot, day):
        if snapshot["missing"] or snapshot["value"] is None:
            return None
        currencies = set(snapshot.get("investment_cash_by_currency", {}))
        for h in snapshot["holdings"]:
            if not h.get("certificate") and (h["price_source"] == "COST" or h["price_date"] != day):
                return None
            currencies.add(h.get("currency", c.base_currency))
        for currency in currencies - {c.base_currency}:
            rate = c.reporting.valuer.fx(currency, day)
            if rate is None or rate.date != day:
                return None
        return snapshot["value"] + snapshot["investment_cash"]

    flows = defaultdict(Decimal, report.get("dated_flows", {}))
    for paid in c.reporting.certificate_interest(end):
        if paid["date"] > before:
            flows[paid["date"]] -= paid["amount"]
    previous = mark(report["opening"], before)
    final = mark(report, end)
    if (previous is None or final is None or report.get("opening_adjustments")
            or report["recon_difference"] is None or abs(report["recon_difference"]) > Decimal("0.01")):
        return None, None
    investor_flows = [(before, -previous)] if previous else []
    investor_flows.extend((day, -amount) for day, amount in flows.items() if amount)
    comparison = benchmark(investor_flows, final, end, parse_history(c.settings.get(SETTING_KEY)))
    factor = Decimal(1)
    invested = False
    for day in sorted({end} | {d for d, amount in flows.items() if amount}):
        value = final if day == end else mark(build_investment_report(
            c.db, c.accounts, c.assets, c.reporting, day, day, report.get("scope")), day)
        if value is None:
            return None, comparison
        before_flow = value - flows[day]
        if before_flow < ZERO or previous < ZERO:
            return None, comparison
        if previous:
            factor *= before_flow / previous
            invested = True
        elif before_flow:
            return None, comparison
        previous = value
    return ((factor - 1) * 100 if invested else None), comparison


def investing_rate(money_added: Decimal, net_flow: Decimal) -> Decimal | None:
    """Investing rate = Money added ÷ Net flow, as a percentage: the share of what you kept that you invested
    (owner, feedback ticket 89, 2026-10-14). None when nothing was kept. Money added beyond what was kept came
    from earlier savings, so the rate stops at 100%."""
    if net_flow <= ZERO:
        return None
    return min(max(money_added, ZERO), net_flow) / net_flow * 100


def income_split(flow, money_added: Decimal) -> dict | None:
    """Where each 100 that came in went: ``invested``, ``cash`` (kept, not invested) and ``spent``, whole percentages of
    Money in that always add up to 100 (owner, 2026-12-29). None when nothing was kept, or the rate says nothing."""
    if flow.inflows <= ZERO or flow.net <= ZERO or flow.rate_says_nothing:
        return None
    kept = round(flow.savings_rate)
    invested = min(round(flow.invested_from_net(money_added) / flow.inflows * 100), kept)
    return {"invested": invested, "cash": kept - invested, "spent": 100 - kept}


def saved_and_invested(flow, money_added: Decimal) -> dict:
    """Signed financial rates with a bounded, nonnegative savings/overspending picture."""
    inflow = flow.inflows
    saved = max(flow.net, ZERO)
    excess = max(-flow.net, ZERO)
    state = "overspent" if excess else "saved" if inflow > ZERO else "empty"
    displayed_rate = (excess if excess else saved) / inflow * 100 if inflow > ZERO else None
    saved_cells = min(100, max(0, round(saved / inflow * 100))) if inflow > ZERO else 0
    excess_cells = min(100, max(0, round(excess / inflow * 100))) if inflow > ZERO else (100 if excess else 0)
    cells = (["overspent"] * excess_cells + ["spent"] * (100 - excess_cells) if excess else
             ["kept"] * saved_cells + ["spent"] * (100 - saved_cells) if inflow > ZERO else [""] * 100)
    bar = {"cells": cells, "kept": saved, "saved_amount": saved, "spent_amount": flow.outflows,
           "overspent_amount": excess, "state": state, "displayed_rate": displayed_rate,
           "excess_rate": excess / inflow * 100 if inflow > ZERO else None}
    return {"saved": flow.savings_rate, "invested": investing_rate(money_added, flow.net),
            "split": income_split(flow, money_added),
            "saved_cells": saved_cells, "bar": bar, "money_in": inflow,
            "net": flow.net, "money_added": money_added}


@request_cached(deep=True)
def foreign_gain_split(units: Decimal, cost_native: Decimal, cost_base: Decimal, price: Decimal,
                       rate: Decimal) -> tuple[Decimal, Decimal]:
    """(price part, FX part) of a foreign holding's unrealized gain in the profile currency.

    price part = (value - cost) in the holding's own currency x today's rate
    FX part    = cost in the holding's own currency x today's rate - cost in the profile currency
    They add up to value x rate - cost in the profile currency: the unrealized gain the Investments tab shows."""
    value_native = units * price
    return (value_native - cost_native) * rate, cost_native * rate - cost_base


def build_investment_report(db, accounts, assets, reporting, start: str, end: str, scope: Scope | None = None):
    """Return period flows and end positions for the user's own investment portfolio, or for ``scope`` alone."""
    account_rows = accounts.list(active_only=False)
    account_by_id = {a.id: a for a in account_rows}
    investment_account_ids = {a.id for a in account_rows if a.account_type in INVESTMENT_ACCOUNT_TYPES}
    # Only a brokerage holds uninvested cash. A balance kept in a physical-asset or "Other" account
    # (a share of a flat, a car) is the value of that asset: a holding, never brokerage cash.
    brokerage_ids = {a.id for a in account_rows if a.account_type == AccountType.BROKERAGE}
    # Cash left in a deposit account (older profiles kept CD money as cash there) is a deposit, and
    # deposits are holdings (owner decision 2026-10-04: everything that is not cash under one roof).
    # A gam'eya circle is the same: its balance is its value and instalments and the payout cross the boundary.
    # While you owe the circle (a negative balance) this page shows it below zero, so it reconciles; the
    # Position (Overview) moves that debt to What you owe instead.
    balance_ids = (investment_account_ids - brokerage_ids) | {
        a.id for a in account_rows if a.account_type in (AccountType.DEPOSIT, AccountType.GAMEYA)}
    portfolio_ids = set(scope.accounts) if scope else investment_account_ids | balance_ids
    if not portfolio_ids:
        return {"new_money": ZERO, "withdrawn": ZERO, "net_money": ZERO,
                "dividends": ZERO, "tax": ZERO, "fees": ZERO, "realized": ZERO, "unresolved_dividends": 0,
                "holdings": [], "investment_cash": ZERO, "missing": [], "at_cost": [], "cost": ZERO,
                "value": ZERO, "unrealized": ZERO, "cash_flow_base": ZERO}
    rows = db.all(
        f"SELECT le.*,fa.is_cash,t.id AS txn_id,t.type,t.ref,t.status,t.description,c.code AS category_code, "
        f"da.asset_id AS dividend_asset_id "
        f"FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id "
        f"JOIN financial_assets fa ON fa.id=le.asset_id "
        f"LEFT JOIN categories c ON c.id=le.category_id "
        f"LEFT JOIN investment_dividend_assets da ON da.transaction_id=t.id "
        f"WHERE t.status='POSTED' AND t.type<>'VAL' AND le.owner_id IS NULL AND le.date<=? "
        # only transactions that touch a portfolio account or a non-cash asset can change this report
        f"AND le.transaction_id IN (SELECT x.transaction_id FROM ledger_entries x "
        f"JOIN financial_assets fa ON fa.id=x.asset_id WHERE fa.is_cash=0 "
        f"OR x.account_id IN ({','.join('?' for _ in portfolio_ids)})) "
        f"ORDER BY le.date,t.id,le.line_no", (end, *sorted(portfolio_ids)))
    if scope:
        rows = [r for r in rows if scope.holds(r["account_id"], r["asset_id"])]
    if any(r["type"] == "TRF" and (r["memo"] or "").startswith("Move ") for r in rows):
        rows = replay_transfers(rows, {a.id: a.cost_method for a in account_rows})
    # Metadata is stable for this read-only report invocation. Loading it once
    # avoids one SELECT per historical ledger row while keeping all results
    # local to this report (no cross-request invalidation concerns).
    asset_by_id = {a.id: a for a in assets.list_assets()}
    # Average cost is retained independently for each account and asset.
    pool_lines, pool_native = defaultdict(list), defaultdict(list)
    movements = defaultdict(Decimal)
    dividends = tax = fees = ZERO
    cash_quantities = defaultdict(Decimal)
    cash_flow_base = ZERO   # what the period's postings moved into brokerage cash, at the rate of each day
    asset_balances = defaultdict(Decimal)   # (account, cash asset) -> balance held as an asset's value
    # Use asset metadata by id; account boundaries are determined by account type.
    for row in rows:
        key = (row["owner_id"], row["account_id"], row["asset_id"])
        asset = asset_by_id[row["asset_id"]]
        q, amount = from_e6(row["quantity_e6"]), from_e6(row["amount_base_e6"])
        if asset.is_cash:
            if row["account_id"] in brokerage_ids:
                cash_quantities[row["asset_id"]] += q
                if row["date"] >= start:
                    cash_flow_base += amount
            elif row["account_id"] in balance_ids:
                asset_balances[(row["account_id"], row["asset_id"])] += q
            if row["account_id"] in investment_account_ids and row["date"] >= start:
                if row["category_code"] == "EXP.INVEST.TAX":  # withheld from a dividend: a cost, not a lower dividend
                    tax -= amount
                elif row["category_code"] == "EXP.INVEST.FEES" and row["account_id"] in brokerage_ids:
                    fees -= amount  # the broker's own charge
                elif ((row["type"] == "DIV" and row["effect"] != "INTERNAL") or row["category_code"] in
                      ("EXP.INVEST.DIVIDEND", "EXP.INVEST.INTEREST")):
                    dividends += amount
            continue
        # (A reinvested dividend's units line is a purchase like any other; its income is counted above.)
        kind = lot_type(row["type"], row["description"])
        pool_lines[key].append(LotLine(row["date"], kind, row["effect"], q, amount, dict(row).get("opened")))
        pool_native[key].append(LotLine(row["date"], kind, row["effect"], q, from_e6(row["amount_e6"]), dict(row).get("opened")))
    books = {}
    for key, lines in pool_lines.items():
        method = account_by_id[key[1]].cost_method
        base, native = build_lots(lines, method, key[0]), build_lots(pool_native[key], method, key[0])
        books[key] = {"units": base.quantity, "cost": base.cost, "cost_native": native.cost, "realized": base.realized}
    # A certificate's interest lands on the bank account; it is still the certificate's return.
    dividends += sum((paid["amount"] for paid in reporting.certificate_interest(end) if paid["date"] >= start), ZERO)
    # Portfolio boundary movement per source transaction: inside-to-inside lines cancel. Deposit
    # accounts are inside: buying a certificate from the bank is money added (owner decision 2026-10-04).
    for row in rows:
        if (row["date"] < start or row["type"] in ("DIV", "OPN") or row["category_code"] in
                ("EXP.INVEST.DIVIDEND", "EXP.INVEST.INTEREST", "EXP.INVEST.TAX") or
                (row["category_code"] == "EXP.INVEST.FEES" and row["account_id"] in brokerage_ids)):
            continue
        acc = row["account_id"]
        if acc in portfolio_ids:
            movements[(row["date"], row["transaction_id"])] += from_e6(row["amount_base_e6"])
    # Normalize transaction deltas: positive means cash/value entered the portfolio.
    new_money = withdrawn = ZERO
    dated_flows = defaultdict(Decimal)
    for (day, _), delta in movements.items():
        dated_flows[day] += delta
        if delta > ZERO:
            new_money += delta
        elif delta < ZERO:
            withdrawn -= delta
    period_realized = _realized_between(rows, start, end, {a.id: a.cost_method for a in account_rows},
                                        {a.id for a in asset_by_id.values() if a.is_cash})
    holdings = []; total_cost = total_value = unrealized = ZERO; missing=[]; at_cost=[]
    holdings_unavailable = False
    for (owner_id, account_id, asset_id), b in books.items():
        if b["units"] <= ZERO:
            continue
        asset = asset_by_id[asset_id]
        valuation = reporting.value_of(asset_id, b["units"], end)
        value = valuation.value
        if value is None:
            missing.append({"asset": asset.name, "reason": valuation.reason or "Missing confirmed market price"})
            holdings_unavailable = True
        else:
            # Before an asset's first price, what you paid is the best value there is: count it at
            # cost (no gain yet) and say so, rather than making the whole result unavailable.
            if valuation.source == "COST":
                at_cost.append({"asset": asset.name, "since": valuation.price_date})
            total_value += value
            unrealized += value-b["cost"]
        total_cost += b["cost"]
        price_part = fx_part = None  # a holding in another currency: its gain from price and from the exchange rate
        if (value is not None and asset.currency != reporting.base_currency and valuation.price is not None
                and valuation.source != "COST"):
            fx_rate = reporting.valuer.fx(asset.currency, end)
            if fx_rate:
                price_part, fx_part = foreign_gain_split(b["units"], b["cost_native"], b["cost"], valuation.price,
                                                         fx_rate.rate)
                fx_part = value - b["cost"] - price_part  # the two parts add to the gain to the cent
        holdings.append({"account": account_by_id[account_id].label, "asset": asset.name,
                         "account_id": account_id, "asset_id": asset.id,
                         "units": b["units"], "cost": b["cost"], "value": value,
                         "realized": b["realized"], "unrealized": None if value is None else value-b["cost"],
                         "price_date": valuation.price_date, "price_source": valuation.source,
                         "currency": asset.currency, "cost_native": b["cost_native"],
                         "price_part": price_part, "fx_part": fx_part,
                         # IV-12J4: a certificate is valued from its terms, so it never has an "old price"
                         "certificate": account_by_id[account_id].account_type == "DEPOSIT"})
    for (account_id, cash_asset_id), quantity in asset_balances.items():
        if quantity == ZERO:
            continue
        valuation = reporting.value_of(cash_asset_id, quantity, end)
        account = account_by_id[account_id]
        if valuation.value is None:
            missing.append({"asset": account.name, "reason": valuation.reason or "Missing dated exchange rate"})
            holdings_unavailable = True
            continue
        total_value += valuation.value
        total_cost += valuation.value
        holdings.append({"account": account.label, "asset": account.name, "units": quantity, "cost": valuation.value,
                         "value": valuation.value, "realized": ZERO, "unrealized": ZERO,
                          "currency": asset_by_id[cash_asset_id].currency,
                         "price_date": end, "price_source": "BALANCE"})
    cash = ZERO
    cash_unavailable = False
    cash_by_currency: dict[str, Decimal] = {}
    for cash_asset_id, quantity in cash_quantities.items():
        if quantity == ZERO:
            continue
        valuation = reporting.value_of(cash_asset_id, quantity, end)
        asset = assets.get_asset(cash_asset_id)
        if valuation.value is None:
            missing.append({"asset": f"{asset.currency} investment cash", "reason": valuation.reason or "Missing dated exchange rate"})
            cash_unavailable = True
        else:
            cash += valuation.value
            cash_by_currency[asset.currency] = cash_by_currency.get(asset.currency, ZERO) + valuation.value
    unresolved = db.scalar("SELECT COUNT(*) FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
                           "LEFT JOIN investment_dividend_assets da ON da.transaction_id=t.id "
                           "WHERE t.status='POSTED' AND t.type='DIV' AND le.owner_id IS NULL AND da.asset_id IS NULL "
                           "AND le.date BETWEEN ? AND ?", (start,end)) or 0
    # Brokerage cash is reported on its own (investment_cash); it is cash you own, not a holding.
    return {"dated_flows": dict(dated_flows), "new_money": new_money, "withdrawn": withdrawn, "net_money": new_money-withdrawn,
            "dividends": dividends, "tax": tax, "fees": fees, "realized": period_realized, "holdings": holdings,
            "investment_cash": None if cash_unavailable else cash, "cost": total_cost,
            "investment_cash_by_currency": cash_by_currency, "cash_flow_base": cash_flow_base,
            "value": None if holdings_unavailable else total_value,
            "unrealized": None if holdings_unavailable else unrealized,
            "missing": missing, "at_cost": at_cost, "unresolved_dividends": unresolved}


def _realized_between(rows, start, end, methods=None, cash_assets=frozenset()):
    """Gains locked in by sales (and returns of capital) dated start..end, by each account's cost method."""
    pools = defaultdict(list)
    for row in rows:
        if row["date"] > end or row["asset_id"] is None:
            continue
        # Caller rows include cash; only sale/buy/opening investment lines have signed units and no cash asset.
        kind = lot_type(row["type"], row["description"])
        if kind not in ("BUY", "SEL", "OPN", "DIV", "SPL") and not (kind == "TRF" and row["asset_id"] not in cash_assets):
            continue
        pools[(row["owner_id"], row["account_id"], row["asset_id"])].append(LotLine(
            row["date"], kind, row["effect"], from_e6(row["quantity_e6"]), from_e6(row["amount_base_e6"]), dict(row).get("opened")))
    realized = ZERO
    for (owner_id, account_id, asset_id), lines in pools.items():
        method = "average" if asset_id in cash_assets else (methods or {}).get(account_id, "average")
        realized += sum((piece.gain for piece in build_lots(lines, method, owner_id).disposals if piece.sold >= start), ZERO)
    return realized


def contribution_breakdown(asset_results, result):
    """Rank dated gains and preserve any unattributed part of the ledger result."""
    contributors = sorted((r for r in asset_results.values() if r["result"]), key=lambda r: -abs(r["result"]))
    remainder = (result - sum((r["result"] for r in contributors), ZERO)
                 if result is not None else None)
    return contributors, remainder


def results_by_asset(investments, money_from_others, reporting, opening_day: str, current_day: str):
    """Result per asset class and per asset between two dates, for the user's own share.

    Each holding's Result = Change in unrealized gain + Realized gain + Dividends and interest; a
    holding sold out during the period keeps its realized gain and distributions.
    Returns ({class name: result}, {asset id: {"label", "asset_id", "result"}}).
    """
    current_portfolio = investments.portfolio(current_day)
    opening_portfolio = investments.portfolio(opening_day)
    current_by_key = {(h.account_id, h.asset_id): h for h in current_portfolio.positions}
    opening_by_key = {(h.account_id, h.asset_id): h for h in opening_portfolio.positions}

    def owned_values(portfolio, on_day):
        custody_units = money_from_others.investment_units_by_holding(on_day)
        values = {}
        for holding in portfolio.open:
            key = (holding.account_id, holding.asset_id)
            others = custody_units.get(key, ZERO)
            other_value = (reporting.value_of(holding.asset_id, others, on_day).value or ZERO) if others else ZERO
            share = ((holding.value or ZERO) - other_value) / holding.value if holding.value else ZERO
            values[key] = (share, (holding.value or ZERO) - other_value,
                           holding.owned_cost_basis)
        return values

    current_owned = owned_values(current_portfolio, current_day)
    opening_owned = owned_values(opening_portfolio, opening_day)
    class_results = defaultdict(lambda: ZERO)
    asset_results = defaultdict(lambda: {"label": "", "result": ZERO})
    for key, holding in current_by_key.items():
        previous = opening_by_key.get(key)
        _, old_value, old_cost = opening_owned.get(key, (ZERO, ZERO, ZERO))
        if not holding.is_open:
            # Sold out during the period: its sale gain and distributions still
            # belong to the period result, less any gain it carried in.
            realized = (holding.owned_realized or ZERO) - ((previous.owned_realized or ZERO) if previous else ZERO)
            dividends = holding.owned_net_dividends - (previous.owned_net_dividends if previous else ZERO)
            if not realized and not dividends and old_value == old_cost:
                continue
            result = realized + dividends - ((old_value - old_cost) if previous else ZERO)
            class_results[holding.asset_class.split(" › ")[-1]] += result
            asset_result = asset_results[holding.asset_id]
            asset_result["label"], asset_result["asset_id"] = holding.asset_name, holding.asset_id
            asset_result["result"] += result
            continue
        if holding.value is None:
            continue
        _, owned_value, owned_cost = current_owned.get(key, (ZERO, ZERO, ZERO))
        if previous and previous.value is not None:
            unrealized_change = (owned_value - owned_cost) - (old_value - old_cost)
            realized_change = (holding.owned_realized or ZERO) - (previous.owned_realized or ZERO)
            distribution_change = holding.owned_net_dividends - previous.owned_net_dividends
        else:
            unrealized_change = owned_value - owned_cost
            realized_change = holding.owned_realized or ZERO
            distribution_change = holding.owned_net_dividends
        result = unrealized_change + realized_change + distribution_change
        class_results[holding.asset_class.split(" › ")[-1]] += result
        asset_result = asset_results[holding.asset_id]
        asset_result["label"], asset_result["asset_id"] = holding.asset_name, holding.asset_id
        asset_result["result"] += result
    return class_results, asset_results


PLANNER_MODES = ("prorata", "fill_gaps")


def normalized_target_weights(targets: dict[str, Decimal]) -> dict[str, Decimal]:
    """Planning-only weights; never change the user's saved target allocation."""
    total = sum(targets.values(), ZERO)
    if total <= ZERO or total > 100 or any(weight < ZERO for weight in targets.values()):
        return {}
    return {bucket: weight * 100 / total for bucket, weight in targets.items()}


def suggest_by_current_mix(values: dict[str, Decimal], amount: Decimal) -> dict[str, Decimal]:
    """Split new money in proportion to what is held now, for a profile with no target weights.
    Same rounding as suggest_contributions: whole cents, the leftover to the largest part. {} without holdings."""
    held = {b: v for b, v in values.items() if v > ZERO}
    total = sum(held.values(), ZERO)
    if amount <= ZERO or total <= ZERO:
        return {}
    cent = Decimal("0.01")
    split = {b: (amount * v / total).quantize(cent) for b, v in held.items()}
    split[max(split, key=lambda b: (split[b], b))] += amount - sum(split.values(), ZERO)
    return {b: x for b, x in split.items() if x > ZERO}


def suggest_contributions(values: dict[str, Decimal], targets: dict[str, Decimal], amount: Decimal,
                          mode: str = "prorata") -> dict[str, Decimal]:
    """Split new money across allocation classes to move toward their targets; nothing is ever sold.

    A class's gap is how far below its target share it would sit once the new money is in, in
    percentage points of that total. At a fixed total that is proportional to its shortfall in money,
    so both modes work on shortfalls. ``prorata`` gives every under-target class the same fraction of
    its gap. ``fill_gaps`` levels from the top: the furthest-behind class is filled until it matches
    the next, then both together, and so on. When the money covers every gap the two agree.
    Partial positive targets are normalized for this suggestion only; saved targets stay unchanged.
    Returns {} for missing, negative or over-100% targets."""
    if mode not in PLANNER_MODES:
        raise ValueError(f"Unknown planner mode: {mode}")
    targets = normalized_target_weights(targets)
    if amount <= ZERO or not targets:
        return {}
    total = sum(values.values(), ZERO) + amount
    shortfalls = {b: s for b, t in targets.items() if (s := t * total / 100 - values.get(b, ZERO)) > ZERO}
    deficit = sum(shortfalls.values(), ZERO)
    if not deficit:
        return {}
    if mode == "prorata":
        raw = {b: amount * s / deficit for b, s in shortfalls.items()}
    else:
        # The level every gap is brought down to: the k largest gaps lose (sum - amount) / k each,
        # as long as that stays at or above the next gap down.
        ordered = sorted(shortfalls.values(), reverse=True)
        level, running = ZERO, ZERO
        for k, s in enumerate(ordered, 1):
            running += s
            level = (running - amount) / k
            if k == len(ordered) or level >= ordered[k]:
                break
        level = max(ZERO, level)
        raw = {b: s - level for b, s in shortfalls.items() if s > level}
    cent = Decimal("0.01")
    split = {b: x.quantize(cent) for b, x in raw.items()}
    # Rounding leftovers go to the largest suggestion, so the split adds up and none turns negative.
    split[max(split, key=lambda b: (split[b], b))] += amount - sum(split.values(), ZERO)
    return {b: x for b, x in split.items() if x > ZERO}


def moves_to_targets(values: dict[str, Decimal], targets: dict[str, Decimal]) -> dict[str, Decimal]:
    """Money to move between classes so every one sits on its target, the total unchanged: in (+) and out (−).

    The moves are followed together, so they add up to exactly zero. Whole units: what goes out rounds down, never
    more than is held, and the largest move in takes the rounding. A class held without a target counts as 0%.
    {} unless the targets total 100%, as any other total leaves part of the money with no place to go."""
    total = sum(values.values(), ZERO)
    if total <= ZERO or sum(targets.values(), ZERO) != 100:
        return {}
    exact = {b: targets.get(b, ZERO) * total / 100 - values.get(b, ZERO) for b in {**targets, **values}}
    moves = {b: x.quantize(Decimal(1), rounding=ROUND_DOWN) for b, x in exact.items()}
    into = [b for b, x in moves.items() if x > ZERO]
    if not into:  # nothing is a whole unit away from its target
        return {b: ZERO for b in moves}
    moves[max(into, key=lambda b: (moves[b], b))] -= sum(moves.values(), ZERO)
    return moves


def moved(moves: dict[str, Decimal]) -> Decimal:
    """How much changes place in all: what goes in, which is also what comes out."""
    return sum((m for m in moves.values() if m > ZERO), ZERO)


def are_whole_targets(targets: dict[str, Decimal]) -> bool:
    return all(ZERO <= t <= 100 for t in targets.values()) and sum(targets.values(), ZERO) == 100


def whole_targets(names: list[str], current: dict[str, Decimal], targets: dict[str, Decimal]) -> dict[str, Decimal]:
    """Targets that total 100%, to start changing from: the saved ones, or with none today's shares in whole percents
    (even ones when nothing is held). What is missing goes to the largest level without a target, else the largest."""
    if sum(targets.values(), ZERO):
        shares = {n: targets.get(n, ZERO) for n in names}
    else:
        shares = {n: (current[n] if current else Decimal(100) / len(names)).to_integral_value(rounding=ROUND_DOWN) for n in names}
    fill = max(names, key=lambda n: (n not in targets, current.get(n, ZERO)))
    shares[fill] += 100 - sum(shares.values(), ZERO)
    return shares


def new_money_to_targets(values: dict[str, Decimal], targets: dict[str, Decimal]) -> Decimal | None:
    """The least new money that puts every class on its target with nothing sold, in whole units rounded up: the class
    furthest above its target sets the total. None when no amount can (a class held with a target of 0%, or without
    one), or the targets do not total 100%."""
    total = sum(values.values(), ZERO)
    if sum(targets.values(), ZERO) != 100 or any(v > ZERO and not targets.get(b) for b, v in values.items()):
        return None
    needed = max((v * 100 / targets[b] for b, v in values.items() if v > ZERO), default=total) - total
    return max(needed, ZERO).to_integral_value(rounding=ROUND_CEILING)


def split_new_money(values: dict[str, Decimal], targets: dict[str, Decimal], amount: Decimal, mode: str) -> dict:
    """New money over the classes with nothing sold (``suggest_contributions``), and how close it brings the whole to its
    targets: the split in whole units (the largest takes the rounding), each share after it, on target before and after,
    and ``behind``, the classes below their target once the money is in. The two modes can differ only when more than one
    is behind."""
    exact = suggest_contributions(values, targets, amount, mode)
    split = {b: x.to_integral_value(rounding=ROUND_DOWN) for b, x in exact.items()}
    if split:
        split[max(exact, key=lambda b: (exact[b], b))] += amount - sum(split.values(), ZERO)
        split = {b: x for b, x in split.items() if x > ZERO}
    after = {b: values.get(b, ZERO) + split.get(b, ZERO) for b in {**targets, **values}}
    whole = sum(after.values(), ZERO)
    return {"split": split, "after": {b: v / whole * 100 if whole else ZERO for b, v in after.items()},
            "on_before": on_target(values, targets), "on_after": on_target(after, targets),
            "behind": [b for b, t in targets.items() if t * whole / 100 > values.get(b, ZERO)]}


def on_target(values: dict[str, Decimal], targets: dict[str, Decimal]) -> Decimal | None:
    """The part of what is held that sits where the targets want it, in percent (V2, 2026-12-23)."""
    total = sum(values.values(), ZERO)
    if not total or not sum(targets.values(), ZERO):
        return None
    return sum((min(v / total * 100, targets.get(b, ZERO)) for b, v in values.items()), ZERO)


def allocation_plan(values: dict[str, Decimal], targets: dict[str, Decimal], classes: list[str]) -> dict:
    """Target allocation: for each risk level (``classes``, in their own order) its current share, the required share, the
    difference, and the value to adjust: how much to move into it, or out of it when negative, so that every level reaches
    its target together (``moves_to_targets``; None until the targets total 100%). ``values`` are owned holdings by class."""
    moves = moves_to_targets(values, targets)
    total = sum(values.values(), ZERO)
    # Every level is listed, in its own order, so a target can be set on one you hold nothing in yet.
    names = list(classes) + sorted(set(values) - set(classes))
    rows = []
    for name in names:
        value = values.get(name, ZERO)
        current = value / total * 100 if total else ZERO
        target = targets.get(name)
        rows.append({"name": name, "value": value, "current": current, "target": target,
                     "difference": None if target is None else target - current,
                     "adjust": moves.get(name)})
    required = sum(targets.values(), ZERO)
    on = on_target(values, targets)
    return {"rows": rows, "total": total, "required": required, "complete": required == 100, "on_target": on,
            "unset": [n for n in classes if n not in targets and not values.get(n)]}

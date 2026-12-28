"""The register — an account's transactions with a quick-add bar and in-place editing.

One signed Amount (+ money in, − money out). "Counterparty" is the person or account on the other side;
typing or picking one of your own accounts there makes the row a transfer.
Used by one account (/accounts/{id}) and by all accounts (/transactions). Only calls services.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode

from fastapi import Request

from lightning.accounts.domain import AccountType, INVESTMENT_ACCOUNT_TYPES
from lightning.accounts.property import CONTRACT_FREQUENCIES, is_property, property_cost, property_return
from lightning.accounts.valuations import ASSET_KINDS
from lightning.planning.domain import PlanKind
from lightning.reporting import account_figures
from lightning.workflows import investment_entry as entry_workflow
from lightning.categories.domain import Movement
from lightning.assets.catalog import instruments as catalog_instruments
from lightning.core.dates import fmt_date, parse_date, parse_month, today
from lightning.core.errors import ConflictError, LightningError, ValidationError
from lightning.core.money import ZERO, fmt, fmt_amount, to_decimal
from lightning.market.iso import venue_name
from lightning.core.refs import DocType
from lightning.ui import visuals
from lightning.transactions.tags import normalize as normal_tag

from ..web import settled_save, container, render
from ..row_sheet import category_for_party
from ..charts import class_tone
from ..i18n import translate

ENTRY_FIELDS = ("date", "account_id", "counterparty", "counterparty_choice", "counterparty_typed", "category", "category_choice", "whom", "notes", "amount", "early_checked", "sign_checked")
FAR_PAST, FAR_FUTURE = "1900-01-01", "9999-12-31"
# The phone's chips narrow the list by what a row did (?kind=): money in, money out, a move between accounts, or money
# in or out nobody has sorted into a category yet. Without ?kind= the register is exactly what it was.
REGISTER_KINDS = ("in", "out", "transfer", "unsorted")


def _row_kind(row) -> str:
    """What a register row did, split the way its arrow chip splits it: in, out, transfer (moves and currency
    conversions); investment trades, opening balances, adjustments and value updates are none of these."""
    if row.type in ("TRF", "CNV"):
        return "transfer"
    if row.type in ("BUY", "SEL", "VAL", "OPN", "ADJ"):
        return ""
    return "in" if row.amount > 0 else "out"


def account_composition(breakdown, value, owned, held):
    """U4: the account's classes as one 100% bar (four, then Other) and, when held for others, an owned/held bar."""
    mix = account_figures.class_mix(breakdown)
    parts, total = mix["parts"], mix["total"]
    held_bar = None
    if held and held > 0 and value and value > 0:
        yours = max(owned, ZERO)
        held_bar = {"owned": yours, "held": held, "owned_pct": float(yours / value * 100), "held_pct": float(held / value * 100)}  # not money: bar widths
    if (len(parts) < 2 and not held_bar) or not total:
        return None
    segments = [{"name": row["name"], "tone": class_tone(row["code"]), "amount": row["total"]} for row in parts[:4]]
    if mix["other"] is not None:
        segments.append({"name": "Other", "tone": "other", "amount": mix["other"]})
    for seg in segments:
        share = account_figures.share_of(seg["amount"], total)
        seg["pct"] = float(share)
        seg["share"] = int(share.quantize(Decimal(1), ROUND_HALF_UP))
    return {"segments": segments if len(parts) >= 2 else [], "held_bar": held_bar}


def _int(value) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def counterparty_category_map(c, names) -> dict:
    """{name: {"id", "name"} or None}: the category a Counterparty fills in when picked. A rule on the name alone
    wins (one that also needs the amount decides when the row is saved), then the category set on the
    Counterparty, else the one it is usually filed under. Every saved Counterparty stays in the map."""
    return categories_for_parties(c, c.counterparties.resolve_many(names))


def categories_for_parties(c, parties) -> dict:
    """Build picker suggestions from rows already resolved to their saved payees."""
    usual = c.transactions.offered_categories()
    pickable = {item.id: item for item in c.categories.pickable()}
    by_rules = c.rules.name_categories(parties)
    found = {}
    plain = [item.name for item in pickable.values()]
    shared_labels = {}
    if len(set(plain)) < len(plain):   # a plain name used twice: read the tree once and spell those out
        tree = {item.id: item for item in c.categories.tree()}
        for item in pickable.values():
            if plain.count(item.name) > 1:
                chain, node = [], item
                while node.parent_id is not None:
                    chain.append(node.name)
                    node = tree[node.parent_id]
                shared_labels[item.id] = " › ".join(reversed(chain))
    for name, party in parties.items():
        found[name] = None
        category_id, depends = by_rules[name]
        if category_id not in pickable:
            category_id = None if depends else category_for_party(party, usual, pickable)
        if category_id:
            category = pickable.get(category_id) or c.categories.get(category_id)
            # The id is what counts; the text is only what the field shows, and it carries its group when another category
            # shares the plain name, so even the text alone cannot mean the wrong one.
            found[name] = {"id": category.id, "name": shared_labels.get(category.id, category.name)}
    return found


def _lists(request: Request) -> dict:
    """Data for register typeahead pickers."""
    c = container(request)
    # L1 is the group header; an L3 sits indented under its L2 (sorted right after it).
    categories = []
    for cat in c.categories.pickable():
        parent = c.categories.get(cat.parent_id) if cat.parent_id else None
        l2 = parent if cat.depth >= 3 and parent else cat
        l1 = c.categories.get(l2.parent_id) if l2.parent_id else None
        categories.append({"id": cat.id, "name": cat.name, "parent": l1.name if l1 else "",
                           "level": min(cat.depth, 3), "order": f"{l2.name.casefold()}\u0000{cat.name.casefold() if cat.depth >= 3 else ''}",
                           "label": c.categories.display_name(cat.id)})
    categories.sort(key=lambda row: (row["parent"].casefold(), row["order"], row["id"]))
    # A gold account holds things, not cash: money in or out is refused there, so the pickers do not offer it.
    accounts = [a for a in c.accounts.list(active_only=True) if a.account_type != AccountType.PHYSICAL_ASSET]
    counterparty_options = c.counterparties.search_names()
    counterparty_categories = counterparty_category_map(c, counterparty_options)
    return {
        "category_choices": categories,
        "account_options": [a.name for a in accounts],
        "counterparty_options": counterparty_options,
        "owner_options": [row["name"] for row in c.counterparties.list_people()],
        "counterparty_categories": counterparty_categories,
        "counterparty_accounts": {name: aid for name, aid in c.transactions.last_accounts().items()
                                  if aid in {a.id for a in accounts}},
        "accounts": accounts,
    }


def _counterparty_matches(c, value: str):
    matches = []
    for name, score in c.counterparties.suggestions(value):
        party = c.counterparties.resolve(name)
        if party:
            matches.append({"id": party["id"], "name": name, "score": score})
    return matches


def _category_matches(c, value: str):
    return [{"id": category.id, "name": c.categories.display_name(category.id), "score": score}
            for category, score in c.categories.suggestions(value)]


def _budget_feedback(c, txn) -> str:
    """A saved posting stays successful when optional report feedback is unavailable (2N)."""
    try:
        return _budget_feedback_text(c, txn)
    except LightningError as exc:
        return f"Budget · {exc.message}"
    except Exception:
        logging.getLogger("lightning").exception("Budget feedback failed after saving transaction %s", txn.id)
        return "Budget details are unavailable. Open Budget to check them."


def _budget_feedback_text(c, txn) -> str:
    if txn.status.value != "POSTED":
        return ""
    budget_effect_lines = [line for line in txn.lines if line.category_id and line.effect.value == "OUTFLOW"]
    if not budget_effect_lines:
        return ""
    month = txn.date[:7]
    view = c.budgets.month_view(month, schedule=c.schedules.view())
    by_id = {line.category_id: line for section in view.sections for line in section.lines}
    impacts = []
    seen = set()
    for line in budget_effect_lines:
        if not line.category_id or line.category_id not in by_id or line.category_id in seen:
            continue
        seen.add(line.category_id)
        budget_line = by_id[line.category_id]
        shown = budget_line
        if shown.remaining is None and shown.covered:
            parent = c.categories.get(line.category_id).parent_id
            while parent:
                ancestor = by_id.get(parent)
                if ancestor and ancestor.remaining is not None:
                    shown = ancestor
                    break
                parent = c.categories.get(parent).parent_id
        label = budget_line.name if shown is budget_line else f"inside {shown.name}"
        if shown.remaining is None:
            continue  # nothing planned for it: "Saved." says enough (owner, 2026-12-23)
        if shown.remaining < 0:
            state = f"{fmt_amount(-shown.remaining)} over this month"
        else:
            state = f"{fmt_amount(shown.remaining)} left this month"
        impacts.append(f"{label}: {state}")
    feedback = "; ".join(impacts[:2]) + "." if impacts else ""
    # An expense without a category limit can still use part of the overall monthly plan.
    if view.available and any(by_id[cid].remaining is None and not by_id[cid].covered
                              for cid in seen.difference(c.budgets.one_off_ids())):
        left = c.budgets.plan_summary(month, schedule=c.schedules.view())["left"]
        phrase = ("Monthly plan: {amt} left across all categories." if left >= ZERO
                  else "Monthly plan: {amt} over across all categories.")
        balance = translate(phrase, c.settings.get("locale") or "en", amt=fmt_amount(abs(left)))
        return f"{feedback} {balance}".strip()
    return feedback


def _catalog_key(item, duplicated):
    """catalog:TICKER, or catalog:TICKER@MIC when the same ticker is listed on more than one exchange."""
    mic = (item.get("mic") or "").upper()
    return f"catalog:{item['ticker']}@{mic}" if mic and item["ticker"].casefold() in duplicated else f"catalog:{item['ticker']}"


def _offered_abroad(c, account, assets) -> set[str]:
    """The Gulf and European packs whose catalogue rows the picker offers on this account: those the broker's
    institution (else its name, as its tile reads it) lists, all of them for an unknown broker, and any market already held (the Gulf and Europe list is
    large, so a broker that trades neither keeps a light page: 5G, owner 2026-11-04)."""
    from lightning.accounts.institutions import match_builtin
    from lightning.market.packs import PACKS
    abroad = {"gcc", "europe"}
    broker = c.accounts.broker_of(account)
    found = match_builtin(broker.institution or broker.name) if account.account_type == AccountType.BROKERAGE else None
    offered = abroad if found is None or not found.markets else abroad & set(found.markets)
    held = {(a.mic or "").upper() for a in assets}
    return offered | {p for p in abroad if held & set(PACKS[p].venues)}


def _trade_choices(c, account, positions) -> list[dict]:
    """Typeahead choices: bundled stocks/funds plus any custom assets already in this account."""
    if not account or account.account_type not in INVESTMENT_ACCOUNT_TYPES:
        return []
    assets = [a for a in c.investments.in_use() if c.investments.can_hold(account, a)]
    held = {position.asset_id: position.quantity for position in positions}
    methods = {}
    if account.account_type == AccountType.BROKERAGE:
        broker = c.accounts.broker_of(account)
        pockets = c.accounts.pockets(broker.id)
        methods = {a.currency: a.cost_method for a in [broker, *pockets]}
        if pockets:
            pocket_ids = {a.id for a in [broker, *pockets]}
            held = {h.asset_id: h.quantity for h in c.reporting.holdings(today())[0] if h.account.id in pocket_ids}
    choices, included_ids = [], set()
    accounts_in = {a.currency for a in c.accounts.list(active_only=True)}

    def currency_note(currency: str) -> str:
        """One line when a foreign listing cannot be paid for yet: its currency needs an account and a rate."""
        if currency == c.base_currency:
            return ""
        broker = account.account_type == AccountType.BROKERAGE  # a broker holds it in a pocket (2026-10-16)
        missing = [what for ok, what in ((broker or currency in accounts_in, f"a {currency} account"),
                                         (c.reporting.valuer.fx(currency, fmt_date(today())) is not None,
                                          f"a {currency} rate")) if not ok]
        if missing:
            return translate(f"Priced in {currency}: add {' and '.join(missing)} first.", c.settings.get("locale") or "en")
        if account.currency != currency and broker:
            return translate(f"Priced in {currency}: held in this broker's {currency} pocket.",
                             c.settings.get("locale") or "en")
        if account.currency != currency:
            return translate(f"Priced in {currency}: buy it from a {currency} account.", c.settings.get("locale") or "en")
        return ""

    from functools import lru_cache as _cache

    @_cache(maxsize=None)
    def note_for(currency: str) -> str:
        return currency_note(currency)

    from lightning.market.packs import PACKS
    offered = _offered_abroad(c, account, assets)
    hidden = {mic for p in ("gcc", "europe") if p not in offered for mic in PACKS[p].venues}
    # Shares and funds are held at a broker only: any other account is offered just what it can hold.
    catalogue = [item for item in catalog_instruments() if (item.get("mic") or "").upper() not in hidden
                 and account.account_type == AccountType.BROKERAGE]
    seen, duplicated = set(), set()
    for item in catalog_instruments():  # every row: a ticker on two exchanges names its exchange wherever it shows
        name = item["ticker"].casefold()
        (duplicated if name in seen else seen).add(name)
    for item in catalogue:
        asset = entry_workflow.catalog_asset(assets, item)
        if asset:
            included_ids.add(asset.id)
        choices.append({
            "key": f"asset:{asset.id}" if asset else _catalog_key(item, duplicated),
            "name": asset.name if asset else item["name"],
            "ticker": item["ticker"],
            "kind": "Stock" if item["class_code"] == "STOCK" else "Fund",
            "holding": str(held.get(asset.id, ZERO)) if asset else "0",
            "unit": asset.unit if asset else ("share" if item["class_code"] == "STOCK" else "unit"),
            "decimals": asset.quantity_decimals if asset else (0 if item["class_code"] == "STOCK" else 4),
            "exchange": venue_name(item.get("mic")) if item.get("mic") else "",
            "currency": asset.currency if asset else item.get("currency", ""),
            "note": note_for(asset.currency if asset else item.get("currency", "")),
        })
    for asset in assets:
        if asset.id in included_ids:
            continue
        ticker = asset.code.split(":", 1)[-1]
        choices.append({"key": f"asset:{asset.id}", "name": asset.name, "ticker": ticker,
                        "kind": c.assets.display_name(asset.asset_class_id),
                        "holding": str(held.get(asset.id, ZERO)), "unit": asset.unit,
                        "decimals": asset.quantity_decimals, "exchange": venue_name(asset.mic) if asset.mic else "",
                        "currency": asset.currency, "note": currency_note(asset.currency)})
    if methods:
        for item in choices:
            item["cost_method"] = methods.get(item["currency"], broker.cost_method)
    return sorted(choices, key=lambda item: (item["name"].casefold(), item["ticker"].casefold()))


def base_url_for(account_id: int | None) -> str:
    return f"/accounts/{account_id}" if account_id else "/transactions"


def _period_filters(c, qp, account_id, error: str):
    """The register's search text, month, date range and saved view from the query string, with the first
    problem found: (q, month, preset, from_query, to_query, date_from, date_to, active_view, error)."""
    q, month = qp.get("q", "").strip(), qp.get("month", "").strip()
    date_from, date_to = FAR_PAST, FAR_FUTURE
    from_query, to_query = qp.get("date_from", "").strip(), qp.get("date_to", "").strip()
    preset = qp.get("preset", "").strip()
    active_view = None
    try:
        parse_month(month) if month else None
    except ValidationError as exc:  # whatever else the address asks for: the phone's stepper counts from this month
        error, month = error or exc.message, ""
    if qp.get("saved_view", "").strip():
        try:
            active_view = c.saved_views.get(qp.get("saved_view"), account_id)
            q, preset, from_query, to_query = (active_view[k] or "" for k in ("q", "preset", "date_from", "date_to"))
            month = ""
        except LightningError as exc:
            error = error or exc.message
    if preset == "custom" and not (from_query and to_query):
        # Let the user choose the range after selecting the custom option.
        date_from, date_to = FAR_PAST, FAR_FUTURE
        month = ""
    elif preset:
        try:
            definition = c.saved_views.normalize({"preset": preset, "date_from": from_query,
                                                 "date_to": to_query, "q": q, "tag": qp.get("tag", ""),
                                                 "category_id": qp.get("category_id", "")}, account_id=account_id)
            date_from, date_to = c.saved_views.dates(definition)
            from_query, to_query = date_from, date_to
            month = ""
        except LightningError as exc:
            error, preset, from_query, to_query = error or exc.message, "", "", ""
    elif from_query or to_query:
        try:
            if not from_query or not to_query:
                raise ValidationError("Choose both start and end dates.")
            date_from, date_to = fmt_date(parse_date(from_query)), fmt_date(parse_date(to_query))
            if date_to < date_from:
                raise ValidationError("End date must be on or after the start date.")
            preset = "custom"
        except ValidationError as exc:
            error, from_query, to_query = error or exc.message, "", ""
    elif month:
        first, last = parse_month(month)
        date_from, date_to = fmt_date(first), fmt_date(last)
        from_query, to_query, preset = date_from, date_to, ""
    return q, month, preset, from_query, to_query, date_from, date_to, active_view, error


def _category_filter(c, category_id: int) -> tuple[str, set]:
    """A category's display name and the ids of every transaction in it or in a category below it."""
    category = c.categories.get(category_id)
    children = {}
    for item in c.categories.tree(Movement.OUTFLOW):
        if item.parent_id:
            children.setdefault(item.parent_id, []).append(item.id)
    category_ids, pending = {category.id}, [category.id]
    while pending:
        for child in children.get(pending.pop(), []):
            if child not in category_ids:
                category_ids.add(child)
                pending.append(child)
    return c.categories.display_name(category.id), c.reporting.category_transaction_ids(category_ids)


def _account_holdings(c, account):
    """What an account page shows of its holdings and value, its broker pockets added in (owner 2026-10-16):
    (holdings, account_value, owned_value, held_value, asset_breakdown). A broker with pockets shows the
    selected pocket's holdings under its tab (owner 2026-11-04); its value stays the whole broker's."""
    day = today()
    if account.account_type == AccountType.BROKERAGE and (account.parent_id or c.accounts.pockets(account.id)):
        broker = c.accounts.broker_of(account)
        holdings = c.investments.portfolio(fmt_date(day), account.id).open
        value, owned, held = account_figures.combined_value(
            c.reporting, [pocket.id for pocket in [broker, *c.accounts.pockets(broker.id)]], day)
        breakdown = c.reporting.account_asset_class_breakdown(account.id, day)
        return holdings, value, owned, held, breakdown
    holdings = c.investments.portfolio(fmt_date(day), account.id).open
    breakdown = []
    if account.account_type == AccountType.BROKERAGE:
        breakdown = c.reporting.account_asset_class_breakdown(account.id, day)
    pockets = c.accounts.pockets(account.id)
    for pocket in pockets:
        holdings = list(holdings) + list(c.investments.portfolio(fmt_date(day), pocket.id).open)  # not money: list glue
    account_value, account_owned_value, account_held_value = account_figures.combined_value(
        c.reporting, [account.id, *(pocket.id for pocket in pockets)], day)
    return holdings, account_value, account_owned_value, account_held_value, breakdown


def _edit_original(c, row, txn_id: int, custody_owners) -> dict:
    """The register row being edited, as the form's own values (what a changed field is compared with)."""
    return {
        "date": row.date, "estimate_date": c.budgets.estimate_date(txn_id), "account_id": str(row.account_id), "notes": row.notes,
        "counterparty": row.other_account_label if row.type == DocType.TRF else (row.counterparty or ""),
        "category": c.categories.get(row.category_id).name if row.category_id else "",
        "category_choice": str(row.category_id) if row.category_id else "",
        "amount": str(row.amount),
        "whom": custody_owners.get(row.txn_id, ""),
        "revision": c.transactions.revision(txn_id),
    }


def _asset_view(c, account) -> dict | None:
    """What a property or vehicle shows on its Other asset account page (NF-9C): its details, the change since it was
    bought, the dated values and the loan that paid for it. None for any other account."""
    if not account or account.account_type != AccountType.OTHER_ASSET:
        return None
    details = c.accounts.other_asset_details(account.id)
    value, value_date = c.reporting.other_asset_native_value(account.id, today())  # BT-2AF: the dated estimate, not cash
    price = details["purchase_price"] if details else None
    history = c.accounts.other_asset_history(account.id)
    figures = account_figures.other_asset_figures(value, price, history)
    rows = [{"date": row["effective_date"], "value": row["value"], "change": change}
            for row, change in zip(history, figures["history_changes"])]
    loan = None
    if details and details["loan_item_id"]:
        try:
            item = c.planning.get(details["loan_item_id"])
            left = c.planning.loan_progress(item)["still_to_pay"]
            loan_currency = c.accounts.get(item.account_id).currency if item.account_id else c.base_currency
            # Value less what is left only when both are in one currency; never subtract across currencies.
            loan = {"id": item.id, "name": item.name, "left": left, "currency": loan_currency,
                    "equity": account_figures.equity(value, left) if loan_currency == account.currency else None}
        except LightningError:
            loan = None
    view = {"details": details, "value": value, "value_date": value_date, "price": price, "change": figures["change"],
            "change_pct": figures["change_pct"],
            "history": list(reversed(rows))[:8], "loan": loan,
            "loans": [{"id": i.id, "name": i.name} for i in c.planning.items((PlanKind.LOAN,))],
            "kinds": ASSET_KINDS, "property": None}
    if is_property(details):
        view["property"] = _property_view(c, account, details, value)
        contract = view["property"]["contract"]
        if contract:  # bought by instalments: the change is from what you paid so far, not the contract price
            change = account_figures.other_asset_figures(value, contract["paid"], history)
            view.update(change=change["change"], change_pct=change["change_pct"])
    return view


def _property_view(c, account, details, value) -> dict:
    """NF-12M3/12M4: a property's instalments, its rent and costs, and its return, read from PropertyService."""
    day = today()
    paid = c.reporting.account_balance(account.id, day)
    contract = c.property.contract(account.id, paid, day)
    cost = property_cost({**details, "contract": contract is not None}, fmt_date(day), paid)
    year = c.property.flows(account.id, fmt_date(day - timedelta(days=365)), fmt_date(day))  # not money: dates
    since = c.property.flows(account.id, details.get("purchase_date") or "0001-01-01", fmt_date(day))
    cash = [a for a in c.accounts.list(active_only=True)
            if a.account_type in (AccountType.BANK, AccountType.CASH) and a.currency == account.currency]
    return {"contract": contract, "cost": cost, "year": year, "since": since, "cash_accounts": cash,
            "returns": property_return(value, cost, year, since), "frequencies": CONTRACT_FREQUENCIES}


def page(request: Request, account_id: int | None, entry: dict | None = None, edit_values: dict | None = None,
         error: str = "", error_field: str = "", status_code: int = 200,
         edit_id: int | None = None, edit_acct: int | None = None,
         investment_entry: dict | None = None, investment_error_field: str = ""):

    """Render the register for one account, or all accounts when account_id is None."""
    c = container(request)
    qp = request.query_params
    account = c.accounts.get(account_id) if account_id else None
    q, month, preset, from_query, to_query, date_from, date_to, active_view, error = _period_filters(
        c, qp, account_id, error)
    # A tag (#eid, from a note's link or typed in the search) matches exactly: never #eid2026.
    filter_tag = normal_tag(active_view["tag"] if active_view else qp.get("tag", "")) or (normal_tag(q) if q.startswith("#") and " " not in q else "")
    kind = qp.get("kind", "").strip()
    kind = kind if kind in REGISTER_KINDS else ""
    matched_ids = None
    if q and q.casefold() != ("#" + filter_tag).casefold():
        locale = c.settings.get("locale")
        category_labels = {cat.id: translate(cat.name, locale) for cat in c.categories.tree()} if locale == "ar" else None
        matched_ids = c.transactions.search_ids(q, category_labels=category_labels)
    if filter_tag:
        tagged = c.transactions.tag_transaction_ids(filter_tag)
        matched_ids = tagged if matched_ids is None else matched_ids & tagged
    raw_category_id = active_view["category_id"] if active_view else qp.get("category_id", "")
    filter_category = ""
    category_sheet = ""
    if str(raw_category_id).isdigit():
        filter_category, category_txns = _category_filter(c, int(raw_category_id))
        matched_ids = category_txns if matched_ids is None else matched_ids & category_txns
        sheet_month = month or (date_from[:7] if date_from and date_to and date_from[:7] == date_to[:7] else fmt_date(today())[:7])
        picked = c.categories.get(int(raw_category_id))
        if picked.movement.name == "OUTFLOW" and not picked.is_system and not picked.is_root:  # spending has a plan
            category_sheet = f"/budget/category/{picked.id}/sheet?month={sheet_month}"  # the one sheet (3G6)
    page_sizes = (50, 100, 250, 500)
    page_size = _int(qp.get("page_size")) or 50
    if page_size not in page_sizes:
        page_size = 50
    show_val = qp.get("val") == "1"
    val_count = c.reporting.register_value_updates(account_id, date_from, date_to)
    # Money in and Money out of what a search, tag or category found (a tag's note and the phone's two tiles).
    matched_flows = None
    replace_ids = None
    matching_ids = None  # every row a filter found, so "Select all N matching" reaches past this page
    unsorted_ids = c.reporting.register_unsorted(account_id, date_from, date_to) if kind == "unsorted" else set()
    if matched_ids is None and not kind and not (val_count and not show_val):
        # read only the page shown; its running balance comes from SQL
        rows, total_rows, page_number = c.reporting.register_page(
            account_id, date_from, date_to, _int(qp.get("page")) or 1, page_size)
    elif matched_ids is not None and not kind:
        rows, total_rows, page_number, ids = c.reporting.register_search_page(
            account_id, date_from, date_to, matched_ids, _int(qp.get("page")) or 1, page_size, show_val)
        replace_ids = ids
        matched_flows = c.reporting.money_in_out(set(ids), account_id)
        if page_size < total_rows <= 2000:
            matching_ids = ids
    else:  # a search, category or kind filter, or value updates folded: filter in Python; balances stay per row
        all_rows = c.reporting.register(account_id, date_from, date_to, matched_ids)
        if val_count and not show_val:
            all_rows = [row for row in all_rows if row.type != DocType.VAL]
        if kind == "unsorted":
            all_rows = [row for row in all_rows if row.txn_id in unsorted_ids]
        elif kind:
            all_rows = [row for row in all_rows if _row_kind(row) == kind]
        replace_ids = list(dict.fromkeys(row.txn_id for row in all_rows))
        total_rows = len(all_rows)
        if matched_ids is not None:  # the totals cover exactly the rows counted
            matched_flows = c.reporting.money_in_out(set(replace_ids), account_id)
        if matched_ids is not None and page_size < total_rows <= 2000:
            # a transfer shows once per account here; one id each, so "Select all N" counts transactions
            matching_ids = list(dict.fromkeys(row.txn_id for row in all_rows))
        page_number = min(max(_int(qp.get("page")) or 1, 1), max(1, -(-total_rows // page_size)))  # not money: paging
        rows = all_rows[(page_number - 1) * page_size:page_number * page_size]  # not money: paging
    total_pages = max(1, -(-total_rows // page_size))  # not money: paging
    tag_flows = matched_flows if filter_tag else None
    custody_owners = c.money_from_others.transaction_owners(row.txn_id for row in rows)
    conversions = {row.txn_id: c.transactions.conversion_of(c.transactions.get(row.txn_id))
                   for row in rows if row.type == DocType.CNV}
    edit_id = edit_id or _int(qp.get("edit"))
    edit_acct = edit_acct or _int(qp.get("acct")) or account_id
    edit_original = {}
    if edit_id:
        row = next((r for r in rows if r.txn_id == edit_id and r.account_id == edit_acct), None)
        if row is not None:
            edit_original = _edit_original(c, row, edit_id, custody_owners)
            if edit_values is None:
                edit_values = dict(edit_original)
    holdings, account_value, account_owned_value, account_held_value = [], None, None, None
    held_total = None if account else c.reporting.money_from_others_total(today())  # the one Held for others figure
    # r59 P1 (owner, 2026-12-05): every account's register leads with this month's money in and out, each against
    # last month by the same day, not with a count of rows.
    month_flows = None
    if not account:
        now = today()
        first = now.replace(day=1)
        prev_last = first - timedelta(days=1)  # not money
        prev_first, prev_day = prev_last.replace(day=1), prev_last.replace(day=min(now.day, prev_last.day))
        this, before = c.reporting.cash_flow(first, now), c.reporting.cash_flow(prev_first, prev_day)
        month_flows = {"in": this.inflows, "out": this.outflows, "in_before": before.inflows, "out_before": before.outflows}
    account_asset_breakdown = []
    if account:
        holdings, account_value, account_owned_value, account_held_value, account_asset_breakdown = (
            _account_holdings(c, account))
    can_invest = bool(account and account.account_type in INVESTMENT_ACCOUNT_TYPES)
    trade_choices = _trade_choices(c, account, holdings)
    investment_entry = investment_entry or {"date": fmt_date(today()), "instrument_key": "", "units": "",
                                            "total": "", "unit_price": "", "price_basis": "total",
                                            "dividend_basis": "total", "notes": ""}
    if investment_entry.get("instrument_key") and not investment_entry.get("instrument_label"):
        picked = next((item for item in trade_choices if item["key"] == investment_entry["instrument_key"]), None)
        if picked:
            investment_entry["instrument_label"] = picked["name"]
    keep = {k: v for k, v in (("q", q), ("tag", "" if q.startswith("#") else filter_tag), ("month", month),
                              ("preset", preset), ("date_from", from_query), ("date_to", to_query),
                              ("category_id", str(raw_category_id) if raw_category_id else ""),
                              ("kind", kind), ("val", "1" if show_val else "")) if v}
    if page_size != 50:
        keep["page_size"] = str(page_size)
    if qp.get("saved_view"):
        keep["saved_view"] = qp["saved_view"]
    if qp.get("select"):
        keep["select"] = qp["select"]
    page_size_keep = {k: v for k, v in keep.items() if k != "page_size"}
    page_base_qs = urlencode(keep)
    val_toggle_url = base_url_for(account_id) + "?" + urlencode({**{k: v for k, v in keep.items() if k != "val"},  # not money: a link
                                                                 **({} if show_val else {"val": "1"})})
    if page_number > 1:
        keep["page"] = page_number
    base_url = base_url_for(account_id)
    reserve_rows = [row.txn_id for row in rows if row.type == DocType.OUT]
    reserve_suggestions = c.reserves.suggested_reserves_for_transactions(reserve_rows)
    certificate_rows = []
    if account and account.account_type.value == "DEPOSIT" and not total_rows and not (
            q or month or preset or kind or filter_tag or filter_category):
        certificate_rows = [{"name": cert.terms.name, "maturity": cert.terms.maturity_date, "principal": cert.terms.principal,
                             "rate": f"{cert.terms.annual_rate.normalize():f}%",
                             "next": c.deposits.next_payment(cert, today()),
                             "href": f"/investments/holding/{cert.terms.asset_id}?account={account.id}"}
                            for cert in c.deposits.list_certificates(account.id)]
    return render(
        request, "register.html", status_code=status_code,
        account=account,
        # NF-7AB2: a statement of this account half reviewed is continued from the account, not only from Import.
        import_waiting=[w for w in c.bank_imports.waiting_all() if w["account_id"] == account.id
                        and not str(w["file_name"]).startswith("SMS ")] if account else [],
        depends=c.linked.account(account.id) if account else None,
        account_spendable=account.counts_as_spendable(c.base_currency) if account else None,
        account_cost_method=account.cost_method if account else None,
        pocket_cash=_pocket_cash(c, account),
        pocket_homes=c.accounts.pocket_homes(account) if account else [],
        broker=c.accounts.broker_of(account) if account and account.account_type == AccountType.BROKERAGE else None,
        today=fmt_date(today()),
        account_balance=c.reporting.account_balance(account.id, today()) if account else None,
        balance_typed_on=c.transactions.balance_typed_on(account.id) if account else None,
        balance_trend=visuals.account_balance_trend(c, account.id, today())
            if account and account.account_type in (AccountType.CASH, AccountType.BANK) and not q else None,
        asset=_asset_view(c, account),
        manual_asset_value=c.accounts.manual_value(account.id, fmt_date(today())) if account and account.account_type == AccountType.OTHER_ASSET else None,
        group=c.accounts.reporting_group(account) if account else "",
        account_value=account_value, account_owned_value=account_owned_value,
        account_native_value=_native_value(c, account, account_value),
        shared_cash=(c.reporting.shared_cash(account.id, fmt_date(today()))
                     if account and account.currency != c.base_currency
                     and account.account_type in (AccountType.BANK, AccountType.CASH) else None),
        unvalued_cash=c.reporting.cash_when_unvalued(account.id, today()) if account else None,
        held_total=held_total, month_flows=month_flows,
        account_held_value=account_held_value, account_asset_breakdown=account_asset_breakdown,
        holdings=holdings,
        certificate_rows=certificate_rows,
        composition=account_composition(account_asset_breakdown, account_value, account_owned_value, account_held_value) if account_asset_breakdown else None,
        can_invest=can_invest, trade_choices=trade_choices,
        move_targets=[a for a in c.accounts.list(active_only=True)
                      if account and a.id != account.id and a.account_type == AccountType.BROKERAGE
                      and a.currency == account.currency] if can_invest and account.account_type == AccountType.BROKERAGE else [],
        investment_entry=investment_entry, investment_error_field=investment_error_field,
        cash_accounts=[a for a in c.accounts.list(active_only=True) if account and a.id != account.id]
                      if can_invest and account.account_type.value != "BROKERAGE" else [],
        rows=rows, register_pickers=lambda: _lists(request),
        reserve_suggestions=reserve_suggestions,
        custody_owners=custody_owners,
        conversions=conversions,
        custody_present=any(custody_owners.values()),
        entry=entry or {"date": qp.get("date") or fmt_date(today()), "account_id": qp.get("new_acct", "")},
        edit_id=edit_id if edit_values is not None else None, edit_acct=edit_acct, edit=edit_values or {}, edit_original=edit_original,
        chosen_kind=kind, unsorted_ids=unsorted_ids, span=(date_from, date_to),
        q=q, month=month, preset=preset, active_view=active_view, show_val=show_val, val_count=val_count, val_toggle_url=val_toggle_url,
        saved_views=c.saved_views.list(account_id), view_account_id=account_id or "",
        filter_category=filter_category, category_sheet=category_sheet, filter_tag=filter_tag, tag_flows=tag_flows, matched_flows=matched_flows, matched_net=account_figures.search_net(matched_flows), matching_ids=matching_ids,
        import_accounts=[] if account_id else [a for a in c.accounts.list(active_only=True)
                                                          if a.account_type.value in ("CASH", "BANK") and not a.parent_id],
        replace_ids=replace_ids, replace_scope={"account_id": account_id or "", "date_from": "" if date_from == FAR_PAST else date_from,
                       "date_to": "" if date_to == FAR_FUTURE else date_to},
        date_from=from_query, date_to=to_query, base_url=base_url, keep_qs=urlencode(keep),
        selection_done_qs=urlencode({k: v for k, v in keep.items() if k != "select"}),
        page_number=page_number, total_pages=total_pages, total_rows=total_rows, page_base_qs=page_base_qs,
        page_size=page_size, page_sizes=page_sizes, page_size_keep=page_size_keep,
        suggest_payees=lambda: c.counterparties.suggestions(q, limit=3) if q else [],
        post_url=(f"/accounts/{account_id}/register" if account_id else "/transactions/register"),
        show_account=account is None, error=error, error_field=error_field,
        counterparty_matches=_counterparty_matches(c, (entry or {}).get("counterparty", "")),
        category_matches=_category_matches(c, (entry or {}).get("category", "")),
        review_mode=("counterparty" if error_field == "counterparty_review" else
                     ("category" if error_field == "category_review" else "")),
    )


def _learn_alias(c, party, typed: str) -> None:
    """You typed a spelling, then picked this counterparty from the list instead: remember the
    spelling as its alias, so it matches straight away next time. Only for a close spelling that
    matches nothing yet; a full alias list never blocks the save."""
    typed = " ".join((typed or "").split())
    if not typed or c.counterparties.resolve(typed):
        return
    if party["name"] not in {name for name, _ in c.counterparties.suggestions(typed, limit=10)}:
        return
    try:
        c.counterparties.add_alias(int(party["id"]), typed)
    except (ValidationError, ConflictError):
        pass


def category_when_empty(c, name: str, notes: str, amount, account_id: int | None, party=None) -> int | None:
    """A row saved with no category: a rule decides first (Rules with conditions), then the counterparty's
    own or usual category. Used by the register and the phone's entry sheet."""
    party = party or (c.counterparties.resolve(name) if name else None)
    pickable = {item.id for item in c.categories.pickable()}
    ruled = c.rules.outcome([name, party["name"] if party else ""], notes, amount, account_id).category_id
    if ruled in pickable:
        return ruled
    return category_for_party(party, c.transactions.usual_categories(), pickable) if party else None


def _resolve(request: Request, row_account: int | None, values: dict, allow_missing_category: bool = False, own=()):
    """Typed counterparty text -> internal account transfer or external transaction party. ``own`` holds the categories
    an edited row already has: it keeps one that was archived since, or that Lightning filed itself."""
    c = container(request)
    if row_account is None:
        raise ValidationError("Choose an account.", "account")
    raw = values["counterparty"].strip()
    other = c.accounts.find_by_text(raw)
    if other is not None:
        if other.id == row_account:
            raise ValidationError("That is this same account — pick a different account for a transfer.", "counterparty")
        return other.id, None, ""
    party = c.counterparties.resolve(raw)
    choice = values.get("counterparty_choice", "")
    if not raw:
        canonical = ""
    elif party:
        canonical = party["name"]
        _learn_alias(c, party, values.get("counterparty_typed", ""))
    else:
        guesses = c.counterparties.suggestions(raw)
        if guesses:
            if choice.startswith("existing:"):
                selected_id = _int(choice.split(":", 1)[1])
                selected = c.counterparties.get(selected_id) if selected_id else None
                if not selected or selected["name"] not in {name for name, _ in guesses}:
                    raise ValidationError("Choose one of the suggested payees, or explicitly create this name.", "counterparty")
                c.counterparties.add_alias(int(selected["id"]), raw)
                canonical = selected["name"]
            elif choice == "create":
                canonical = raw
                c.counterparties.create(canonical)
            else:
                names = ", ".join(name for name, _ in guesses[:3])
                raise ValidationError(f"Review similar payees before saving: {names}.", "counterparty_review")
        else:
            # Nothing similar exists, so a new name cannot duplicate one: save it without an extra
            # question. Similar spellings above still need a deliberate choice.
            canonical = raw
            c.counterparties.create(canonical)

    category_text = values["category"].strip()
    category_choice = _int(values.get("category_choice"))
    if allow_missing_category and not category_text and category_choice is None:
        return None, None, canonical
    if not category_text and category_choice is None:
        try:
            amount = to_decimal(values.get("amount", ""), "amount")
        except ValidationError:
            amount = None
        category_choice = category_when_empty(c, raw, values.get("notes", ""), amount, row_account, party)
    if category_choice is not None:
        category = c.categories.get(category_choice)
        if category.id not in own and category.id not in {item.id for item in c.categories.pickable()}:
            raise ValidationError("Choose one of the suggested broad categories.", "category")
    else:
        exact = [item for item in c.categories.pickable()
                 if category_text.casefold() in {item.name.casefold(), c.categories.display_name(item.id).casefold(),
                                                 item.code.casefold()}]
        if not exact:
            exact = [item for item in c.categories.tree(active_only=False)
                     if not item.is_root and item.depth == 2 and item.code.startswith("EXP.")
                     and category_text.casefold() in {item.name.casefold(), c.categories.display_name(item.id).casefold(),
                                                      item.code.casefold()}]
        if len(exact) == 1:
            category = exact[0]
        elif len(exact) > 1 or c.categories.suggestions(category_text):
            raise ValidationError("Review similar categories and choose the one you mean.", "category_review")
        else:
            try:
                category = c.categories.find_by_text(category_text)
            except ValidationError:
                # System categories are intentionally absent from the picker,
                # but an imported row must be editable without changing its
                # category first.
                system = [item for item in c.categories.tree(active_only=True)
                          if item.is_system and category_text.casefold() in {
                              item.name.casefold(), c.categories.display_name(item.id).casefold(),
                              item.code.casefold()}]
                if len(system) != 1:
                    raise
                category = system[0]
    return None, category.id, canonical


def check_before_opening(c, account_id: int | None, day: str, values: dict) -> None:
    """Ask once before saving a transaction dated before its account opened (2E, owner 2026-11-02): history from
    before the opening is allowed on purpose, but it moves averages and can leave an earlier balance below zero.
    The second Save, with the same date, keeps it as typed."""
    if not account_id:
        return
    try:
        opened = c.accounts.get(account_id).opening_date
        when = fmt_date(parse_date(day, "date"))
    except (LightningError, ValueError):
        return  # a bad date is refused by the save itself
    if not opened or when >= opened or values.get("early_checked") == when:
        return
    values["early_checked"] = when
    raise ValidationError("{when} is before this account opened on {opened}. Check the date, then press Save again "
                          "to keep it.".format(when=when, opened=opened), "date")


def check_forgotten_minus(values: dict, category, other_id) -> None:
    """Ask once when a positive amount lands on a spending category (IV-12W, owner 2026-11-10): the minus may have been
    forgotten, and saved as typed it is money back, a refund. The second Save, with the same amount, keeps it."""
    if other_id or category is None or category.is_system or category.movement.value != "OUTFLOW":
        return
    try:
        amount = to_decimal(values["amount"], "amount")
    except (LightningError, ValueError):
        return  # a bad amount is refused by the save itself
    if amount <= ZERO or values.get("sign_checked") == values["amount"].strip():
        return
    values["sign_checked"] = values["amount"].strip()
    raise ValidationError("Refund of {amount}, or a payment? For a payment put a minus before the amount; press Save "
                          "again to keep it as a refund.".format(amount=fmt(amount, 0)), "amount")


def resent_guard(c, form):
    """On a journal profile a resent form reuses its first proposal (2J); on every other profile, nothing."""
    scope = getattr(c, "journal_submission", None)
    return scope(form.get("submission")) if scope else nullcontext()


async def create(request: Request, account_id: int | None, *, auto_reserves: bool = False):
    """Save the quick-add row; come back ready for the next one."""
    c = container(request)
    form = await request.form()
    entry = {k: str(form.get(k, "")) for k in ENTRY_FIELDS}
    row_account = account_id or _int(entry["account_id"])
    # A resent row returns its first save (2J). Journal profiles get their command identity from the journal.
    submission = None if getattr(c, "is_journal", False) else str(form.get("submission", ""))
    if form.get("estimate_date"):
        entry["estimate_date"] = str(form["estimate_date"])
    payload = entry | {"row_account": row_account}
    try:
        with resent_guard(c, form), settled_save(request, c):
            earlier = c.transactions.submitted(submission, payload)
            if earlier is not None:
                return earlier, entry
            check_before_opening(c, row_account, entry["date"], entry)
            other_id, category_id, counterparty = _resolve(request, row_account, entry)
            category = c.categories.get(category_id) if category_id else None
            check_forgotten_minus(entry, category, other_id)
            owner_name = (_transfer_custody_owner(c, entry) if other_id else _custody_owner(c, entry, category))
            owner_party = c.counterparties.resolve(owner_name) if owner_name else None
            args = dict(account_id=row_account, date=entry["date"], amount=entry["amount"], category_id=category_id,
                        other_account_id=other_id, counterparty=counterparty, notes=entry["notes"],
                        owner_id=owner_party["id"] if owner_party else None)
            txn = (c.dated_entries.record(entry["estimate_date"], **args) if entry.get("estimate_date") else
                   c.transactions.record_in_account(**args))
            amount = to_decimal(entry["amount"], "amount")
            if other_id:
                source, target = (other_id, row_account) if amount > ZERO else (row_account, other_id)
                owner = _transfer_custody_owner(c, entry)
                c.money_from_others.sync_transfer(txn.id, txn.date, owner, source, target, abs(amount), entry["notes"])
            else:
                owner = _custody_owner(c, entry, category)
                c.money_from_others.sync_transaction(txn.id, txn.date, owner, row_account, amount, entry["notes"])
            c.transactions.remember_submission(submission, payload, txn.id)
            if auto_reserves:
                entry["_matched_reserve"] = c.reserves.auto_link_transaction(txn.id)
    except LightningError as exc:
        return page(request, account_id, entry=entry, error=exc.message, error_field=exc.field or "",
                    status_code=400)
    return txn, entry


async def update(request: Request, account_id: int | None, txn_id: int):
    """Save an edited row in place."""
    c = container(request)
    form = await request.form()
    values = {k: str(form.get(k, "")) for k in ENTRY_FIELDS}
    if "estimate_date" in form:
        values["estimate_date"] = str(form["estimate_date"])
    values["revision"] = form.get("revision")
    row_account = account_id or _int(values["account_id"])
    try:
        with settled_save(request, c):
            c.transactions.require_revision(txn_id, values["revision"])
            check_before_opening(c, row_account, values["date"], values)
            existing = c.transactions.get(txn_id)
            reserve_links = c.reserves.links_for_transaction(txn_id)  # an edit clears them; fitting ones come back (7R)
            cash_lines = [line for line in existing.lines if c.assets.get_asset(line.asset_id).is_cash]
            is_split = existing.type.value == "OUT" and len(cash_lines) > 1
            other_id, category_id, counterparty = _resolve(
                request, row_account, values, allow_missing_category=is_split,
                own={line.category_id for line in existing.lines})
            category = c.categories.get(category_id) if category_id else None
            owner_name = (_transfer_custody_owner(c, values) if other_id else _custody_owner(c, values, category))
            owner_party = c.counterparties.resolve(owner_name) if owner_name else None
            args = dict(account_id=row_account, date=values["date"], amount=values["amount"], category_id=category_id,
                        other_account_id=other_id, counterparty=counterparty, notes=values["notes"],
                        owner_id=owner_party["id"] if owner_party else None)
            txn = (c.dated_entries.edit(txn_id, values["estimate_date"] or None, **args) if "estimate_date" in values
                   else c.transactions.update_in_account(txn_id, **args))
            if txn.id != txn_id:
                c.money_from_others.sync_transaction(txn_id, values["date"], None, row_account, ZERO, "")
            values["_notice"] = " ".join(filter(None, (
                c.reserves.carry_links(reserve_links, txn.id) if reserve_links else "",
                c.planning.review_links(txn.id, existing))))
            amount = to_decimal(values["amount"], "amount")
            if other_id:
                source, target = (other_id, row_account) if amount > ZERO else (row_account, other_id)
                owner = _transfer_custody_owner(c, values)
                c.money_from_others.sync_transfer(txn.id, txn.date, owner, source, target, abs(amount), values["notes"])
            else:
                owner = _custody_owner(c, values, category)
                c.money_from_others.sync_transaction(txn.id, txn.date, owner, row_account, amount, values["notes"])
            values["_matched_reserve"] = c.reserves.auto_link_transaction(txn.id)
    except LightningError as exc:
        return page(request, account_id, edit_values=values, error=exc.message, error_field=exc.field or "",
                    status_code=400, edit_id=txn_id, edit_acct=row_account)
    return txn, values


def _custody_owner(c, values: dict, category) -> str | None:
    if not category or category.code != "EXP.SYSTEM.CUSTODY":
        return None
    name = values.get("whom", "").strip()
    party = c.counterparties.get(c.counterparties.ensure_person(name))
    if not party["active"]:
        raise ValidationError("That payee is archived. Activate it before using it in Held for.", "whom")
    return party["name"]


def _transfer_custody_owner(c, values: dict) -> str | None:
    """Transfer custody only when the user explicitly identifies its owner."""
    name = values.get("whom", "").strip()
    if name.casefold() in {"self", "me", "my money", "my own money"}:
        return None
    if name:
        party = c.counterparties.get(c.counterparties.ensure_person(name))
        if not party["active"]:
            raise ValidationError("Choose an active saved payee in Held for.", "whom")
        return party["name"]
    return None


async def create_investment_entry(request: Request, account_id: int):
    """Record a buy, sell, or dividend from the account's inline transaction row."""
    c = container(request)
    account = c.accounts.get(account_id)
    form = await request.form()
    values = {key: str(form.get(key, "")).strip() for key in entry_workflow.FIELDS}
    values["instrument_label"] = str(form.get("instrument_label", ""))
    values["is_others"] = "1" if (form.get("is_others") or values.get("whom")) else ""
    submission = None if getattr(c, "is_journal", False) else str(form.get("submission", ""))
    payload = values | {"account": account_id}
    try:
        with settled_save(request, c):
            txn = c.transactions.submitted(submission, payload)  # a resent form returns its first save (2AD)
            if txn is None:
                txn = entry_workflow.record(c, account, values)
                c.transactions.remember_submission(submission, payload, txn.id)
                values["_matched_reserve"] = c.reserves.auto_link_transaction(txn.id)
    except LightningError as exc:
        return page(request, account_id, investment_entry=values, error=exc.message,
                    investment_error_field=exc.field or "", status_code=400)
    return txn, values


def _native_value(c, account, value):
    """A foreign account's value in its own currency (audit 2026-10-15): "2,211 USD" beside "≈ 114,211 EGP"."""
    if not account or value is None or account.currency == c.base_currency:
        return None
    rate = c.reporting.valuer.fx(account.currency, fmt_date(today()))
    return account_figures.in_own_currency(value, rate)


def _pocket_cash(c, account):
    """A broker's pockets, its own currency first (one row per broker, owner 2026-10-16), as the overview and tabs
    of its page (owner 2026-11-04): each pocket's cash and investments in its own currency and its value in the
    profile currency. Empty for a broker with one pocket, which keeps the ordinary account page."""
    if not account or account.account_type != AccountType.BROKERAGE:
        return []
    broker = c.accounts.broker_of(account)
    pockets = c.accounts.pockets(broker.id)
    if not pockets:
        return []
    day = today()
    rows = []
    for a in [broker, *pockets]:
        cash = c.reporting.account_balance(a.id, day)
        value = c.reporting.account_value(a.id, day)
        if a.currency == c.base_currency:
            rate = Decimal(1)
        else:
            found = c.reporting.valuer.fx(a.currency, fmt_date(day))
            rate = found.rate if found and found.rate else None
        invested = account_figures.pocket_invested(value, rate, cash)
        rows.append({"id": a.id, "currency": a.currency, "cash": cash, "invested": invested, "value": value,
                     "current": a.id == account.id})
    return rows


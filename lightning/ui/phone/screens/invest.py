"""Investments (V2, owner 2026-12-23: "look at investment again"): what it is worth, how far the mix is from its targets, what
it gained, and what is held where. Investing only, as Planner and Targets count it: a flat or a car is Money's Also yours.
Every figure is a service's; this groups them by kind and places them."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from lightning.accounts.domain import AccountType
from lightning.core.dates import fmt_date
from lightning.core.money import ZERO
from lightning.investments import owned, views
from lightning.investments.owned import counts_as_invested
from lightning.ui import river
from lightning.ui.phone.screens import held_for
from lightning.ui.targets import target_plan
from lightning.ui.visuals import month_ends

SHOWN = 3
GAIN_MONTHS = 10
# A kind of holding: its key, name, colour and icon. One colour for a kind wherever it is drawn; a fund is one kind
# whatever it buys, as its own class says.
KINDS = (("cert", "Certificates", "#00907F", "cert"), ("gold", "Gold", "#B9831F", "gold"), ("stock", "Stocks", "#08744A", "up"),
         ("fund", "Funds", "#3FA372", "cloud"), ("circle", "Gam'eya", "#3A78B8", "people"), ("silver", "Silver", "#6F8794", "gold"),
         ("rest", "Other", "#6F8794", "dot"))
FUND_ICONS = {"FUND.EQUITY": "up", "FUND.GOLD": "gold"}  # what a fund buys, on the funds' own colour (owner, 2026-12-29)
KIND_OF_CLASS = {"DEPOSIT": "cert", "GOLD": "gold", "STOCK": "stock", "FUND": "fund", "GAMEYA": "circle", "SILVER": "silver"}
LEVELS = {"Low risk": ("#00907F", "cert"), "Medium risk": ("#B9831F", "gold"), "High risk": ("#08744A", "up")}


def kind_key(class_code: str) -> str:
    return KIND_OF_CLASS.get((class_code or "").split(".")[0], "rest")


def kinds(c, position) -> list[dict]:
    """What is invested by kind, biggest first: {key, name, colour, icon, value, items}."""
    held: dict[str, list] = {}
    for cls in position.classes:
        if counts_as_invested(cls.code):
            held.setdefault(kind_key(cls.code), []).extend(item for item in cls.items if item.value)
    look = {key: (name, colour, icon) for key, name, colour, icon in KINDS}
    rows = [{"key": key, "name": look[key][0], "colour": look[key][1], "icon": look[key][2],
             "value": c.reporting.balances_total([i.value for i in items]), "items": items} for key, items in held.items() if items]
    return sorted(rows, key=lambda r: (-r["value"], r["name"]))


def shares(rows: list[dict], whole) -> list[dict]:
    """Each row with its share of ``whole`` in percent, the length of its piece of a bar, and ``said``, the whole number beside it."""
    said = views.whole_shares([r["value"] for r in rows])
    return [dict(r, share=float(r["value"] / whole * 100) if whole else 0.0, said=n) for r, n in zip(rows, said)]  # not money: lengths


def mix(plan: dict) -> dict | None:
    """The mix against its targets, by risk level: two rings, and the levels furthest from their target first."""
    if not plan["total"] or not plan["required"]:
        return None
    rows = [dict(r, colour=LEVELS.get(r["name"], ("#6F8794", "dot"))[0], icon=LEVELS.get(r["name"], ("", "dot"))[1],
                 off=round(r["difference"]) if r["difference"] is not None else None) for r in plan["rows"] if r["value"] or r["target"]]
    now = river.ring([{"value": r["value"], "colour": r["colour"]} for r in rows], 0)
    aim = river.ring([{"value": r["target"] or 0, "colour": r["colour"]} for r in rows], 0)
    rows.sort(key=lambda r: -abs(r["off"] or 0))
    return {"rows": rows, "now": now, "aim": aim, "on": plan["on_target"], "complete": plan["complete"]}


def gain_line(c, day: date, total, certificates: set) -> dict | None:
    """What the holdings had gained at each month end; the last point is the page's own Gained."""
    ends = month_ends(day, GAIN_MONTHS, c.reporting.first_activity_date())
    values = [owned.gained(c.reporting, c.money_from_others, c.investments.portfolio(fmt_date(end), include_returns=False), fmt_date(end), certificates)
              for _, end in ends[:-1]]
    values.append(total)
    first = next((i for i, v in enumerate(values) if v), len(values))
    start = max(first - 1, 0)  # not money: the month before the first gain, so the line rises from it
    line = river.trend(values[start:])
    return dict(line, start=ends[start][0], end=ends[-1][0]) if line else None


def brokers(c, day: date) -> list[dict]:
    """Each broker's account: everything of yours in it, and how much of that is cash ready to invest."""
    cash = {r["id"]: r["value"] or ZERO for r in c.reporting.owned_brokerage_cash_by_account(day)}
    rows = [{"id": a.id, "name": a.name, "institution": a.institution or a.name, "value": c.reporting.owned_account_value(a.id, day),
             "cash": cash.get(a.id, ZERO)} for a in c.accounts.list(active_only=True)
            if a.account_type == AccountType.BROKERAGE and not a.parent_id]
    return sorted((r for r in rows if r["value"]), key=lambda r: (-r["value"], r["name"].casefold()))


def build(c, period, context: dict, expanded: bool, kind: str = "") -> dict:
    """``expanded`` lists everything held; ``kind`` (a key of KINDS) lists that kind alone, whatever the grouping."""
    kind = kind if any(kind == key for key, *_ in KINDS) else ""
    position, divisor = context["pos"], context["lens"]["divisor"]
    outside = {(i.account_id, i.asset_id) for cls in position.classes if not counts_as_invested(cls.code) for i in cls.items}
    code = {(i.account_id, i.asset_id): cls.code for cls in position.classes for i in cls.items}
    place = lambda r: (r["h"].account_id, r["h"].asset_id) if r["h"] else (r["account_id"], r["asset_id"])  # noqa: E731
    worth = owned.in_lens(position.invested, divisor)
    look = {key: (name, colour, icon) for key, name, colour, icon in KINDS}
    groups = []
    for g in context["holding_groups"]:
        rows = [r for r in g["rows"] if place(r) not in outside]
        for r in rows:
            _, r["colour"], r["icon"] = look[kind_key(code.get(place(r), ""))]
            r["icon"] = FUND_ICONS.get(code.get(place(r), ""), r["icon"])
            r["label"] = c.assets.get_asset(r["h"].asset_id).short_name if r["h"] else r["name"]
        if rows:
            groups.append(views.make_group(g["name"], rows, worth))
    if kind or context["view"] == "class":  # by kind, as the bar above names them: certificates are one kind whatever the bank calls them
        keyed: dict[str, list] = {}
        for r in (r for g in groups for r in g["rows"]):
            keyed.setdefault(look[kind_key(code.get(place(r), ""))][0], []).append(r)
        groups = sorted((views.make_group(name, rows, worth) for name, rows in keyed.items()), key=lambda g: (-g["value"], g["name"]))
    for g, share in zip(groups, views.whole_shares([g["value"] for g in groups])):
        g["share"] = share
    rows = sorted((r for g in groups for r in g["rows"]), key=lambda r: (r["value"] is None, -(r["value"] or ZERO), r["h"].asset_name if r["h"] else r["name"]))
    gained = c.reporting.balances_total([g["gain"] for g in groups])
    certificates = {(r["account_id"], r["asset_id"]) for r in context["investment_report"].get("holdings", []) if r.get("certificate")}
    by_kind = shares(kinds(c, position), position.invested)
    only = next((g for g in groups if g["name"] == look[kind][0]), None) if kind else None
    expanded = expanded or bool(kind and not only)   # none of that kind is held: everything, not an empty page
    at = brokers(c, period.end)
    ready = [b for b in at if b["cash"] > ZERO]
    goal = c.settings.get("investment_monthly_goal")
    return {"ready": {"value": owned.in_lens(c.reporting.balances_total([b["cash"] for b in ready]), divisor), "name": ready[0]["name"] if len(ready) == 1 else "",
                      "href": f"/accounts/{ready[0]['id']}" if len(ready) == 1 else "/money/accounts"} if ready else None,
            "others": held_for.people(c, period.end) if not (expanded or only) else [], "worth": worth, "groups": groups if expanded else [], "rows": rows[:SHOWN], "more": rows[SHOWN:], "count": len(rows),
            "more_total": c.reporting.balances_total([r["value"] or ZERO for r in rows[SHOWN:]]), "kinds": by_kind,
            "only": only, "only_share": next((r["said"] for r in by_kind if r["key"] == kind), None),
            "mix": None if expanded or only else mix(target_plan(c)), "gained": gained,
            "line": None if expanded or only else gain_line(c, period.end, gained, certificates), "brokers": at,
            "brokers_total": c.reporting.balances_total([b["value"] for b in at]),
            "goal": Decimal(goal) if goal else None, "expanded": expanded, "split": context["waffle"]["split"]}

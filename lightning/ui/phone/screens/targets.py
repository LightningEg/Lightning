"""Target allocation (owner, 2026-12-25: level by level, "a toggle of sell or no sell"): each risk level against its target,
and one amount. Can sell: what to move between levels, adding up to zero. No selling: the new money that reaches the
targets, or where an amount goes and how close it gets. The sums are lightning/investments/report.py's."""
from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

from lightning.assets.risk import RISK_LEVELS
from lightning.core.errors import LightningError
from lightning.core.money import ZERO, to_decimal
from lightning.investments.report import PLANNER_MODES, new_money_to_targets, split_new_money
from lightning.ui.phone.screens.invest import LEVELS
from lightning.ui.targets import target_plan

SHOWN = 5
SELL, MODE = "investment_targets_sell", "investment_planner_mode"
HELP = {"Low risk": "Steady and close to cash: fixed income, money market and Cloud funds, certificates, deposits and gam'eya start here.",
        "Medium risk": "Moves with markets but less than single stocks: gold, gold and equity funds, silver, real estate and other investments start here.",
        "High risk": "Can rise or fall a lot: stocks start here."}
FIELDS = dict(zip(RISK_LEVELS, ("low", "medium", "high"), strict=True))


def _typed(text: str) -> tuple[Decimal | None, str]:
    """The new money asked about, in whole units, and what is wrong with it."""
    if not text.strip():
        return None, ""
    try:
        amount = to_decimal(text, "amount").to_integral_value(rounding=ROUND_DOWN)
    except LightningError as exc:
        return None, exc.message
    return (amount, "") if amount > ZERO else (None, "Enter an amount greater than zero.")


def _level(r: dict, move: Decimal, after: Decimal | None) -> dict:
    colour, icon = LEVELS.get(r["name"], ("#6F8794", "dot"))
    now = round(r["current"])
    then = None if after is None or round(after) == now else round(after)
    solid = r["current"] if after is None else min(r["current"], after)
    return {"name": r["name"], "colour": colour, "icon": icon, "help": HELP.get(r["name"], ""), "value": r["value"], "now": now,
            "then": then, "target": r["target"], "move": move, "bar": float(solid),   # not money: lengths of a bar
            "grown": float(max(solid, after or ZERO)), "holdings": r["holdings"][:SHOWN], "rest": len(r["holdings"][SHOWN:]),
            "count": len(r["holdings"])}


def build(c, typed: str = "") -> dict:
    """``state``: empty (nothing held), unset (targets missing or not 100%), done (on target), sell, need (the new money
    that gets there), stuck (new money alone cannot) or place (an amount to split)."""
    plan = target_plan(c)
    targets = c.investments.target_weights()
    values = {r["name"]: r["value"] for r in plan["rows"] if r["value"]}
    sell = c.settings.get(SELL) != "0"
    mode = c.settings.get(MODE)
    mode = mode if mode in PLANNER_MODES else PLANNER_MODES[0]
    amount, error = _typed(typed)
    moves: dict[str, Decimal] = {}
    split, need, hero = None, None, None
    if not plan["total"]:
        state = "empty"
    elif not plan["complete"]:
        state = "unset"
    elif sell:
        moves = {r["name"]: r["adjust"] or ZERO for r in plan["rows"]}
        hero = sum((m for m in moves.values() if m > ZERO), ZERO)
        state = "sell" if hero else "done"
    else:
        need = new_money_to_targets(values, targets)
        state = "place" if amount else "done" if need == ZERO else "stuck" if need is None else "need"
        hero = amount or need
        if hero:
            split = split_new_money(values, targets, hero, mode)
            moves = split["split"]
    into = [n for n, m in moves.items() if m > ZERO]
    out = [n for n, m in moves.items() if m < ZERO]
    return {"state": state, "sell": sell, "mode": mode, "modes": state == "place" and len(split["behind"]) > 1, "amount": amount,
            "error": error, "hero": hero, "need": need, "into": into, "out": out, "total": plan["total"], "counted": plan["counted"],
            "required": plan["required"], "goal": c.settings.get("investment_monthly_goal") or "",
            "on": (round(split["on_before"]), round(split["on_after"])) if split else None,
            "levels": [_level(r, moves.get(r["name"], ZERO), split["after"].get(r["name"], ZERO) if split else None) for r in plan["rows"]]}


def remember(c, sell: str, mode: str) -> None:
    if sell in ("0", "1"):
        c.settings.set(SELL, sell)
    if mode in PLANNER_MODES:
        c.settings.set(MODE, mode)


def level(c, name: str) -> dict | None:
    """One risk level with everything in it."""
    found = next((r for r in target_plan(c)["rows"] if r["name"] == name and r["holdings"]), None)
    return None if found is None else _level(found, ZERO, None) | {"holdings": found["holdings"], "rest": 0}


def _start(plan: dict) -> dict[str, Decimal]:
    """Where the editor opens: the saved targets; with none, the mix of today in whole percents; what is missing from
    100% goes to the level with no target yet."""
    rows = {r["name"]: r for r in plan["rows"] if r["name"] in FIELDS}
    if not plan["required"]:
        if not plan["total"]:
            return dict(zip(FIELDS, (Decimal(34), Decimal(33), Decimal(33)), strict=True))
        shares = {n: r["current"].to_integral_value(rounding=ROUND_DOWN) for n, r in rows.items()}
        fill = max(shares, key=lambda n: rows[n]["current"])
    else:
        shares = {n: r["target"] or ZERO for n, r in rows.items()}
        fill = max(shares, key=lambda n: (rows[n]["target"] is None, rows[n]["current"]))
    shares[fill] += 100 - sum(shares.values(), ZERO)
    return shares


def editor(c) -> dict:
    plan = target_plan(c)
    shares = _start(plan)
    now = {r["name"]: r["current"] for r in plan["rows"]}
    return {"saved": bool(plan["required"]), "held": bool(plan["total"]),
            "rows": [{"name": n, "field": f, "colour": LEVELS[n][0], "icon": LEVELS[n][1], "share": f"{shares[n].normalize():f}",
                      "now": round(now[n])} for n, f in FIELDS.items()]}


def save(c, form) -> None:
    """All three together, or none: they must total 100%."""
    if form.get("clear"):
        for name in FIELDS:
            c.investments.clear_target_weight(name)
        return
    shares = {name: to_decimal(str(form.get(field, "")), "target") for name, field in FIELDS.items()}
    if any(not ZERO <= s <= 100 for s in shares.values()) or sum(shares.values(), ZERO) != 100:
        raise LightningError("The three targets must add up to 100%.")
    for name, share in shares.items():
        c.investments.set_target_weight(name, share)

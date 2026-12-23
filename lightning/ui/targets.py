"""Target allocation as both surfaces show it: what counts, and each risk level against its target. Planner and Targets on
the PC and Investments and Money on the phone read this one plan."""
from __future__ import annotations

from lightning.assets.risk import RISK_LEVELS, RISK_TONES
from lightning.core.dates import today
from lightning.investments import owned
from lightning.investments.report import allocation_plan


def investment_rows(c) -> list:
    """What Planner and Targets count: owned investment holdings, after units held for others (IV-11AJ4)."""
    rows, _ = c.position.owned_holdings(today())
    return owned.investment_holdings(rows)


def target_plan(c) -> dict:
    """Owned holdings by risk level (a holding's class's level unless moved) against targets, with the
    holdings in each level, biggest first, so the user sees what counts where and can move one."""
    prefs = c.assets.all_investment_preferences()
    rows = investment_rows(c)
    values = owned.values_by_bucket(rows, lambda row: owned.risk_level(prefs, row.asset_id, row.class_code))
    plan = allocation_plan(dict(values), c.investments.target_weights(), list(RISK_LEVELS))
    members = owned.holdings_by_level(rows, prefs)
    for r in plan["rows"]:
        r["holdings"] = members.get(r["name"], [])
        r["tone"] = RISK_TONES.get(r["name"], "other")
    plan["counted"] = sum(len(m) for m in members.values())  # not money: the same count Planner names (IV-11AJ4)
    return plan

"""The phone's page of one investment (templates/phone/investments/holding.html): its ticker, and what the gain sheet says."""
from __future__ import annotations

from urllib.parse import urlencode

from lightning.accounts.domain import AccountType
from lightning.core.dates import fmt_date, today
from lightning.core.money import ZERO
from lightning.workflows.investment_value import CLOUD


def _add(c, h, asset) -> dict | None:
    """Add's Invest sheet opened on this holding, which shows the units held: its address, and whether it is a Cloud."""
    account = c.accounts.get(h.account_id)
    if account.account_type != AccountType.BROKERAGE:
        return None
    key = f"asset:{h.asset_id}@{c.accounts.broker_of(account).id}"
    back = f"/investments/holding/{h.asset_id}?account={h.account_id}"
    return {"href": "/add/invest?" + urlencode({"holding": key, "return_to": back}) + "&happened=",
            "owner_href": f"/investments/holding/{h.asset_id}/owner/{h.account_id}",
            "others": [{"name": p["owner"], "units": p["units"]} for p in c.money_from_others.investment_positions(fmt_date(today()))
                       if (p["account_id"], p["asset_id"]) == (h.account_id, h.asset_id) and p["units"] > ZERO],
            "cloud": c.assets.get_class(asset.asset_class_id).code == CLOUD}


def present(request, c, context: dict) -> dict:
    h = context["h"]
    known = h.cost_basis is not None and h.cost_basis > ZERO
    gain = h.unrealized if known else None
    return {"held": {"add": _add(c, h, context["asset"]), "short": context["asset"].short_name, "cost_known": known, "gain": gain,
                     "line": context["journey"].get("worth_paid") if known else None}}

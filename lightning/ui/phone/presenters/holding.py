"""The phone's page of one investment (templates/phone/investments/holding.html): its ticker, and what the gain sheet says."""
from __future__ import annotations

from lightning.core.money import ZERO


def present(request, c, context: dict) -> dict:
    h = context["h"]
    known = h.cost_basis is not None and h.cost_basis > ZERO
    gain = h.unrealized if known else None
    return {"held": {"short": context["asset"].short_name, "cost_known": known, "gain": gain,
                     "line": context["journey"].get("worth_paid") if known else None}}

"""The phone's Prices page (templates/phone/investments/prices.html): what you hold first, biggest first, five then Other."""
from __future__ import annotations

from lightning.core.money import ZERO
from lightning.ui.phone.screens.invest import KINDS, kind_key

SHOWN = 5


def present(request, c, context: dict) -> dict:
    look = {key: (colour, icon) for key, _, colour, icon in KINDS}
    rows = []
    for r in context["rows"]:
        asset = r["asset"]
        colour, icon = look[kind_key(c.assets.get_class(asset.asset_class_id).code)]
        rate = c.reporting.valuer.fx(asset.currency, context["day"]) if asset.currency != c.reporting.base_currency else None
        value = r["current_value"] or ZERO
        worth = value * rate.rate if rate else value   # not money: only the order of the list
        rows.append({**r, "label": asset.short_name, "colour": colour, "icon": icon, "worth": worth})
    # A certificate's value comes from its terms, so its row has no price to type and comes last.
    rows.sort(key=lambda r: (r["is_certificate"], r["held"] is None, -r["worth"], r["label"].casefold()))
    asked = request.query_params.get("asset", "")   # "Update price" on an investment opens its own field
    opened = next((i for i, r in enumerate(rows) if str(r["asset"].id) == asked), None)
    return {"price_rows": rows[:SHOWN], "price_rest": rows[SHOWN:], "price_open": int(asked) if opened is not None else None,
            "rest_open": opened is not None and opened >= SHOWN}

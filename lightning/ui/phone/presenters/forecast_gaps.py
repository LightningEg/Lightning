"""The phone's Forecast gaps (templates/phone/planning/inputs.html, IV-11AO3): each currency by its name, and whether
something is left out of the forecast or only old."""
from __future__ import annotations

from lightning.planning.freshness import NO_PRICE, NO_RATE


def present(request, c, context: dict) -> dict:
    kinds = {note.kind for note in context["notes"]}
    return {"currency_names": {row["code"]: row["name"] for row in c.currencies.list()},
            "left_out": bool(kinds & {NO_PRICE, NO_RATE})}

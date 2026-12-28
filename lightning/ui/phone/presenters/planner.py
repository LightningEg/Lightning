"""The phone's Invest page (templates/phone/investments/planner.html): where the new money goes, said first, then a bar per level."""
from __future__ import annotations

from lightning.core.money import ZERO
from lightning.ui.phone.screens.invest import LEVELS


def present(request, c, context: dict) -> dict:
    rows = sorted(reversed(context["rows"]), key=lambda r: -r["suggested"])
    levels = [{**r, "colour": LEVELS[r["bucket"]][0], "icon": LEVELS[r["bucket"]][1]} for r in rows]
    return {"levels": levels, "into": [r["bucket"] for r in rows if r["suggested"] > ZERO],
            "enough": [] if context["by_current_mix"] else [r["bucket"] for r in context["rows"] if r["suggested"] <= ZERO]}

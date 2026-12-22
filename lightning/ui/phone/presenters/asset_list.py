"""The phone's Investment list (templates/phone/investments/assets.html, IV-11AO3): the names you can buy or sell, in one
card per kind instead of one long list."""
from __future__ import annotations

# The class code's root -> (heading, icon). A kind with no card of its own goes under Other.
KINDS = {"STOCK": ("Stocks", "invest"), "FUND": ("Funds", "pie"), "DEPOSIT": ("Certificates", "lock"),
         "GOLD": ("Gold and silver", "spark"), "SILVER": ("Gold and silver", "spark")}
OTHER = ("Other", "price")
ORDER = [*dict.fromkeys(KINDS.values()), OTHER]


def asset_groups(rows: list[dict]) -> list[dict]:
    """One group per kind that has a name in it, the names in the order given (hidden ones already last)."""
    by_kind: dict[tuple, list] = {}
    for row in rows:
        root = row["class"].code.split(".")[0] if row["class"] else ""
        by_kind.setdefault(KINDS.get(root, OTHER), []).append(row)
    return [{"title": kind[0], "icon": kind[1], "rows": by_kind[kind]} for kind in ORDER if kind in by_kind]


def present(request, c, context: dict) -> dict:
    return {"groups": asset_groups(context["rows"])}

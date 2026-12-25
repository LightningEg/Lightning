"""The phone's Categories page: each group opens on the five used most, the rest under Other (owner, 2026-12-24)."""
from __future__ import annotations


def present(request, c, context: dict) -> dict:
    used = [cid for kind in ("out", "in") for cid in c.transactions.usual_capture_categories(kind, 1000)]
    place = {category_id: n for n, category_id in enumerate(used)}
    table = []
    for group, rows in context["table"]:
        kids = [row for row in rows if row["level"] != 2]
        table.append((group, sorted((row for row in rows if row["level"] == 2),  # not money: a list of rows
                                    key=lambda row: place.get(row["category"].id, len(place))) + kids))
    return {"table": table}

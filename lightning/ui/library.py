"""The library (Settings › Theme on the phone): what people can add to Lightning, on cards, by kind (owner, 2026-12-29).

Today it holds one kind, the themes. A new kind is one more `Kind` in KINDS: the page shows a tab per kind as soon as
there are two, five cards or fewer to a tab. Each item names the drawing its world uses ("river", "papyrus" or "cotton",
drawn in partials/library_world.html) and its colours come from library_worlds.json by theme id. Prices are never here:
Google Play gives its own, and the website keeps the other.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from .entitlements import store_themes

_WHOLE = re.compile(r"[.,\u066b][0\u0660]{2}(?!\d)")  # Google Play writes "EGP 200.00"; a whole price reads whole
WORLDS = Path(__file__).parent / "library_worlds.json"


@dataclass(frozen=True)
class Item:
    id: str
    world: str
    line: str
    until: date | None = None  # the last day it is offered; whoever has it keeps it
    until_words: str = ""


@dataclass(frozen=True)
class Kind:
    key: str
    name: str
    items: tuple[Item, ...]


KINDS = (
    Kind("themes", "Themes", (
        Item("christmas", "christmas", "Snow on the Nile.", date(2027, 1, 19), "Until 19 January"),
        Item("dendera", "river", "The temple ceiling, in its own colours."),
        Item("papyrus", "papyrus", "Gold lines on deep lapis blue."),
        Item("cotton", "cotton", "Warm Egyptian cotton, easy on the eyes."),
        Item("nile", "river", "The river after dark."),
    )),
)


@lru_cache(maxsize=1)
def worlds() -> dict[str, dict[str, str]]:
    """Every world's colours, by theme id: its sky, water, land, page and button."""
    return json.loads(WORLDS.read_text(encoding="utf-8"))


def shelves(day: date, mine: frozenset[str], offers: dict[str, str] | None, pending: list[str]) -> list[dict]:
    """Each kind with the items to show: yours always, the others while they are offered. `offers` is Google Play's price
    per item in the Play build (None elsewhere); once Play has priced something, what it does not sell is left out."""
    names = {t["id"]: t["name"] for t in store_themes(mine)}
    result = []
    for kind in KINDS:
        items = []
        for item in kind.items:
            owned = item.id in mine
            over = item.until is not None and day > item.until
            unsold = bool(offers) and item.id not in offers and item.id not in pending
            if item.id not in names or (not owned and (over or unsold)):
                continue
            items.append({"id": item.id, "name": names[item.id], "world": item.world, "line": item.line,
                          "until": "" if owned or over else item.until_words, "owned": owned,
                          "pending": item.id in pending, "price": _WHOLE.sub("", (offers or {}).get(item.id, "")),
                          "night": f"{item.id}-night" in worlds()})
        if items:
            result.append({"key": kind.key, "name": kind.name, "items": items})
    return result

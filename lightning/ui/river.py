"""Geometry for V2's charts (river.css, owner's mockup 2026-12-23). Services work out the money; this turns their series
into positions in percent of a plot, so a drawing stretches with its sheet and its words stay HTML at their own size.
Nothing here is a figure anyone reads."""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal
from math import ceil, hypot, sqrt

from lightning.core.dates import parse_date

TOP, FLOOR = 8.0, 100.0   # not money: percent of the plot


def _pct(value) -> str:
    return f"{float(value):.2f}".rstrip("0").rstrip(".") or "0"


def _y(value, high, low=0.0) -> float:
    span = float(high) - float(low)
    share = (float(value) - float(low)) / span if span else 0.0
    return FLOOR - min(max(share, 0.0), 1.0) * (FLOOR - TOP)


def path(points) -> str:
    return "M" + "L".join(f"{_pct(x)} {_pct(y)}" for x, y in points) if points else ""


def steps(points) -> str:
    """A balance holds until the day it changes: across, then up or down."""
    if not points:
        return ""
    out = [points[0]]
    for x, y in points[1:]:
        if y != out[-1][1]:
            out.append((x, out[-1][1]))
        out.append((x, y))
    return path(out)


def area(line: str, points) -> str:
    return f"{line}L{_pct(points[-1][0])} 100L{_pct(points[0][0])} 100Z" if points else ""


def spans(amounts, running: bool = False) -> dict:
    """Bars for amounts that may be gains or losses, beside one zero mark: each {"x", "w"} is its start and length in percent
    of the widest reach. ``running``: a waterfall, each bar starting where the one before it ended."""
    ends, at = [], 0.0
    for amount in map(float, amounts):
        ends.append((at, at + amount))
        at = at + amount if running else 0.0
    low, high = min((0.0, *(min(e) for e in ends))), max((0.0, *(max(e) for e in ends)))
    share = 100 / (high - low) if high > low else 0.0
    return {"zero": _pct(-low * share), "two_way": low < 0 < high,
            "bars": [{"x": _pct((min(a, b) - low) * share), "w": _pct(abs(b - a) * share)} for a, b in ends]}


def burn(everyday) -> dict | None:
    """What is left of the month's everyday money, day by day, against the pace that would use it up on the last day.
    The line starts at the money there was (left now and spent so far) and stops at today's Left in limits. ``days`` is
    what a finger on the line reads: each day so far, with what was spent by then and what it left."""
    if everyday is None or not everyday.current or not everyday.by_day or everyday.days_in_month < 2:
        return None
    start = everyday.everyday_left + max(everyday.everyday_spent, Decimal(0))
    if start <= 0:
        return None
    days = everyday.days_in_month
    at = lambda day: day / days * 100  # noqa: E731 - not money: a day's place
    left = [(0.0, _y(start, start))] + [(at(i), _y(start - spent, start)) for i, spent in enumerate(everyday.by_day[:everyday.day], 1)]
    shape = everyday.usual_shape
    usual = bool(shape)
    pace = [(0.0, TOP)] + [(at(i), _y(1 - float(shape[min(i, len(shape)) - 1]), 1)) for i in range(1, days + 1)] if usual else [(0.0, TOP), (100.0, FLOOR)]
    line = path(left)
    x, y = left[-1]
    read = [{"x": _pct(place), "y": _pct(height), "date": f"{everyday.month}-{i:02d}", "spent": spent, "left": start - spent}
            for i, (spent, (place, height)) in enumerate(zip(everyday.by_day[:everyday.day], left[1:]), 1)]
    return {"line": line, "area": area(line, left), "pace": path(pace), "usual": usual, "days": read,
            "ahead": path([(x, y), (100.0, FLOOR)]), "x": _pct(x), "y": _pct(y),
            "start": f"{everyday.month}-01", "end": f"{everyday.month}-{days:02d}", "near_end": x > 78, "near_start": x < 22}


def balance(rows, day: date, incomes=()) -> dict | None:
    """Cash from today on: ``rows`` are (ISO date, balance) from the forecast. Marks its lowest point and the income days."""
    rows = [(d, Decimal(v)) for d, v in rows]
    if len(rows) < 2:
        return None
    first, last = parse_date(rows[0][0]), parse_date(rows[-1][0])
    span = max((last - first).days, 1)
    high, low = max(v for _, v in rows), min(v for _, v in rows)
    base = min(low, Decimal(0))
    at = lambda text: (parse_date(text) - first).days / span * 100  # noqa: E731 - not money
    points = [(at(d), _y(v, high, base)) for d, v in rows]
    line = steps(points)
    lowest = min(range(len(rows)), key=lambda i: (rows[i][1], i))
    return {"line": line, "area": area(line, points), "low": low, "low_date": rows[lowest][0],
            "low_x": _pct(points[lowest][0]), "low_y": _pct(points[lowest][1]), "end": rows[-1][1], "end_date": rows[-1][0],
            "start_y": _pct(points[0][1]), "low_side": "start" if points[lowest][0] < 34 else "end" if points[lowest][0] > 66 else "mid",
            "incomes": [_pct(at(d)) for d in incomes if rows[0][0] < d <= rows[-1][0]],
            "zero": _pct(_y(0, high, base)) if base < 0 else ""}


def series(lines, keep=None) -> dict:
    """Several running totals over the same days on one scale. ``lines`` maps a name to its values by day; ``points`` are
    where each of its days sits, for a finger on the line."""
    days = max((len(v) for v in lines.values()), default=0)
    high = max((max(v) for v in lines.values() if v), default=0)
    if days < 2 or not high:
        return {}
    out = {}
    for name, values in lines.items():
        points = [(i / (days - 1) * 100, _y(v, high)) for i, v in enumerate(values)]
        line = path(points)
        out[name] = {"line": line, "area": area(line, points), "x": _pct(points[-1][0]), "y": _pct(points[-1][1]),
                     "points": [(_pct(x), _pct(y)) for x, y in points]} if points else None
    return out


def trend(values, against=()) -> dict | None:
    """One line through a few months' ends, with room above and below so a small change still shows. ``against`` is a second
    line on the same scale (what you paid, under what it is worth)."""
    values = [Decimal(v) for v in values]
    if len(values) < 2:
        return None
    against = [Decimal(v) for v in against]
    high, low = max(values + against), min(values + against)   # not money: two lists joined, for the scale
    room = (high - low) * Decimal("0.18") or abs(high) * Decimal("0.05") or Decimal(1)
    points = [(i / (len(values) - 1) * 100, _y(v, high + room, low - room)) for i, v in enumerate(values)]
    line = path(points)
    return {"line": line, "area": area(line, points), "dots": [(_pct(x), _pct(y)) for x, y in points], "x": _pct(points[-1][0]), "y": _pct(points[-1][1]),
            "against": path([(i / (len(against) - 1) * 100, _y(v, high + room, low - room)) for i, v in enumerate(against)]) if len(against) > 1 else ""}


WIDE, TALL = 342.0, 176.0   # not money: the timeline's nominal box in px; places are shares of it


def bubbles(rows, day: date, until: date, wide: float = WIDE, tall: float = TALL) -> list[dict]:
    """Bills on the river from today to ``until``: a circle each, its area by its amount, on the day it is due, moved up
    or down where two would touch. ``rows`` are dicts with date and amount; the soonest is marked first."""
    if not rows:
        return []
    span = max((until - day).days, 1)
    biggest = max(float(r["amount"]) for r in rows) or 1.0
    order = sorted(range(len(rows)), key=lambda i: (rows[i]["date"], i))
    placed: list[tuple[float, float, float]] = []
    out: dict[int, dict] = {}
    for i in sorted(range(len(rows)), key=lambda i: -float(rows[i]["amount"])):
        r = rows[i]
        size = max(30.0, min(82.0, 82.0 * sqrt(max(float(r["amount"]), 0.0) / biggest)))
        half = size / 2
        x = min(max((parse_date(r["date"]) - day).days / span * wide, half), wide - half)
        best = None
        for step in range(0, 60):
            for dx, dy in ((0, step * 3), (0, -step * 3), (step * 2, step * 2), (step * 2, -step * 2), (-step * 2, step * 2), (-step * 2, -step * 2)):
                px, py = x + dx, tall / 2 + dy
                if not (half <= px <= wide - half and half + 2 <= py <= tall - half - 2):
                    continue
                if all(hypot(px - a, py - b) >= half + c + 3 for a, b, c in placed):
                    best = (px, py)
                    break
            if best:
                break
        if best is None:
            continue
        placed.append((*best, half))
        out[i] = dict(r, x=_pct(best[0] / wide * 100), y=_pct(best[1] / tall * 100), z=ceil(size), named=size >= 60, first=i == order[0])
    return [out[i] for i in order if i in out]


def ring(parts, radius: float) -> list[dict]:
    """A ring's arcs in percent of its turn, each a little short of the next so they read as pieces."""
    total = sum((Decimal(p["value"]) for p in parts), Decimal(0))
    if total <= 0:
        return []
    gap = 0.7 if len([p for p in parts if p["value"] > 0]) > 1 else 0.0
    out, start = [], 0.0
    for p in parts:
        share = float(Decimal(p["value"]) / total * 100)
        if share > 0:
            out.append(dict(p, r=_pct(radius), dash=f"{_pct(max(share - gap, 0.4))} 100", offset=_pct(-start)))
        start += share
    return out


def days_of(day: date) -> int:
    return monthrange(day.year, day.month)[1]


def flow(parts, least: float = 13.5, gap: float = 2.0) -> list[dict]:
    """Money in on the left, what became of it on the right: a ribbon to each part. A small part keeps ``least`` percent of
    the height on the right so its name fits; its ribbon starts at its true size."""
    parts = [p for p in parts if p["value"] > 0]
    total = float(sum((Decimal(p["value"]) for p in parts), Decimal(0)))
    if not total:
        return []
    shares = [float(p["value"]) / total * 100 for p in parts]
    room = 100 - gap * (len(parts) - 1)
    small = [s * room / 100 < least for s in shares]
    rest = sum(s for s, tiny in zip(shares, small) if not tiny) or 1.0
    free = max(room - least * sum(small), 0.0)
    out, a, b = [], 0.0, 0.0
    for p, s, tiny in zip(parts, shares, small):
        h = least if tiny else s / rest * free
        d = (f"M2 {_pct(a)}C24 {_pct(a)} 24 {_pct(b)} 46 {_pct(b)}V{_pct(b + h)}C24 {_pct(b + h)} 24 {_pct(a + s)} 2 {_pct(a + s)}Z")
        out.append(dict(p, d=d, y=_pct(b), h=_pct(h), mid=_pct(b + h / 2), share=s))
        a += s
        b += h + gap
    return out

"""How a figure adds up (NF-12AB2): one shape for every headline figure's working.

The service that owns a figure returns its working as rows (name, signed amount, the row's own home), so the
"How it adds up" panel on the PC and the sheet on the phone draw the same rows, and no screen adds anything up.
For a money figure the rows sum to it; a ratio (savings rate, months covered) names its numerator and denominator.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .money import ZERO, quantize, round_to_total


@dataclass(frozen=True)
class WorkingRow:
    name: str
    amount: Decimal           # signed: what it adds to the figure (a deduction is negative)
    href: str = ""            # the row's own home, when it has one


@dataclass(frozen=True)
class Working:
    figure: str               # the registry key of the figure it explains
    total: Decimal | None     # the figure itself (a ratio's value for a ratio)
    rows: tuple[WorkingRow, ...]
    home: str = ""            # "Open <its home page>": the one link (A09.2)
    ratio_of: tuple[Decimal, Decimal] | None = None  # numerator and denominator, for a ratio

    @property
    def sum(self) -> Decimal:
        return sum((row.amount for row in self.rows), ZERO)

    @property
    def shown(self) -> tuple[WorkingRow, ...]:
        """The rows in whole units that still add up to the figure as shown (largest remainder), for a money figure;
        a ratio's rows are shown as they are."""
        if self.ratio_of is not None or self.total is None or not self.rows:
            return tuple(WorkingRow(r.name, quantize(r.amount, 0), r.href) for r in self.rows)
        whole = round_to_total([r.amount for r in self.rows], quantize(self.total, 0))
        return tuple(WorkingRow(r.name, value, r.href) for r, value in zip(self.rows, whole))

    @property
    def adds_up(self) -> bool:
        if self.ratio_of is not None:
            top, bottom = self.ratio_of
            return self.sum == top and (self.total is None or not bottom or abs(self.total - top / bottom * (100 if self.figure.endswith("rate") else 1)) < Decimal("0.05"))
        return self.total is not None and self.sum == self.total


@dataclass(frozen=True)
class OneSum:
    """Two workings read as one: what they start from, the steps to the middle figure, it, the steps to the answer."""
    start: WorkingRow
    before: tuple[WorkingRow, ...]
    middle: WorkingRow
    after: tuple[WorkingRow, ...]
    home: str = ""


def one_sum(first: Working | None, then: Working) -> OneSum | None:
    """``then`` starts from the figure ``first`` ends on, so its steps follow on, and the whole units add up all the way
    down. None when the two do not meet: they are shown apart."""
    if first is None or first.total is None or not first.rows or not then.rows or then.rows[0].amount != first.total:
        return None
    shown = Working(then.figure, then.total, first.rows + then.rows[1:]).shown
    before, after = shown[1:len(first.rows)], shown[len(first.rows):]
    middle = sum((row.amount for row in before), shown[0].amount)
    return OneSum(shown[0], before, WorkingRow(first.figure, middle), after, then.home)

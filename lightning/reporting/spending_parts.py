"""Spending in two parts: bills (rent, loan payments, whatever a plan pays) and everyday money, which is the rest.

Rent is the biggest thing most people pay, and it hardly moves, so it hid what they can change (owner, 2026-12-28).
A ``SpendingPart`` answers the spending questions the charts ask of ``ReportingService``, over its own lines only.
The two parts are the same lines split once, so they always add up to Spent."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from lightning.core.money import ZERO

from .service import Group, ReportingService

# Bills even when no plan pays them: rent, and what is owed on a loan.
ALWAYS_BILLS = ("EXP.PERSONAL.HOUSING", "EXP.SYSTEM.LOANS")


class SpendingPart:
    """The spending lines ``keep`` picks, under the names the charts call on the whole of it."""

    def __init__(self, reporting: ReportingService, keep: Callable[[dict], bool]):
        self._reporting, self._keep = reporting, keep
        self.base_currency, self.categories = reporting.base_currency, reporting.categories

    def first_activity_date(self) -> str | None:
        return self._reporting.first_activity_date()

    def monthly_flow_between(self, date_from, date_to) -> list[dict]:
        """Money in and out has no parts: the whole flow."""
        return self._reporting.monthly_flow_between(date_from, date_to)

    def spending_lines(self, date_from: date | str, date_to: date | str) -> list[dict]:
        return [line for line in self._reporting.spending_lines(date_from, date_to) if self._keep(line)]

    def total(self, date_from: date | str, date_to: date | str) -> Decimal:
        return sum((line["value"] for line in self.spending_lines(date_from, date_to)), ZERO)

    def spending_by_counterparty(self, date_from: date | str, date_to: date | str) -> list[tuple[str, Decimal]]:
        return self._reporting.by_counterparty(self.spending_lines(date_from, date_to))

    def spending_by_category(self, date_from: date | str, date_to: date | str, depth: int = 2) -> list[Group]:
        return self._rolled_up(self.spending_lines(date_from, date_to), depth)

    def spending_by_category_by_month(self, date_from: date | str, date_to: date | str, depth: int = 2) -> dict[str, list[Group]]:
        months: dict[str, list[dict]] = {}
        for line in self.spending_lines(date_from, date_to):
            months.setdefault(line["date"][:7], []).append(line)
        return {key: self._rolled_up(lines, depth) for key, lines in months.items()}

    def flows_by_date(self, date_from: date | str, date_to: date | str, by: str = "day", code_prefix: str = "") -> dict[str, dict]:
        """What was spent per day or month; no money comes in here, so net is what went out."""
        out: dict[str, dict] = {}
        categories = self.categories.by_id()
        for line in self.spending_lines(date_from, date_to):
            item = out.setdefault(line["date"] if by == "day" else line["date"][:7],
                                  {"inflows": ZERO, "outflows": ZERO, "spending": ZERO, "spent": ZERO, "net": ZERO})
            item["outflows"] += line["value"]
            item["spent"] += line["value"]
            item["net"] -= line["value"]
            if not code_prefix or categories[line["category_id"]].code.startswith(code_prefix):
                item["spending"] += line["value"]
        return out

    def _rolled_up(self, lines: list[dict], depth: int) -> list[Group]:
        categories, groups = self.categories, {}
        by_id = categories.by_id()
        for line in lines:
            code = ".".join(by_id[line["category_id"]].code.split(".")[: depth + 1])
            if code not in groups:
                groups[code] = Group(code, categories.display_name(categories.get_by_code(code).id), ZERO)
            groups[code].value += line["value"]
        return sorted((g for g in groups.values() if g.value != ZERO), key=lambda g: g.value, reverse=True)


def split(reporting: ReportingService, bill_payments: tuple[frozenset, frozenset]) -> dict[str, SpendingPart]:
    """``everyday`` and ``bills``. ``bill_payments`` is the plan's word (``ScheduleView.bill_payments``): the payments
    marked as paying a bill, and each bill's (payee, category), as the everyday budget reads them."""
    linked, payees = bill_payments
    always = {category.id for category in reporting.categories.by_id().values() if category.code.startswith(ALWAYS_BILLS)}

    def is_bill(line: dict) -> bool:
        return (line["transaction_id"] in linked or (line.get("counterparty_id"), line["category_id"]) in payees
                or line["category_id"] in always)

    return {"everyday": SpendingPart(reporting, lambda line: not is_bill(line)), "bills": SpendingPart(reporting, is_bill)}

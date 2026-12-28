"""One total for a month's bills (owner, 2026-12-28): bills and subscriptions, loan payments and gam'eya instalments due in
the month, paid already or not. Budget, Change budget and Recurring all read it here."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lightning.core.dates import fmt_date, parse_month
from lightning.deposits.gameya import installment_date
from lightning.planning.domain import PaymentStatus, PlanKind

ZERO = Decimal(0)


@dataclass(frozen=True)
class MonthBills:
    bills: Decimal     # bills and subscriptions, less what a reserve pays
    loans: Decimal
    gameya: Decimal
    paid: Decimal      # the part of all three paid already

    @property
    def total(self) -> Decimal:
        return self.bills + self.loans + self.gameya


def month_bills(c, month: str, day: date, *, budget_only: bool = True) -> MonthBills:
    """``budget_only`` leaves out the bills of categories set outside the budget, as the budget's pages do (owner,
    2026-12-23); Recurring lists every bill, so it counts them all."""
    first, last = parse_month(month)
    outside = c.budgets.one_off_ids() if budget_only else ()
    schedule = c.planning.budget_fill_schedule(month)
    bills = sum((row["amount"] for cid, row in schedule.items() if cid not in outside), ZERO)
    paid = sum((row["paid"] for cid, row in schedule.items() if cid not in outside), ZERO)
    loans = sum((amount for cid, amount in c.planning.loan_payments_by_category(month).items() if cid not in outside), ZERO)
    for item in c.planning.items((PlanKind.BILL, PlanKind.SUBSCRIPTION, PlanKind.LOAN)):
        named = item.category_id is not None
        if (named and item.kind != PlanKind.LOAN) or item.category_id in outside:
            continue
        for p in c.planning.payments(item, last):
            if p.due_date < fmt_date(first) or p.status == PaymentStatus.SKIPPED:
                continue
            if not named:   # a bill nobody sorted is in no category's schedule, and still a bill
                bills += c.planning.payment_value(p, min(day, last))
            paid += p.paid_base
    circles = [(account, terms) for account, terms in c.gameya.circles() if account.currency == c.reporting.base_currency]
    for account, terms in circles:
        paid += sum((terms.installment for index in range(1, c.gameya.progress(account.id).paid + 1)
                     if first <= installment_date(terms, index) <= last), ZERO)
    return MonthBills(bills, loans, c.gameya.installments_between(first, last, c.reporting.base_currency), paid)

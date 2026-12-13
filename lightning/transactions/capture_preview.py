"""Read-only hints for a draft. The submitted transaction still goes through the regular entry service."""
from decimal import Decimal, ROUND_HALF_UP

from lightning.core.dates import parse_date
from lightning.core.money import fmt, to_decimal
from lightning.core.refs import DocType
from lightning.transactions.domain import TxnFilter


def preview(c, fields) -> dict:
    amount = to_decimal(fields.get("amount", ""))
    if amount <= 0:
        return {}
    if fields.get("people"):
        people = int(fields["people"])
        if not 2 <= people <= 99:
            return {}
        share = (amount / people).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return {"share": str(share)} if share else {}

    account = c.accounts.get(int(fields["account"]))
    day = parse_date(fields["date"]).isoformat()
    payee = fields.get("payee", "").strip().casefold()
    result = {}
    if payee:
        query = TxnFilter(account_id=account.id, date_from=day, date_to=day, types=[DocType.OUT])
        while True:
            rows, total = c.transactions.find(query)
            result["duplicate"] = any(r.counterparty.strip().casefold() == payee and abs(r.amount) == amount
                                      for r in rows)
            query.offset += len(rows)
            if result["duplicate"] or not rows or query.offset >= total:
                break
    if account.currency == c.base_currency and fields.get("category"):
        plan = c.budgets.plan_left(int(fields["category"]), day[:7], schedule=c.schedules.view())
        if plan and plan["left"] is not None:
            after = plan["left"] - amount
            result.update(name=plan["name"], after=fmt(abs(after)), over=after < 0)
    return result

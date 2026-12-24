"""Can I afford it? (owner, 2026-12-24): type the amount, read yes or no and what is left. Today and any account are assumed;
both can be changed. The answer is Cash planning's own (planning/afford.py); this only words it and lists its sum."""
from __future__ import annotations

from lightning.core.dates import fmt_date, today
from lightning.core.figures import FIGURES

WORDS = {"yes": ("Yes", "good"), "after_income": ("Not yet", "near"), "plan": ("Not quite", "near"), "no": ("No", "bad")}


def _said(afford, forecast, short) -> dict:
    """The word, its line (an amount, and a day or an account's name) and the sum behind it, each row (label, amount, tone)."""
    word, tone = WORDS[afford.verdict]
    buy = ("This purchase", -afford.amount, "")
    safe = (FIGURES["safe_to_spend"].label, forecast.safe_to_spend, "")
    name = on = ""
    if afford.low_on:
        say = "{amt} left at your lowest, on {sa}" if afford.verdict == "yes" else "{amt} short on {sa}"
        amt, on, rows = abs(afford.left), afford.low_on, [buy, (FIGURES["lowest_point_ahead"].label, afford.left, tone)]
    elif afford.verdict == "yes":
        say, amt, rows = "you keep {amt} safe to spend", afford.left, [safe, buy, ("You keep", afford.left, tone)]
    elif afford.verdict == "after_income":
        say, amt, on = "it fits after {amt} arrives on {sa}", afford.arriving, afford.arrives_on
        rows = [safe, buy, ("Short until then", -afford.left, "bad")]
    elif afford.verdict == "plan":
        say, amt, rows = "it takes {amt} from your plan", afford.takes, [safe, buy, ("From your plan", afford.takes, "bad")]
    else:
        say, amt = "you are {amt} short", afford.short
        rows = [(FIGURES["free_cash"].label, forecast.free_cash, ""), buy, ("Short by", afford.short, "bad")]
    if short is not None and afford.verdict != "no":   # the money is there, but not in the account it would be paid from
        word, tone = WORDS["plan"]
        say, amt, name, on = "{name} is {amt} short on {sa}", short.first_shortfall, short.account, short.short_on
        rows = [*rows, (short.account, -short.first_shortfall, "bad")]
    return {"word": word, "tone": tone, "say": say, "amt": amt, "name": name, "on": on, "rows": rows}


def build(request, c) -> dict:
    from lightning.ui.answers import afford_account_answer, afford_answer, paying_accounts
    asked, day = request.query_params, today()
    raw = str(asked.get("afford", "")).strip()
    answer = error = plan_url = None
    if raw:
        forecast = c.forecaster.forecast()
        afford, error, plan_url, on = afford_answer(c, request, raw, forecast, day)
        if afford is not None:
            account = afford_account_answer(c, request, afford, day, on)
            checked = account["answer"] if account else None
            answer = _said(afford, forecast, checked if checked and checked.enough is False else None)
    return dict(amount=raw, answer=answer, afford_error=error or "", plan_url=plan_url or "", base=c.base_currency, as_of=fmt_date(day),
                on=str(asked.get("afford_date", "")), account_id=str(asked.get("afford_account", "")),
                accounts=[a for a in paying_accounts(c) if a.currency == c.base_currency])

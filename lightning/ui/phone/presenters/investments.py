"""The phone's Investments page (templates/phone/investments/index.html): the period's verdict in one line, and what
phone/screens/invest.py works out from the page's own figures (3AY11; V2, 2026-12-23)."""
from __future__ import annotations

from urllib.parse import urlencode

from lightning.core.dates import today
from lightning.core.money import ZERO, fmt, signed_pct
from lightning.investments import owned
from lightning.investments.report import invested_scope, investment_period
from lightning.ui.date_text import month_name
from lightning.ui.i18n import translate
from lightning.ui.phone.screens import invest


def _signed_percent(value) -> str | None:
    """+1.9% or −0.4%, one decimal, a real minus sign; a value that rounds to zero reads 0.0% (as the signed_pct filter)."""
    if value is None:
        return None
    return signed_pct(value) + "%"


def _when_phrase(period, current: bool, locale: str) -> str:
    """How the period reads inside the hero sentence: this month, in 2026-09, this year, since your first record."""
    if period.key == "month":
        return translate("this month", locale) if current else translate("in {month}", locale, month=month_name(period.start_text[:7], locale))
    return translate({"ytd": "this year", "all": "since your first record"}.get(period.key, "in these dates"), locale)


def _phone_verdict(result, growth, period, current: bool, locale: str) -> dict | None:
    """The bold verdict of the hero sentence (IV-11M8): "+7,956 this month (+1.9%)." in its meaning's colour, or None
    when nothing moved or a price is missing (the page's own sentence says why instead)."""
    if result is None or result == ZERO:
        return None
    pct = _signed_percent(growth)
    sign = "+" if result > ZERO else "\u2212"
    text = f"{sign}{fmt(abs(result), 0)} {_when_phrase(period, current, locale)}" + (f" ({pct})" if pct else "") + "."
    return {"text": text, "tone": "good" if result > ZERO else "bad"}


def _moved(c, period, context: dict) -> tuple:
    """(result, growth, result in pounds) for what the page calls Worth today. The page's own report also counts a flat, a car
    and a savings circle. Beside one of them its percentage would be of the wrong total, so it is left to What changed; and
    where one with a price moved, the result is read again without it, as What changed does."""
    report = context["investment_report"]
    if report["value"] is None or report["value"] == context["pos"].invested:
        return context["hero_result"], context["growth"], context["explain"]["total"]
    scope = invested_scope(c.accounts, c.assets)
    if not any(h.get("asset_id") in scope.left_out for h in (*report["holdings"], *report["opening"]["holdings"])):
        return context["hero_result"], None, context["explain"]["total"]
    result = investment_period(c.db, c.accounts, c.assets, c.reporting, period.start_text, period.end_text, scope)["result"]
    return None if result is None else owned.in_lens(result, context["lens"]["divisor"]), None, result


def present(request, c, context: dict) -> dict:
    period = context["period"]
    expanded = request.query_params.get("holdings") == "all"
    kind = request.query_params.get("kind", "")   # one kind alone: Stocks opens only stocks (owner, 2026-12-24)
    query = {k: v for k, v in request.query_params.items() if v and k not in ("holdings", "view", "kind")}
    asked = {k: query[k] for k in ("period", "month", "date_from", "date_to") if k in query}   # the same period on What changed
    link = lambda **more: "/investments?" + urlencode({**query, **more})  # noqa: E731
    result, growth, total = _moved(c, period, context)
    verdict = _phone_verdict(result, growth, period, period.end >= today(),
                             "ar" if c.settings.get("locale") == "ar" else "en")
    return {"invest_phone": {**invest.build(c, period, context, expanded, kind), "verdict": verdict, "changed_total": total, "all_link": link(holdings="all"), "changed_link": "/investments/changed" + ("?" + urlencode(asked) if asked else ""),
                             "view_links": {v: link(holdings="all", view=v) for v in ("class", "account")}}}

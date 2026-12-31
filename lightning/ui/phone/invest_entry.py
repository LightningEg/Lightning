"""The buy and sell form (guideline C09.8): one form, one set of figures, on the phone and the PC. ``draw`` is how each
puts the page in its own frame; ``home`` is where it goes when it was opened from nowhere."""
from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlencode

from fastapi import APIRouter, Request

from lightning.ui.web import container, redirect


def add_to(router: APIRouter, draw: Callable, home: str) -> None:
    from lightning.ui.phone.router import inside

    def invest_page(request: Request, values: dict, back: str, status: int = 200, error=None):
        from lightning.ui.phone.screens import add_invest
        return draw(request, "phone/investments/add_entry.html", status, values=values, return_to=back,
                    error=error.message if error else "", error_field=(error.field or "") if error else "",
                    hide_global_error=True, **add_invest.context(container(request), values))

    @router.get("/add/invest")
    async def add_invest_tab(request: Request):
        """What you own, what happened to it, then the amount (owner, 2026-12-24; on the PC 2026-12-31)."""
        from lightning.core.dates import fmt_date, today
        from lightning.ui.phone.screens.add_invest import FIELDS
        asked = {key: request.query_params.get(key, "") for key in FIELDS}
        return invest_page(request, asked | {"date": asked["date"] or fmt_date(today()), "whom": asked["whom"] or asked["for_whom"]}, inside(request.query_params.get("return_to"), home))

    @router.get("/add/invest/find")
    async def add_invest_find(request: Request):
        from fastapi.responses import JSONResponse
        from lightning.ui.phone.screens.add_invest import find
        return JSONResponse(find(container(request), request.query_params.get("q", ""), request.query_params.get("whom", "")), headers={"Cache-Control": "no-store"})

    @router.get("/add/invest/preview")
    async def add_invest_preview(request: Request):
        """Units held and left, or the gain, while the number is typed; an unfinished number says nothing."""
        from fastapi.responses import JSONResponse
        from lightning.core.errors import LightningError
        from lightning.ui.phone.screens.add_invest import FIELDS, preview
        try:
            told = preview(container(request), {key: request.query_params.get(key, "").strip() for key in FIELDS})
        except (LightningError, ValueError, ArithmeticError):
            told = {}
        return JSONResponse(told, headers={"Cache-Control": "no-store"})

    @router.post("/add/invest")
    async def save_add_invest(request: Request):
        from contextlib import nullcontext
        from lightning.core.errors import LightningError
        from lightning.transactions.duplicates import record_answered
        from lightning.ui.phone.screens import add_invest
        from lightning.ui.web import settled_save
        c, form = container(request), await request.form()
        values = {key: str(form.get(key, "")).strip() for key in add_invest.FIELDS}
        back, token = inside(form.get("return_to"), home), str(form.get("submission", ""))
        journal = getattr(c, "journal_submission", None)
        submission = None if getattr(c, "is_journal", False) else token
        try:
            with journal(token) if journal else nullcontext(), settled_save(request, c):
                if values["happened"] in add_invest.NO_ENTRY:  # may be a new price alone, with no transaction to answer or remember
                    if not c.transactions.form_seen(submission, values):
                        add_invest.save(c, values)
                        c.transactions.remember_form(submission, values)
                elif c.transactions.submitted(submission, values) is None:  # a resent form returns its first save (2J)
                    c.transactions.remember_submission(submission, values, record_answered(
                        c, form.get("same_payment"), lambda: add_invest.save(c, values)).id)
        except (LightningError, ValueError, ArithmeticError) as exc:
            return invest_page(request, values | {"submission": token}, back, 400, add_invest.failed(exc))
        if form.get("again") == "1":
            return redirect("/add/invest?" + urlencode({"date": values["date"], "return_to": back} | {key: values[key] for key in ("for_whom", "at") if values[key]}), "Saved. Add the next one.")
        return redirect(back, "Saved.")

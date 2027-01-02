"""The PC's main pages (V2, owner 2026-12-23): Home, Spending, Plan, Money and Investments are the phone's own pages, drawn
in the PC's frame with their sheets side by side (river.css, river-pc.css). One template and one set of figures for both.

What the older PC pages say in more depth keeps an address of its own, one tap away in the side menu, so nothing is lost:
the period report (/overview), the spending tables (/birdview/expenses/detail), the forecast month by month
(/plan/forecast) and the holdings table (/investments/holdings)."""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse

from lightning.ui.web import PERIOD_KEYS, container, redirect, render

def render_v2(request: Request, name: str, **context) -> HTMLResponse:
    """One of the shared V2 pages in the PC's frame."""
    request.state.v2 = True
    return render(request, name, **context)


def _started(request: Request) -> bool:
    c = container(request)
    return c is not None and bool(c.accounts.list())


def pc_router() -> APIRouter:
    router = APIRouter()

    @router.get("/")
    async def home(request: Request):
        from lightning.core.dates import today
        from lightning.ui.phone.router import read_new_sms
        from lightning.ui.phone.screens import home as screen
        from lightning.ui.routes.dashboard import dashboard
        asked = request.query_params
        if not _started(request):   # no account yet: currencies, the first account and the samples
            return await dashboard(request)
        if any(asked.get(key) for key in (*PERIOD_KEYS, "as_of")):   # a period link reads the report; Home is today
            return redirect("/overview?" + urlencode({k: v for k, v in asked.items() if v}))
        c = container(request)
        read_new_sms(request, c)
        session = getattr(request.app.state, "profile_session", None)
        return render_v2(request, "phone/home.html", screen=screen.build(c, today(), getattr(session, "name", "") or ""))

    @router.get("/birdview/expenses")
    async def spending(request: Request):
        from lightning.ui.phone.screens import spending as screen
        return render_v2(request, "phone/birdview/expenses.html", **screen.build(request, container(request)))

    @router.get("/birdview/expenses/month")
    async def spending_month(request: Request):
        from lightning.ui.phone.screens import spending as screen
        return render_v2(request, "phone/birdview/month.html", **screen.month(request, container(request)))

    @router.get("/birdview/expenses/categories")
    async def spending_categories(request: Request):
        from lightning.ui.phone.screens import spending as screen
        return render_v2(request, "phone/birdview/every.html", **screen.every(request, container(request), "category"))

    @router.get("/birdview/expenses/payees")
    async def spending_payees(request: Request):
        from lightning.ui.phone.screens import spending as screen
        return render_v2(request, "phone/birdview/every.html", **screen.every(request, container(request), "payee"))

    @router.get("/plan/afford")
    async def afford(request: Request):
        from lightning.ui.phone.screens import afford as screen
        return render_v2(request, "phone/planning/afford.html", **screen.build(request, container(request)))

    @router.get("/money")
    async def money(request: Request):
        from lightning.core.dates import today
        from lightning.ui.phone.screens import money as screen
        return render_v2(request, "phone/money.html", screen=screen.build(container(request), today()))

    @router.get("/money/count-as-cash")
    async def count_as_cash(request: Request):
        from lightning.ui.phone.screens import cash_choice as screen
        return render_v2(request, "phone/count_as_cash.html", screen=screen.build(container(request), request.query_params))

    @router.get("/plan")
    async def plan(request: Request):
        from lightning.ui.routes.planning import plan_page
        request.state.v2 = True   # web.render gives it the shared page (phone/presenters)
        return await plan_page(request)

    @router.get("/investments")
    async def investments(request: Request):
        from lightning.ui.routes.investments import portfolio
        request.state.v2 = True
        return await portfolio(request)

    @router.get("/investments/changed")
    async def investments_changed(request: Request):
        from lightning.ui.phone.screens import changed as screen
        return render_v2(request, "phone/investments/changed.html", screen=screen.build(container(request), request.query_params))

    @router.get("/investments/for/{owner_id:int}")
    async def investments_for(request: Request, owner_id: int):
        from lightning.ui.phone.screens import held_for as screen
        found = screen.build(container(request), owner_id)
        return redirect("/money-from-others") if found is None else render_v2(request, "phone/investments/person.html", screen=found)

    @router.get("/accounts/{account_id:int}")
    async def account(request: Request, account_id: int):
        """A broker leads with what it holds (owner, 2026-12-31); every other account, and any search, is the register."""
        from lightning.ui.phone.screens import broker as screen
        from lightning.ui.routes.accounts import account_register
        c = container(request)
        if not screen.leads(c, account_id, request.query_params):
            return await account_register(request, account_id)
        return render_v2(request, "phone/accounts/broker.html", screen=screen.build(c, account_id))

    @router.get("/investments/changed/list")
    async def investments_changed_list(request: Request):
        from lightning.ui.phone.screens import changed as screen
        found = screen.listed(container(request), request.query_params)
        return redirect("/investments/changed") if found is None else render_v2(request, "phone/investments/changed_list.html", screen=found)

    # The shared pages link to these; the PC answers with its own page for the same thing.
    def goes(path: str, to: str) -> None:
        async def go(request: Request):
            return redirect(f"{to}{'&' if '?' in to else '?'}" + urlencode(request.query_params.multi_items())
                            if request.query_params else to)
        router.add_api_route(path, go, methods=["GET"], include_in_schema=False)

    for path, to in (("/home", "/"), ("/money/accounts", "/accounts"), ("/money/bills", "/plan/upcoming"),
                     ("/money/report", "/overview"), ("/budget/plan", "/budget"),
                     ("/birdview/expenses/more", "/birdview/expenses/detail"), ("/catch-up", "/plan/catch-up"),
                     ("/todo/cards", "/todo"), ("/add/bills", "/plan/upcoming")):
        goes(path, to)
    return router


def mount_pc(app: FastAPI) -> None:
    """Put the PC's V2 pages before the older pages of the same address, and the V2 menu in the side bar."""
    app.state.pc_pages = True
    existing = list(app.router.routes)
    app.include_router(pc_router())
    added = [route for route in app.router.routes if route not in existing]
    app.router.routes[:] = added + existing  # not money: routes

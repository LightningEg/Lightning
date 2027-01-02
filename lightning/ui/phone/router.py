"""The phone router: owns every URL a migrated slot serves, and answers before the old shared routes do."""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.routing import APIRoute
from starlette.routing import Match

from lightning.core.dates import month_of, today
from lightning.core.errors import LightningError
from lightning.ui.inside import is_inside
from lightning.ui.web import container, redirect, render

PHONE_TEMPLATES = "phone/"

# Pages that are only practical on a PC (3AY4 d): on the phone they open "This is on your PC" instead of PC markup
# squeezed into one column. Empty on purpose (owner, 2026-11-08): Data checks and price files still work on the phone
# today, so a path joins this list only when its phone version exists or the owner decides it is PC-only.
BEST_ON_PC: tuple[str, ...] = ()


# What narrows the register to a period or to what was looked for: with any of these the phone leaves its dates alone.
NARROWS = ("month", "preset", "date_from", "date_to", "saved_view", "q", "tag", "category_id")


def _plain(*allowed: str, when=None, any_query: bool = False) -> type[APIRoute]:
    """A route class that matches a URL only when its query holds nothing but ``allowed`` keys. A slot's bare URL is
    the new screen; the same path with a filter or another page's parameters still reaches the older shared route,
    so no link breaks while the old screens are removed (3AY11). ``when`` (a request test) also lets the older route
    answer: the empty profile's welcome page, where currencies, the first account and the samples are set up."""
    class PlainRoute(APIRoute):
        def matches(self, scope):
            match, child = super().matches(scope)
            if match == Match.FULL:
                keys = {part.split("=", 1)[0] for part in scope.get("query_string", b"").decode().split("&") if part}
                if not any_query and keys - set(allowed):  # not money: query keys
                    return Match.NONE, {}
                if when is not None:
                    try:
                        if not when(Request(scope)):
                            return Match.NONE, {}
                    except Exception:  # no profile open yet: the older route answers (and says so)
                        return Match.NONE, {}
            return match, child
    return PlainRoute


PERIOD_KEYS = ("period", "month", "date_from", "date_to", "as_of")   # what an Overview period link carries


def read_new_sms(request: Request, c) -> None:
    """New bank messages join the review before To do is counted, as the old Overview did on every visit. Never breaks
    the page that asked; a read-only session reads nothing."""
    source = getattr(request.app.state, "sms_source", None)
    if source is None or getattr(request.state, "read_only", False):
        return
    try:
        c.sms_imports.read_source(source)
    except Exception:  # noqa: BLE001 - the phone's inbox is a convenience: the page still opens
        pass


def _is_broker(request: Request) -> bool:
    from lightning.ui.phone.screens import broker as screen
    return screen.leads(container(request), int(request.url.path.rsplit("/", 1)[-1]), request.query_params)


def _just_added(request: Request) -> bool:
    """An investment added a moment ago, on its way to be bought: it has no account yet."""
    asked = request.query_params
    return asked.get("kind") in ("buy", "holding") and asked.get("asset", "").isdigit() and not asked.get("account")


def phone_router() -> APIRouter:
    """Every phone-owned URL. Home answers / for every query: a period link goes to Money's report (3AY10)."""
    router = APIRouter()
    started = APIRouter(route_class=_plain(any_query=True, when=lambda request: bool(container(request).accounts.list())))
    slots = APIRouter(route_class=_plain())              # a bare slot URL: no query at all
    months = APIRouter(route_class=_plain(any_query=True))   # Budget answers every query (3AY9): the older page is gone
    picking = APIRouter(route_class=_plain(any_query=True, when=_picks_account))  # the list, not the sheet
    brokers = APIRouter(route_class=_plain(any_query=True, when=_is_broker))
    added = APIRouter(route_class=_plain(any_query=True, when=_just_added))
    unnarrowed = APIRouter(route_class=_plain(any_query=True, when=lambda request: not any(
        request.query_params.get(key) for key in NARROWS)))  # a register address that names no period or search

    @router.get("/home")
    @started.get("/")
    async def home(request: Request):
        from lightning.core.dates import today
        from lightning.ui.phone.screens import home as screen
        asked = request.query_params
        if request.url.path == "/" and any(asked.get(key) for key in PERIOD_KEYS):   # 3AY10: a period link reads the report
            return redirect("/money/report?" + urlencode({key: asked.get(key) for key in ("period", "date_from", "date_to")
                                                          if asked.get(key)} or {"period": "month"}))
        c = container(request)
        from lightning.ui.phone.start import running
        if running(c):   # IV-11N2: setup was left half way; it resumes where it stopped
            return redirect("/start")
        read_new_sms(request, c)
        session = getattr(request.app.state, "profile_session", None)
        return render_phone(request, "phone/home.html", screen=screen.build(c, today(), getattr(session, "name", "") or ""))

    @router.get("/budget/flexible")
    @months.get("/budget")
    async def budget_flexible(request: Request):
        """Budget, flexible first (3AY9). The older page's addresses land here; its plan list is /budget/plan."""
        from lightning.core.dates import today
        from lightning.ui.phone.screens import budget as screen
        asked = request.query_params
        if asked.get("open_group") or asked.get("make"):
            return redirect("/budget/plan?" + urlencode({"month": asked.get("month", "")} if asked.get("month") else {}))
        if asked.get("view") == "spending":   # V2: Budget's Spending view is the Spending page itself
            return redirect("/birdview/expenses?" + urlencode({"period": "month", **({"month": asked["month"]} if asked.get("month") else {})}))
        from lightning.core.dates import month_of
        from lightning.ui.budget_rows import neighbours
        c = container(request)
        from lightning.workflows import everyday_budget as everyday
        this = month_of(today())
        rule = c.budgets.one.rule(asked.get("month") or this)
        if asked.get("month", this) == this and rule is None and not c.budgets.has_plan(this, schedule=c.schedules.view()):
            from lightning.ui.budget_exclusions import exclusion_context
            return render_phone(request, "phone/budget_everyday.html", screen=everyday.build(
                c, today(), exclusions=exclusion_context(c)["estimate_exclusions"]))
        if asked.get("month") == neighbours(month_of(today()))[1]:  # NF-12AL4: next month, read only
            return render_phone(request, "phone/budget_next.html",
                                preview=c.budgets.preview(asked["month"], schedule=c.schedules.view()))
        from lightning.ui.everyday_budget import suggestions
        from lightning.ui.kpis import PAIR_TIP
        from lightning.ui.answers import afford_on_budget, unspent_goes
        built = screen.build(c, today(), request.query_params.get("month", ""))
        current = built.state == "current"   # NF-12AR2/3: the two answers under the hero, this month only
        unspent = unspent_goes(c.budgets.month_view(built.month, schedule=c.schedules.view())) if current else None
        return render_phone(request, "phone/budget_flexible.html", pair_tip=PAIR_TIP, screen=built, unspent=unspent,
                            everyday={"rule": rule, "moved": everyday.moved(c, today()) if current else None,
                                      "worth": suggestions(request, built.month), "mine": everyday.your_limits(c, built.month, today(), built) if built.everyday_plan else None,
                                      "back_to": everyday.for_this_month(c, this) if current else None},
                            **(afford_on_budget(c, request) if current else {}))

    @router.get("/budget/everyday")
    async def budget_everyday(request: Request):
        """The budget that sets itself (owner, 2026-12-26): choose its amount, and see how it splits."""
        from lightning.ui.everyday_budget import chosen
        return render_phone(request, "phone/budget_everyday.html", screen=chosen(request))

    @router.get("/budget/everyday/category/{category_id:int}")
    async def budget_category_edit(request: Request, category_id: int):
        """One category of a budget that sets itself: with the rest, its own limit, or none."""
        from lightning.ui.everyday_budget import one_category
        shown = one_category(request, category_id)
        return redirect("/budget/everyday") if shown is None else render_phone(request, "phone/budget_everyday_category.html", **shown)

    @router.get("/budget/plan")
    async def budget_plan(request: Request):
        """Your plan (3AY9): one field per everyday category; Make, Edit and Change the plan open it."""
        from lightning.core.dates import month_of, today
        from lightning.ui.phone.screens import budget as screen
        month = request.query_params.get("month") or month_of(today())
        c = container(request)
        if month == month_of(today()) and (c.budgets.one.rule(month) or not c.budgets.has_plan(month, schedule=c.schedules.view())):
            return redirect("/budget/everyday")   # one amount, not a field per category
        try:
            plan = screen.plan_list(container(request), month)
        except Exception:   # a malformed month: this month's plan
            plan = screen.plan_list(container(request), month_of(today()))
        return render_phone(request, "phone/budget_plan.html", plan=plan)

    @router.get("/more")
    @slots.get("/accounts")
    async def to_money():
        """More is gone (3AY11): Money holds what it held. The account list is Money's Accounts page too (3AY10)."""
        return RedirectResponse("/money", status_code=307)

    # The PC's pages in tables (ui/pc.py): the phone answers with its own page for the same thing.
    for path, to in (("/overview", "/money/report"), ("/birdview/expenses/detail", "/birdview/expenses"),
                     ("/plan/forecast", "/plan"), ("/investments/holdings", "/investments")):
        router.add_api_route(path, _to_phone_page(to), methods=["GET"], include_in_schema=False)

    @slots.get("/transactions")
    async def to_activity():
        return RedirectResponse("/activity", status_code=307)

    @unnarrowed.get("/transactions")
    async def register_this_month(request: Request):
        """The phone's every-account register opens on this month (IV-3AL3, C08.3): the stepper shows and Money in and
        out answer for the month. All time stays a choice (preset=all_time); a search, tag or category still looks
        across every year. The register itself no longer knows who asks (3AY11)."""
        from lightning.core.dates import fmt_date, today
        return redirect("/transactions?" + urlencode([*request.query_params.multi_items(), ("month", fmt_date(today())[:7])]))

    @router.get("/money")
    async def money(request: Request):
        """Money (3AY10): net worth, the balances, Coming up and one row for each of the rest. Served beside More until
        the tab bar switches."""
        from lightning.core.dates import today
        from lightning.ui.phone.screens import money as screen
        return render_phone(request, "phone/money.html", screen=screen.build(container(request), today()))

    @router.get("/pc")
    async def on_your_pc(request: Request):
        """This is on your PC: what a PC-only page is for, and the way back. ``?for=`` names the page asked for."""
        return render_phone(request, "phone/on_pc.html", asked=_on_pc_label(request.query_params.get("for") or request.url.path),
                            leave=_safe_back(request.query_params.get("return_to", "")))

    for path in BEST_ON_PC:  # a PC-only page answers its own address with the same page
        router.add_api_route(path, on_your_pc, methods=["GET"], include_in_schema=False)

    @router.get("/money/report")
    async def money_report(request: Request):
        """How did a period go? (the Overview's report, which Home no longer carries)"""
        from lightning.core.dates import today
        from lightning.ui.phone.screens import report as screen
        return render_phone(request, "phone/money_report.html",
                            screen=screen.build(container(request), today(), request.query_params.get("period", "month"),
                                                request.query_params.get("date_from", ""), request.query_params.get("date_to", "")))

    @router.get("/money/reviews")
    async def money_reviews():
        """Reports and reviews was a page of links (IV-11H); Money's Reports card holds them now (IV-11R, r50 P1)."""
        return RedirectResponse("/money", status_code=307)

    @router.get("/money/accounts")
    async def money_accounts(request: Request):
        from lightning.core.dates import today
        from lightning.ui.phone.screens import money as screen
        return render_phone(request, "phone/money_accounts.html", page=screen.accounts_page(container(request), today()))

    @router.get("/money/count-as-cash")
    async def count_as_cash(request: Request):
        """Which accounts and investments count as cash (owner, 2026-12-31)."""
        from lightning.ui.phone.screens import cash_choice as screen
        return render_phone(request, "phone/count_as_cash.html", screen=screen.build(container(request), request.query_params))

    @router.get("/money/bills")
    async def money_bills(request: Request):
        from lightning.core.dates import today
        from lightning.ui.phone.screens import money as screen
        return render_phone(request, "phone/money_bills.html", page=screen.bills_page(container(request), today()))

    @router.get("/activity")
    async def activity(request: Request):
        from lightning.core.dates import today
        from lightning.ui.phone.screens import activity as screen
        if request.query_params.get("tab") == "review":   # To review was one more list of To do's rows (IV-11AR)
            return redirect("/todo", request.query_params.get("msg", ""))
        return render_phone(request, "phone/activity_home.html", screen=screen.build(
            container(request), today(), request.query_params.get("month", "")))

    @router.get("/transactions/sorted")
    async def transactions_sorted(request: Request):
        """The end of To sort: nothing left to sort (a PC request is redirected by the shared route)."""
        from lightning.ui.row_sheet import return_to
        return render_phone(request, "phone/transactions/sorted.html",
                            return_to=return_to(request.query_params.get("return_to")))

    @router.get("/transactions/{txn_id:int}/sheet")
    async def row_sheet(request: Request, txn_id: int):
        """A row's own sheet, to look at first (guideline C09.7, owner 2026-11-02): Edit opens the form."""
        from lightning.ui import row_sheet as sheet
        c = container(request)
        txn = c.transactions.get(txn_id)
        if not sheet.sheetable(c, txn):
            return redirect(f"/transactions/{txn_id}")   # the app's own redirect: a local path only
        return render_phone(request, "phone/transactions/sheet.html", **sheet.sheet_context(request, c, txn))

    @router.get("/sms/item/{key}")
    async def sms_item(request: Request, key: str):
        """One bank message's own sheet (owner, 2026-12-22): what it was, and the one thing Lightning needs to file it."""
        from lightning.ui import sms_queue
        c = container(request)
        found = sms_queue.items(c)
        item = sms_queue.find(found, key)
        if item is None:
            return redirect("/sms", "This message is no longer waiting.")
        return render_phone(request, "phone/sms_item.html",
                            **sms_queue.sheet(c, found, item, new=bool(request.query_params.get("new"))))

    @router.post("/sms/item/{key}")
    async def save_sms_item(request: Request, key: str):
        """File one message from its sheet, then open the next one still to check."""
        from lightning.ui import sms_queue
        from lightning.ui.web import settled_save
        c = container(request)
        form = await request.form()
        done = sms_queue.answer(c, key, form, lambda: settled_save(request, c))
        if not done.error:
            return redirect(done.href, done.msg)
        found = sms_queue.items(c)
        item = sms_queue.find(found, done.item["key"])
        if item is None:
            return redirect("/sms", done.error)
        return render_phone(request, "phone/sms_item.html", 400, error=done.error, hide_global_error=True,
                            **sms_queue.sheet(c, found, item, new=bool(form.get("new")), form=form))

    @router.get("/sms/checked")
    async def sms_checked(request: Request):
        return render_phone(request, "phone/sms_checked.html")

    @router.get("/birdview/expenses")
    async def spending(request: Request):
        from lightning.ui.phone.screens import spending as screen
        return render_phone(request, "phone/birdview/expenses.html", **screen.build(request, container(request), boxed=True))

    @router.get("/spending/one-offs")
    async def spending_one_offs(request: Request):
        """A month's one-offs, to put a wrong guess right with one tap (owner, 2026-12-29)."""
        from lightning.ui.phone.screens import spending as screen
        try:
            seen = screen.one_offs(container(request), str(request.query_params.get("month") or month_of(today())))
        except LightningError as exc:
            return redirect("/birdview/expenses", exc.message)
        return render_phone(request, "phone/birdview/one_offs.html", **seen)

    @router.get("/birdview/expenses/month")
    async def spending_month(request: Request):
        """The month (V2): what came in, what was kept and where the rest went."""
        from lightning.ui.phone.screens import spending as screen
        return render_phone(request, "phone/birdview/month.html", **screen.month(request, container(request), boxed=True))

    @router.get("/birdview/expenses/categories")
    async def spending_categories(request: Request):
        """Every category of the period."""
        from lightning.ui.phone.screens import spending as screen
        return render_phone(request, "phone/birdview/every.html", **screen.every(request, container(request), "category"))

    @router.get("/birdview/expenses/payees")
    async def spending_payees(request: Request):
        """Everyone paid in the period."""
        from lightning.ui.phone.screens import spending as screen
        return render_phone(request, "phone/birdview/every.html", **screen.every(request, container(request), "payee"))

    @router.get("/plan/afford")
    async def afford(request: Request):
        """Can I afford it?: the amount, then yes or no."""
        from lightning.ui.phone.screens import afford as screen
        return render_phone(request, "phone/planning/afford.html", **screen.build(request, container(request)))

    @router.get("/birdview/expenses/more")
    async def spending_more(request: Request):
        from lightning.ui.phone.screens import spending as screen
        return render_phone(request, "phone/birdview/more.html", **screen.more(request, container(request)))

    @router.get("/catch-up")
    async def catch_up(request: Request):
        """Catch up (3AY6, C13): the long-overdue bills as one question, then bank messages and a statement."""
        from lightning.core.dates import today
        from lightning.ui.phone.screens import catch_up as screen
        c = container(request)
        read_new_sms(request, c)
        return render_phone(request, "phone/catch_up.html", screen=screen.build(
            c, today(), has_sms=getattr(request.app.state, "sms_source", None) is not None))

    @router.get("/plan/catch-up")
    async def plan_catch_up(request: Request):
        """The PC's Catch up on late bills (IV-12AA5) is the phone's own Catch up, never PC markup."""
        return redirect("/catch-up")

    @router.get("/todo")
    async def todo_list(request: Request):
        """The shared list (routes/todo.py) in the phone's page."""
        from lightning.core.dates import today
        from lightning.workflows import todo
        return render_phone(request, "phone/todo.html", screen=todo.build(container(request), today()))

    @router.get("/todo/cards")
    async def one_by_one(request: Request):
        """To do one row at a time (IV-11AR): ``i`` is the row, ``s`` the payment inside a row that holds several."""
        from lightning.core.dates import today
        from lightning.ui.phone.screens import one_by_one as screen
        asked = request.query_params
        index, inside = (int(asked[key]) if asked.get(key, "").isdigit() else 0 for key in ("i", "s"))
        built = screen.build(container(request), today(), index, inside)
        if built is None:
            return redirect("/todo", asked.get("msg", ""))
        return render_phone(request, "phone/one_by_one.html", screen=built)

    @picking.get("/accounts/add-transaction")
    async def pick_account(request: Request):
        """The Add button's account list (3AY18): asked for with ?pick=1, or when no account is set up yet. Otherwise
        the shared route opens the entry sheet on the usual account (C05.2)."""
        from lightning.ui.entry import entry_accounts
        return render_phone(request, "phone/accounts/pick.html", accounts=entry_accounts(container(request)))

    @router.post("/add/preview")
    async def add_preview(request: Request):
        """A private, read-only calculation. Keep draft fields out of URLs and caches."""
        from fastapi.responses import JSONResponse
        from lightning.core.errors import LightningError
        from lightning.transactions.capture_preview import preview
        from lightning.ui.i18n import translate
        fields = await request.form()
        try:
            hints = preview(container(request), fields)
            if "name" in hints:
                hints["name"] = translate(hints["name"], container(request).settings.get("locale"))
        except (LightningError, ValueError, TypeError, KeyError, OverflowError):
            hints = {}
        return JSONResponse(hints, headers={"Cache-Control": "no-store"})

    @router.get("/add/bills")
    async def add_bills(request: Request):
        """Pay a bill, from the Add sheet (3AY7): what is due, earliest first; a row opens that bill's pay sheet."""
        from lightning.core.dates import today
        from lightning.planning import bill_state
        c = container(request)
        back = inside(request.query_params.get("return_to"))
        rows = bill_state.open_bills(c.planning, today(), bill_state.SOON_DAYS)
        return render_phone(request, "phone/add_bills.html", rows=rows, back=back)

    @router.post("/add/category")
    async def add_category(request: Request):
        """A category typed in Add's search that is not there yet: made under Personal, chosen at once."""
        from fastapi.responses import JSONResponse
        from lightning.core.errors import LightningError
        from lightning.ui.web import settled_save
        c, form = container(request), await request.form()
        try:
            with settled_save(request, c):
                category = c.categories.create(c.categories.get_by_code("EXP.PERSONAL").id, str(form.get("name", "")))
                if form.get("kind") == "in":
                    c.categories.set_direction(category.id, "IN")
                category = c.categories.get(category.id)
        except LightningError as exc:
            return JSONResponse({"error": exc.message}, status_code=400)
        return JSONResponse({"id": category.id, "name": category.name, "movement": category.movement.value})

    def invest_page(request: Request, values: dict, back: str, status: int = 200, error=None):
        from lightning.ui.phone.screens import add_invest
        return render_phone(request, "phone/investments/add_entry.html", status, values=values, return_to=back,
                            error=error.message if error else "", error_field=(error.field or "") if error else "",
                            hide_global_error=True, **add_invest.context(container(request), values))

    @router.get("/add/invest")
    async def add_invest_tab(request: Request):
        """Add's fourth tab (owner, 2026-12-24): what you own, what happened to it, then the amount."""
        from lightning.core.dates import fmt_date, today
        from lightning.ui.phone.screens.add_invest import FIELDS
        asked = {key: request.query_params.get(key, "") for key in FIELDS}
        return invest_page(request, asked | {"date": asked["date"] or fmt_date(today()), "whom": asked["whom"] or asked["for_whom"]}, inside(request.query_params.get("return_to")))

    @added.get("/investments/new")
    async def buy_what_was_added(request: Request):
        """On in the phone's own form (Mohamed, 2026-12-31), with the new investment picked."""
        asked = request.query_params
        return redirect("/add/invest?" + urlencode({"holding": f"asset:{asked['asset']}@new", "happened": "buy" if asked["kind"] == "buy" else "own",
                                                    "return_to": "/investments"}))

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
        back, token = inside(form.get("return_to")), str(form.get("submission", ""))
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

    @router.get("/investments/changed")
    async def investments_changed(request: Request):
        """What changed in the period (owner, 2026-12-26: "its own page with charts"): why, which ones, start to end."""
        from lightning.ui.phone.screens import changed as screen
        return render_phone(request, "phone/investments/changed.html", screen=screen.build(container(request), request.query_params))

    @router.get("/investments/for/{owner_id:int}")
    async def investments_for(request: Request, owner_id: int):
        """What one person holds in your accounts (owner, 2026-12-30)."""
        from lightning.ui.phone.screens import held_for as screen
        found = screen.build(container(request), owner_id)
        return redirect("/money-from-others") if found is None else render_phone(request, "phone/investments/person.html", screen=found)

    @brokers.get("/accounts/{account_id:int}")
    async def broker(request: Request, account_id: int):
        """A broker leads with what it holds (owner, 2026-12-31); every other account, and any search, is the register."""
        from lightning.ui.phone.screens import broker as screen
        return render_phone(request, "phone/accounts/broker.html", screen=screen.build(container(request), account_id))

    @router.get("/investments/changed/list")
    async def investments_changed_list(request: Request):
        """Every investment behind one bar of What changed, or behind its Other."""
        from lightning.ui.phone.screens import changed as screen
        found = screen.listed(container(request), request.query_params)
        return (redirect("/investments/changed") if found is None
                else render_phone(request, "phone/investments/changed_list.html", screen=found))

    @router.get("/investments/targets")
    async def targets(request: Request):
        """Target allocation (owner, 2026-12-25): each risk level against its target, and what to move with or without
        selling. ``amount`` is the new money to place."""
        from lightning.ui.phone.screens import targets as screen
        return render_phone(request, "phone/investments/targets.html",
                            screen=screen.build(container(request), request.query_params.get("amount", "")))

    @router.post("/investments/targets/view")
    async def targets_view(request: Request):
        """Sell or no selling, and how new money is split: both are remembered."""
        from lightning.ui.phone.screens import targets as screen
        from lightning.ui.web import settled_save
        c, form = container(request), await request.form()
        with settled_save(request, c):
            screen.remember(c, str(form.get("sell", "")), str(form.get("mode", "")))
        amount = str(form.get("amount", "")).strip()
        return redirect("/investments/targets" + ("?" + urlencode({"amount": amount}) if amount else ""))

    @router.get("/investments/targets/level")
    async def targets_level(request: Request):
        """Everything held in one risk level: what its sheet's Other opens."""
        from lightning.ui.phone.screens import targets as screen
        level = screen.level(container(request), request.query_params.get("name", ""))
        return (redirect("/investments/targets") if level is None
                else render_phone(request, "phone/investments/targets_level.html", level=level))

    @router.get("/investments/targets/edit")
    async def targets_edit(request: Request):
        from lightning.ui.phone.screens import targets as screen
        return render_phone(request, "phone/investments/targets_edit.html", editor=screen.editor(container(request)))

    @router.post("/investments/targets/all")
    async def save_targets(request: Request):
        """The three targets together, so they always total 100%; or all of them removed."""
        from lightning.core.errors import LightningError
        from lightning.ui.phone.screens import targets as screen
        from lightning.ui.web import settled_save
        c, form = container(request), await request.form()
        try:
            with settled_save(request, c):
                screen.save(c, form)
        except LightningError as exc:
            return redirect("/investments/targets/edit", exc.message)
        return redirect("/investments/targets", "Targets removed." if form.get("clear") else "Targets saved.")

    from lightning.ui.phone.start import start_router
    router.include_router(start_router())   # setup's steps 3 to 6 (IV-11N2)
    router.include_router(started)
    router.include_router(slots)
    router.include_router(months)
    router.include_router(unnarrowed)
    router.include_router(brokers)
    router.include_router(added)
    router.include_router(picking)
    return router


def inside(url, otherwise: str = "/home") -> str:
    """``url`` when it is a path of this app, else ``otherwise``."""
    url = str(url or "")
    return url if is_inside(url) else otherwise


def _picks_account(request: Request) -> bool:
    from lightning.ui.entry import entry_accounts
    return bool(request.query_params.get("pick")) or not entry_accounts(container(request))


def _to_phone_page(to: str):
    async def go(request: Request):  # `to` is no parameter of this one: a report's own ?to=2026-12-31 is not where to go
        return RedirectResponse(f"{to}?{request.url.query}" if request.url.query else to, status_code=307)
    return go


def _safe_back(value: str) -> str:
    return value if is_inside(value) else "/money"


def _on_pc_label(path: str) -> tuple[str, str, str] | None:
    """The plain name of a PC-only page for its message; unknown addresses say nothing specific."""
    from lightning.ui.sections import locate

    path = path.partition("?")[0].partition("#")[0]
    section, tab = locate(path)
    if section is None or tab is None:
        return None
    return section.label, tab.label, tab.gear_label if path == tab.gear else ""


def render_phone(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    """Render a phone screen. The template must live under ``templates/phone/``: a phone route never draws a PC
    template, however a PC page of the same name looks (the "no PC fallback" rule of 3AY4)."""
    if not name.startswith(PHONE_TEMPLATES) or ".." in name:
        raise ValueError(f"A phone screen renders only templates/phone/, not {name!r}")
    request.state.phone = True
    return render(request, name, status_code, **context)


def mount_phone(app: FastAPI, router: APIRouter | None = None) -> None:
    """Add the phone's routes at the front of the app's routing table, so a phone-owned URL wins over an older
    shared route of the same path. Called only by ``profile_app(..., phone=True)``."""
    app.state.phone_screens = True   # web.py's remembered period must not redirect Home or Budget away from them
    existing = list(app.router.routes)
    app.include_router(router if router is not None else phone_router())
    added = [route for route in app.router.routes if route not in existing]
    app.router.routes[:] = added + existing  # not money: routes

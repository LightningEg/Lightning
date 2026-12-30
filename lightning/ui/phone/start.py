"""Setup on the phone, steps 5 to 8 (IV-11N2, IV-11AU): after the profile and its recovery key, one screen each for the first
account, the salary, the cash wallet and this phone's helpers (bank SMS, fingerprint). Then Home's first day.

Owner decisions, 2026-11-20: the first account comes before the salary and can be skipped; a cash wallet is made by
default and its weekly count is explained; SMS and fingerprint are offered, never required. Each step writes through
the same services as the screens that do the job later (accounts, salary setup), so nothing here is a second way to
make an account. ``phone_start`` is "open" while the steps run (a closed app comes back to them) and "done" after.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Request

from lightning.accounts.institutions import KIND_TO_ACCOUNT_TYPE
from lightning.core.errors import LightningError, ValidationError
from lightning.planning.domain import PlanKind
from lightning.ui.i18n import translate
from lightning.ui.web import container, redirect, settled_save

STEPS = ("account", "salary", "cash", "phone")   # setup steps 4 to 7 (1 to 3 are the profile)
TOTAL = 7
OPEN, DONE = "open", "done"
KEY = "phone_start"
PENDING_SALARY = "phone_start_salary"   # a salary paid in cash waits here until the cash step makes the wallet
FIRST_DAY = "first_day_bills"           # "open" after setup: Home's first day asks for bills; "none": no regular bills
ACCOUNT_KINDS = (("BANK", "Bank account"), ("CASH", "Mobile wallet"))
# One tap. InstaPay is not a place money lands: it moves money between bank accounts and holds none (owner, 2026-12-28).
QUICK = {"CIB": "BANK", "NBE": "BANK", "Banque Misr": "BANK", "QNB": "BANK", "Vodafone Cash": "CASH"}
NEXT = ("Banque du Caire", "Bank of Alexandria", "ADIB Egypt", "Orange Cash")   # Other's list before you type
RIVER = ("key", *STEPS, "ready")        # the stops of the river these steps stand at (templates/onboarding/nile.html)


def running(c) -> bool:
    return c.settings.get(KEY) == OPEN


def _step_of(c) -> str:
    """The first step not yet passed: what /start resumes."""
    passed = json.loads(c.settings.get("phone_start_passed") or "[]")
    return next((s for s in STEPS if s not in passed), "phone")


def _pass(c, step: str) -> None:
    passed = json.loads(c.settings.get("phone_start_passed") or "[]")
    if step not in passed:
        c.settings.set("phone_start_passed", json.dumps(passed + [step]))  # not money: steps


def _next(step: str) -> str:
    i = STEPS.index(step)
    return f"/start/{STEPS[i + 1]}" if i + 1 < len(STEPS) else "/"  # not money: steps


def brought_file(c) -> str:
    """Records came in from a file instead of the steps that ask for them (owner, 2026-12-30): only this phone's
    helpers are left to offer. The address to go on to, or "" when setup is not running."""
    if not running(c):
        return ""
    for step in STEPS[:-1]:  # not money: steps
        _pass(c, step)
    return f"/start/{STEPS[-1]}"  # not money: steps


def _cash_wallet(c):
    return next((a for a in c.accounts.list(active_only=True) if a.cash_at_hand and a.currency == c.base_currency), None)


def _known_kind(c, name: str) -> str:
    """BANK or CASH when Lightning knows the bank or wallet, else "" (the person says which)."""
    found = c.institutions.match(name) if name else None
    kind = KIND_TO_ACCOUNT_TYPE.get(found.kind, "") if found else ""
    return kind if kind in dict(ACCOUNT_KINDS) else ""


def _places(c) -> list[dict]:
    """Other's search: every bank and wallet but the ones already offered in one tap."""
    rows = []
    for row in c.institutions.options():
        kind = _known_kind(c, row["value"])
        if not kind or row["label"] in QUICK or row["value"] in QUICK:
            continue
        rows.append({**row, "type": kind, "words": " ".join((row["value"], row["label"], row["arabic"])).casefold()})
    return sorted(rows, key=lambda row: NEXT.index(row["value"]) if row["value"] in NEXT else len(NEXT))  # not money


def _salary_accounts(c):
    return [a for a in c.accounts.list(active_only=True)
            if a.account_type.value in ("BANK", "CASH") and a.currency == c.base_currency]


def _page(request: Request, step: str, status_code: int = 200, **context):
    from lightning.ui.phone.router import render_phone
    from lightning.samples.tour import scenes
    n = STEPS.index(step) + 4  # not money: steps
    back = f"/start/{STEPS[STEPS.index(step) - 1]}" if step != STEPS[0] else ""  # not money: steps
    return render_phone(request, f"phone/start/{step}.html", status_code, step=step, n=n, total=TOTAL, back=back,
                        stop=step, sky="day", before=RIVER[n - 5], after=RIVER[n - 3], tour=scenes(),  # not money: steps
                        person=getattr(request.state, "profile_name", ""), **context)


def start_router() -> APIRouter:
    router = APIRouter()

    @router.get("/start")
    async def resume(request: Request):
        c = container(request)
        if c.settings.get(KEY) == DONE:
            return redirect("/")
        if not running(c):
            with settled_save(request, c):
                c.settings.set(KEY, OPEN)
                # A new profile speaks the language chosen on Welcome (the gate's cookie); before this it opened in
                # English whatever Welcome had shown.
                chosen = request.cookies.get("lightning_ui_locale", "")
                if chosen in ("en", "ar") and not c.settings.get("locale"):
                    c.settings.set("locale", chosen)
        return redirect(f"/start/{_step_of(c)}")

    @router.post("/start/skip")
    async def skip(request: Request):
        form = await request.form()
        step = str(form.get("step", ""))
        if step not in STEPS:
            return redirect("/start")
        c = container(request)
        with settled_save(request, c):
            _pass(c, step)
        if step == "phone":
            return await _finish(request, c)
        return redirect(_next(step))

    # ---- 5. Your first account
    def account_page(request, values=None, error="", error_field="", status_code=200):
        c = container(request)
        values = values or {"name": "", "institution": "", "account_type": "BANK", "opening_balance": ""}
        values = values | {"other": bool(values["institution"]) and values["institution"] not in QUICK}
        return _page(request, "account", status_code, values=values, kinds=ACCOUNT_KINDS, quick=tuple(QUICK), error=error,
                     error_field=error_field, base=c.base_currency,
                     places=_places(c),
                     made=[a for a in c.accounts.list(active_only=True) if not a.cash_at_hand])

    @router.get("/start/account")
    async def account(request: Request):
        return account_page(request)

    @router.post("/start/account")
    async def save_account(request: Request):
        c = container(request)
        form = await request.form()
        values = {k: str(form.get(k, "")).strip() for k in ("name", "institution", "account_type", "opening_balance")}
        values["institution"] = values["institution"] or str(form.get("institution_other", "")).strip()
        kinds = dict(ACCOUNT_KINDS)
        kind = (QUICK.get(values["institution"]) or _known_kind(c, values["institution"])
                or (values["account_type"] if values["account_type"] in kinds else "BANK"))
        locale = request.cookies.get("lightning_ui_locale", "en")
        default = translate(kinds[kind], locale)
        name = values["name"] or (f"{values['institution']} · {default}" if values["institution"] else default)
        try:
            with settled_save(request, c):
                c.account_flows.open_account(
                    name=name, account_type=kind, opening_date="1900-01-01",
                    opening_balance=values["opening_balance"], currency=c.base_currency,
                    opening_balance_date=_today(), institution=values["institution"], last4="", notes="",
                    owner_id=None)
                _pass(c, "account")
        except LightningError as exc:
            return account_page(request, values, exc.message, exc.field or "", 400)
        return redirect("/start/salary")

    # ---- 6. Your salary
    def salary_page(request, values=None, error="", error_field="", status_code=200):
        c = container(request)
        accounts = [a for a in _salary_accounts(c) if not a.cash_at_hand]
        values = values or {"amount": "", "payday": "", "account_id": str(accounts[0].id) if accounts else "cash"}
        return _page(request, "salary", status_code, values=values, accounts=accounts, error=error,
                     error_field=error_field, base=c.base_currency,
                     already=bool(c.planning.items((PlanKind.INCOME,))))

    @router.get("/start/salary")
    async def salary(request: Request):
        return salary_page(request)

    @router.post("/start/salary")
    async def save_salary(request: Request):
        c = container(request)
        form = await request.form()
        values = {k: str(form.get(k, "")).strip() for k in ("amount", "payday", "account_id")}
        try:
            with settled_save(request, c):
                if values["account_id"] == "cash":   # paid in cash: the wallet is the next step's, so the salary waits for it
                    _check_salary(values)
                    c.settings.set(PENDING_SALARY, json.dumps({"amount": values["amount"], "payday": values["payday"]}))
                else:
                    c.salary_setup.set_up_salary(**values)
                _pass(c, "salary")
        except LightningError as exc:
            return salary_page(request, values, exc.message, exc.field or "", 400)
        return redirect("/start/cash")

    # ---- 7. Your cash wallet
    def cash_page(request, values=None, error="", error_field="", status_code=200):
        c = container(request)
        return _page(request, "cash", status_code, values=values or {"opening_balance": ""}, error=error,
                     error_field=error_field, base=c.base_currency, wallet=_cash_wallet(c),
                     salary_in_cash=bool(c.settings.get(PENDING_SALARY)))

    @router.get("/start/cash")
    async def cash(request: Request):
        return cash_page(request)

    @router.post("/start/cash")
    async def save_cash(request: Request):
        c = container(request)
        form = await request.form()
        values = {"opening_balance": str(form.get("opening_balance", "")).strip()}
        locale = request.cookies.get("lightning_ui_locale", "en")
        try:
            with settled_save(request, c):
                wallet = _cash_wallet(c)
                if wallet is None:
                    wallet = c.account_flows.open_account(
                        name=translate("Cash wallet", locale), account_type="CASH_AT_HAND", opening_date="1900-01-01",
                        opening_balance=values["opening_balance"], currency=c.base_currency,
                        opening_balance_date=_today(), institution="", last4="", notes="", owner_id=None)
                pending = c.settings.get(PENDING_SALARY)
                if pending:
                    c.salary_setup.set_up_salary(account_id=wallet.id, **json.loads(pending))
                    c.settings.set(PENDING_SALARY, "")
                _pass(c, "cash")
        except LightningError as exc:
            return cash_page(request, values, exc.message, exc.field or "", 400)
        return redirect("/start/phone")

    # ---- 8. This phone: bank SMS and fingerprint
    @router.get("/start/phone")
    async def phone(request: Request):
        source = getattr(request.app.state, "sms_source", None)   # the phone's SMS bridge; none where it cannot read
        if getattr(request.state, "read_only", False):
            source = None
        try:
            permission = source.permission() if source is not None else "unavailable"
        except Exception:  # noqa: BLE001 - a bridge that cannot answer offers the paste instead
            permission = "unavailable"
        return _page(request, "phone", sms=permission, fingerprint=getattr(request.state, "fingerprint_row", ""),
                     csrf=_csrf(request))

    @router.post("/start/finish")
    async def finish(request: Request):
        return await _finish(request, container(request))

    async def _finish(request, c):
        with settled_save(request, c):
            _pass(c, "phone")
            c.settings.set(KEY, DONE)
            if c.settings.get(FIRST_DAY) != "none":
                c.settings.set(FIRST_DAY, OPEN)
        return redirect("/profiles/ready")

    @router.post("/start/no-bills")
    async def no_bills(request: Request):
        """Home's first day: "I have no regular bills" passes the bills step."""
        c = container(request)
        with settled_save(request, c):
            c.settings.set(FIRST_DAY, "none")
        return redirect("/")

    @router.get("/start/samples")
    async def samples(request: Request):
        """A sample instead of setup. Looking changes nothing: loading one ends the steps (``_sample_ends_setup``)."""
        from lightning.samples.profiles import WELCOME_SAMPLES, sample_stories
        from lightning.ui.phone.router import render_phone
        if container(request).accounts.list():
            return redirect("/")
        return render_phone(request, "phone/start/samples.html", sample_stories=sample_stories(WELCOME_SAMPLES))

    return router


def _check_salary(values: dict) -> None:
    from lightning.core.money import to_decimal
    amount = to_decimal(values["amount"], "amount")
    if amount <= 0:
        raise ValidationError("Enter the salary as a number, like 30,000.", "amount")  # Arabic: i18n_onboarding
    if not values["payday"].isdigit() or not 1 <= int(values["payday"]) <= 31:
        raise ValidationError("Choose a payday from 1 to 31.", "payday")


def _today() -> str:
    from lightning.core.dates import today
    return today().isoformat()


def _csrf(request: Request) -> str:
    """The profile pages' own form token: the fingerprint form posts to /profiles/fingerprint."""
    return getattr(request.state, "csrf", "") or ""

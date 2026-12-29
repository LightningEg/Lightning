from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi import Response

from lightning.core.errors import LightningError, ValidationError
from lightning.investments.domain import DEFAULT_SALE_FACTOR
from lightning.planning.position import class_group_totals
from lightning.core.money import ZERO
from lightning.budgeting.domain import INCOME_BASIS_FROM, INCOME_FROM_RECURRING, dated_basis
from lightning.core.dates import today, wall_now

from ..sections import PC_SECTIONS, SECTIONS
from .. import status as page_status
from ..web import build_version, container, redirect, render, settled_save
from lightning.categories.domain import Movement, CategoryFamily
from lightning.core.dates import month_of
from lightning.workflows.ai_analysis import AIAnalysisService
from lightning.workflows.ask_ai import PRESETS, SIZES, AskAIService, AskOptions
from ..periods import parse_period

router = APIRouter(prefix="/settings")


def _update_context(request: Request) -> dict:
    """The "Lightning version" block (NF-9B4). The updater exists only in the frozen Windows app
    (`app.state.updates`); everywhere else the block shows the version and the download page."""
    updates = getattr(request.app.state, "updates", None)
    if updates is None:
        return {"update": {"state": "unavailable", "current": build_version()}, "update_notice": None}
    return {"update": updates.status(), "update_notice": updates.take_notice()}


@router.get("/update/status")
async def update_status(request: Request):
    """The block alone, for the page's small polling script (progress is read here, never computed in JavaScript)."""
    return render(request, "settings/_update.html", **_update_context(request))


@router.post("/update/{action}")
async def update_action(request: Request, action: str):
    updates = getattr(request.app.state, "updates", None)
    if updates is None or action not in ("check", "download", "restart"):
        return redirect("/settings")
    {"check": updates.start_check, "download": updates.start_download, "restart": updates.restart}[action]()
    return redirect("/settings#lightning-version")


FONTS = ("Bricolage Grotesque", "Manrope", "Noto Sans Arabic", "Readex Pro")  # static/fonts/LICENSE-FONTS.txt


def licences(*, play: bool = False) -> list[dict]:
    """The parts this build is made from, each with its own licence, read from the installed packages themselves, so
    the list is the build's (the phone's packages on the phone, the PC's on the PC), then the parts no package
    names: Python, the fonts, and in the Google Play app what takes its payments."""
    import platform
    from importlib import metadata
    parts = [("Python", platform.python_version(), "PSF-2.0"), *((font, "", "OFL-1.1") for font in FONTS)]
    if play:
        parts.append(("Google Play Billing Library", "", "See its own files"))
    rows = {name.casefold(): {"name": name, "version": version, "licence": licence} for name, version, licence in parts}
    for dist in metadata.distributions():
        meta = dist.metadata
        name = (meta.get("Name") or "").strip()
        if not name or name.casefold() == "lightning":
            continue
        licence = (meta.get("License-Expression") or "").strip()
        if not licence:
            text = (meta.get("License") or "").strip()
            licence = text if text and "\n" not in text and len(text) <= 60 else ""
        if not licence:
            licence = next((c.split("::")[-1].strip() for c in (meta.get_all("Classifier") or [])
                            if c.startswith("License ::") and c.split("::")[-1].strip() not in ("OSI Approved", "")), "")
        rows[name.casefold()] = {"name": name, "version": dist.version, "licence": licence or "See its own files"}
    return sorted(rows.values(), key=lambda r: r["name"].casefold())


@router.get("/licences")
async def licences_page(request: Request):
    """About and licences (IV-11H): Lightning's licence, then every part it is built from with its licence."""
    return render(request, "settings/licences.html", licence_rows=licences(
        play=getattr(request.app.state, "play_store", None) is not None))


@router.get("/glossary")
async def glossary_page(request: Request):
    """The words Lightning uses, in plain language (Settings › Glossary): each term, what it means, where it is read."""
    from lightning.ui.glossary import glossary_terms
    from lightning.ui.i18n import translate
    locale = container(request).settings.get("locale")
    rows = []
    for term in glossary_terms():
        if locale == "ar":
            name = translate(term.name, "ar")
            rows.append({"id": term.key, "name": name if name != term.name else term.name_ar,
                         "meaning": term.meaning_ar, "where": term.where_ar})
        else:
            rows.append({"id": term.key, "name": term.name, "meaning": term.meaning, "where": term.where})
    return render(request, "settings/glossary.html", terms=rows)


@router.get("")
async def settings_page(request: Request):
    c = container(request)
    if request.query_params.get("play") and _library(request) != "/settings":  # back from Google Play's sheet
        return redirect("/settings/themes?play=" + ("done" if request.query_params["play"] == "done" else "1"))  # not money: a link
    # Old addresses for settings that live on their own tab's page now.
    moved = {"investments": "/investments/assets", "reserves": "/plan/reserves", "imports": "/accounts"}
    if request.query_params.get("section") in moved:
        return redirect(moved[request.query_params["section"]])
    backups = c.backup_files()[:10]
    try:
        return_to = request.query_params.get("return_to", "/")
        if not return_to.startswith("/") or return_to.startswith("//") or "\\" in return_to:
            return_to = "/"
    except Exception:
        return_to = "/"
    classes = [x for x in c.assets.list_classes() if x.active and x.root_code != "CASH" and x.code not in ("CUSTODY", "GAMEYA", "RECEIVABLE")]  # a circle cannot be sold: always 100%; money lent is not sold
    # The same class values and factors as Birdview's "If you sold today".
    position_classes = {row.code: row for row in c.position.class_values(today())[0]}
    sources = c.investments.sale_factor_sources()
    own = c.investments.own_liquidation_factors()
    names = {cls.id: cls.name for cls in c.assets.list_classes()}

    def factor_row(cls):
        factor, source = sources.get(cls.id, (DEFAULT_SALE_FACTOR, None))
        position_class = position_classes.get(cls.code)
        value = position_class.value if position_class else ZERO
        return {"id": cls.id, "code": cls.code, "name": cls.name, "depth": cls.depth, "value": value,
                "own": own.get(cls.id), "factor": factor,
                "estimate": position_class.after_sale if position_class else ZERO,
                "locked": [item for item in position_class.items if item.locked_until] if position_class else [],
                "from": "the default" if source is None else names.get(source, "")}

    # One group per top-level class: its own row (a factor here applies to every child left empty),
    # then its children. A child's own factor overrides its parent's.
    factor_rows, factor_groups = [], []
    for root in (cls for cls in classes if cls.parent_id is None or cls.parent_id not in {x.id for x in classes}):
        members = [root] + [cls for cls in classes if cls.code.startswith(root.code + ".")]  # not money: list glue
        rows = [factor_row(cls) for cls in members]
        factor_rows += rows  # not money: list glue
        value, estimate = class_group_totals([position_classes.get(cls.code) for cls in members])
        factor_groups.append({"root": rows[0], "children": rows[1:], "value": value, "estimate": estimate})
    income_categories = [x for x in c.categories.tree(Movement.INFLOW) if not x.is_root and x.income_class is not None]
    system_income = {x.id for x in income_categories if x.is_system}   # IV-12Q5: offered nowhere, kept if chosen
    income_categories = [x for x in income_categories if not x.is_system]
    expense_categories = [x for x in c.categories.tree(Movement.OUTFLOW) if not x.is_root]
    # IV-12Q5: the one-off list offers spending categories only: never System Categories (transfers, adjustments,
    # loan payments), Unaccounted Spending or investments, which the budget never counts anyway.
    one_off_categories = [x for x in expense_categories if x.active and not x.is_system
                          and x.code != "EXP.SYSTEM" and not x.code.startswith("EXP.SYSTEM.")
                          and str(getattr(x.family, "value", x.family)) != "INVESTMENT"]
    category_ids_by_code = {item.code: item.id for item in c.categories.tree()}

    def stored_category_ids(key):
        values = __import__("json").loads(c.settings.get(key) or "[]")
        result = set()
        for value in values:
            try:
                result.add(int(value))
            except (ValueError, TypeError):
                if str(value) in category_ids_by_code:
                    result.add(category_ids_by_code[str(value)])
        return result

    try:
        selected_income = stored_category_ids("budget_income_categories") if c.settings.get("budget_income_categories") else {x.id for x in income_categories if x.family == CategoryFamily.WORK or any(w in x.name.casefold() for w in ("salary", "pay", "wage"))}
        excluded_categories = stored_category_ids("budget_one_off_exclusions")
    except (ValueError, TypeError):
        selected_income, excluded_categories = set(), set()
    section = request.query_params.get("section", "general")
    plan = None
    if section == "targets":
        from lightning.ui.targets import target_plan
        plan = target_plan(c)
    health_limits = c.health.limit_settings() if section == "financial-health" else []
    health_fund = c.health.emergency_fund(today()) if section == "financial-health" else None
    zakat_on = c.zakat.enabled()
    if section == "zakat" and not zakat_on:
        return redirect("/settings", "Zakat is off. Turn it on in Settings.")
    zakat_settings = c.zakat.settings() if section == "zakat" else None
    currency_registry = c.currencies
    currency_suggestions = currency_registry.suggestions()
    currency_tab = "rates" if request.query_params.get("tab") == "rates" else "currencies"
    fx_history = ([row for row in c.reevaluations.history() if row["price_source"] == "FX"]
                  if section == "currencies" and currency_tab == "rates" else [])
    play = _play_context(request) if section in ("", "general") else {"play_offers": None, "play_pending": [], "play_waiting": False}
    if news := _play_news(request) if section in ("", "general") else "":
        return redirect("/settings", news)
    return render(request, "settings/index.html", **_update_context(request), **play, db_path=c.db.path, backups=[b.name for b in backups], backup_count=len(c.backup_files()), plan=plan,
                  classes=c.assets.list_classes(), assets=c.assets.list_assets(), factor_rows=factor_rows, factor_groups=factor_groups,
                  section=request.query_params.get("section", "general"), return_to=return_to,
                  budget_return_to=f"/settings?section=budget&return_to={return_to}",
                  income_categories=income_categories, expense_categories=expense_categories,
                  selected_income=selected_income, excluded_categories=excluded_categories,
                  one_off_categories=one_off_categories,
                  kept_exclusions=sorted(excluded_categories - {x.id for x in one_off_categories}),  # not money: ids
                  kept_income=sorted(selected_income & system_income),
                  carryover=c.settings.get("budget_carryover_global")=="1",
                  income_months=c.settings.get("budget_income_months") or "3",
                  emergency_basis=c.budgets.emergency_basis(),
                  manual_income=c.settings.get("budget_manual_monthly_income") or "",
                  income_from_recurring=c.settings.get(INCOME_FROM_RECURRING) == "1",
                  income_basis=dated_basis(c.settings.get(INCOME_BASIS_FROM)),  # an income drop planned on (NF-12AL1)
                  current_month=month_of(today()), health_limits=health_limits,
                  health_fund=health_fund, zakat_settings=zakat_settings, zakat_on=zakat_on,
                  reminders_on=c.settings.get("reminders_enabled") == "1",
                  currencies=currency_registry.list(),
                  currency_suggestions=currency_suggestions,
                  currency_suggestion_codes={row["code"] for row in currency_suggestions},
                  currency_tab=currency_tab, fx_history=fx_history,
                  fx_rates=c.fx.list() if hasattr(c, "fx") else [],
                  pending_fx=c.reevaluations.pending_fx() if section == "currencies" and request.query_params.get("tab") == "rates" else [],
                  # Every tab's gear, so each tab's settings can be reached from Settings too.
                  tab_settings=[{"label": tab.gear_label, "href": tab.gear, "where": section.label
                                 if len(section.tabs) == 1 else f"{section.label} · {tab.label}"}
                                for section in (PC_SECTIONS if getattr(request.app.state, "pc_pages", False) else SECTIONS) for tab in section.tabs
                                if tab.gear and (tab.key != "zakat" or zakat_on)])


@router.post("/currency")
async def save_currency(request: Request):
    c = container(request)
    form = await request.form()
    registry = c.currencies
    try:
        action = str(form.get("action", "base"))
        with settled_save(request, container(request)):
            if action == "register":
                registry.register(str(form.get("code", "")), str(form.get("name", "")) or None)
                message = "Currency registered."
            else:
                c.set_profile_currency(str(form.get("base_currency", "")))
                message = "Profile currency saved."
    except (ValueError, LightningError) as exc:
        return redirect("/settings?section=currencies", exc.message if isinstance(exc, LightningError) else str(exc))
    return redirect("/settings?section=currencies", message)


@router.post("/fx-rate")
async def save_fx_rate(request: Request):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, container(request)):
            if getattr(c, "is_journal", False):
                c.journal_workflows.save_fx_rate(currency=str(form.get("currency", "")),
                                                 day=str(form.get("date", "")),
                                                 rate=str(form.get("rate", "")))
                return redirect("/settings?section=currencies&tab=rates", "Exchange rate saved.")
            c.fx.save(str(form.get("currency", "")), str(form.get("date", "")), str(form.get("rate", "")))
            c.reevaluations.process_due()
    except (ValueError, LightningError) as exc:
        return redirect("/settings?section=currencies&tab=rates", exc.message if isinstance(exc, LightningError) else str(exc))
    return redirect("/settings?section=currencies&tab=rates", "Exchange rate saved.")


@router.post("/financial-health-limit")
async def save_financial_health_limit(request: Request):
    c = container(request)
    form = await request.form()
    key = str(form.get("key", ""))
    try:
        with settled_save(request, container(request)):
            if form.get("action") == "reset":
                c.health.restore_limit(key)
                message = "Restored the default limit."
            else:
                c.health.set_limit(key, str(form.get("value", "")), form.get("no_limit") == "1", str(form.get("alert", "")))
                message = "Financial health limit saved."
        if key == "savings_rate":  # the savings target sets Most you can plan
            message = " ".join(x for x in (message, c.health.plan_note()) if x)
    except LightningError as exc:
        if request.headers.get("X-Requested-With") == "fetch":
            return Response(exc.message, status_code=400, media_type="text/plain; charset=utf-8")
        return redirect("/settings?section=financial-health", exc.message)
    if request.headers.get("X-Requested-With") == "fetch":
        return Response(status_code=204)
    return redirect("/settings?section=financial-health", message)


@router.post("/theme")
async def save_theme(request: Request):
    """Keep appearance through native launches whose loopback port changes."""
    from ..themes import theme_ids
    form = await request.form()
    selected = str(form.get("theme", ""))
    if selected not in theme_ids():
        return Response("Unknown theme", status_code=400)
    from ..entitlements import wearable
    if not wearable(selected):  # anyone may try a paid theme for the session; keeping it needs its licence
        return Response("Unlock this theme to keep it", status_code=402)
    with settled_save(request, container(request)):
        container(request).settings.set("appearance_theme", selected)
    return Response(status_code=204)


@router.post("/theme/night")
async def save_theme_night(request: Request):
    """Keep the night choice with the profile: the PC's loopback origin changes at every launch, so the browser's own
    storage would forget it (BT-8U3). "1" follows the computer, "night" always wears the night version (owner,
    2026-11-02, IV-10F7), anything else is day."""
    form = await request.form()
    on = form.get("on")
    with settled_save(request, container(request)):
        container(request).settings.set("appearance_follow_night", on if on in ("1", "night") else "0")
    return Response(status_code=204)


@router.post("/theme/unlock")
async def unlock_theme(request: Request):
    """Exchange the one-time code from the website account page for the licence of the theme it was bought for, then wear
    it. The code claims a seat for THIS profile; the licence is shared through the profile's settings, so its other
    devices unlock by themselves."""
    from ..entitlements import UnlockError, redeem, shared
    from ..i18n import translate
    from ..web import saved_locale
    from ..themes import theme_name
    form = await request.form()
    db = container(request).db
    if not db.read_only:  # the licence names this profile's own id, so a profile that has none yet gets it now
        from lightning.sync.copies import ensure_profile_id
        ensure_profile_id(db)
    try:
        theme = redeem(str(form.get("code", "")))
    except UnlockError as exc:
        return redirect(_library(request), str(exc))
    with settled_save(request, container(request)):
        container(request).settings.set("appearance_theme", theme)
    if _library(request) != "/settings":
        return redirect(f"{_library(request)}?got={theme}")
    done = ("{name} is unlocked for this profile and its other devices." if shared(theme)
            else "{name} is unlocked on this device.")  # sharing waits for the home, or this profile is read-only
    return redirect("/settings", translate(done, saved_locale(request), name=theme_name(theme)))


@router.post("/theme/link")
async def link_profile(request: Request):
    """Add this profile to the website account that issued the code (NF-10H6): themes bought on Google Play for this
    profile then show on the website as Owned. PC and GitHub APK only: the Play build never names the website."""
    if getattr(request.app.state, "play_store", None) is not None:
        return Response(status_code=404)
    from ..entitlements import UnlockError, link_profile as link
    form = await request.form()
    db = container(request).db
    if not db.read_only:  # the store records this profile's own id
        from lightning.sync.copies import ensure_profile_id
        ensure_profile_id(db)
    try:
        found = link(str(form.get("code", "")))
    except UnlockError as exc:
        return redirect(_library(request), str(exc))
    return redirect(_library(request), "Linked. The themes you bought on Google Play for this profile now show on your website account."
                    if found else "Linked. A theme you buy on Google Play for this profile will show on your website account.")


def _play_context(request: Request) -> dict:
    """The Play build's theme offers (NF-11B3) as last answered: Settings never waits for Google Play (BT-12BA). It asks
    again in the background, and the page fetches `/settings/play` until the answer is in. None elsewhere."""
    desk = getattr(request.app.state, "play_store", None)
    if desk is None:
        return {"play_offers": None, "play_pending": [], "play_waiting": False}
    db = container(request).db
    if not db.read_only:  # the licence names this profile's own id
        from lightning.sync.copies import ensure_profile_id
        ensure_profile_id(db)
    desk.ask(again=request.query_params.get("play") == "1")  # back from Play's sheet; "done" is after its answer
    return {"play_offers": desk.offers(), "play_pending": desk.pending, "play_waiting": desk.waiting}


def _library(request: Request) -> str:
    """Where themes are chosen and bought: the library on the phone, Settings on the PC."""
    return "/settings/themes" if getattr(request.state, "phone", False) else "/settings"


def _play_outcome(request: Request) -> tuple[str, str]:
    """What a purchase came to, once: (the theme it unlocked, now worn; or nothing), and why it did not."""
    desk = getattr(request.app.state, "play_store", None)
    if desk is None or desk.waiting:
        return "", ""
    unlocked, message = desk.take_news()
    result = desk.billing.take_result() if request.query_params.get("play") else ""
    if unlocked:
        with settled_save(request, container(request)):
            container(request).settings.set("appearance_theme", unlocked[0])
        return unlocked[0], ""
    return "", (message
            or ("The payment is not finished yet. It unlocks when Google Play confirms it." if desk.pending and result == "ok" else "")
            or ("Google Play could not finish the purchase. Nothing was charged." if result == "error" else ""))


def _unlocked_words(request: Request, theme: str) -> str:
    from ..i18n import translate
    from ..themes import theme_name
    from ..web import saved_locale
    return translate("{name} is unlocked for this profile and its other devices.", saved_locale(request), name=theme_name(theme))


def _play_news(request: Request) -> str:
    """The same, as the one line Settings says."""
    theme, message = _play_outcome(request)
    return _unlocked_words(request, theme) if theme else message


@router.get("/themes")
async def library_page(request: Request):
    """The library: every theme on a card that opens into its own world, with its price, a try and a thank-you. The
    phone's; the PC keeps its choice in Settings."""
    if _library(request) == "/settings":
        return redirect("/settings")
    from ..entitlements import owned
    from ..library import shelves, worlds
    play = _play_context(request)
    query = request.query_params
    theme, message = _play_outcome(request)
    if theme and query.get("play"):  # bought just now: the thank-you. One brought back by a reinstall is only said
        return redirect(f"/settings/themes?got={theme}")
    if theme or message:
        return redirect("/settings/themes", _unlocked_words(request, theme) if theme else message)
    mine = owned()
    rows = shelves(today(), mine, play["play_offers"], play["play_pending"])
    return render(request, "phone/settings/themes.html", **play, shelves=rows, worlds=worlds(),
                  got=query.get("got") if query.get("got") in mine else "",
                  open_item=next((i["id"] for k in rows for i in k["items"] if i["id"] == query.get("item")), ""),
                  play_back=bool(query.get("play")), display_name=container(request).settings.get("display_name") or "")


@router.get("/play")
async def play_answer(request: Request):
    """Whether Google Play has answered, for the library: 204 not yet, 205 with news of a purchase (the page loads again
    to say it and wear the theme), 200 with prices."""
    desk = getattr(request.app.state, "play_store", None)
    if desk is None or desk.waiting:
        return Response(status_code=204)
    desk.collect()
    return Response(status_code=205 if desk.unlocked or desk.has_message or request.query_params.get("play") else 200)


@router.post("/theme/buy")
async def buy_theme(request: Request):
    """The Play build's Buy (NF-11B3): Play's own sheet opens over the app; when it closes, the app comes back to
    Settings, which unlocks the theme from the store's signed licence."""
    desk = getattr(request.app.state, "play_store", None)
    form = await request.form()
    theme = str(form.get("theme", ""))
    from ..entitlements import paid_themes, profile_id
    from lightning.sync.copies import ensure_profile_id
    if desk is None or theme not in paid_themes():
        return redirect(_library(request))
    db = container(request).db
    if db.read_only:
        return redirect(_library(request), "This copy is read-only. Buy on the profile’s home device.")
    ensure_profile_id(db)
    profile = profile_id()
    if not profile or not desk.billing.buy(theme, profile):
        return redirect(_library(request), "Google Play is not answering. Try again in a moment.")
    return redirect(f"{_library(request)}?item={theme}" if _library(request) != "/settings" else "/settings")


@router.post("/privacy")
async def save_privacy(request: Request):
    """Remember privacy mode in the profile; the window has already switched it with its cookie."""
    form = await request.form()
    c = container(request)
    # A display preference neither changes financial records nor triggers payment matching.
    with c.db.transaction():
        c.settings.set("privacy_mode", "1" if form.get("on") == "1" else "0")
    return Response(status_code=204)


@router.post("/name")
async def save_name(request: Request):
    """The name Home greets you by (owner, 2026-11-25). Empty goes back to the profile's own name."""
    from lightning.ui.phone.screens.home import NAME_LONGEST
    form = await request.form()
    name = " ".join(str(form.get("name", "")).split())[:NAME_LONGEST]
    with settled_save(request, container(request)):
        container(request).settings.set("display_name", name)
    return redirect("/settings#your-name")


@router.post("/locale")
async def save_locale(request: Request):
    """Store the interface language in this profile; unsupported values fall back to English."""
    form = await request.form()
    locale = str(form.get("locale", "en"))
    locale = locale if locale in ("en", "ar") else "en"
    with settled_save(request, container(request)):
        container(request).settings.set("locale", locale)
    response = redirect("/settings")
    # The profile pages and the locked chooser read this cookie (encrypted settings are closed there),
    # so they follow the language chosen here.
    response.set_cookie("lightning_ui_locale", locale, max_age=60 * 60 * 24 * 365, httponly=False,  # not money: seconds
                        secure=request.url.scheme == "https", samesite="lax", path="/")
    return response


@router.get("/ask-ai")
async def ask_ai_page(request: Request):
    """Ask an AI, in one place (IV-12Y5): the period, the question, then Copy or Save. Pages that hand a question
    over link here with their own period."""
    c = container(request)
    try:
        ai_period = parse_period(request.query_params, today(), c.reporting.first_activity_date())
    except LightningError:
        ai_period = parse_period({}, today(), c.reporting.first_activity_date())
    ai_preview = AIAnalysisService(c).preview(ai_period)
    return render(request, "settings/ask_ai.html", ai_period=ai_period, ai_preview=ai_preview, ai_presets=PRESETS,
                  ai_sizes=SIZES, ai_month=month_of(ai_period.end), current_month=month_of(today()),
                  answer=page_status.count(ai_preview["transactions"], "1 transaction in these dates.",
                                           "{n} transactions in these dates.", "No transactions in these dates."))


@router.post("/ask-ai")
async def ask_ai(request: Request):
    """The brief for an AI tool, built here from this profile's own figures. The page copies or saves it; nothing is sent."""
    c = container(request)
    try:
        form = await request.form()
        period = parse_period(form, today(), c.reporting.first_activity_date())
        brief = AskAIService(c).build(AskOptions(
            period, preset=str(form.get("preset", "review")), size=str(form.get("size", "standard")),
            hide_names=str(form.get("hide_names", "")) == "1", question=str(form.get("question", ""))))
    except LightningError as exc:                      # written for the person: a bad choice or an unreadable period
        return Response(exc.message, status_code=400, media_type="text/plain; charset=utf-8")
    except ValueError:                                 # anything else is not a message for a page: say so plainly, keep the detail out
        return Response("Could not prepare the file.", status_code=400, media_type="text/plain; charset=utf-8")
    # To copy or share, the page needs the words: as an attachment the phone's app would take them as a file to save.
    kind = "inline" if form.get("as") == "text" else "attachment"
    return Response(brief.text, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'{kind}; filename="{brief.filename}"', "Cache-Control": "no-store",
                             "X-Brief-Tokens": str(brief.tokens), "X-Brief-Rows": str(brief.rows_shown),
                             "X-Brief-Rows-Total": str(brief.rows_total)})


@router.post("/ai-analysis")
async def prepare_ai_analysis(request: Request):
    c = container(request)
    try:
        form = await request.form()
        period = parse_period(form, today(), c.reporting.first_activity_date())
        content, filename, _ = AIAnalysisService(c).build(period)
    except (LightningError, ValueError) as exc:
        message = exc.message if isinstance(exc, LightningError) else str(exc)
        return Response(message, status_code=400, media_type="text/plain; charset=utf-8")
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})


@router.post("/liquidation-factor/{asset_class_id:int}")
async def save_liquidation_factor(request: Request, asset_class_id: int):
    c = container(request)
    try:
        form = await request.form()
        with settled_save(request, container(request)):
            c.investments.set_liquidation_factor(asset_class_id, str(form.get("factor", "")))
    except LightningError as exc:
        return Response(exc.message, status_code=400, media_type="text/plain")
    except ValueError:
        raise ValidationError("Enter a number for this value.")
    return Response(status_code=204)


@router.post("/backup")
async def backup_now(request: Request):
    path = container(request).backup_now()
    return redirect("/settings", f"Backup saved as {path.name}." if path else "Nothing to back up yet.")


@router.get("/backup/latest")
async def newest_backup(request: Request):
    """A copy that can leave the device (on the phone the app's "Save to" screen takes it, 2F). For an encrypted
    profile it is the profile file (BT-2AI5): the key file and a fresh encrypted snapshot, which a fresh device
    can open with the profile password. Without a profile (browser mode) it is the newest backup as it is."""
    from starlette.concurrency import run_in_threadpool
    c = container(request)
    profiles = getattr(request.app.state, "profile_session", None)
    paths = getattr(profiles, "paths", None)
    if paths is not None and getattr(profiles, "borrowed", None) is None and c.db.encrypted:
        import tempfile
        with tempfile.TemporaryDirectory(dir=paths.backups_dir, prefix=".save-a-copy-") as folder:
            saved = profiles.write_profile_file(folder)
            data = await run_in_threadpool(saved.read_bytes)
        # A header carries ASCII only; a name in another script keeps its date and kind.
        name = saved.name if saved.name.isascii() else f"Lightning-profile{saved.name[-len('-0000-00-00.lightning'):]}"
        return Response(data, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
    files = c.backup_files()
    if not files:
        return redirect("/settings", "Nothing to back up yet.")
    newest = files[0]
    data = await run_in_threadpool(newest.read_bytes)
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{newest.name}"', "Cache-Control": "no-store"})


@router.post("/fresh")
async def start_fresh(request: Request):
    """Browser mode: set the current database aside (after a backup) and open an empty one in its
    place. Nothing is deleted. The desktop app uses a new profile instead (Settings links there)."""
    import os
    from pathlib import Path
    from lightning.bootstrap import build

    profiles = getattr(request.app.state, "profile_session", None)
    if getattr(request.state, "secure_profiles", False) and profiles is not None:
        # Desktop: this profile stays as it is; lock it and set up a new, empty one.
        profiles.close()
        request.app.state.container = None
        return redirect("/profiles/new")
    c = container(request)
    current = Path(c.db.path)
    if str(current) == ":memory:":
        return redirect("/settings", "This database is not a file, so there is nothing to set aside.")
    saved = c.backup_now()
    aside = current.with_name(f"{current.stem}_before-fresh_{wall_now():%Y-%m-%d_%H%M%S}{current.suffix}")
    c.db.close()
    try:
        os.replace(current, aside)
        for suffix in ("-journal", "-wal", "-shm"):
            side = Path(f"{current}{suffix}")
            if side.exists():
                os.replace(side, Path(f"{aside}{suffix}"))
    except OSError:
        request.app.state.container = build(current, backup_dir=c.backup_dir)  # reopen the untouched file
        return redirect("/settings", "Couldn't set the current database aside, so nothing changed. Close other programs using it and try again.")
    request.app.state.container = build(current, backup_dir=c.backup_dir)
    note = f" A backup is in {saved.name}." if saved else ""
    return redirect("/", f"Started a fresh database. Your old one is kept as {aside.name}.{note}")

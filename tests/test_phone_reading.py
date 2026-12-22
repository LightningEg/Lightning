"""The phone's reading screens (IV-3AN: 3AN7 Budget, 3AN9 no wall of zeros, 3AN12 the rest, 3AN10 Arabic): what each
screen leads with, what opens a sheet, and that Arabic has no English word.

Figures come from the services; these tests read what the pages say, as the phone shows them. Digits become
Arabic-Indic in the browser (arabic-numbers.js), so the one-digit-system check is tools/phone_check.py's."""
import re

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials

from test_profile_app import create, token
from tests.screens import said

NAMES = ("Lightning", "EGP", "Microbus", "Carrefour", "ACME", "Landlord")  # the brand, the currency and names the sample typed


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    folder = tmp_path_factory.mktemp("phone-reading")
    cfg = Credentials("http://127.0.0.1:9866")
    app = profile_app(cfg, folder / "docs", devices=Devices(folder / "app", port=0), phone=True)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as browser:
        browser.get("/__launch", params={"code": cfg.launch_code})
        create(browser)
        page = browser.get("/")
        browser.post("/demo", data={"__session": token(page.text, "__session")})
        yield browser


def _text(html: str) -> str:
    return re.sub(r"(?s)<(script|style)\b.*?</\1>|<[^>]+>", " ", html)


def _english(html: str) -> list[str]:
    """Latin words of three letters or more in what a page shows, less the brand, the currency and typed names."""
    text = _text(html)
    for name in NAMES:
        text = text.replace(name, "")
    return re.findall(r"[A-Za-z]{3,}", text)


def _in_arabic(browser, *paths):
    session = token(browser.get("/settings").text, "__session")
    browser.post("/settings/locale", data={"locale": "ar", "__session": session})
    try:
        return [browser.get(path).text for path in paths]
    finally:
        browser.post("/settings/locale", data={"locale": "en", "__session": session})


def test_the_category_sheet_is_arabic(phone):
    """3AN7 + 3AN10 + 3AY9: Budget's category sheet (last payments, or an empty month) has no English word."""
    html = phone.get("/budget?period=month").text
    src = re.search(r'href="(/budget/category/\d+/sheet\?month=[\d-]+)"', html).group(1)
    page, sheet, empty = _in_arabic(phone, "/budget?period=month", src, src.split("?")[0] + "?month=2020-01")
    assert _english(page) == [] and _english(sheet) == [] and _english(empty) == []
    assert "الشهر ده" in sheet or "لسه ماصرفتش" in sheet   # IV-11M5 (mockup v2.0): This month's payments


def test_cash_planning_ahead_is_one_card_whose_forecast_opens_as_a_sheet(phone):
    """IV-11T (r52 P4): one Ahead card: the forecast opens as a sheet (its chart and each month), then Can I afford it?;
    What you owe lives on Money."""
    html = phone.get("/plan").text
    forecast = html[html.index('id="plan-forecast"'):]
    assert 'class="card phone-card" id="plan-forecast"' not in html and forecast.count('class="phone-sheet-row"') >= 1
    assert "chart-trend" in forecast and "In " in forecast and "Can I afford it?" in forecast
    assert "What is promised" not in html and "What you owe" not in html


def test_recurring_leads_with_the_list_and_links_the_fixed_costs_ratio_to_financial_health(phone):
    html = phone.get("/plan/recurring").text
    rows = html[html.index('id="recurring-list"'):html.index('class="phone-tabbar"')]
    assert not re.search(r"\d\.00\b", _text(rows))  # rows drop ".00" (C10)
    # IV-11X (r52 F7): the ratio is the hero's line, a link to Financial health, not a card alone at the end
    assert re.search(r'<a class="phone-hero-link" href="/financial-health">\d+\.\d% of your income', html)
    assert 'id="recurring-totals"' not in html
    assert "<table" not in html and "plan-figure" not in html


def test_reserves_names_its_tab_or_itself_in_the_app_bar(phone):
    """IV-11R (r50 F2): in the Plan slot the bar says Plan; opened from Money it says Goals and reserves, never
    Financial health (another page's name) or Safety."""
    for path, title in (("/plan/reserves", "Plan"), ("/plan/reserves?return_to=/money", "Goals and reserves")):
        bar = re.search(r'(?s)<header class="phone-appbar">.*?</header>', phone.get(path).text).group(0)
        assert f'class="phone-appbar-title" data-section>{title}<' in bar or f'class="phone-appbar-title">{title}<' in bar, path
        assert "Safety" not in bar and "Financial health" not in bar, path


def test_investments_draws_no_chart_card_until_it_has_two_months(phone, monkeypatch):
    """3AN9: a card that only says "Not enough history yet" is a wall of nothing; the holdings follow the hero."""
    from lightning.ui import charts
    assert "phone-six" in phone.get("/investments").text  # two months or more: the chart (IV-11M8, mockup v2.0: Six months), then the holdings
    real = charts.trend
    monkeypatch.setattr(charts, "trend", lambda *a, **k: {**real(*a, **k), "too_short": True})
    html = phone.get("/investments").text
    assert "phone-six" not in html and "phone-invest-seg" not in html
    assert html.index('id="holdings-heading"') < html.index('id="alloc-heading"')  # the owner's order after the hero


def test_spending_opens_on_this_month_with_the_lead_four_categories_other_and_more_analysis(phone):
    from lightning.core.dates import month_of, today
    html = phone.get("/birdview/expenses").text
    assert 'class="phone-appbar-title">Spending<' in html and "Birdview" not in html and "Expense analysis" not in html
    assert re.search(r'<summary class="phone-period-now"[^>]*>%s</summary>' % said(month_of(today())), html)  # this month, not last
    assert "so-far-line" not in html
    where = html[html.index('id="where-heading"'):]
    rows = re.findall(r'<a class="phone-row" href="[^"]+"><span>([^<]+)<small>\d+% of what you spent', where)
    assert 1 <= len(rows) <= 5 and ("Other" in rows or len(rows) <= 4)
    assert ">More analysis<" in where and 'data-fold-src="/birdview/expenses/more?' in where
    for heavy in ("treemap", "cal-months", "multiples", "cluster-bars", "chart-sankey", "phone-flow", "phone-months", "<table"):
        assert heavy not in html, heavy  # the heat map, flows, small multiples and month grid left the first page


def test_spending_more_analysis_loads_apart_with_the_heat_map_and_the_flows(phone):
    fragment = phone.get("/birdview/expenses/more").text
    assert "<html" not in fragment
    for part in ("cal-months", "phone-flow", "phone-months"):
        assert part in fragment, part


def test_spending_light_first_page_does_not_draw_the_rest(phone, monkeypatch):
    """3AN12: the first page reads only the lead and the category rows; its heavy charts are never worked out."""
    from lightning.ui import visuals

    def boom(*args, **kwargs):
        raise AssertionError("the first page drew a chart that lives in More analysis")
    for name in ("day_calendars", "cash_flow_charts", "month_calendar", "spending_trend", "counterparty_bars", "account_bars"):
        monkeypatch.setattr(visuals, name, boom)
    assert phone.get("/birdview/expenses").status_code == 200


def _phone_client(c, monkeypatch, today):
    from lightning.ui.web import create_app
    from lightning.ui.phone.router import mount_phone
    monkeypatch.setenv("LIGHTNING_TODAY", today)
    app = create_app(c)
    mount_phone(app)   # the real phone app: its router answers first (3AY11)

    @app.middleware("http")
    async def as_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    return TestClient(app)


def test_a_month_with_nothing_spent_offers_last_month_with_its_figure(c, setup, monkeypatch):
    """3AN9: no wall of zeros; Spending opens on this month and says what last month was."""
    accounts, cats = setup
    c.transactions.record_in_account(accounts["cib"].id, "2026-09-03", "-1200", cats["EXP.PERSONAL.FOOD"].id, None, "Carrefour", "")
    html = _phone_client(c, monkeypatch, "2026-10-02").get("/birdview/expenses").text
    assert "No spending in this period" in html and "More analysis" not in html
    assert re.search(r'<a class="phone-row" href="/birdview/expenses\?period=month&amp;month=2026-09"><span>Last month<small>September 2026</small></span><b>1,200</b>', html)


def test_spending_more_analysis_is_arabic(phone):
    page, fragment = _in_arabic(phone, "/birdview/expenses", "/birdview/expenses/more")
    assert _english(page) == [] and _english(fragment) == []

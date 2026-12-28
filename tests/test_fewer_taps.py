"""Fewer taps to one specific thing (owner, 2026-12-24): Can I afford it? as a popup that needs only the amount, one kind of
investment alone, a category's last months, every category and everyone paid, and links that keep the month being read."""
from __future__ import annotations

import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.reporting.spending import beside, months_of
from lightning.samples import load_mohab_2026
from lightning.ui.pc import mount_pc
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


def _as_phone(app):
    async def asgi(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return asgi


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        patch.setenv("LIGHTNING_TODAY", "2026-10-04")
        c = build(tmp_path_factory.mktemp("taps") / "t.db")
        load_mohab_2026(c)
        clients = {}
        for name, mount in (("phone", mount_phone), ("pc", mount_pc)):
            app = create_app(c)
            mount(app)
            clients[name] = TestClient(_as_phone(app) if name == "phone" else app)
        yield c, clients
        c.db.close()


@pytest.fixture(params=["phone", "pc"])
def page(sample, request):
    client = sample[1][request.param]

    def get(url, **kw):
        answer = client.get(url, **kw)
        assert answer.status_code == 200, url
        return answer.text
    return get


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|[⁦⁩]", " ", html))


def _answer(html: str) -> str:
    return _text(html.split("data-live-answer", 1)[1].split("</section>", 1)[0])


# ---------------------------------------------------------------- Can I afford it?
def test_only_the_amount_is_asked_and_nothing_is_answered_before_it(page):
    html = page("/plan/afford")
    assert "rv-ask-word" not in html and 'placeholder="Today"' in html and "Any account" in html


def test_the_answer_is_yes_not_quite_or_no_with_one_figure(sample, page):
    forecast = sample[0].forecaster.forecast()
    safe, free = forecast.safe_to_spend, forecast.free_cash
    whole = lambda v: f"{v:,.0f}"  # noqa: E731
    yes = _answer(page("/plan/afford?afford=6000"))
    assert " Yes " in yes and f"you keep {whole(safe - 6000)} safe to spend" in yes
    near = _answer(page("/plan/afford?afford=100000"))
    assert " Not quite " in near and f"it takes {whole(100000 - safe)} from your plan" in near
    no = _answer(page("/plan/afford?afford=140000"))
    assert " No " in no and f"you are {whole(140000 - free)} short" in no and "Free cash" in no


def test_a_purchase_that_waits_for_income_is_not_yet():
    from types import SimpleNamespace

    from lightning.planning.afford import can_afford
    from lightning.ui.phone.screens.afford import _said
    answer = can_afford(Decimal(3000), Decimal(1000), Decimal(2000), "2026-10-25", Decimal(6000),
                        [SimpleNamespace(date="2026-10-20", amount=Decimal(5000))])
    said = _said(answer, SimpleNamespace(safe_to_spend=Decimal(1000), free_cash=Decimal(2000)), None)
    assert (said["word"], said["amt"], said["on"]) == ("Not yet", 5000, "2026-10-20")


def test_a_purchase_never_takes_more_from_the_plan_than_it_costs():
    from lightning.planning.afford import Affordability
    short_already = Affordability(Decimal(500), "plan", Decimal(-9000), Decimal(0), "")
    assert short_already.takes == 500


def test_the_date_and_the_account_change_the_answer(sample, page):
    account = next(a for a in sample[0].accounts.list(active_only=True) if a.name == "Cash wallet")
    held = _answer(page(f"/plan/afford?afford=60000&afford_account={account.id}"))
    assert " Not quite " in held and "Cash wallet is" in held and "short on" in held
    later = _answer(page("/plan/afford?afford=6000&afford_date=2026-12-10"))
    assert "at your lowest, on" in later and "Lowest point ahead" in later


def test_a_wrong_amount_says_so_and_answers_nothing(page):
    html = page("/plan/afford?afford=abc")
    assert "rv-ask-say is-bad" in html and "rv-ask-word" not in html


def test_home_and_plan_open_it_as_a_popup(page):
    for url in ("/", "/plan"):
        link = re.search(r'<a[^>]*href="/plan/afford"[^>]*>', page(url))
        assert link and "data-popup-open" in link[0], url
    home = page("/")
    card = home.split('class="rv-pills has-safe has-cash"', 1)[1].split("Can I afford it?", 1)[0]
    assert "Safe to spend" in card and 'data-fig="safe_to_spend"' in card


# ---------------------------------------------------------------- one kind of investment
def test_stocks_opens_only_stocks(page):
    assert 'href="/investments?kind=stock"' in page("/money")
    html = page("/investments?kind=stock").split('id="kind-heading"', 1)[1]
    text = _text(html)
    assert all(name in text for name in ("COMI", "TMGH", "FWRY", "Everything you hold"))
    assert not any(other in text for other in ("Certificate", "Money market", "Gold "))


def test_an_unknown_or_empty_kind_still_opens_a_page(page):
    for kind in ("nonsense", "silver"):
        html = page(f"/investments?kind={kind}")
        assert 'id="kind-heading"' not in html and "rv-hero" in html


# ---------------------------------------------------------------- a category's months
def test_a_category_shows_its_last_six_months_beside_the_usual(sample, page):
    c = sample[0]
    food = next(cat for cat in c.categories.tree() if cat.name == "Food & groceries")
    ids = {food.id, *(cat.id for cat in c.categories.descendants(food.id))}
    months = months_of(c.reporting, ids, "2026-09")
    assert [r["month"] for r in months["rows"]] == [f"2026-0{m}" for m in range(4, 10)]
    for row in months["rows"]:   # each bar is that month's own spending
        first, last = f"{row['month']}-01", f"{row['month']}-{31 if row['month'][-1] in '578' else 30}"
        assert row["value"] == sum(g.value for g in c.reporting.spending_by_category(first, last, depth=2) if g.code == food.code)
    html = page(f"/budget/category/{food.id}/sheet?month=2026-09")
    chart = html.split('class="rv-months"', 1)[1].split("</ol>", 1)[0]
    assert chart.count("<li") == 6 and re.search(r'class="is-now".*?Sep', chart, re.S)
    assert f"{months['usual']:,.0f} in a usual month" in _text(html) and f'href="/analysis/category/{food.id}"' in html


def test_the_first_month_of_records_draws_no_chart(sample):
    c = sample[0]
    first = c.reporting.first_activity_date()[:7]
    assert months_of(c.reporting, {cat.id for cat in c.categories.tree()}, first) is None


# ---------------------------------------------------------------- every category, everyone paid
def test_every_category_adds_up_and_opens(sample, page):
    c = sample[0]
    html = page("/birdview/expenses/categories?period=month&month=2026-09")
    rows = c.reporting.spending_by_category("2026-09-01", "2026-09-30", depth=2)
    assert sum(r.value for r in rows) == c.reporting.cash_flow("2026-09-01", "2026-09-30").spent
    assert f"{len(rows)} categories" in _text(html)
    assert len(set(re.findall(r'href="/budget/category/(\d+)/sheet\?month=2026-09', html))) == len(rows)
    assert "against August" in _text(html) and "the same" in _text(html)


def test_a_running_month_is_compared_over_the_same_days(page):
    assert "against the first 4 days of September" in _text(page("/birdview/expenses/categories?period=month&month=2026-10"))


def test_everyone_paid_opens_from_who_got_it(page):
    # The phone says it in Spending's swipe box, the PC in The month (owner, 2026-12-28: never the same chart twice).
    month, box = page("/birdview/expenses/month?period=month&month=2026-09"), page("/birdview/expenses?period=month&month=2026-09")
    assert ("Who got it" in month, "Day by day" in month) != ("Who got it" in box, "Day by day" in box)
    who = (month if "Who got it" in month else box).split("Who got it", 1)[1]
    payee = "Landlord" if "Who got it" in month else "Carrefour"     # the phone keeps bills apart: Landlord is in that list
    assert f"/analysis/payee?name={payee}" in who and "/birdview/expenses/payees?" in who and "more names" in who
    everyone = page("/birdview/expenses/payees?period=month&month=2026-09")
    names = re.findall(r'href="/analysis/payee\?name=([^&"]+)', everyone)
    assert len(names) == len(set(names)) == int(re.search(r"(\d+) names", _text(everyone))[1])
    page(f"/analysis/payee?name={names[0]}")


def test_spending_other_leads_to_every_category(page):
    assert "/birdview/expenses/categories?" in page("/birdview/expenses?period=month&month=2026-09")


def test_compare_and_calendar_keep_the_month_being_read(page):
    more = page("/birdview/expenses/month?period=month&month=2026-08").split("More about it", 1)[1]
    assert re.search(r'href="/spending/compare\?[^"]*2026-08', more) and re.search(r'href="/spending/calendar\?month=2026-08"', more)


def test_nothing_before_is_no_comparison():
    assert beside([("a", "A", Decimal(5)), ("b", "B", Decimal(10))], None)[0] == {
        "key": "b", "name": "B", "value": Decimal(10), "diff": None, "bar": 100.0}
    assert beside([("a", "A", Decimal(5))], {})[0]["diff"] == 5


# ---------------------------------------------------------------- in the browser
def test_the_answer_changes_as_you_type_and_closing_asks_nothing(tmp_path, monkeypatch):
    executable = require_chromium()
    from playwright.sync_api import sync_playwright

    from tools.look_check import open_sample
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "live.db")
    host = open_sample(c, phone=True)
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=executable) as browser:
            context = browser.new_context(viewport={"width": 390, "height": 844})
            context.new_page().goto(host.launch_url)
            page = context.new_page()
            page.goto(host.origin + "/")
            page.locator('a[href="/plan/afford"]').first.click()
            field = page.locator('.rv-ask input[name="afford"]')
            field.click()   # one outline, the box's own: never a second one around the field inside it (owner, 2026-12-24)
            for theme in (None, "dendera-night"):
                page.evaluate("theme => theme && (document.documentElement.dataset.theme = theme)", theme)
                assert field.evaluate("e => { const s = getComputedStyle(e); return [s.boxShadow, s.outlineStyle, s.borderTopWidth, s.backgroundColor]; }") \
                    == ["none", "none", "0px", "rgba(0, 0, 0, 0)"]
            field.fill("6000")
            page.locator(".rv-ask-word", has_text="Yes").wait_for()
            field.fill("140000")
            page.locator(".rv-ask-word", has_text=re.compile("^No$")).wait_for()
            assert field.input_value().replace(",", "") == "140000"
            page.locator("#app-popup [data-popup-close]").first.click()
            page.wait_for_function("!document.querySelector('dialog[open]')")   # nothing to save, so nothing to discard
    finally:
        host.stop()
        c.db.close()


# ---------------------------------------------------------------- five, then the rest (owner, 2026-12-28)
def test_a_payee_shows_six_months_and_five_payments(sample):
    from lightning.ui.routes.analysis import analyse
    c, clients = sample
    html = clients["phone"].get("/analysis/payee?name=Carrefour").text
    data = analyse(c, "payee", "Carrefour")
    assert html.count("<li", html.index('class="rv-months"'), html.index("</ol>", html.index('class="rv-months"'))) == 6
    assert len(re.findall(r'href="/transactions/\d+/sheet"', html)) == 5 and f"{data['others']} more payments" in _text(html)
    assert sum(r["value"] for r in data["biggest"]) + data["others_total"] == data["total"]


def test_compare_shows_five_changes_and_the_rest_on_a_tap(sample):
    from lightning.core.money import fmt
    phone = sample[1]["phone"]
    asked = "/spending/compare?period=month&month=2026-09"
    html = phone.get(asked).text
    links = re.findall(r'class="rv-row[^"]*" href="/analysis/category/\d+"', html)
    more = re.search(r'class="rv-other" href="([^"]+all=1)"', html)[1].replace("&amp;", "&")
    count = int(re.search(r"(\d+) more categories", _text(html))[1])
    every = phone.get(more).text
    assert len(links) == 5 and len(re.findall(r'class="rv-row[^"]*" href="/analysis/category/\d+"', every)) == 5 + count
    assert "more categories" not in _text(every) and fmt(Decimal(35268), 0) in _text(every)

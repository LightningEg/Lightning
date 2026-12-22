"""IV-11AT, IV-12BB: headings have air, blocks never touch, compared bars share a scale, no label is cut to a letter."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lightning.ui.i18n import translate
from lightning.ui.web import _short_back, create_app
from tests.test_phone_readability import CHROMIUM, phone_page  # noqa: F401  (the sample profile on a phone)

STATIC = Path(__file__).resolve().parents[1] / "lightning" / "ui" / "static"

FAULTS = """() => {
  const out = [], main = document.querySelector('main');
  const seen = e => e.checkVisibility() && e.getBoundingClientRect().height > 4 && !e.closest('dialog:not([open])');
  const top = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect().top; };
  const boxed = e => { const s = getComputedStyle(e);
    return parseFloat(s.borderRadius) > 8 && (s.backgroundColor !== 'rgba(0, 0, 0, 0)' || s.backgroundImage !== 'none')
      && !['fixed', 'absolute'].includes(s.position); };
  const name = e => e.tagName + '.' + e.className + ' ' + e.innerText.trim().slice(0, 30);
  for (const card of main.querySelectorAll('.card, section, form')) {
    if (!seen(card) || !boxed(card)) continue;
    const box = card.getBoundingClientRect(), head = [...card.querySelectorAll('h1, h2, h3')].find(seen);
    if (!head) continue;
    const gap = top(head) - box.top;
    if (gap < 8 && gap > -20) out.push('heading at the edge: ' + name(card));
    const tint = getComputedStyle(head).backgroundImage !== 'none' ? head.getBoundingClientRect() : null;
    if (tint && tint.width > box.width * .6 && tint.left - box.left > 4) out.push('heading in a box: ' + name(card));
  }
  const blocks = [...main.querySelectorAll('*')].filter(e => seen(e) && boxed(e)
    && e.getBoundingClientRect().width > innerWidth * .4 && !e.parentElement.closest('.card, svg, .phone-segment'));
  blocks.forEach((a, i) => blocks.slice(i + 1, i + 6).forEach(b => {
    if (a.contains(b)) return;
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect(), gap = q.top - p.bottom;
    if (gap > -3 && gap < 7 && Math.min(p.right, q.right) - Math.max(p.left, q.left) > 40)
      out.push('touching: ' + name(a) + ' / ' + name(b));
  }));
  return out;
}"""

PAGES = ["/home", "/budget", "/plan", "/plan/loans", "/plan/reserves", "/money", "/activity", "/todo", "/todo/cards",
         "/financial-health", "/spending/compare", "/reports", "/birdview/expenses", "/accounts/currencies",
         "/transactions/merge", "/investments/targets", "/budget/plan", "/accounts/1?kind=in"]


@pytest.mark.skipif(not CHROMIUM, reason="no browser")
def test_headings_have_air_and_blocks_never_touch(phone_page):  # noqa: F811
    page, origin = phone_page
    page.set_viewport_size({"width": 360, "height": 800})
    found = {}
    for path in PAGES:
        page.goto(origin + path)
        if faults := page.evaluate(FAULTS):
            found[path] = faults
    assert not found, json.dumps(found, indent=1, ensure_ascii=False)


@pytest.mark.skipif(not CHROMIUM, reason="no browser")
def test_one_search_well_and_one_length_of_bar(phone_page):  # noqa: F811
    page, origin = phone_page
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(origin + "/activity")
    form = page.locator(".phone-search-field")
    assert form.evaluate("e => getComputedStyle(e).backgroundColor") == "rgba(0, 0, 0, 0)", "not a box in a box"
    assert form.locator("input[type=search]").evaluate("e => getComputedStyle(e).borderTopWidth") == "0px"
    page.goto(origin + "/financial-health")
    widths = page.locator(".health-meter-track").evaluate_all("all => all.map(e => Math.round(e.offsetWidth))")
    assert len(widths) > 1 and max(widths) - min(widths) <= 6, widths
    page.goto(origin + "/plan/loans")
    for pill in page.locator(".phone-two-actions .btn").all():
        assert pill.evaluate("e => e.scrollWidth <= e.clientWidth"), pill.inner_text()


def test_the_back_label_is_whole_or_gone():
    bar = '<a class="phone-back" href="/x"><svg></svg><span>{}</span></a>\n <span class="phone-appbar-title">{}</span>'
    assert 'class="phone-back"' in _short_back(bar.format("Money", "Activity"))
    long = _short_back(bar.format("Investments", "NBE 3-year certificate"))
    assert 'class="phone-back is-short"' in long and "<span>Investments</span>" in long, "a reader still hears it"
    assert 'class="phone-back"' in _short_back(bar.format("Money", "Food &amp; groceries").replace("Money", "Plan"))


def test_spending_is_rose_and_the_hidden_chips_stay_hidden():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "background: var(--tone-spend)" in css[css.index(".month-bar i {"):][:160]
    assert ".limit-spent:not(.is-over) .chart-meter-track i { background:var(--tone-spend); }" in css
    assert ".main .import-chips[hidden] { display:none; }" in css


def test_the_free_theme_is_original_and_spent_has_one_arabic_word():
    theme = json.loads((STATIC / "cosmetics" / "lightning-default.json").read_text(encoding="utf-8"))
    assert (theme["id"], theme["name"]) == ("lightning-default", "Original")
    assert translate("Original", "ar") == "الأصلي"
    assert translate("Spent", "ar") == "المصروف" and translate("Spent of plan", "ar") == "المصروف من الخطة"


@pytest.fixture
def spent(c):
    bank = c.account_flows.open_account("Bank", "BANK", "2026-01-01", "0")
    c.transactions.record_inflow("2026-01-01", bank.id, "9000", c.categories.get_by_code("EXP.WORK.SALARY").id)
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    c.transactions.record_outflow("2026-01-02", bank.id, "100", food.id, counterparty="Koshary Corner")
    return c


def test_a_week_starts_on_saturday_in_the_spending_calendar(spent):
    page = TestClient(create_app(spent)).get("/spending/calendar?month=2026-01").text
    heads = re.findall(r"<th>(\w+)</th>", page[page.index("spend-cal"):])[:7]
    assert heads == ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"]
    first = page[page.index("<tbody>", page.index("spend-cal")):].split("</tr>")[0]
    assert first.count("<td") == 7 and first.count("<a ") == 2, "1 January 2026 is a Thursday: only Thu and Fri fall in it"


def test_a_payee_names_what_each_payment_was_for(spent):
    from lightning.core.dates import parse_date
    from lightning.ui.routes.analysis import analyse
    food = spent.categories.get_by_code("EXP.PERSONAL.FOOD")
    now = parse_date("2026-01-20")
    assert [t["payee"] for t in analyse(spent, "payee", "Koshary Corner", now)["top"]] == [food.name]
    assert [t["payee"] for t in analyse(spent, "category", food, now)["top"]] == ["Koshary Corner"]


@pytest.mark.parametrize("phone", [False, True])
def test_a_view_with_no_dates_says_all_time(spent, phone):
    view_id = spent.saved_views.save("Everything", {"preset": "all_time"})
    app = create_app(spent)

    @app.middleware("http")
    async def frame(request, call_next):
        request.state.phone = phone
        return await call_next(request)

    page = TestClient(app).get(f"/transactions/views/{view_id}/report").text
    assert "All time" in page and "1900" not in page and "9999" not in page

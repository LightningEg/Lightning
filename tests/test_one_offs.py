"""One-off or usual (owner, 2026-12-29): Spending's Days shows what a person usually spends apart from the big things that
do not repeat, by day or by whole weeks. Lightning guesses; one tap puts a guess right and is remembered."""
from __future__ import annotations

import re
import shutil
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.core.errors import NotFoundError, ValidationError
from lightning.database import migrator
from lightning.database.connection import Database
from lightning.database.seed import seed
from lightning.reporting.spending_weeks import average_day, week_start, weeks
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium
from tests.test_fewer_taps import _as_phone
from tests.test_swipe_box import DAY, sample  # noqa: F401 - Mohab's year, once for the module

D = Decimal
YEAR = (date(2026, 1, 1), date(2026, 10, 4))
AUGUST = "/birdview/expenses?period=month&month=2026-08"


@pytest.fixture
def bank(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-09-30")
    return c.account_flows.open_account("Bank", "BANK", "2026-03-01", "500000", institution="CIB")


def _spend(c, bank, day, amount, payee, code="EXP.PERSONAL.SHOPPING"):
    return c.transactions.record_outflow(day, bank.id, str(amount), c.categories.get_by_code(code).id,
                                         counterparty=c.transactions.own_name(payee) if payee else "")


def _daily(c, bank, months=("2026-07", "2026-08", "2026-09"), amount=200):
    for month in months:
        for day in range(1, 28, 3):
            _spend(c, bank, f"{month}-{day:02d}", amount, "Kiosk", "EXP.PERSONAL.FOOD")


def _once(c, first=date(2026, 3, 1), last=date(2026, 9, 30)):
    return {p.transaction_id for p in c.one_offs.purchases(first, last, c.schedules.view().bill_payments()) if p.one_off}


# ---------------------------------------------------------------- the rule
def test_mohabs_year_has_the_one_offs_a_person_would_name(sample):  # noqa: F811
    c, _ = sample
    every = c.one_offs.purchases(*YEAR, c.schedules.view().bill_payments())
    assert {p.name for p in every if p.one_off} == {
        "Hacienda Bay", "Vodafone", "Al Orman", "Al Mansour Service", "Zara", "noon", "Eidiya", "Smile Dental", "Amazon Egypt", "Charity"}
    usual = {p.name for p in every if not p.one_off}
    assert {"Carrefour", "Seoudi", "Mom", "Gold's Gym"} <= usual and "Landlord" not in usual  # rent is a bill: in neither


def test_a_purchase_reads_the_same_from_every_period(sample):  # noqa: F811
    c, _ = sample
    paid = c.schedules.view().bill_payments()
    whole = {(p.transaction_id, p.category_id): p.one_off for p in c.one_offs.purchases(*YEAR, paid)}
    for month in range(1, 10):
        first = date(2026, month, 1)
        for p in c.one_offs.purchases(first, first + timedelta(days=27), paid):
            assert whole[(p.transaction_id, p.category_id)] == p.one_off


def test_big_and_not_repeating_is_a_one_off(c, bank):
    _daily(c, bank)
    fridge = _spend(c, bank, "2026-08-10", 9000, "Raya")
    small = _spend(c, bank, "2026-08-11", 450, "Bookshop")
    gym = [_spend(c, bank, f"2026-{m}-05", 900, "Gym", "EXP.PERSONAL.HEALTH") for m in ("07", "08")]
    once = _once(c)
    assert fridge.id in once and small.id not in once and not once & {g.id for g in gym}


def test_a_shop_you_know_can_still_sell_a_one_off(c, bank):
    _daily(c, bank)
    runs = [_spend(c, bank, f"2026-{m}-02", 3000, "Carrefour", "EXP.PERSONAL.FOOD") for m in ("07", "08", "09")]
    oven = _spend(c, bank, "2026-08-20", 14000, "Carrefour", "EXP.PERSONAL.FOOD")
    assert _once(c) == {oven.id} and len(runs) == 3


def test_the_first_big_grocery_run_is_not_called_a_one_off(c, bank):
    _spend(c, bank, "2026-09-02", 3000, "Carrefour", "EXP.PERSONAL.FOOD")
    _spend(c, bank, "2026-09-05", 100, "Kiosk", "EXP.PERSONAL.FOOD")
    assert not _once(c)


# ---------------------------------------------------------------- what the person says
def test_an_answer_is_remembered_for_the_payee_at_that_size_and_can_be_undone(c, bank):
    _daily(c, bank, ("2026-03", "2026-04", "2026-07", "2026-08", "2026-09"))
    first = _spend(c, bank, "2026-04-10", 5000, "Dentist", "EXP.PERSONAL.HEALTH")
    later = _spend(c, bank, "2026-09-10", 6000, "Dentist", "EXP.PERSONAL.HEALTH")
    bigger = _spend(c, bank, "2026-07-10", 40000, "Dentist", "EXP.PERSONAL.HEALTH")
    assert _once(c) == {first.id, later.id, bigger.id}
    assert c.one_offs.set_purchase(first.id, False) and not c.one_offs.set_purchase(first.id, False)
    assert _once(c) == {bigger.id}
    c.one_offs.set_purchase(later.id, True)          # the nearest word wins: this one was named itself
    assert _once(c) == {later.id, bigger.id}
    with pytest.raises(NotFoundError):
        c.one_offs.set_purchase(10 ** 6, True)


def test_a_category_can_be_usual_or_one_off_and_a_purchase_still_answers_for_itself(c, bank):
    _daily(c, bank)
    shopping, food = (c.categories.get_by_code(f"EXP.PERSONAL.{x}").id for x in ("SHOPPING", "FOOD"))
    coat, socks = _spend(c, bank, "2026-08-10", 9000, "Zara"), _spend(c, bank, "2026-08-12", 60, "Socks")
    c.one_offs.set_category(shopping, False)
    assert not _once(c)
    c.one_offs.set_category(shopping, True)
    assert _once(c) == {coat.id, socks.id}
    c.one_offs.set_purchase(socks.id, False)
    assert _once(c) == {coat.id} and c.one_offs.category_answer(shopping) is True
    c.one_offs.set_category(shopping, None)
    assert c.one_offs.category_answer(shopping) is None and c.one_offs.category_answer(food) is None
    with pytest.raises(ValidationError):
        c.one_offs.set_category(c.categories.get_by_code("EXP.WORK.SALARY").id, True)


def test_an_answer_moves_no_budget_and_does_not_keep_an_unused_category(c, bank):
    _daily(c, bank)
    fridge = _spend(c, bank, "2026-08-10", 9000, "Raya")
    marks = (c.budgets.outside_plan_ids(), c.budgets.counted_purchase_ids(), c.budgets.one_off_ids(), c.budgets.left_out_ids())
    c.one_offs.set_purchase(fridge.id, False)
    assert marks == (c.budgets.outside_plan_ids(), c.budgets.counted_purchase_ids(), c.budgets.one_off_ids(), c.budgets.left_out_ids())
    mine = c.categories.create(c.categories.get_by_code("EXP.PERSONAL").id, "Camping")
    c.one_offs.set_category(mine.id, True)
    assert c.categories.delete_or_archive(mine.id) is False
    assert c.db.scalar("SELECT COUNT(*) FROM one_off_answers WHERE category_id IS NOT NULL") == 0


def test_money_back_for_a_one_off_leaves_the_usual_with_it(c, bank):
    _daily(c, bank)
    shopping = c.categories.get_by_code("EXP.PERSONAL.SHOPPING").id
    coat = _spend(c, bank, "2026-08-10", 9000, "Zara")
    back = c.transactions.record_inflow("2026-08-14", bank.id, "9000", shopping, counterparty="Zara")
    august = (date(2026, 8, 1), date(2026, 8, 31), c.schedules.view().bill_payments())
    day = lambda: c.one_offs.usual(c.reporting, *august).flows_by_date(*august[:2]).get("2026-08-14", {}).get("spending", D(0))  # noqa: E731
    assert day() == -9000                   # not tied to a purchase: it stays on the day it came back
    c.refunds.link(back.id, coat.id)
    assert day() == 0


# ---------------------------------------------------------------- weeks
def _flows(spent: dict[str, int]) -> dict[str, dict]:
    return {day: {"spending": D(amount)} for day, amount in spent.items()}


def test_weeks_are_seven_days_and_run_past_the_end_of_the_month():
    spent = _flows({"2026-08-01": 70, "2026-08-31": 10, "2026-09-04": 60, "2026-09-05": 999, "2026-07-31": 700})
    shown, usual = weeks(spent, spent, date(2026, 8, 1), date(2026, 8, 31), date(2026, 10, 4), date(2026, 7, 25))
    assert [w.start.weekday() for w in shown] == [5] * 5 and all(w.end - w.start == timedelta(days=6) and w.days == 7 for w in shown)
    assert shown[-1].start == date(2026, 8, 29) and shown[-1].spent == 70   # 31 Aug and 4 Sep together
    assert usual == 700                                                    # the one whole week recorded before


def test_a_running_week_says_how_far_it_is_and_never_sets_the_usual():
    spent = _flows({"2026-09-26": 100, "2026-09-19": 300})
    shown, usual = weeks(spent, spent, date(2026, 9, 1), date(2026, 9, 28), date(2026, 9, 28), date(2026, 9, 19))
    assert shown[-1].days == 3 and shown[-1].spent == 100 and usual == 300
    assert weeks({}, {}, date(2026, 9, 1), date(2026, 9, 2), date(2026, 9, 2), None)[1] is None
    assert week_start(date(2026, 9, 4)) == date(2026, 8, 29) and average_day(spent, date(2026, 9, 1), date(2026, 9, 10)) == 40


# ---------------------------------------------------------------- the screens
def _text(part: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|[\u2066\u2069]", " ", part))


def test_days_draws_usual_and_all_by_day_and_by_week(sample):  # noqa: F811
    c, clients = sample
    page = clients["phone"].get(AUGUST).text
    views = dict(re.findall(r'data-days-view="([^"]+)"[^>]*>(.*?)(?=<div class="rv-days-view"|<a class="rv-other rv-once")', page, re.S))
    assert list(views) == ["usual day", "all day", "usual week", "all week"]
    assert "a usual day 378" in _text(views["usual day"]) and "14k" not in views["usual day"]
    assert "most on 12 Aug 14,200" in _text(views["all day"]) and "14k" in views["all day"]
    assert "a usual week" in views["usual week"] and "29 Aug – 4 Sep" in _text(views["usual week"])
    assert "most in 8–14 Aug 16,482" in _text(views["all week"]) and "2,282" in views["usual week"]
    assert all(views[v].count('class="cal-once"') == 1 for v in ("usual day", "all day"))
    assert "One-off 14,200" in _text(page[page.index("rv-once"):][:900])
    assert "rv-days" not in clients["pc"].get(AUGUST).text


@pytest.mark.parametrize("path", [AUGUST, "/spending/one-offs?month=2026-08", "/categories"])
def test_the_new_words_are_in_arabic(sample, path):  # noqa: F811
    c, clients = sample
    c.settings.set("locale", "ar")
    try:
        page = _text(clients["phone"].get(path).text)
        assert not re.search(r"a usual (day|week)|Biggest usual|It’s usual|Its spending is|One-off|most in", page)
        assert "معتاد" in page
    finally:
        c.settings.set("locale", "en")


def test_one_tap_in_the_sheet_puts_a_guess_right(c, bank):
    _daily(c, bank)
    fridge = _spend(c, bank, "2026-08-10", 9000, "Raya")
    app = create_app(c)
    mount_phone(app)
    client = TestClient(_as_phone(app))
    sheet = client.get("/spending/one-offs?month=2026-08").text
    assert sheet.index("Raya") < sheet.index("Biggest usual") < sheet.index("Kiosk")
    sent = {"transaction_id": fridge.id, "one_off": "0", "month": "2026-08"}
    saved = client.post("/spending/one-off", data=sent, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"] == AUGUST
    sheet = client.get("/spending/one-offs?month=2026-08").text
    assert sheet.index("Biggest usual") < sheet.index("Raya") and not _once(c)
    assert "msg=" in client.post("/spending/one-off", data=sent | {"transaction_id": "x"}, follow_redirects=False).headers["location"]
    shopping = c.categories.get_by_code("EXP.PERSONAL.SHOPPING")
    row = {"name": shopping.name, "direction": "OUT", "action": "save"}
    client.post(f"/categories/{shopping.id}/row", data=row | {"spending_kind": "one-off"})
    client.post(f"/categories/{shopping.id}/row", data=row)     # the PC's table does not ask: the answer stays
    assert c.one_offs.category_answer(shopping.id) is True
    client.post(f"/categories/{shopping.id}/row", data=row | {"spending_kind": "auto"})
    assert c.one_offs.category_answer(shopping.id) is None


def test_an_older_profile_upgrades_to_0103_and_keeps_its_records(monkeypatch, tmp_path):
    old, bundled = tmp_path / "migrations_102", migrator.MIGRATIONS_DIR
    old.mkdir()
    for path in bundled.glob("*.sql"):
        if int(path.name[:4]) <= 102:
            shutil.copy(path, old / path.name)
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", old)
    db = Database(tmp_path / "old.db")
    try:
        migrator.migrate(db)
        seed(db)
        before = [dict(r) for r in db.all("SELECT * FROM categories")]
        monkeypatch.setattr(migrator, "MIGRATIONS_DIR", bundled)
        assert migrator.migrate(db)[0] == "0103_one_off_answers (APPLIED)" and migrator.migrate(db) == []
        assert [dict(r) for r in db.all("SELECT * FROM categories")] == before
        assert db.scalar("SELECT COUNT(*) FROM one_off_answers") == 0
    finally:
        db.close()


def test_the_table_takes_one_subject_and_a_yes_or_no(c):
    for values in ("(NULL,NULL,1,'','')", "(1,1,1,'','')", "(NULL,1,2,'','')"):
        with pytest.raises(Exception, match='(?i)constraint'):
            with c.db.transaction():
                c.db.execute("INSERT INTO one_off_answers(transaction_id,category_id,one_off,created_at,updated_at) VALUES" + values)
    assert c.db.scalar("SELECT COUNT(*) FROM one_off_answers") == 0


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_the_switches_show_one_view_and_nothing_moves(tmp_path, monkeypatch, locale):
    """Usual or All, Days or Weeks: one view at a time, the box keeps its height, a saved tap comes back to the same card."""
    executable = require_chromium()
    from playwright.sync_api import sync_playwright

    from tools.look_check import open_sample
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", DAY)
    c = build(tmp_path / "days.db")
    host = open_sample(c, phone=True)
    c.settings.set("locale", locale)
    shown = """() => [...document.querySelectorAll('[data-days-view]')].filter(v => getComputedStyle(v).visibility === 'visible')
      .map(v => v.dataset.daysView)"""
    spills = """() => [...document.querySelectorAll('.rv-days-by button, .rv-weeks a, .rv-weeks span, .rv-once')]
      .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.innerText)"""
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=executable) as browser:
            context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            context.new_page().goto(host.launch_url)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(host.origin + "/birdview/expenses?period=month&month=2026-09")
            page.locator("[data-card=days-heading]").tap()
            page.locator("[data-card=days-heading][aria-current]").wait_for()
            tall = page.locator(".rv-swipe").bounding_box()["height"]
            seen = [page.evaluate(shown)]
            for pick in ("all", "week", "usual"):
                page.locator(f"[data-days-pick={pick}]").tap()
                seen.append(page.evaluate(shown))
                assert page.locator(".rv-swipe").bounding_box()["height"] == tall
            assert seen == [["usual day"], ["all day"], ["all week"], ["usual week"]]
            for width in (390, 320):
                page.set_viewport_size({"width": width, "height": 844})
                assert page.evaluate(spills) == [] and page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator(".rv-once").tap()
            page.locator("#app-popup form[action='/spending/one-off'] button").last.tap()
            page.locator("#app-popup").wait_for(state="hidden")
            page.locator("[data-card=days-heading][aria-current]").wait_for()
            assert page.evaluate(shown) == ["usual week"] and not errors
            assert c.db.scalar("SELECT COUNT(*) FROM one_off_answers WHERE one_off=1") == 1
    finally:
        host.stop()
        c.db.close()

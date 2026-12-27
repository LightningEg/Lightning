"""3AY6: Home. Always today; the Safe to spend hero, To do (three rows, one action each), Latest five, This month;
and the five states (first run, catch-up, payday, overspent, calm) each lead with what they should."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import home
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        patch.setenv("LIGHTNING_TODAY", "2026-10-04")
        c = build(tmp_path_factory.mktemp("home") / "t.db")
        load_mohab_2026(c)
        yield c, patch
        c.db.close()


def _on(sample, day):
    c, patch = sample
    patch.setenv("LIGHTNING_TODAY", day)
    return c, date.fromisoformat(day)


def test_an_empty_profile_is_the_first_run_with_no_hero(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "empty.db")
    screen = home.build(c, date(2026, 10, 4))
    assert screen.state == "first_run" and screen.safe is None
    c.account_flows.open_account("CIB Current", "BANK", "2026-10-04", "15000")
    assert dict(home.build(c, date(2026, 10, 4)).steps) == {"account": True, "payday": False, "payment": False}
    c.db.close()


# r41: on payday "Salary arrived · Share it out" is To do's first row (guideline C13); bills lead on other days.
@pytest.mark.parametrize("day,state,first", [("2026-10-02", "payday", "payday"), ("2026-10-04", "calm", "bill"),
                                              ("2026-10-11", "catch_up", "bill")])
def test_the_state_follows_the_day_and_to_do_leads_with_bills(sample, day, state, first):
    screen = home.build(*_on(sample, day))
    assert screen.state == state
    assert len(screen.todo) <= home.TODO_SHOWN and screen.todo[0].kind == first
    assert all(row.action for row in screen.todo)  # one action each
    if state == "payday":
        assert any(row.kind == "payday" for row in screen.todo)


def test_catch_up_names_the_stale_bills_and_calm_does_not(sample):
    assert home.build(*_on(sample, "2026-10-11")).catch_up.stale_bills >= 1
    assert home.build(*_on(sample, "2026-10-04")).catch_up.stale_bills == 0


def test_an_overspent_day_has_a_negative_hero_and_says_so(sample, monkeypatch):
    c, day = _on(sample, "2026-10-04")
    real = home.ReviewInbox

    class Short(real):
        def items(self, on, **kw):
            out = super().items(on, **kw)
            self.forecast = SimpleNamespace(safe_to_spend=-1200, expected_by_payday=-1200, next_income_date=self.forecast.next_income_date,
                                            payday_source="salary", income_before_payday=0, income_before_payday_items=(),
                                            safe_to_spend_parts=self.forecast.safe_to_spend_parts,
                                            safe_to_spend_working=self.forecast.safe_to_spend_working,
                                            payments_before_income_total=self.forecast.payments_before_income_total,
                                            due_before_payday=self.forecast.due_before_payday)
            return out
    monkeypatch.setattr(home, "ReviewInbox", Short)
    screen = home.build(c, day)
    assert screen.state == "overspent" and screen.safe < 0


def _page(sample, day="2026-10-04"):
    c, _ = _on(sample, day)
    app = create_app(c)
    mount_phone(app)
    return TestClient(app).get("/home")


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_the_page_answers_first_then_what_waits_the_month_what_comes_and_latest(sample):
    """V2 (owner's mockup, 2026-12-23): everyday money a day leads; the ladder (Cash and banks, Free cash, Safe to spend)
    is one sum in the sheet its card opens; Cash and banks stands beside Safe to spend (owner, 2026-12-24); then Waiting for
    you, Latest, and the swipe box with Until payday and Coming up."""
    c, day = _on(sample, "2026-10-04")
    screen = home.build(c, day)
    html = _page(sample).text
    assert (html.index('id="home-hero"') < html.index('data-fig="cash_in_accounts"') < html.index('data-fig="safe_to_spend"')
            < html.index('id="todo-heading"') < html.index('id="latest-heading"') < html.index('id="until-heading"')
            < html.index('id="ahead-heading"'))
    assert f"{screen.per_day:,.0f}" in _text(html.split('class="rv-hero"', 1)[1].split("</p>", 1)[0])
    assert f"Safe to spend {screen.safe:,.0f}" in _text(html) and "/plan/afford" in html
    todo = _text(html.split('id="todo-heading"', 1)[1].split("</section>", 1)[0])
    assert "Landlord" in todo and re.search(r"Pay [\d,]+", todo)


def test_the_answer_and_what_waits_hold_at_most_ten_figures(sample):
    html = _page(sample).text
    parts = ["<p " + html.split('class="rv-hero"', 1)[1].split("</p>", 1)[0], "<p " + html.split('class="rv-hello"', 1)[1].split("</p>", 1)[0], "<h2 " + html.split('id="todo-heading"', 1)[1].split("</section>", 1)[0]]
    text = re.sub(r"<svg.*?</svg>", " ", " ".join(parts), flags=re.S)
    text = re.sub(r"</summary>.*?</details>", " ", text, flags=re.S)   # a group's rows show once it is opened
    text = re.sub(r"<[^>]+>", " ", text)
    months = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
    text = re.sub(rf"\d{{4}}-\d\d-\d\d|\b\d{{1,2}} (?:{months})\b(?: \d{{4}})?", " ", text)  # dates (1 Nov) are not figures
    figures = re.findall(r"\d[\d,]*(?:\.\d+)?(?!\d)(?!\s*(?:days?|bills?|more|items?))", text)  # amounts, not counts of days
    assert len(figures) <= 10 and not any("." in f for f in figures), (figures, text)


def test_home_ends_within_two_screens(sample):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    c, _ = _on(sample, "2026-10-04")
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-home-session", csrf="test-home-csrf")
    app = create_app(c)
    mount_phone(app)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}
    gate = SessionGate(app, session)
    gate.phone = True
    host = Host(lambda cfg: Guard(gate, cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
                page = browser.new_page(viewport={"width": 412, "height": 915}, is_mobile=True, has_touch=True)
                page.goto(host.launch_url)
                page.goto(host.origin + "/home")
                page.wait_for_selector("[aria-labelledby=latest-heading] .phone-txn")
                # V2 (owner's mockup, 2026-12-23): five sheets, 1,870 px at 844 in the mockup; the last ends within
                # two and a half screens above the tab bar, and what waits for you starts on the first.
                above_tabs = page.evaluate("document.querySelector('.phone-tabbar').getBoundingClientRect().top")
                end = page.evaluate("document.querySelector('.rv-swipe').getBoundingClientRect().bottom + scrollY")
                assert end <= 2.5 * above_tabs, (end, above_tabs)
                first = page.evaluate("document.querySelector('[aria-labelledby=todo-heading] .rv-row').getBoundingClientRect().bottom")
                assert first < above_tabs, first
    finally:
        host.stop()


def test_every_home_sentence_has_an_arabic_form():
    from lightning.ui.i18n import translate
    for key in ("Home", "Three steps to your first answer", "Your salary account", "Your payday", "Your first payment",
                "Salary arrived", "{n} days not recorded", "1 bill long overdue", "{n} bills long overdue",
                "Everyday budget: about {amt} a day.", "Everyday budget: about {amt} a day for {n} days.",
                "Pay", "Catch up", "Sort", "To do", "Open"):
        assert translate(key, "ar") != key, key


def test_add_sheet_returns_to_its_slot_and_offers_bills(sample):
    """3AY7: the Add slot carries the page it was opened from; the sheet says Move, and Pay a bill lists what is due."""
    c, _ = _on(sample, "2026-10-04")
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    home = client.get("/home").text
    assert "/accounts/add-transaction?return_to=/home" in home
    from test_phone_capture import _phone
    sheet = _phone(c).get("/accounts/add-transaction?return_to=/home").text
    assert "phone-pay-bill" in sheet and ">Transfer<" in sheet   # IV-11M4 (mockup v2.0): Expense, Income, Transfer
    bills = client.get("/add/bills?return_to=/home")
    assert bills.status_code == 200 and "/plan/items/" in bills.text


def test_every_to_do_row_has_a_figure_and_a_verb_and_the_hero_says_a_day(sample):
    """IV-11E (guideline C11.1): a To do row is the thing's name, its figure (an amount or a count), when, and one verb
    that says what happens, never "Review"; the hero's line is about how much a day, Budget's own figure (BV-12A)."""
    from lightning.planning import bill_state
    from lightning.workflows.todo import todo_rows
    c, day = _on(sample, "2026-10-04")
    inbox = home.ReviewInbox(c)
    items = inbox.items(day)
    bills = bill_state.open_bills(c.planning, day, bill_state.SOON_DAYS)
    rows = todo_rows(c, day, bills, items, bill_state.catch_up(c, day, bills), paid_today=True)
    assert len(rows) >= 8
    for row in rows:
        assert row.action and row.action != "Review", row
        assert row.amount is not None or row.count is not None or row.days is not None, row
    screen = home.build(c, day)
    assert screen.todo and all(r.action != "Review" for r in screen.todo)
    html = _page(sample).text
    assert "a day" in _text(html.split('class="rv-hero"', 1)[1].split("</p>", 1)[0])
    section = html.split('id="todo-heading"', 1)[1].split("</section>", 1)[0]
    shown = section.split('class="rv-row')[1:]
    assert len(shown) >= len(screen.todo)
    for row in shown:
        text = _text("<" + row)
        assert re.search(r"\d", text) and "Review" not in text, text


def test_days_not_recorded_is_a_to_do_row_not_the_hero_line(sample):
    """IV-11E: catch-up says how many days in To do; the hero keeps its figure a day."""
    screen = home.build(*_on(sample, "2026-10-11"))
    assert screen.state == "catch_up" and screen.per_day is not None
    html = _page(sample, "2026-10-11").text
    head = _text(html.split('class="rv-hero"', 1)[1].split("</header>", 1)[0])
    assert "not recorded" not in head and "a day" in head
    assert "not recorded" in _text(html.split('id="todo-heading"', 1)[1].split("</section>", 1)[0]) or screen.todo_total > len(screen.todo)


def test_the_payday_meter_reads_budgets_own_everyday_figures(sample):
    """IV-11D1 (C06.1): under Safe to spend, everyday money gone (fill) against the pace by today (tick), from the same
    EverydayBudget the hero's line and Budget read; rose only when Budget says spending is ahead of its pace."""
    c, day = _on(sample, "2026-10-04")
    e = c.forecaster.everyday("2026-10", day)
    meter = home.build(c, day).meter
    assert meter is not None and e.everyday_plan > 0
    assert meter.spent == round(float(min(e.everyday_spent / e.everyday_plan, 1) * 100), 1)
    assert meter.pace == round(float(min(e.pace / e.everyday_plan, 1) * 100), 1)
    assert meter.ahead == (e.pace_gap > 0)
    card = _text(_page(sample).text.split('id="until-heading"', 1)[1].split("</section>", 1)[0])   # V2: the line until payday
    assert f"{e.everyday_left:,.0f}" in card
    assert ("more than" in card) == meter.ahead


def test_no_meter_without_a_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "empty.db")
    assert home.build(c, date(2026, 10, 4)).meter is None
    c.db.close()


def test_see_all_lists_every_to_do_row_and_home_links_to_it(sample):
    """IV-3AY14: /todo lists every row todo_rows returns, in order; Home's See all opens it, not the PC's Needs you."""
    from lightning.workflows import todo
    c, day = _on(sample, "2026-10-04")
    rows = todo.build(c, day).rows
    screen = home.build(c, day)
    assert len(rows) == screen.todo_total and rows[:2] == screen.todo[:2]
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    page = client.get("/todo")
    assert page.status_code == 200
    body = page.text[page.text.index('phone-todo"'):]   # the list card, after the hero (polish 2026-11-25)
    assert body.count('class="todo-item"') == len(rows)
    for r in rows:
        page_of, _, anchor = r.href.replace("&", "&amp;").partition("#")   # a page's link also carries its way back
        assert page_of in body and (not anchor or f"#{anchor}" in body)
    if screen.todo_total > len(screen.todo):
        assert 'href="/todo"' in client.get("/home").text
    assert 'href="/needs-you"' not in client.get("/home").text


def test_to_do_puts_needs_review_first_and_suggestions_below_with_the_count_unchanged(sample):
    """IV-11P (r40 F5): imports, receipts and interest to match are Needs review, offers are Suggestions below; the
    lead counts what needs the person, as Home does (owner, 2026-12-27)."""
    from lightning.workflows import todo
    c, day = _on(sample, "2026-10-04")
    rows = todo.build(c, day).rows
    review = [r for r in rows if r.group == "review"]
    offers = [r for r in rows if r.group == "suggestion"]
    assert review and offers and rows == tuple(review + offers)
    assert {r.action for r in review} >= {"Pay", "Finish"} and {r.action for r in review} & {"Confirm", "Check"}  # IV-11S: interest in plain words
    assert {"Make it a bill", "Top up", "Plan less"} <= {r.action for r in offers}
    assert all(r.group == "review" for r in home.build(c, day).todo)
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    for locale, heads in (("en", ("Needs review", "Suggestions")), ("ar", ("محتاج مراجعة", "اقتراحات"))):
        assert client.post("/settings/locale", data={"locale": locale}, follow_redirects=False).status_code == 303
        text = client.get("/todo").text
        lead = text.split('class="phone-lead">', 1)[1].split("<", 1)[0].strip()
        assert lead in (str(len(review)), str(len(review)).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")))
        assert text.index(heads[0]) < text.index(heads[1])
        between = text.split('id="todo-review"', 1)[1].split('id="todo-offers"', 1)[0]
        assert between.count('class="todo-item"') == len(review)
    client.post("/settings/locale", data={"locale": "en"}, follow_redirects=False)  # the sample is shared


def test_over_plan_leaves_nothing_and_says_by_how_much(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    bank, food = setup[0]["cib"].id, setup[1]["EXP.PERSONAL.FOOD"].id
    c.budgets.set_budget(food, "2026-10", "100", schedule=c.schedules.view())
    c.planning.create(kind="INCOME", name="Salary", amount="1000", frequency="MONTHLY", start_date="2026-10-25")
    c.transactions.record_outflow("2026-10-04", bank, "150", food)
    app = create_app(c)
    mount_phone(app)
    page = TestClient(app).get("/home").text
    left = _text(page.split('id="until-heading"', 1)[1].split("</section>", 1)[0])
    assert " 0 " in left and "more than an even pace" in left   # nothing left, and by how much it went too fast


def test_the_ladder_adds_up_step_by_step(sample):
    """Owner proposal 2026-11-25: Cash and banks is where Free cash starts (Spendable cash, with any holding counted
    as cash), its rows add up to it, Free cash's working starts from it, and Safe to spend's working starts from Free
    cash. No step needs a catch-all row."""
    c, day = _on(sample, "2026-10-04")
    screen = home.build(c, day)
    position = c.position.at(day)
    assert screen.accounts_total == position.spendable_cash
    assert sum((a["balance"] for a in screen.accounts), Decimal(0)) == screen.accounts_total
    assert screen.free_working.rows[0].amount == screen.accounts_total
    assert screen.free_working.sum == screen.free_cash == position.free_cash
    assert screen.working.rows[0].amount == screen.free_cash and screen.working.total == screen.safe


def test_home_welcomes_you_by_the_name_you_chose_else_the_profile_name(sample):
    """Owner, 2026-11-25: Settings' name leads; empty, Home uses the profile's own name; a long name is cut to fit."""
    c, day = _on(sample, "2026-10-04")
    assert home.build(c, day, "Mohab").name == "Mohab"
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    client.post("/settings/name", data={"name": "  Mo   Salah  "}, follow_redirects=False)
    assert c.settings.get("display_name") == "Mo Salah"
    assert home.build(c, day, "Mohab").name == "Mo Salah"
    page = client.get("/home").text
    assert "<bdi>Mo Salah</bdi>" in page.split('class="rv-hello"', 1)[1].split("</p>", 1)[0] and "payday in" in page
    client.post("/settings/name", data={"name": "x" * 90}, follow_redirects=False)
    assert len(home.build(c, day).name) == home.NAME_LONGEST
    client.post("/settings/name", data={"name": ""}, follow_redirects=False)
    assert home.build(c, day, "Mohab").name == "Mohab"


def test_a_bill_is_paid_from_home_and_comes_back_to_it(sample):
    """Owner, 2026-11-25: Pay a bill in two taps. V2: a bill that is due waits at the top of Home with its Pay button, the
    next ones are in Coming up, and each payment comes back to Home; the whole list is one link away, in Plan."""
    c, day = _on(sample, "2026-10-04")
    screen = home.build(c, day)
    html = _page(sample).text
    coming = html.split('id="ahead-heading"', 1)[1].split("</section>", 1)[0]
    assert len(screen.ahead_rows) > 0 and coming.count("%2Fhome") >= len(screen.ahead_rows)
    assert 'href="/plan"' in coming
    assert not {r.name for r in screen.ahead_rows} & {r.subject for r in screen.todo if r.kind == "bill"}   # a bill is asked for once


def test_certificate_interest_reads_as_the_job_in_plain_words(sample):
    """IV-11S (r51 P5): not "2 to match / Match" but what happened and what to do: the interest arrived, Confirm (or,
    with no bank receipt found yet, Check); the row opens the certificate page at its interest section."""
    from lightning.ui.i18n import translate
    from lightning.workflows import todo
    c, day = _on(sample, "2026-10-04")
    rows = [r for r in todo.build(c, day).rows if r.href.endswith("#interest-receipts")]
    assert rows and all(r.action in ("Confirm", "Check") and "interest" in r.when and "match" not in r.when for r in rows)
    for r in rows:
        assert translate(r.when, "ar") != r.when and translate(r.action, "ar") != r.action


def test_dismiss_and_restore_todos_without_changing_entries(c, monkeypatch):
    from lightning.workflows.todo import build as todo
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    load_mohab_2026(c)
    day = date(2026, 10, 4)
    app = create_app(c)
    mount_phone(app)
    client = TestClient(app)
    count = c.db.scalar("SELECT COUNT(*) FROM transactions")
    initial = todo(c, day).rows
    assert initial
    for row in initial:
        response = client.post("/todo/visibility", data={"action": "dismiss", "key": row.key, "back": "/home"})
        assert response.status_code == 200
    assert not home.build(c, day).todo and not todo(c, day).rows
    assert "Dismissed reminders" in response.text
    assert todo(c, day).dismissed == initial
    response = client.post("/todo/visibility", data={"action": "restore", "key": initial[0].key})
    assert response.status_code == 200
    assert home.build(c, day).todo == (initial[0],)
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == count


def test_what_waits_is_grouped_and_every_row_is_in_one_group(sample):
    """Owner, 2026-12-27: never a warning for each thing. Bills say how many, how many are late and what they come to."""
    from lightning.workflows import todo
    c, day = _on(sample, "2026-10-04")
    listed = todo.build(c, day)
    groups = listed.review_groups + listed.idea_groups
    assert sorted(r.key for g in groups for r in g.rows) == sorted(r.key for r in listed.rows)
    assert len({g.topic for g in listed.review_groups}) == len(listed.review_groups) <= 5 >= len(listed.idea_groups)
    bills = next(g for g in groups if g.topic == "bill")
    assert bills.amount == sum(r.amount for r in bills.rows) and bills.late == sum(r.late > 0 for r in bills.rows)
    section = _text(_page(sample).text.split('id="todo-heading"', 1)[1].split("</section>", 1)[0])
    assert "Bills to pay" in section and f"{bills.amount:,.0f}" in section and f"{len(listed.ideas)} ideas can wait" in section
    assert "Make it a bill" not in section


def test_safe_to_spend_opens_on_its_answer_and_says_each_step_once(sample):
    c, day = _on(sample, "2026-10-04")
    screen = home.build(c, day)
    panel = _page(sample).text.split('class="phone-sheet-panel"', 1)[1].split("</header>", 1)[0]
    text = _text(panel.split('class="rv-pill', 1)[0])
    assert panel.index('class="rv-answer"') < panel.index("Cash and banks")
    assert text.count("Cash and banks") == 1 and text.count("Free cash") == 1
    one = screen.safe_sum
    assert one.start.amount + sum(r.amount for r in one.before) == one.middle.amount
    assert one.middle.amount + sum(r.amount for r in one.after) == round(screen.safe)


def test_everyday_money_used_up_leads_with_safe_to_spend(c, setup, monkeypatch):
    """Owner, 2026-12-27: "0 a day" beside a Safe to spend of thousands said two things at once."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    bank, food = setup[0]["cib"].id, setup[1]["EXP.PERSONAL.FOOD"].id
    c.budgets.set_budget(food, "2026-10", "100", schedule=c.schedules.view())
    c.planning.create(kind="INCOME", name="Salary", amount="1000", frequency="MONTHLY", start_date="2026-10-25")
    c.transactions.record_outflow("2026-10-04", bank, "150", food)
    screen = home.build(c, date(2026, 10, 4))
    assert screen.everyday_used_up and screen.safe > 0
    app = create_app(c)
    mount_phone(app)
    head = _text(TestClient(app).get("/home").text.split('class="rv-head"', 1)[1].split("</header>", 1)[0])
    assert f"{screen.safe:,.0f}" in head and "Used up" in head and "a day" not in head

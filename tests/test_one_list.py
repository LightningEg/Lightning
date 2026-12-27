"""IV-11AR: To do is the one list. Needs you, its groups, the Weekly review and Activity's To review held the same things
with four different counts (13, 18, 18 and 7 on the sample)."""
import html
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from lightning.workflows import todo
from lightning.workflows.review import ReviewInbox, consequence_of

DAY = date(2026, 10, 20)


def _client(c, phone: bool):
    app = create_app(c)
    if phone:
        mount_phone(app)

    async def surface(scope, receive, send):
        scope.setdefault("state", {})["phone"] = phone
        await app(scope, receive, send)
    return TestClient(surface)


@pytest.fixture
def sample(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    load_mohab_2026(c)
    return c


def test_every_page_shows_the_same_count(sample):
    """The PC counts every row; the phone counts what needs the person, on every screen, and its ideas apart (owner, 2026-12-27)."""
    listed_all = todo.build(sample, DAY)
    every, count = len(listed_all.rows), len(listed_all.review)
    assert every == 14 and 0 < count < every
    phone, pc = _client(sample, True), _client(sample, False)
    assert f'class="phone-lead">{count} ' in phone.get("/todo").text
    assert f"1 of {count}" in phone.get("/todo/cards").text
    assert f"<span>To do</span><b>{count}</b>" in phone.get("/activity").text
    waiting = phone.get("/home").text.split('id="todo-heading"', 1)[1].split("</section>", 1)[0]   # V2: Home's Waiting for you
    assert re.search(rf">{count}<", waiting.split('class="rv-row', 1)[0]), waiting[:400]
    assert f"{every - count} ideas can wait" in waiting
    assert f"To do <span>· {every}</span>" in pc.get("/").text
    listed = pc.get("/todo").text
    assert listed.count('class="todo-what"') == every
    assert f"· {count}</span>" in listed and f"· {every - count}</span>" in listed


@pytest.mark.parametrize("phone", [False, True])
def test_the_old_lists_open_this_one(sample, phone):
    client = _client(sample, phone)
    for old in ("/needs-you", "/needs-you/payments", "/review") + (("/activity?tab=review",) if phone else ()):
        assert client.get(old).url.path == "/todo", old


def test_the_cards_walk_the_same_rows_and_hide_is_the_row_s_x(sample):
    phone, rows = _client(sample, True), todo.build(sample, DAY).review
    seen = []
    for i in range(len(rows)):
        page = phone.get(f"/todo/cards?i={i}").text
        seen.append(re.sub(r"<button.*?</button>|<[^>]+>", "", re.search(r'id="card-heading">(.*?)</h2>', page, re.S).group(1)).strip())
    assert [html.unescape(name) for name in seen] == [row.subject or "20 days not recorded" for row in rows]
    assert 'href="/todo/cards?i=0">Skip<' in phone.get(f"/todo/cards?i={len(rows) - 1}").text    # the last leads round
    here = "http://testserver/todo/cards?i=0"
    after = phone.post("/todo/visibility", data={"key": rows[0].key, "action": "dismiss"}, headers={"referer": here})
    assert after.url.path == "/todo/cards" and f"1 of {len(rows) - 1}" in after.text and "20 days not recorded" in after.text
    assert todo.build(sample, DAY).dismissed == (rows[0],)
    for row in rows[1:]:
        todo.set_dismissed(sample, DAY, row.key, True)
    ideas = todo.build(sample, DAY).rows   # nothing needs the person: the ideas come
    assert ideas and f"1 of {len(ideas)}" in phone.get("/todo/cards").text
    for row in ideas:
        todo.set_dismissed(sample, DAY, row.key, True)
    assert phone.get("/todo/cards").url.path == "/todo"


@pytest.mark.parametrize("phone", [False, True])
def test_a_job_done_on_its_page_comes_back_to_the_place_it_was_opened_from(sample, phone):
    """A bill paid from the PC's list or from a card lands there again, with its message."""
    client = _client(sample, phone)
    row = next(r for r in todo.build(sample, DAY).rows if r.kind == "bill")
    page = client.get(row.href).text
    fields = dict(re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', page)) | {"action": "record"}
    fields["account_id"] = str(next(a.id for a in sample.accounts.list() if a.name == "CIB Payroll"))
    came = "/todo/cards?i=0" if phone else "/todo"
    done = client.post(row.href, data=fields, headers={"referer": "http://testserver" + came})
    assert done.url.path == came.split("?")[0] and "WE Internet" in done.text
    assert row.key not in {r.key for r in todo.build(sample, DAY).rows}


def test_accounts_waiting_for_one_rate_are_one_row(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", DAY.isoformat())
    c.currencies.register("USD")
    c.fx.save("USD", "2026-05-01", "50")
    for name in ("Dollar savings", "Dollar cash"):
        c.account_flows.open_account(name, "BANK", "2026-05-01", "100", currency="USD", opening_balance_date="2026-05-01")
    rows = [r for r in todo.build(c, DAY).rows if r.currency]
    assert [(r.subject, r.action) for r in rows] == [("Add the dollar rate", "Add")]
    assert "Dollar savings" in rows[0].since and "Dollar cash" in rows[0].since
    assert "Needed for" in _client(c, False).get("/todo").text


def test_the_reason_sits_behind_the_question_mark(sample):
    row = next(r for r in todo.build(sample, DAY).rows if r.why)
    assert row.subject == "This month's plan"
    for waiting in todo.build(sample, DAY).review:   # the phone's cards reach the ideas once nothing needs the person
        todo.set_dismissed(sample, DAY, waiting.key, True)
    for client, path in ((_client(sample, False), "/todo"),
                         (_client(sample, True), f"/todo/cards?i={todo.build(sample, DAY).rows.index(row)}")):
        page = html.unescape(client.get(path).text)
        assert f'data-tip="{row.why}"' in page and row.why not in re.sub(r'data-tip="[^"]*"', "", page)


def test_every_item_has_one_consequence(sample):
    items = ReviewInbox(sample).items(DAY)
    assert items and all(item["consequence"] == consequence_of(item) for item in items)
    of = {item["label"]: item["consequence"] for item in items}
    assert of["Bill due: WE Internet"] == "risk" and of["Imported activity needs a decision"] == "unreconciled"


def test_the_overview_s_verb_is_rose_only_when_money_is_late_or_due(sample):
    """IV-3AM O2: strong rose means a problem (guideline A03)."""
    pc = _client(sample, False)
    strip = lambda: pc.get("/").text.split('<section class="needs"', 1)[1].split("</section>", 1)[0]
    assert "WE Internet" in strip() and 'needs-act is-risk">Pay<' in strip()
    for row in todo.build(sample, DAY).rows:
        if row.kind in ("bill", "catch_up"):
            todo.set_dismissed(sample, DAY, row.key, True)
    assert "vodafone-october.csv" in strip() and 'needs-act">Finish<' in strip()


def test_hiding_a_bill_does_not_pay_it(sample):
    owed = sample.planning.what_you_owe(DAY).bills_due_items
    row = next(r for r in todo.build(sample, DAY).rows if r.kind == "bill")
    todo.set_dismissed(sample, DAY, row.key, True)
    assert owed and sample.planning.what_you_owe(DAY).bills_due_items == owed


@pytest.mark.parametrize("phone", [False, True])
def test_reminders_are_switched_in_settings(sample, monkeypatch, phone):
    """The switch lived on the Weekly review page, which is gone."""
    monkeypatch.setenv("LIGHTNING_REMINDER_SCHEDULE", str(sample.data_dir / "test-reminder-schedule.json"))
    client = _client(sample, phone)
    switch = lambda: re.search(r'<input id="reminders-on"[^>]*>', client.get("/settings").text).group(0)
    assert "checked" not in switch()
    assert client.post("/reminders/settings", data={"enabled": "1"}).url.path == "/settings"
    assert "checked" in switch() and sample.settings.get("reminders_enabled") == "1"
    client.post("/reminders/settings", data={})
    assert "checked" not in switch()


def test_a_save_stays_a_save_when_the_list_cannot_be_read_after_it(sample, monkeypatch):
    from lightning.ui import from_todo
    client, page = _client(sample, False), "/plan/reserves?return_to=/todo"
    answers = iter([{("other", "Emergency fund")}])

    def read_once(c, path):
        try:
            return next(answers)
        except StopIteration:
            raise ValueError("history cannot be read")
    monkeypatch.setattr(from_todo, "jobs", read_once)
    done = client.post("/reminders/settings", data={"enabled": "1"}, headers={"referer": "http://testserver" + page},
                       follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"].startswith("/settings")


def test_the_x_works_the_list_out_before_its_transaction(sample, monkeypatch):
    """Inside a transaction the request's memo is off: the X took four seconds on an encrypted profile and looked dead."""
    build, inside = todo.build, []

    def spy(c, day):
        inside.append(c.db.conn.in_transaction)
        return build(c, day)
    monkeypatch.setattr(todo, "build", spy)
    row = build(sample, DAY).rows[0]
    todo.set_dismissed(sample, DAY, row.key, True)
    assert row in build(sample, DAY).dismissed
    todo.set_dismissed(sample, DAY, row.key, False)
    assert row in build(sample, DAY).rows and inside == [False, False]


def test_a_second_x_pressed_meanwhile_keeps_the_first(sample, monkeypatch):
    build = todo.build
    first, second = build(sample, DAY).rows[:2]

    def slow(c, day):
        shown = build(c, day)
        monkeypatch.setattr(todo, "build", build)
        todo.set_dismissed(c, day, first.key, True)     # saved after the second X read its list
        return shown
    monkeypatch.setattr(todo, "build", slow)
    todo.set_dismissed(sample, DAY, second.key, True)
    assert {first.key, second.key} <= {row.key for row in build(sample, DAY).dismissed}


def test_budget_s_dismiss_reads_the_inbox_before_its_transaction(sample, monkeypatch):
    inbox, read, inside = ReviewInbox(sample), ReviewInbox.items, []
    item = inbox.items(DAY)[0]

    def spy(self, *args, **kwargs):
        inside.append(self.c.db.conn.in_transaction)
        return read(self, *args, **kwargs)
    monkeypatch.setattr(ReviewInbox, "items", spy)
    inbox.decide_all([item["review_id"]], "reviewed", DAY)
    assert inside and not any(inside)
    assert item["review_id"] not in {i["review_id"] for i in inbox.items(DAY)}

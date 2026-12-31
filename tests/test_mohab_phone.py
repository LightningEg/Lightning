"""Mohab's year on the phone: the same year as tests/test_mohab_year.py, lived through the phone app's screens
(guideline Part C). Every page renders in the phone frame, and where the phone's way differs from the PC's
he takes the phone's way: the add button and its sheet for a row, Select for several rows, ⋯ for the rarer
account actions, the tab bar for an account the PC lists in its sidebar.

What this checks: the whole year can be lived on the phone with no dead end (2026-10-06 audit: no CDs, no
buy or sell, no refund, no first plan, no budget limits, no delete, no selecting rows), every screen he
meets is in the phone frame, and the phone answers his questions. Where the phone's way differs from the
PC's, DETOURS names it; a new difference fails here until it is a deliberate phone way and added there."""
from __future__ import annotations

import html
import json
import os
import re
from collections import Counter
from decimal import Decimal
from datetime import datetime, time, timezone

import pytest

import screens
from lightning.bootstrap import build
from lightning.core import dates
from lightning.ui.phone.router import mount_phone
from test_mohab_year import Mohab, _live_the_year

# The PC's link or button -> the phone's taps. A step starting with "/" opens that page; with "?" it is
# typed into the page's search box; anything else is tapped on the page.
DETOURS = {
    "Add account": ("Money", "Add an account"),                     # the PC's sidebar +; Money's own pill (V2)
    "Held for others": ("Money", "Cash and banks", "Held for others"),   # an Accounts tab; Transactions opens on this month
    "Change the plan": ("Edit limits",),
    "Edit": ("Change the amount set aside",),                      # Reserves prints the fund's amount once, on its meter (IV-11T)
    "Change ownership": ("Whose money is it?",),                   # the phone asks it as a question (IV-11AN4)
    "Add rule": ("Add a rule",),                                   # the button under the list, not a corner link (IV-11AM2)
    "Upcoming": ("Coming up", "Calendar"),                         # behind the list of bills (V2)
    "Limits": ("Plan", "Coming up", "Recurring", "Financial health"),           # V2: the fixed costs' share of income opens Financial healthoming up's Before payday card: Calendar (IV-11M6)                             # Budget's track: Categories, Spending, Edit plan (IV-11M5)
    "Accounts": ("Money", "Cash and banks"),                       # Money's first sheet opens every account (V2)
    "Recurring": ("Coming up", "Recurring"),                       # below the list of payments (owner, 2026-12-28)
    "Loans": ("Coming up", "Recurring", "Loans"),                               # Plan opens on its answer; its tabs are on the pages below (V2)
    "Cash planning": ("Plan",),                                    # the Plan slot is Cash planning (IV-11M1); Money no longer repeats it (IV-11R)
    "Investments": ("Money", "Invested"),
    "Financial health": ("Plan", "Coming up", "Recurring", "Financial health"),
    "Add transaction": ("Add",),
    "Settings": ("Money", "Settings"),                             # ⚙ in every page's app bar (C03.2)
    "Investment list": ("Settings", "Investment list"),            # ⚙ on Investments: that page's own settings lead Settings (C03.2)
    "Health": ("Plan", "Coming up", "Recurring", "Financial health"),                       # the Overview opens on its answer, no tab row
    "Budget": ("Plan", "Budget"),                      # its box on Plan (owner, 2026-12-28)
    "Safety": ("Plan", "Set aside"),                               # Plan's third sheet (V2)
    "Currencies": ("Money", "Invested", "Update prices", "Currencies"),                         # Prices' own row
    "NBE 3-year certificate": ("/money/accounts", "NBE 3-year certificate"),  # the PC lists accounts in its sidebar
    "Gold at home": ("/money/accounts", "Gold at home"),
    "Family flat (my share)": ("/money/accounts", "Family flat (my share)"),
    "Import statement": ("Import a statement",),                        # behind the account's ⋯
    "Loans still to pay": ("Money", "What you owe"),  # Money's fourth sheet, with its figure (V2)
    "Data checks": ("/settings", "Data checks"),                  # from a settings sheet: Settings, then the tab
    "Categories": ("/settings", "Categories"),
    "Rules": ("/settings", "Rules"),
    "#Eid": ("?q=%23eid",),                                       # a note's tag: typed into the search
    "See them": ("What changed this month?", "Interest and dividends"),   # the bar of What changed that opens the same list
    "COMI": ("What you hold", "COMI"),                             # past the biggest three (V2)
    "Invesco NASDAQ 100 ETF": ("QQQM",),                          # a row has room for the ticker (owner, 2026-12-28)
    "Planner": ("Invest new money",),                              # the page's first button (V2)
    "Prices": ("Update prices",),
    "Zakat": ("Money", "Zakat"),                                  # Money's places, when Zakat is on
    "Transactions": ("Money", "Every payment and transfer"),       # Money's More: Activity lists them
    "View CDs": ("Open certificates",),                            # an account of certificates, in the phone's words
    "Set a plan for September 2026": ("/budget?month=2026-09",),  # the budget that sets itself is ready to keep (owner, 2026-12-26)
    "Open gam'eya": (),                                            # Money's gam'eya row opens the circle itself (IV-11Z, r57)
}
# Home names no account (3AY6): the accounts the PC lists in its sidebar are reached through Money, then its Accounts
# page (3AY10), which lists every balance.
VIA_CASH_YOU_OWN = "Cash you own"
# The Overview's period report (how did my year go?) has no phone screen yet: Home is always today (3AY6, D2).
OVERVIEW_REPORT = "Overview report"
# Home's To do shows three rows; See all opens the whole list.
TODO_SEE_ALL = "To do: See all"
BROKER_ROWS = "Everything in this account"
# Sections without a tab-bar slot (phone overhaul 2026-10-22): their taps go through More.
MOVED = {"Accounts", "Cash planning", "Investments", "Financial health", "Health", "Spending", "Currencies", "Settings"}
# The phone's Choose period sheet (phone overhaul 2026-10-22) names the PC's period buttons in words.
BUTTONS = {"Create plan": "Keep this budget",
           "Post ready rows": "Save the ready rows",   # the import review in plain words (IV-11AN1)
           "Lock profile": "Lock Lightning", "Preview": "See the plan first",   # IV-11AN4
           "Adjust balance": "Compare",   # IV-11AL4: nothing is adjusted by the first press
           "Add reserve": "Add a goal",   # NF-12AW: the phone's own word for it
           "Custom": "Apply", "This year": "Year to date", "Monthly": "This month", "Search": None}  # the phone's Search is live: no button, Enter sends it (3AN6)

# What happened, on Whose money is it? (IV-11AN4): the PC's label, the phone's words, the value both send.
CHOICES = {"Change who owns this money": ("This money belongs to someone else", "assign"),
           "Someone paid an expense for you": ("Someone paid an expense for you", "expense")}


def _phone(app):
    """The phone app: every request renders in the phone frame, as profile_app(phone=True) does."""
    async def wrapped(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return wrapped


class PhoneBrowser(screens.Browser):
    def __init__(self, app):
        super().__init__(_phone(app))
        self.detours: Counter = Counter()
        self.unframed: set[str] = set()

    def _framed(self, page):
        if 'class="phone-appbar"' not in page.html:
            self.unframed.add(page.path)
        return page

    def open(self, path: str):
        if "?q=Talabat" in path:   # ticking rows starts with Select (or press and hold, C08.5)
            self.detours["Select"] += 1
            path += "&select=1"
        return self._framed(super().open(path))

    def click(self, text: str):
        page = self._reach(text)
        if 'id="holds-heading"' in page.html:   # a broker leads with what it holds (owner, 2026-12-31); its rows are one tap further
            self.detours[BROKER_ROWS] += 1
            page = self._framed(super().click(BROKER_ROWS))
        return page

    def _reach(self, text: str):
        wanted = " ".join(text.split()).casefold()
        moved = text in MOVED and self.page is not None and not any(
            " ".join(link.text.split()).casefold() == wanted for link in self.page.links)
        # Home's latest rows name accounts inside a transfer ("CIB Payroll → Wallet"): that is a row, not the account.
        in_row = self.page is not None and self.page.path.split("?")[0] in ("/", "/home") and not any(
            " ".join(link.text.split()).casefold() == wanted or (wanted in link.text.casefold() and "data-txn" not in link.attrs)
            for link in self.page.links)
        if not moved:  # a section moved to More is reached by its taps there, never by a look-alike link
            try:
                if in_row and text not in DETOURS and text not in MOVED:
                    raise AssertionError(text)
                return self._framed(super().click(text))
            except AssertionError:
                if text not in DETOURS:
                    if self.page is not None and self.page.path.split("?")[0] in ("/", "/home", "/money") and text not in MOVED:
                        self.detours[VIA_CASH_YOU_OWN] += 1   # Home names no account: Money's Accounts lists every balance
                        self._framed(super().click("Money"))
                        self._framed(super().click("Cash and banks"))
                        return self._framed(super().click(text))
                    raise
        self.detours[text] += 1
        for step in DETOURS[text]:
            if step.startswith("/"):
                self.open(step)
            elif step.startswith("?"):
                self.open(self.page.path + step)
            else:
                self._framed(super().click(step))
        return self.page

    def submit(self, values=None, button=None, *args, **kwargs):
        for label, (says, value) in CHOICES.items():     # a dropdown on the PC, described choices on the phone
            if values and values.get("mode") == label and self.page is not None and self.page.shows(says):
                assert re.search(rf'type="radio" name="mode" value="{value}"', self.page.html)
                values = values | {"mode": value}
        if button in ("All time", "Year to date") and self.page is not None and self.page.path.split("?")[0] == "/" \
                and kwargs.get("page") is None and not args:   # Home is always today: the period buttons are the report's
            self.detours[OVERVIEW_REPORT] += 1
            self.open("/?period=month")
        try:
            return super().submit(values, button, *args, **kwargs)
        except (AssertionError, StopIteration):
            if button not in BUTTONS:
                raise
        self.detours[f"button {button}"] += 1
        return super().submit(values, BUTTONS[button] or None, *args, **kwargs)


class PhoneMohab(Mohab):
    """Mohab with the phone in his hand."""
    LET_GOAL_GO = "/delete"

    def first_plan(self, month: str) -> None:
        self.b.submit({}, button="Create plan")

    def __init__(self, c):
        super().__init__(c)
        from lightning.ui.web import create_app
        app = create_app(c)
        mount_phone(app)  # the phone's own screens answer first, as profile_app(phone=True) does
        self.b = PhoneBrowser(app)

    def ask(self, key, question, *clicks, start="/"):
        """Home leads with Safe to spend and To do; what he owns lives on Money (3AY6, 3AY10)."""
        return super().ask(key, question, *clicks, start="/money" if key == "needs_you" and not clicks else start)

    def set_targets(self):
        """Target allocation › Targets: the three together, always 100% (owner, 2026-12-25); then where 10,000 goes with
        nothing sold."""
        self.b.open("/investments/targets/edit")
        self.notes["targets"] = self.b.submit({"low": "20", "medium": "30", "high": "50"}, action="/investments/targets/all")
        self.b.submit({}, button="No selling")
        self.notes["targets_new_money"] = self.b.open("/investments/targets?amount=10000")

    def enter(self, account, when, party, category, amount, refund=False, **more):
        """The add button opens the entry sheet (C05.2, C09): Out, In or Transfer, then the fields."""
        self.b.go("Accounts", account, "Add transaction")  # the Overview leads with transactions now (C11.1)
        value = amount.replace(",", "")
        targets = [label for _, label in self.b.page.form("Save").options.get("to_account_id", [])]
        if any(party.casefold() == t.split(" · ")[0].strip().casefold() for t in targets):
            return self.b.submit({"kind": "transfer", "date": when, "to_account_id": screens.Choose(party),
                                  "amount": value.lstrip("-+")} | more)
        return self.b.submit({"kind": "out" if value.startswith("-") else "in", "date": when, "counterparty": party,
                              "category_id": screens.Choose(category.split(" › ")[-1]),
                              "amount": value.lstrip("-+")} | more)

    def trade(self, action, when, find, **values):
        """THNDR › Add a trade opens Add's Invest sheet: he finds it by name, says what happened, and types what the sheet asks for."""
        self.b.go("THNDR", "Add a trade")
        keys = [json.loads(html.unescape(facts))["key"] for facts, words in re.findall(r"data-holding='([^']*)' data-words=\"([^\"]*)\"", self.b.page.html)
                if find.casefold() in words.casefold()]
        key = keys[0] if keys else self.b.client.get("/add/invest/find", params={"q": find}).json()["found"][0]["key"]
        number = {name: Decimal(str(values.get(name) or 0).replace(",", "")) for name in ("total", "fees", "unit_price")}
        units = values.get("units") or (str((number["total"] + (number["fees"] if action == "sell" else 0)) / number["unit_price"]) if number["unit_price"] else "")
        typed = {"counted": "1", "amount": units, "total": values["total"], "total_typed": "1"} if action == "sell" else {"amount": values["total"], "units": units}
        return self.b.submit({"holding": key, "happened": action, "date": when, "fees": values.get("fees", "")} | typed, action="/add/invest")

    def buy_etf(self, broker, expect=200, units="", total="", fees=""):
        self.b.go("Transactions", "Accounts", broker, "Add a trade")
        choice = next(x for x in self.b.client.get("/add/invest/find", params={"q": "QQQM"}).json()["found"] if x["short"] == "QQQM")
        at = self.b.page.path.split("at=")[1].split("&")[0]
        return choice, self.b.submit({"holding": choice["key"], "happened": "buy", "date": "2027-09-30", "amount": total, "units": units,
                                      "fees": fees, "broker_id": at}, action="/add/invest", expect=expect)

    def ask_needs(self, key, question, row="", *actions):
        """Home's To do names three rows; See all opens the whole list, the PC's own (IV-11AR)."""
        self.b.detours[TODO_SEE_ALL] += 1
        return super().ask_needs(key, question, row, *(a for a in actions if a != "Choose"))

    def period(self, page, date_from, date_to):
        """Home is always today (3AY6, owner D2): the year's report is Money's report with his own dates (3AY10); an
        Overview period address leads there (a known detour, named in DETOURS' neighbour below)."""
        if page:
            return super().period(page, date_from, date_to)
        self.b.detours[OVERVIEW_REPORT] += 1
        self.b.open("/?period=month")
        screen = self.b.submit({"date_from": date_from, "date_to": date_to}, button="Custom")
        return screen

    def pay_from_overview(self, item):
        """Home's To do shows three rows; every bill is one tap behind Plan's Coming up (V2)."""
        self.b.open(self._pay_link(self.b.go("Plan", "Coming up"), item))
        return self.b.submit({}, button="Record and mark")

    def _pay_link(self, screen, name):
        """On the phone the bill's row itself opens its pay sheet."""
        found = re.search(r'href="(/plan/items/\d+/pay\?[^"]+)"[^>]*><span>' + re.escape(name), screen.html)
        return found.group(1).replace("&amp;", "&") if found else super()._pay_link(screen, name)

    def transaction_id(self, account, party):
        """The phone's list: each row opens its sheet; the newest comes first."""
        screen = self.b.go("Accounts", account)  # the Overview leads with transactions now (C11.1)
        while True:
            for href, body in re.findall(r'(?s)<a class="phone-txn" href="([^"]+)"[^>]*>(.*?)</a>', screen.html):
                if party in html.unescape(body):
                    return re.search(r"/transactions/(\d+)", href).group(1)
            if not screen.shows("All payments, search and filters"):   # the account opens on its last five
                break
            screen = self.b.click("All payments, search and filters")
        raise AssertionError(f"No row for {party} in {account}")

    def fix_amount(self, account, party, amount):
        """Tap the row; change the amount in its sheet."""
        self.b.open(f"/transactions/{self.transaction_id(account, party)}/edit-popup?return_to=/")
        return self.b.submit({"amount": amount.lstrip("-")})


@pytest.fixture(scope="module")
def mohab(tmp_path_factory):
    pinned = os.environ.get("LIGHTNING_TODAY")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(dates, "_local_now", lambda: datetime.combine(dates.today(), time(12), timezone.utc))
        c = build(tmp_path_factory.mktemp("mohab-phone") / "mohab.db")
        try:
            person = PhoneMohab(c)
            _live_the_year(person)
            yield person
        finally:
            c.db.close()
            os.environ["LIGHTNING_TODAY"] = pinned or ""


def test_the_whole_year_is_lived_on_the_phone_with_only_the_known_detours(mohab):
    expected = set(DETOURS) | {f"button {b}" for b in BUTTONS} | {"Select", VIA_CASH_YOU_OWN, OVERVIEW_REPORT, TODO_SEE_ALL, BROKER_ROWS}
    assert set(mohab.b.detours) <= expected, set(mohab.b.detours) - expected


def test_a_budget_that_sets_itself_asks_nothing_when_bills_or_pay_change(mohab):
    for key in ("income_up", "loans_planned", "rent_planned", "food_over"):
        screen = mohab.answers[key].screen
        assert screen.path.startswith("/todo")
        for question in ("Your income went up", "planned below its bills", "over plan two months running", "limits look out of date"):
            assert not screen.shows(question), (key, question)


def test_every_screen_he_meets_is_in_the_phone_frame(mohab):
    assert not mohab.b.unframed, mohab.b.unframed


def test_a_refund_and_a_later_budget_work_on_the_phone(mohab):
    # Amazon's refund went in as money in to Shopping (no "matches this transaction type" refusal).
    assert mohab.answers["refund"].screen.path.startswith("/birdview/expenses")
    assert mohab.b.client.get("/budget?month=2027-04").status_code == 200


def test_days_show_what_he_usually_spends_apart_from_one_offs(mohab):
    # Owner, 2026-12-29: one big day hid the usual ones, and a month's last week looked cheap because it was short.
    assert mohab.answers["where"].shows("Usual All Days Weeks", "a usual day", "a usual week", "One-off")


def test_money_back_is_linked_to_the_expense_it_pays_back(mohab):
    assert mohab.notes["claim_linked"].shows("Paid back", "Uber", "Linked for you")


def test_several_rows_get_one_category_together(mohab):
    rows = mohab.notes["bulk_rows"]
    assert rows >= 12   # one Talabat order a month, chosen with Select
    assert mohab.notes["bulk_done"].shows(f"Food & groceries is now the category of {rows} rows.")


def test_a_tag_gathers_its_rows_with_their_totals(mohab):
    assert mohab.answers["eid_tag"].shows("Tagged #eid", "In +1,000 · Out −3,000")   # the period's money in and out, one quiet line (D2)


def test_needs_you_and_get_set_up_say_what_a_tap_does(mohab):
    # Home's To do rows each end with the one action a tap does (3AY6). At the year's end everything may be settled,
    # and Home then leads with the hero alone; test_phone_home.py holds the busy states.
    home = mohab.b.client.get("/").text
    assert 'id="home-hero"' in home
    if 'id="todo-heading"' in home:
        todo = home.split('id="todo-heading"', 1)[1].split("</section>", 1)[0]
        assert re.search(r'<span class="rv-btn is-small[^"]*">(Pay|Plan|Catch up|Sort|Review|Open|Finish|See it)', todo) or 'class="rv-other' in todo


def test_the_targets_are_set_together_and_new_money_is_placed_without_selling(mohab):
    saved, placed = mohab.notes["targets"], mohab.notes["targets_new_money"]
    assert saved.shows("Targets saved.") and saved.shows("Target 50%")
    assert placed.shows("Your new money") and placed.shows("put in") and not placed.shows("move out")

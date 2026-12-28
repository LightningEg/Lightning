"""Mohab's year, through the screens only: the reference workflow in ai/PROJECT_OVERVIEW.md.

Mohab is 31, salaried, in Cairo. He starts with an empty Lightning on 30 September 2026, sets up the
last three months, and then lives a year in it: October 2026 to September 2027. He only does what a
person can do in the app: open pages, follow links, fill in the forms on the page and press their
buttons (tests/screens.py). Along the way he asks the questions a salaried person asks. Each one is
answered by starting at the Overview and clicking through to the page that answers it, and the test
for that question checks both the route he took and what the page told him.

Each open product gap has a direct screen assertion. When a gap is fixed, update its assertion and
the Overview's "Today" column in ai/PROJECT_OVERVIEW.md together.

What Mohab's test focuses on. Mohab is a real Egyptian user, not a tester: he judges Lightning by whether
he gets the right answer quickly, with as little effort and as few words to decode as possible.
Lightning ships as a Windows app (a WebView2 window over the same pages), so every check is a screen
he would see there.
- Right answers: every figure reconciles across tabs and after a year of real life (fees, refunds,
  a bonus, early pay, a raise, Eid, installments, a sale, a job change).
- Usability: each question is answered by starting at the Overview and clicking through; the route is
  checked, and a dead end, a missing way back or a lost half-done task is a failure.
- Efficiency: count the effort. One typed balance instead of clearing lines one by one; one fix
  instead of one per row; nothing he must re-enter.
- Speed: pages must feel instant on an ordinary PC, encrypted, in the WebView2 window; long
  periods stay summarised (months, not 365 days) and pages stay light.
- Simplicity: the fewest controls and choices that do the job; no placeholder text to delete, no
  feature he needs a manual for.
- Clarity: plain words and numbers a person can read (no "System", no −1,351.7%), the date or period
  every figure belongs to, and a warning when something cannot work as planned.
- UI: compact rows, readable messages, and layouts that work in the app window and on a phone.
User feedback (open items: issues/) is added here as steps Mohab takes and checked by screen
assertions. Speed and look are judged on a real PC and in a browser; this file covers what screens show.
"""
from __future__ import annotations

import html
import os
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from lightning.bootstrap import build
from lightning.core import dates
from lightning.ui.web import create_app
from screens import TICK, Browser, Choose, Screen

D = Decimal


def money(text: str) -> Decimal:
    """The first amount in a piece of page text: '−1,299.00 EGP' -> Decimal('-1299.00')."""
    found = re.search(r"([+−-]?)\s?(\d[\d,]*(?:\.\d+)?)", text)
    assert found, f"No amount in {text!r}"
    sign = -1 if found.group(1) in ("−", "-") else 1
    return sign * D(found.group(2).replace(",", ""))


@dataclass
class Answer:
    question: str
    trail: list[str]          # the pages he went through, starting at the Overview
    screen: Screen            # where he found the answer

    def shows(self, *texts) -> bool:
        return self.screen.shows(*texts)

    def figure(self, label: str) -> Decimal:
        return money(self.screen.after(label))


class Mohab:
    """One user and his browser tab."""
    LET_GOAL_GO = "/complete"   # what a goal he gives up offers: Complete here, Delete on the phone (NF-12AW)

    def __init__(self, c):
        self.c = c
        self.b = Browser(create_app(c))
        self.answers: dict[str, Answer] = {}
        self.notes: dict[str, object] = {}

    def set_targets(self):
        """The investing mix he aims for, by risk level, not class (NF-12AM)."""
        self.b.open("/investments/targets")
        for bucket, weight in (("High risk", "50"), ("Medium risk", "30")):
            self.notes[f"target_{bucket}"] = self.b.submit({"bucket": bucket, "target_weight": weight}, action="/investments/targets")

    # -------------------------------------------------------------- time and questions
    def on(self, day: str) -> None:
        """A new day: he opens Lightning again, so the period he last picked is forgotten."""
        os.environ["LIGHTNING_TODAY"] = day
        self.b.client.cookies.clear()

    def ask(self, key: str, question: str, *clicks: str, start: str = "/") -> Screen:
        """Start at the Overview (or ``start``) and click through to the answer."""
        screen = self.b.go(*clicks, start=start)
        self.answers[key] = Answer(question, list(self.b.trail), screen)
        return screen

    def ask_needs(self, key: str, question: str, row: str = "", *actions: str) -> Screen:
        """Overview › To do, the one list (IV-11AR); ``row`` opens the thing with that name, then its actions."""
        self.b.open("/")
        screen = self.b.follow("/todo")
        if row:
            screen = self.open_todo(screen, row)
        for action in actions:
            screen = self.b.click(action)
        self.answers[key] = Answer(question, list(self.b.trail), screen)
        return screen

    def open_todo(self, screen: Screen, name: str) -> Screen:
        from lightning.workflows import todo
        row = next(r for r in todo.build(self.c, dates.today()).rows if r.subject == name)
        path = row.href.partition("#")[0]
        return self.b.follow(next(l.href for l in screen.links if l.href.startswith(path)), name)

    def note_todo(self, key: str) -> None:
        """What waits on him now: To do, the one list (the Overview shows only its first row)."""
        page, trail = self.b.page, list(self.b.trail)
        self.notes[key] = self.b.open("/todo")
        self.b.page, self.b.trail = page, trail

    # -------------------------------------------------------------- things he does
    def account(self, name: str, kind: str, balance: str, when: str = "1/7", bank: str = "") -> Screen:
        self.b.go("Add account")
        return self.b.submit({"name": name, "account_type": Choose(kind), "institution": bank,
                              "opening_balance": balance, "opening_balance_date": when}, button="Add account")

    def enter(self, account: str, when: str, party: str, category: str, amount: str, refund: bool = False, **more) -> Screen:
        """Type one row into an account's register and press Add."""
        self.b.go(account)
        values = {"date": when, "counterparty": party, "category": category, "amount": amount} | more
        if refund:  # IV-12W: money in on a spending category asks once; he means it, so he presses Add again
            asked = self.b.submit(values, button="Add", expect=400)
            assert asked.shows("Refund of", "or a payment?")
            return self.b.submit(None, button="Add", page=asked)
        if not amount.startswith("-"):  # money in he has already confirmed as such (the question is asked once, above)
            values["sign_checked"] = amount
        return self.b.submit(values, button="Add")

    def trade(self, action: str, when: str, find: str, **values) -> Screen:
        """Buy, sell or record a dividend in THNDR, picking the investment from the search results."""
        screen = self.b.go("THNDR")
        picked = next(x for x in screen.catalogue("trade-instrument-catalogue")
                      if find.casefold() in f"{x.get('ticker', '')} {x.get('name', '')}".casefold())
        return self.b.submit({"instrument_key": picked["key"], "trade_action": action, "date": when} | values,
                             action="investment-entry")

    def gold_piece(self, name: str, kind: str, grams: str) -> Screen:
        self.b.go("Gold at home", "Add item")
        return self.b.submit({"name": name, "kind": kind, "weight": grams, "karat": Choose("21K"),
                              "reference_asset_id": Choose("21K")}, button="Create item")

    def prices(self, when: str, typed: dict[str, str]) -> Screen:
        screen = self.b.go("Investments", "Prices")
        fields = {}
        for name, price in typed.items():
            rows = [block for block in re.findall(r'(?s)<tr\b.*?</tr>|<details class="phone-sheet-row"[^>]*>.*?</details>', screen.html)   # PC table or phone rows
                    if name.casefold() in re.sub(r"<[^>]+>", " ", block).casefold()]
            names = [re.findall(r'<(?:input|select|textarea)\b[^>]*\bname="([^"]+)"', row)
                     for row in rows]
            field = next((field for row_names in names for field in row_names if field.startswith("p_")), None)
            assert field is not None, f"No latest-price field found for {name!r}"
            fields[field] = price
        return self.b.submit({"date": when} | fields,
                             button="Save prices")

    def track(self, name: str) -> Screen:
        """Cash planning › Recurring › 'Looks recurring' › Track, then Add on the filled-in form."""
        screen = self.b.go("Cash planning", "Recurring")
        link = next(l for l in screen.links if l.text in ("Track", "Make it a bill", "Track income")
                    and f"name={name.replace(' ', '%20')}&" in l.href)
        self.b.open(link.href)
        return self.b.submit({}, button="Add")

    def add_loan(self, name: str, party: str, amount: str, first: str, payments: str, principal: str) -> Screen:
        self.b.go("Cash planning", "Loans", "Add loan")
        return self.b.submit({"name": name, "counterparty": party, "amount": amount, "start_date": first,
                              "payment_count": payments, "principal": principal,
                              "account_id": Choose("CIB Payroll")}, button="Add")

    def _pay_link(self, screen: Screen, name: str) -> str:
        at = screen.html.find(name)
        assert at >= 0, f"{name} is not on {screen.path}"
        start = screen.html.rfind("<a ", 0, at)   # the row's own link when the name sits inside it (a chip may come first)
        found = (re.search(r'href="(/plan/items/\d+/pay\?[^"]+)"', screen.html[start:at]) if start >= 0 else None) \
            or re.search(r'href="(/plan/items/\d+/pay\?[^"]+)"', screen.html[at:])
        assert found, f"No Mark paid for {name} on {screen.path}"
        return found.group(1).replace("&amp;", "&")

    def pay_from_overview(self, item: str) -> Screen:
        """Overview › Needs you › Mark paid › Record and mark paid."""
        self.b.open(self._pay_link(self.b.go(), item))
        return self.b.submit({}, button="Record and mark")

    def receive_salary(self, employer: str) -> Screen:
        """Cash planning › its payday on the calendar › Mark received › Record and mark received."""
        plan = self.b.go("Cash planning")
        # NF-7AR: the next payments are the Upcoming calendar; salary sits on its payday, so open that day first.
        days = [m for m in re.finditer(r'<a class="pay-cal-day[^"]*is-payday[^"]*"[^>]*href="([^"]+)".*?</a>', plan.html, re.S)
                if re.search(r'pay-mark is-(upcoming|late)', m.group(0))]
        if days:
            plan = self.b.open(days[0].group(1).replace("&amp;", "&"))
        else:
            assert "pay-cal" not in plan.html, f"No payday still to receive on the calendar of {plan.path}"  # the phone lists it
        self.b.open(self._pay_link(plan, employer))
        return self.b.submit({}, button="Record and mark received")

    def transaction_id(self, account: str, party: str) -> str:
        """The newest register row for ``party`` in ``account``."""
        screen = self.b.go(account)
        for block in re.findall(r"(?s)<tr\b.*?</tr>", screen.html):
            if party in block:
                found = re.search(r"/transactions/(\d+)", block) or re.search(r"edit=(\d+)", block)
                if found:
                    return found.group(1)
        raise AssertionError(f"No row for {party} in {account}")

    def to_reserve(self, account: str, party: str, reserve: str) -> Screen:
        """Open the payment's details and apply it to the reserve it was for."""
        self.b.open(f"/transactions/{self.transaction_id(account, party)}")
        return self.b.submit({"reserve_id": Choose(reserve)}, button="Apply payment")

    def settle_due_income(self, name: str) -> Screen:
        """Cash planning › Recurring › the income's "N due" › confirm the payment it suggests, until none is due."""
        for _ in range(12):
            screen = self.b.go("Cash planning", "Recurring")
            at = screen.html.find(f">{name}<")
            due = re.search(r'href="(/plan/items/\d+/pay\?due=[^"]+)"[^>]*>\d+ due<', screen.html[at:]) if at >= 0 else None
            row = screen.html[at:].split("</a>", 1)[0] if at >= 0 else ""
            if not due and re.search(r">\d+ due<", row):   # the phone (IV-11AL4): the row says it, its sheet marks it paid
                sheet = re.findall(r'href="(/plan/items/\d+/sheet[^"]*)"', screen.html[:at])[-1]
                due = re.search(r'href="(/plan/items/\d+/pay\?due=[^"]+)"', self.b.open(sheet.replace("&amp;", "&")).html)
                assert due, f"{name}'s sheet offers no way to mark it paid"
            if not due:
                return screen
            popup = self.b.open(due.group(1).replace("&amp;", "&"))
            button = next((text for text in ("Use this", "Link this payment") if popup.shows(text)), None)
            assert button, f"Nothing is suggested for {name}'s payment: {popup.text[:300]}"
            self.b.submit({}, button=button)
        raise AssertionError(f"{name} kept showing payments due")

    def first_plan(self, month: str) -> None:
        """His PC profile keeps limits set one by one, as profiles from before 2026-12-26 do: the year watches that page.
        The budget that sets itself is lived on the phone (test_mohab_phone) and checked in test_one_number_budget_pc."""
        assert self.b.page.shows("Keep this budget")
        view = self.c.schedules.view()
        self.c.budgets.save_month(month, self.c.budgets.first_plan_suggestions(month), schedule=view)

    def sets_itself(self) -> bool:
        """His budget follows the one amount he chose, as the phone sets it up (owner, 2026-12-26)."""
        return self.c.budgets.one.rule(dates.today().isoformat()[:7]) is not None

    def replan(self, key: str, question: str, note: str, name: str, amount: str) -> None:
        """A limit below its bills, corrected on Budget; a budget that sets itself takes bills off first and asks nothing."""
        if self.sets_itself():
            self.ask_needs(key, question)
            return
        self.ask_needs(key, question, "Budget")
        self.b.click("Change the plan")
        self.notes[note] = self.plan_category(name, amount)

    def plan_category(self, name: str, amount: str) -> Screen:
        """On the Budget page he is on, type a new amount into the category's one field and save it."""
        found = re.search(rf'(?s)<form\b[^>]*action="(/budget/rule/\d+)"(?:(?!</form>).)*aria-label="Budget for {re.escape(html.escape(name))}:',
                          self.b.page.html)
        assert found, f"No budget field for {name} on {self.b.page.path}"
        return self.b.submit({"rule": amount}, action=found.group(1))

    def period(self, page: str, date_from: str, date_to: str) -> Screen:
        """Press Custom on a report and type the dates."""
        self.b.go(page) if page else self.b.go()
        return self.b.submit({"date_from": date_from, "date_to": date_to}, button="Custom")

    def delete_newest(self, account: str, party: str) -> Screen:
        self.b.open(f"/transactions/{self.transaction_id(account, party)}")
        return self.b.submit({}, button="Delete")

    def link_money_back(self):
        """Work paid the Uber ride back. Reimbursements › Link money back: Choose opens the category's unpaid expenses,
        the likely one ticked; Save (NF-12AT)."""
        self.b.open("/reimbursements")
        self.notes["repayment_review"] = self.b.click("Choose")
        self.notes["claim_linked"] = self.b.submit(button="Save")

    def fix_amount(self, account: str, party: str, amount: str) -> Screen:
        """Edit the row in place: the register turns it into a form; change the amount and save."""
        txn = self.transaction_id(account, party)
        screen = self.b.go(account)
        self.b.open(next(l.href for l in screen.links if f"edit={txn}" in l.href))
        return self.b.submit({"amount": amount}, action=f"/register/{txn}")

    def month(self, m: str, salary: str | None = "45,000", rent: str = "12,000", employer: str = "ACME Egypt",
              skip: tuple[str, ...] = ()) -> None:
        """An ordinary month, typed into the registers: pay, rent, the car loan, food, phone, internet,
        electricity, the monthly gift to Mom and the bank fee."""
        rows = [(1, "CIB Payroll", employer, "Salary", salary),
                (2, "CIB Payroll", "Carrefour", "Food & groceries", "-3,250"),
                (3, "CIB Payroll", "Landlord", "Housing & rent", f"-{rent}"),
                (5, "CIB Payroll", "Cash wallet", "", "-3,000"),
                (5, "CIB Payroll", "Toyota Finance", "Loan payments", "-2,500"),
                (7, "CIB Payroll", "Vodafone Cash", "", "-1,000"),
                (9, "Vodafone Cash", "Vodafone", "Utilities & bills", "-350"),
                (10, "CIB Payroll", "Talabat", "Eating out", "-480"),
                (12, "Cash wallet", "Microbus", "Personal › Transportation", "-80"),
                (15, "CIB Payroll", "NBE", "Interest", "1,833.33"),
                (16, "Cash wallet", "Koshary El Tahrir", "Eating out", "-190"),
                (20, "CIB Payroll", "WE Internet", "Utilities & bills", "-650"),
                (22, "CIB Payroll", "Seoudi", "Food & groceries", "-1,420"),
                (24, "CIB Payroll", "North Cairo Electricity", "Utilities & bills", "-480"),
                (25, "CIB Payroll", "Mom", "Gifts & donations", "-2,000"),
                (28, "CIB Payroll", "CIB", "Fees & charges", "-15")]
        if m >= "2027-04":
            rows.append((15, "CIB Payroll", "valU", "Loan payments", "-2,000"))
        for day, account, party, category, amount in rows:
            if amount and party not in skip:
                self.enter(account, f"{m}-{day:02d}", party, category, amount)


# ------------------------------------------------------------------ the year

def _statement() -> bytes:
    """Three months of CIB, as the bank exports it: one signed amount column."""
    rows = []
    for m, groceries, seoudi, talabat in (("07", "3,180.40", "1,388.10", "540.25"), ("08", "3,310.20", "1,452.60", "412.00"),
                                         ("09", "3,250.75", "1,420.40", "468.50")):
        rows += [(f"01/{m}/2026", "ACME EGYPT PAYROLL", "45,000.00"), (f"02/{m}/2026", "CARREFOUR MAADI", f"-{groceries}"),
                 (f"03/{m}/2026", "TRANSFER TO LANDLORD", "-12,000.00"), (f"05/{m}/2026", "ATM WITHDRAWAL", "-3,000.00"),
                 (f"05/{m}/2026", "TOYOTA FINANCE", "-2,500.00"), (f"07/{m}/2026", "VODAFONE CASH TOPUP", "-1,000.00"),
                 (f"10/{m}/2026", "TALABAT", f"-{talabat}"), (f"15/{m}/2026", "NBE CD INTEREST", "1,833.33"),
                 (f"20/{m}/2026", "WE INTERNET", "-650.00"), (f"22/{m}/2026", "SEOUDI MARKET", f"-{seoudi}"),
                 (f"24/{m}/2026", "NORTH CAIRO ELECTRICITY", "-480.00"), (f"25/{m}/2026", "INSTAPAY MOM", "-2,000.00"),
                 (f"28/{m}/2026", "CIB MONTHLY FEE", "-15.00")]
    rows += [("10/08/2026", "INSTAPAY FROM MOM", "10,000.00"), ("11/08/2026", "TRANSFER TO THNDR", "-20,000.00"),
             ("18/08/2026", "AMAZON.EG", "-1,299.00"), ("14/09/2026", "L AZURDE", "-18,450.00")]
    return ("Date,Description,Amount\n" + "\n".join(f'{d},{t},"{a}"' for d, t, a in rows) + "\n").encode()


# What Mohab answers for each imported name: (counterparty, category, transfer to, held for). None = skip.
IMPORT_DECISIONS = {
    "ACME EGYPT PAYROLL": ("ACME Egypt", "Salary", None, None),
    "CARREFOUR MAADI": ("Carrefour", "Food & groceries", None, None),
    "TRANSFER TO LANDLORD": ("Landlord", "Housing & rent", None, None),
    "ATM WITHDRAWAL": ("", None, "Cash wallet", None),
    "TOYOTA FINANCE": ("Toyota Finance", "Loan payments", None, None),
    "VODAFONE CASH TOPUP": ("", None, "Vodafone Cash", None),
    "TALABAT": ("Talabat", "Eating out", None, None),
    "NBE CD INTEREST": ("NBE", "Interest", None, None),
    "WE INTERNET": ("WE Internet", "Utilities & bills", None, None),
    "SEOUDI MARKET": ("Seoudi", "Food & groceries", None, None),
    "NORTH CAIRO ELECTRICITY": ("North Cairo Electricity", "Utilities & bills", None, None),
    "INSTAPAY MOM": ("Mom", "Gifts & donations", None, None),
    "CIB MONTHLY FEE": ("CIB", "Fees & charges", None, None),
    "INSTAPAY FROM MOM": ("Mom", "Money held for others", None, "Mom"),
    "TRANSFER TO THNDR": ("", None, "THNDR", None),
    "AMAZON.EG": ("Amazon", "Shopping", None, None),
    "L AZURDE": None,  # the ring: he records it from Gold at home instead, so it is not counted twice
}


def _first_evening(o: Mohab) -> None:
    """30 September 2026: an empty Lightning, the last three months set up."""
    b = o.b
    o.on("2026-09-30")
    o.ask("start", "I have nothing in here yet. Where do I start?")

    b.submit({"currency": "EGP"}, button="Save currencies")  # step 1: his currencies, then the accounts
    b.go("Bank")
    # CIB holds the 100,000 he puts into the NBE certificate on 1 July (a CD portfolio holds no cash).
    b.submit({"name": "CIB Payroll", "opening_balance": "138,500", "opening_balance_date": "1/7"}, button="Add account")
    for name, kind, balance, *bank in (("Cash wallet", "Cash wallet", "2,000"), ("Vodafone Cash", "Cash wallet", "1,200"),
                                ("THNDR", "Brokerage", "0"), ("NBE 3-year certificate", "Certificates of deposit", "0", "NBE"),
                                ("Gold at home", "Physical asset", "0")):
        o.account(name, kind, balance, bank=bank[0] if bank else "")
    b.go("NBE 3-year certificate", "View CDs")
    o.notes["cd_purchase"] = b.submit({
        "name": "NBE 3-year certificate · 22%", "start_date": "1/7", "principal": "100,000",
        "funding_account_id": Choose("CIB Payroll"), "annual_rate": "22", "interest_method": Choose("Simple"),
        "lockup_end_date": "2027-07-01", "maturity_date": "2029-07-01", "payout_frequency": Choose("Monthly"),
        "destination_account_id": Choose("CIB Payroll")}, button="Record CD purchase")
    o.ask("accounts", "Are all six accounts in, with the right balances?", "Accounts")
    o.ask("opening", "I typed 1/7. Did the starting balances go in on 1 July?", "Vodafone Cash")
    o.ask("setup", "My accounts are in. What should I do next?")

    # Three months of CIB from the bank's CSV.
    b.go("Transactions", "Accounts", "CIB Payroll", "Import statement")
    b.submit({}, button="Review statement", files={"file": ("cib-jul-sep.csv", _statement(), "text/csv")})
    b.submit({"map_Date": Choose("Date"), "map_Amount": Choose("Amount"), "map_Counterparty": Choose("Description")},
             button="Preview rows")
    o.notes["questions"] = b.page  # the review opens on its questions (NF-7AB1)
    o.notes["review"] = b.click("See every row")
    # Halfway through he leaves to check something, then comes back to the review from the Overview.
    o.ask("import_waiting", "I left the import half done. Does Lightning remember it?")
    o.note_todo("import_todo")
    o.notes["import_again"] = b.go("Transactions", "Accounts", "CIB Payroll", "Import statement")
    o.open_todo(b.open("/todo"), "cib-jul-sep.csv")
    b.click("See every row")
    review = b.page.form("ready rows")
    # Rows like the register: he answers each row's own wells. Rows share an imported name, so he answers the
    # same way for each; a new counterparty is "+ New counterparty" in the well, a transfer is picking his account.
    accounts = {a.name: a.id for a in o.c.accounts.list()}
    names = {k.rsplit("_", 1)[1]: v for k, v in review.fields.items()
             if k.startswith("counterparty_") and k.count("_") == 1}
    answers = {}
    for row, raw in names.items():
        decision = IMPORT_DECISIONS[raw]
        if decision is None:
            answers[f"skip_{row}"] = TICK
            continue
        party, category, transfer_to, held_for = decision
        if party:
            answers[f"counterparty_{row}"] = party
            answers[f"counterparty_pick_{row}"] = f"new:{party}"
        if transfer_to:
            answers[f"counterparty_pick_{row}"] = f"account:{accounts[transfer_to]}"
        if raw == "TALABAT":
            answers[f"suggestion_{row}"] = Choose("Use suggestion")
        elif category:
            answers[f"category_{row}"] = Choose(category)
        if held_for:
            answers[f"whom_{row}"] = held_for
            answers[f"whom_pick_{row}"] = f"new:{held_for}"
    o.notes["import_decisions"] = len({raw for raw in names.values()})
    o.notes["import"] = b.submit(answers, button="Post ready rows")

    # THNDR: two shares with their fees, then a money market fund he adds himself.
    o.trade("buy", "11/8", "COMI", units="150", total="12,150", fees="35")
    o.trade("buy", "11/8", "FWRY", units="500", total="4,450", fees="18")
    b.go("Investments", "Investment list", "Add an investment")  # funds outside the catalogue: Holdings' gear
    o.notes["new_fund"] = b.submit({"name": "Azimut money market fund", "class_code": Choose("Money Market"),
                                   "symbol": "AZMM"}, button="Save")
    o.trade("buy", "1/9", "Azimut", total="3,000", unit_price="120")

    # Gold: the ring he paid for by card, and his grandmother's gold pound.
    screen = o.gold_piece("L'Azurde ring", "Ring", "4.3")
    b.submit({"action": Choose("Record purchase"), "date": "14/9", "total": "18,450", "workmanship": "1,950",
              "cash_account_id": Choose("CIB Payroll"), "notes": "Birthday ring"},
             action=screen.action_after("L'Azurde ring", "/trade"))
    screen = o.gold_piece("Gold pound (from grandma)", "Coin", "8")
    b.submit({"action": Choose("Add existing holding"), "date": "1/7", "total": "29,000", "notes": "Inherited"},
             action=screen.action_after("Gold pound (from grandma)", "/trade"))

    # Cash and Vodafone Cash never reach a statement: he types them in.
    for month, koshary, microbus in (("7", "180", "60"), ("8", "210", "75"), ("9", "165", "90")):
        o.enter("Cash wallet", f"16/{month}", "Koshary El Tahrir", "Eating out", f"-{koshary}")
        o.enter("Cash wallet", f"12/{month}", "Microbus", "Personal › Transportation", f"-{microbus}")
        o.enter("Vodafone Cash", f"9/{month}", "Vodafone", "Utilities & bills", "-350")

    for when, typed in (("31/7", {"21K gold": "3,900"}),
                        ("31/8", {"Commercial International": "84.20", "Fawry": "9.10", "21K gold": "4,200"}),
                        ("30/9", {"Commercial International": "86.50", "Fawry": "9.40", "Azimut": "121.30",
                                  "21K gold": "4,650"})):
        o.notes["prices_saved"] = o.prices(when, typed)

    o.ask("position", "How much do I have, and how much of it is really mine?")
    o.note_todo("position_todo")
    o.ask("moms_money", "How much of Mom's money am I holding?", "Transactions", "Held for others")

    # The plan: a budget from his own spending, an emergency fund, his bills and the car loan.
    b.go("Set a plan for September 2026")
    o.first_plan("2026-09")
    b.go("Safety", "Reserves", "Edit")  # Reserves reads; Edit opens the emergency fund's amount
    b.submit({"allocated": "20,000"}, action="/reserves/emergency")
    o.ask("emergency_target", "Six months of income is far more than the cash I have. Does Lightning say so?",
          "Safety", "Reserves")
    for name in ("ACME Egypt", "Landlord", "WE Internet", "North Cairo Electricity"):
        o.track(name)
    o.add_loan("Car loan", "Toyota Finance", "2,500", "2026-07-05", "24", "60,000")

    o.ask("owe", "What do I owe, and when is the car paid off?", "Loans still to pay")
    o.ask("debt", "Is my debt under control?", "Cash planning", "Loans")
    o.ask("fixed_costs", "How much of my income is already promised?", "Cash planning", "Recurring")
    o.ask("safe", "How much can I spend before payday?", "Cash planning")
    o.ask("free_cash", "Why is my free cash lower than what I have?")
    o.ask("where", "Where did my money go in September?", "Spending")
    o.ask("plan", "Am I sticking to my plan?", "Budget")
    o.ask("investing", "How are my investments doing?", "Investments")
    o.ask("checks", "Is my data right?", "Settings", "Data checks")
    # The sidebar's Search (Ctrl-K opens the same search in the app window); a typo still finds the page.
    b.go("Search")
    b.submit({"q": "lons"}, button="Search")
    b.click("Loans")
    o.answers["search"] = Answer("Where are my loans? (typed as lons)", list(b.trail), b.page)


def _confirm_payday_proposal(o: Mohab) -> None:
    """IV-12AQ (r43 F1; NF-3AZ1): the posted salary offers one payday step on Budget; only Confirm assigns cash, and
    that one Confirm turns cash funding on (he never chose a setting first)."""
    if o.sets_itself():   # the phone's budget sets itself: the salary is shared from Home (owner, 2026-12-26)
        assert o.b.open("/payday").shows("Share it out")
        assert not o.b.go("Budget").shows("Salary arrived")
        return
    screen = o.ask("payday_proposal", "My salary just landed. Does Lightning offer one plan for it?", "Budget")
    for line in ("Salary arrived", "Bills protected", "To your plan", "Emergency and goals", "This month’s plan",
                 "Confirming turns on cash funding", "Confirm this month’s plan"):
        assert screen.shows(line), f"Budget's payday step lacks {line!r}"
    pr = o.c.funding.preview()["proposal"]   # BT-12AD: four disjoint lines that add up to the cash they share out
    assert pr["bills"] + pr["to_plan"] + pr["reserves"] + pr["unassigned"] == pr["available_before"]
    assert o.c.db.scalar("SELECT count(*) FROM cash_funding") == 0   # looking assigns nothing
    if getattr(o.c, "is_journal", False):   # a journal profile confirms through its own commands: test_salary_day_portability
        return
    o.b.submit({}, button="Confirm this month’s plan")                # one step
    assert o.c.db.scalar("SELECT count(*) FROM cash_funding") > 0 and o.c.funding.enabled
    assert not o.b.go("Budget").shows("Salary arrived")               # planned: the step is gone
    assert not o.b.open("/todo").shows("Salary arrived")           # confirming reviews it
    # He changes his mind: the one action is undone from the page's history, and the rest of the year is as before.
    o.b.open("/payday")
    o.b.submit({}, button="Undo")
    assert o.c.db.scalar("SELECT count(*) FROM cash_funding") == 0
    o.c.settings.set("cash_funding_enabled", "0")


def _live_the_year(o: Mohab) -> None:
    b = o.b
    _first_evening(o)

    # ============================================================== October: the first live month
    o.on("2026-10-06")
    o.ask("needs_you", "It's the 6th. What needs me today?")
    o.note_todo("due_todo")
    before = o.answers["needs_you"].figure("What you own")
    o.receive_salary("ACME Egypt")
    _confirm_payday_proposal(o)
    o.pay_from_overview("Landlord")
    o.pay_from_overview("Car loan")
    o.ask("paid_from_overview", "Did paying from the Overview move my money?")
    o.note_todo("paid_todo")
    o.ask("upcoming", "Rent and the car are paid. What is still to pay in October, and on which days?",
          "Cash planning", "Coming up")
    o.notes["what_you_own_before_paying"] = before

    o.on("2026-10-31")
    o.month("2026-10", skip=("ACME Egypt", "Landlord", "Toyota Finance"))   # those three went in from the popups
    o.enter("CIB Payroll", "2026-10-10", "Talabat", "Eating out", "-480")      # the same order typed twice
    o.delete_newest("CIB Payroll", "Talabat")
    o.enter("CIB Payroll", "2026-10-26", "Carrefour", "Food & groceries", "-4,600")  # meant 4,060
    o.fix_amount("CIB Payroll", "Carrefour", "-4,060")
    o.enter("CIB Payroll", "2026-10-10", "Cash wallet", "", "-2,000")          # ATM
    o.enter("CIB Payroll", "2026-10-10", "CIB", "Fees & charges", "-25")      # and its fee
    o.enter("CIB Payroll", "2026-10-15", "Amazon", "Shopping", "1,299", refund=True)        # August's purchase returned
    o.enter("CIB Payroll", "2026-10-18", "Al Mansour Service", "Personal › Transportation", "-6,500")
    o.to_reserve("CIB Payroll", "Al Mansour Service", "Emergency Fund")                         # paid from the emergency fund

    o.ask("atm", "What did the ATM withdrawal cost me in October?", "Spending")
    o.ask("refund", "Amazon refunded me. Did my spending go down?", "Spending")
    o.ask("emergency", "After the repair, how much is left in my emergency fund?", "Safety")
    o.ask("fixed", "Is the Carrefour mistake fixed, and the double Talabat gone?", "CIB Payroll")
    o.ask("reconcile", "Does Lightning match my bank statement?", "CIB Payroll", "Adjust balance")
    # The register header is intentionally whole EGP (A16). Reconciliation shows the exact cents.
    statement_balance = money(o.answers["reconcile"].screen.after("Lightning shows"))
    o.answers["reconcile"].screen = b.submit({"date": "2026-10-31", "balance": str(statement_balance)}, button="Adjust balance")

    # ============================================================== November: a dividend
    o.on("2026-11-30")
    o.month("2026-11")
    o.trade("dividend", "2026-11-20", "COMI", total="300")
    o.ask("dividend", "Did my shares pay me anything this month?", "Investments", "See them")

    # ============================================================== December: bonus, reimbursement, early pay
    o.on("2026-12-31")
    o.month("2026-12")
    o.enter("CIB Payroll", "2026-12-10", "Uber", "Work › Transportation", "-1,200")
    o.enter("CIB Payroll", "2026-12-22", "ACME Egypt", "Work › Transportation", "1,200")
    o.enter("CIB Payroll", "2026-12-20", "ACME Egypt", "Bonus", "90,000")
    o.enter("CIB Payroll", "2026-12-24", "ACME Egypt", "Salary", "45,000", notes="January salary, paid early")
    o.ask("work", "Did ACME pay back my work Uber?", "Spending")
    o.ask("bonus", "Where did my bonus go?")
    o.ask("early_salary", "January's salary came on the 24th. Does Needs you notice and offer to link it?")
    o.note_todo("early_salary_todo")

    # ============================================================== January: no pay arrives; a yearly bill
    o.on("2027-01-31")
    o.month("2027-01", salary=None)
    o.ask("january_pay", "January's salary came early. Does Lightning know?", "Cash planning", "Recurring")
    o.settle_due_income("ACME Egypt")   # he confirms the 24 December payment it suggests
    o.ask("january_pay_after", "And after I confirm it?", "Cash planning", "Recurring")
    o.ask("january_saved", "January's pay came in December. Does Lightning say I saved too little?")
    o.ask("bonus_budget", "Does the bonus change what I can budget?", "Safety", "Reserves")
    b.go("Safety", "Reserves")
    b.submit({"name": "Car insurance", "target": "9,000", "due_date": "2027-04-30"}, button="Add reserve")
    o.ask("set_aside", "How much should I put aside each month for the insurance?", "Cash planning")

    # ============================================================== February: the raise
    o.on("2027-02-28")
    o.month("2027-02", salary="50,000")
    o.ask("raise", "Was my raise received, and does the plan know?", "Cash planning", "Recurring")
    o.settle_due_income("ACME Egypt")   # he confirms the 50,000 it suggests
    o.notes["raise_offered"] = b.go("Cash planning", "Recurring").shows("Use 50,000 from now on")
    b.submit({}, button="Use 50,000 from now on")
    o.ask("raise_after", "Is the plan at 50,000 now?", "Cash planning", "Recurring")
    # Needs you notices the raise is not in his average yet; he keeps his plan and saves the 5,000.
    # NF-12AL3: Needs you counts what changed in the plan; the changes themselves are on Budget's card.
    if o.sets_itself():
        o.ask_needs("income_up", "My pay went up. What should my plan do with it?")
    else:
        o.ask_needs("income_up", "My pay went up. What should my plan do with it?", "Budget", "Choose")
        o.notes["raise_saved"] = b.submit({}, button="Save it")
    o.ask("raise_target", "Did my savings target go up?", "Safety", "Limits")

    # ============================================================== March: Eid, and a phone on installments
    o.on("2027-03-31")
    o.month("2027-03", salary="50,000")
    o.enter("Cash wallet", "2027-03-09", "Eidiya", "Gifts & donations", "-3,000", notes="For the nephews #Eid")
    o.enter("Cash wallet", "2027-03-10", "Uncle Hassan", "Gifts received", "1,000", notes="#eid")
    o.add_loan("Phone installments", "valU", "2,000", "2027-04-15", "12", "24,000")
    o.ask("owe_more", "With the phone, what do I owe now?", "Loans still to pay")
    o.ask("eid", "What did Eid cost me?", "Spending")
    o.ask("eid_tag", "And everything I tagged #eid?", "Cash wallet", "#Eid")

    # ============================================================== April: the insurance, and selling COMI
    o.on("2027-04-30")
    o.month("2027-04", salary="50,000")
    b.go("Safety", "Reserves")
    screen = b.open("/plan/reserves?edit=all")  # the amounts are read-only until Edit
    b.submit({"allocated": "9,000"}, action=screen.action_after("Car insurance", "/allocate"))
    o.enter("CIB Payroll", "2027-04-25", "Misr Insurance", "Personal › Transportation", "-9,000")
    o.to_reserve("CIB Payroll", "Misr Insurance", "Car insurance")
    o.prices("2027-04-20", {"Commercial International": "95"})
    # BT-12AO: his statement gives net cash, price and fees; Lightning works out the 75 sold units.
    o.trade("sell", "2027-04-20", "COMI", total="7,100", unit_price="95", fees="25")
    o.enter("THNDR", "2027-04-21", "CIB Payroll", "", "-7,100")
    o.ask("sale", "What did I make on the COMI I sold?", "Investments", "COMI")
    # The phone installments started this month, on top of the car: the plan still says 2,500 for loans.
    o.replan("loans_planned", "Does my plan cover both loans?", "loans_replanned", "Loan payments", "4,500")
    o.ask("loans_planned_after", "And now?")
    o.ask("safe_keeps_saving", "Does Safe to spend leave what I mean to save?", "Cash planning")
    o.notes["safe_raw_forecast"] = o.c.forecaster.forecast()
    o.ask("insurance", "Is the insurance paid from its goal?", "Safety", "Reserves")

    # ============================================================== May and June: the rent goes up
    o.on("2027-05-31")
    o.month("2027-05", salary="50,000")
    # A laptop by the end of June: Needs you says the plan cannot get there in time, and that his free cash
    # can; he sets the 60,000 aside.
    b.go("Safety", "Reserves")
    b.submit({"name": "New laptop", "target": "60,000", "due_date": "2027-06-30"}, button="Add reserve")
    o.ask_needs("laptop", "Can I have a 60,000 laptop by the end of June?")
    b.go("Safety", "Reserves")
    screen = b.open("/plan/reserves?edit=all")
    o.notes["laptop_set_aside"] = b.submit({"allocated": "60,000"}, action=screen.action_after("New laptop", "/allocate"))
    o.ask_needs("laptop_after", "And once the money is set aside?")
    o.on("2027-06-30")
    o.month("2027-06", salary="50,000", rent="13,200")
    o.ask("rent", "My rent went up to 13,200. Does the plan know?", "Cash planning", "Recurring")
    if b.page.shows("Use 13,200 from now on"):
        b.submit({}, button="Use 13,200 from now on")
    o.ask("rent_after", "And now?", "Cash planning", "Recurring")
    o.replan("rent_planned", "Does my budget know the rent went up?", "rent_replanned", "Housing & rent", "13,200")
    o.ask("rent_planned_after", "And now?")

    # ============================================================== July and August: Sahel, and a new job
    o.on("2027-07-31")
    o.month("2027-07", salary="50,000", rent="13,200")
    # The new model is out in the autumn: he lets the laptop goal go and its 60,000 is free again.
    o.ask_needs("laptop_late", "The laptop's date has passed. What now?")
    screen = b.go("Safety", "Reserves")
    o.notes["laptop_done"] = b.submit({}, action=screen.action_after("New laptop", o.LET_GOAL_GO))
    b.go("Safety", "Reserves")
    b.submit({"name": "Sahel trip", "target": "15,000", "due_date": "2027-08-15", "allocated": "15,000"},
             button="Add reserve")
    o.on("2027-08-31")
    o.month("2027-08", salary="50,000", rent="13,200")
    o.enter("CIB Payroll", "2027-08-12", "Hacienda Bay", "Personal › Entertainment", "-14,200")
    o.to_reserve("CIB Payroll", "Hacienda Bay", "Sahel trip")
    o.ask("trip", "How much is left from the Sahel money?", "Safety", "Reserves")
    o.enter("CIB Payroll", "2027-08-31", "ACME Egypt", "Bonus", "30,000", notes="End of service")
    o.ask("end_of_service", "Does my end-of-service money change what I can budget?", "Safety", "Reserves")
    b.go("Cash planning", "Recurring", "ACME Egypt", "Edit")  # the name opens its bill sheet (3G6), Edit its form
    b.submit({}, button="Stop")
    b.go("Cash planning", "Recurring", "Add recurring item")
    b.open(b.page.path.replace("kind=BILL", "kind=INCOME"))  # choosing Income reloads the form with income categories
    b.submit({"name": "Valeo", "amount": "55,000", "start_date": "2027-10-01",
              "account_id": Choose("CIB Payroll"), "category_id": Choose("Salary"), "counterparty": "Valeo"},
             button="Add")

    # ============================================================== September: between jobs
    o.on("2027-09-30")
    o.month("2027-09", salary=None, rent="13,200")
    o.ask("next_pay", "I'm between jobs. When is my next pay?", "Cash planning")
    o.ask("last", "How long could my emergency fund carry me?", "Safety", "Reserves")
    # He would rather count it in months of what he spends; Reserves links to the setting.
    b.go("Safety", "Reserves", "Change in Settings")
    b.submit({"emergency_basis": "spending"}, button="Save budget settings")
    o.ask("last_in_spending", "And in months of what I spend?", "Safety", "Reserves")
    b.go("Safety", "Reserves", "Change in Settings")
    b.submit({"emergency_basis": "income"}, button="Save budget settings")

    # ============================================================== the year
    for key, question, page in (("year", "How did my year go?", ""),
                                ("year_spending", "Where did the year's money go?", "Spending"),
                                ("year_investing", "How did my investments do this year?", "Investments")):
        screen = o.period(page, "2026-10-01", "2027-09-30")
        o.answers[key] = Answer(question, list(b.trail) + ["Custom 2026-10-01 to 2027-09-30"], screen)
    o.ask("year_checks", "Is everything still right after a year?", "Settings", "Data checks")
    _the_feedback_round(o)
    _exercise_cash_ownership(o)
    _a_rule_for_vodafone(o)
    _a_dollar_account_and_a_nasdaq_etf(o)
    _a_gameya(o)
    _the_rest_of_lightning(o)


def _the_rest_of_lightning(o: Mohab) -> None:
    """The parts of Lightning the year's story had no need for, each used once through its screen (the sample, which
    holds one of each, is checked in test_mohab_sample.py): a reimbursement claim for the work Uber ride, a saved
    view of everything tagged #eid, the investing mix he aims for, and 5,000 paid early against the phone."""
    o.on("2027-09-30")
    b = o.b
    o.link_money_back()

    b.go("Cash wallet")
    found = b.open(f"{b.page.path.split('?')[0]}?tag=eid")
    o.notes["view_saved"] = b.submit({"name": "Eid"}, button="Save view")
    o.notes["view_report"] = b.click("Summary and export")

    o.set_targets()

    loans = b.go("Cash planning", "Loans")
    b.open(re.search(r'(?s)Phone installments.*?href="(/plan/items/\d+/early-payment)"', loans.html).group(1))
    o.notes["early_preview"] = b.submit({"principal": "5,000", "date_paid": "2027-09-30",
                                         "account_id": Choose("CIB Payroll")}, button="Preview")
    o.notes["early_paid"] = b.submit(button="Record payment")


def _a_rule_for_vodafone(o: Mohab) -> None:
    """Rules with conditions (Upcoming projects #5): a phone bought at the Vodafone shop is Shopping, while
    the monthly 350 stays a bill. He leaves the category empty and the rule decides on saving."""
    o.on("2027-09-30")
    b = o.b
    b.go("Settings", "Rules", "Add rule")
    o.notes["rule_saved"] = b.submit({"counterparty": "Vodafone", "amount_op": Choose("Between"), "amount": "1,000",
                                      "amount_to": "50,000", "category_id": Choose("Shopping")}, button="Add rule")
    o.enter("CIB Payroll", "2027-09-30", "Vodafone", "", "-350")
    o.enter("CIB Payroll", "2027-09-30", "Vodafone", "", "-12,000", notes="new phone")
    o.ask("rule_filed", "Did the rule file the phone as Shopping and keep the bill?", "CIB Payroll")


def _a_gameya(o: Mohab) -> None:
    """Gam'eya (Upcoming projects #14): Mohab joins an office circle of 10 members, 2,000 EGP a month, and takes the
    third pot. He joined after the first two months, so he records those two, then finds the third instalment
    waiting under Needs you and takes his pot on the day his turn came. Net worth does not move: the pot is a loan
    from the circle until the rest is paid in, so it shows as Gam'eya still to pay under What you owe."""
    o.on("2027-09-30")
    b = o.b
    o.ask("gameya_before", "What am I worth before I join the gam'eya?")
    b.go("Add account")
    o.notes["gameya_account"] = b.submit({"name": "Office gam'eya", "account_type": Choose("Gam'eya"), "currency": "EGP"},
                                         button="Add account")
    o.notes["gameya_terms"] = b.submit(
        {"organiser": "Um Ali", "members": "10", "installment": "2,000", "first_date": "2027-07-05", "my_turn": "3",
         "funding_account_id": Choose("CIB Payroll"), "payout_account_id": Choose("CIB Payroll")}, button="Save terms")
    o.notes["gameya_first"] = b.submit(button="Record instalment")       # prefilled: 2027-07-05, 2,000, CIB Payroll
    o.notes["gameya_second"] = b.submit(button="Record instalment")      # 2027-08-05
    o.ask_needs("gameya_due", "Is a gam'eya instalment waiting for me?")
    o.notes["gameya_page"] = o.open_todo(b.page, "Office gam'eya")
    o.notes["gameya_third"] = b.submit(button="Record instalment")       # 2027-09-05, his turn's month
    o.notes["gameya_payout"] = b.submit(button="Record payout")          # 20,000 on 2027-09-05
    o.ask("gameya_after", "What am I worth now, and what do I owe the circle?")
    o.ask("gameya_circle", "Where do I stand in the gam'eya?", "Transactions", "Accounts", "Office gam'eya", "Open gam'eya")
    o.ask("gameya_plan", "Do I see the instalments still to pay?", "Cash planning")


def _a_dollar_account_and_a_nasdaq_etf(o: Mohab) -> None:
    """US stocks (v1.1): Mohab keeps 3,000 dollars from a freelance job abroad and buys a Nasdaq ETF with them. The
    asset takes its currency (USD) from the exchange. The dollars arrive as the account's opening balance; the
    currency and its rate are typed on Settings (Currencies), which package B reshapes, so they are set here.
    TODO(package B): fund the account by converting pounds (CNV) instead of an opening balance."""
    o.on("2027-09-30")
    b, c = o.b, o.c
    c.currencies.register("USD")
    c.fx.save("USD", "2027-09-30", "49.50")
    b.go("Add account")
    o.notes["usd_account"] = b.submit({"name": "Dollar brokerage", "account_type": Choose("Brokerage"), "currency": "USD",
                                       "opening_balance": "3,000", "opening_balance_date": "2027-09-30"},
                                      button="Add account")
    # In his pound brokerage the ETF is on offer but says it needs a dollar account; he is not let buy it there.
    thndr = b.go("Transactions", "Accounts", "THNDR")
    o.notes["etf_in_pounds_choice"] = next(x for x in thndr.catalogue("trade-instrument-catalogue") if x.get("ticker") == "QQQM")
    o.notes["etf_in_pounds"] = b.submit({"instrument_key": o.notes["etf_in_pounds_choice"]["key"], "trade_action": "buy",
                                         "date": "2027-09-30", "units": "5", "total": "1,000"}, action="investment-entry",
                                        expect=400)
    screen = b.go("Transactions", "Accounts", "Dollar brokerage")
    o.notes["etf_in_dollars_choice"] = next(x for x in screen.catalogue("trade-instrument-catalogue") if x.get("ticker") == "QQQM")
    o.notes["etf_bought"] = b.submit({"instrument_key": o.notes["etf_in_dollars_choice"]["key"], "trade_action": "buy",
                                      "date": "2027-09-30", "units": "10", "total": "2,200", "fees": "5"},
                                     action="investment-entry")
    o.ask("usd_investments", "Is my Nasdaq ETF in my investments?", "Investments")
    o.ask("usd_purchase_return", "Does each purchase agree with my holding in pounds?",
          "Investments", "Invesco NASDAQ 100 ETF")


def _exercise_cash_ownership(o: Mohab) -> None:
    """Use the account workflow to assign part of the cash to Mom, then record an expense she paid."""
    o.on("2027-09-30")
    b = o.b
    account = b.go("CIB Payroll")
    gross_before = money(account.after("In this account"))
    # Mom was saved by an import as a plain name. Before money can be held for her, he says she is a person.
    names = b.open("/counterparties")
    mom_id = re.search(r'name="counterparty_id" value="(\d+)">\s*(?:<label>[^<]*)?<input type="text" name="name" value="Mom"', names.html).group(1)
    assert b.client.post("/counterparties", data={"counterparty_id": mom_id, "counterparty_action": "kind:PERSON"}).status_code == 200
    account = b.go("CIB Payroll")
    b.click("Change ownership")
    assignment = b.submit({"mode": Choose("Change who owns this money"), "date": "2027-09-30", "amount": "500",
                           "from_owner_id": Choose("You"), "to_owner_id": Choose("Mom")}, button="Save")
    gross_after_assignment = money(b.go("CIB Payroll").after("In this account"))

    b.click("Change ownership")
    external_expense = b.submit({"mode": Choose("Someone paid an expense for you"), "date": "2027-09-30",
                                 "amount": "400", "from_owner_id": Choose("You"),
                                 "to_owner_id": Choose("Mom"), "category_id": Choose("Food & groceries"),
                                 "notes": "Mom paid for groceries"}, button="Save")
    gross_after_expense = money(b.go("CIB Payroll").after("In this account"))
    o.notes["cash_ownership"] = {"assignment": assignment, "expense": external_expense,
                                 "gross_before": gross_before,
                                 "gross_after_assignment": gross_after_assignment,
                                 "gross_after_expense": gross_after_expense}


def _year_statement() -> bytes:
    """A year of Vodafone Cash as the wallet exports it: 300 rows, seven columns, debit and credit apart."""
    shops = ("CARREFOUR MAADI", "TALABAT", "SEOUDI MARKET", "UBER", "VODAFONE", "WE INTERNET", "PHARMACY 19011",
             "SHELL FUEL", "AMAZON.EG", "INSTAPAY")
    rows, balance = [], D("50000")
    for n in range(300):
        day = dates.parse_date("2026-10-01") + timedelta(days=n * 365 // 300)
        topup = n % 25 == 0
        amount = D("5000") if topup else D((n * 37) % 900 + 50)
        balance += amount if topup else -amount
        rows.append(f"{day:%d/%m/%Y},{day:%d/%m/%Y},{'TOP UP FROM CIB' if topup else shops[n % 10]},VF{26000000 + n},"
                    f"{'' if topup else amount},{amount if topup else ''},{balance}")
    return ("Date,Value date,Description,Reference,Debit,Credit,Balance\n" + "\n".join(rows) + "\n").encode()


def _the_feedback_round(o: Mohab) -> None:
    """30 September 2027, after the year's answers are read: the pain points users reported in
    feedback batch 001, walked through by Mohab. Nothing here changes an answer above."""
    b = o.b
    # Reports: All time, a past month, and what is a snapshot of today.
    b.go()
    o.answers["all_time"] = Answer("What is my savings rate over all time?", ["/", "All time"],
                                   b.submit({}, button="All time"))
    o.note_todo("all_time_todo")
    o.answers["past_month"] = Answer("What did October 2026 look like?", ["/", "Custom 2026-10-01 to 2026-10-31"],
                                     o.period("", "2026-10-01", "2026-10-31"))
    o.on("2027-09-30")   # opening Lightning again forgets the period he picked

    # Categories, the investment plan, and editing several rows at once.
    # Looks recurring offers bills, not his groceries or the certificate's interest; Mom's gift he hides.
    o.ask("looks_recurring", "What does Lightning think repeats?", "Cash planning", "Recurring")
    o.notes["not_recurring"] = b.submit({}, action=b.page.action_after("<b>Mom</b>", "not-recurring"))
    o.ask("categories", "Which categories are income, which are spending, and which repeat?", "Settings", "Categories")
    o.ask("invest_monthly", "Can I keep a goal of investing 3,000 every month?", "Investments", "Planner")
    o.ask("bulk", "I selected six Talabat rows. Can I change their category together?", "CIB Payroll")
    # He types Talabat in CIB Payroll's search box, ticks every row and gives them one category.
    found = b.open(f"{b.go('CIB Payroll').path.split('?')[0]}?q=Talabat")
    talabat = re.findall(r'class="transaction-select"[^>]*value="(\d+)"', found.html) or \
        re.findall(r'value="(\d+)"[^>]*class="transaction-select"', found.html)
    o.notes["bulk_rows"] = len(talabat)
    o.notes["bulk_done"] = b.submit({"txn_ids": talabat, "category_id": Choose("Food & groceries"),
                                     "back": found.path}, action="/transactions/bulk-category")
    # Talabat is food now, so Food runs over its plan every month; Needs you offers room from Shopping.
    if o.sets_itself():
        o.ask_needs("food_over", "Food is over its plan every month now. What can I do?")
    else:
        o.ask_needs("food_over", "Food is over its plan every month now. What can I do?", "Budget")
        o.notes["move_popup"] = b.click("Move it")
        o.notes["moved"] = b.submit({}, button="Move it")
    o.ask("food_over_after", "And now?")
    o.ask("fund_value", "THNDR shows the fund's value, not its unit price. Can I type that?",
          "Investments", "Prices")

    # His share of the family flat: he only knows what it is worth.
    o.account("Family flat (my share)", "Other", "400,000", when="2027-09-30")
    o.ask("flat", "Is my share of the flat in my investments?", "Investments")
    o.ask("flat_jump", "My net worth jumped this month. Did I really gain 400,000?")
    o.notes["flat_page"] = b.go("Family flat (my share)")

    # What does the bank say? He counts his wallet 30 short; CIB's app shows 5,000 less than Lightning.
    wallet = money(b.go("Cash wallet", "Adjust balance").after("Lightning shows"))
    o.notes["wallet_check"] = b.submit({"date": "2027-09-30", "balance": str(wallet - 30)}, button="Adjust balance")
    o.notes["wallet_adjusted"] = b.submit({}, button="Post adjustment")
    b.go("Cash wallet", "Adjust balance")
    o.notes["wallet_rechecked"] = b.submit({"date": "2027-09-30", "balance": str(wallet - 30)}, button="Adjust balance")
    cib = money(b.go("CIB Payroll", "Adjust balance").after("Lightning shows"))
    o.notes["cib_check"] = b.submit({"date": "2027-09-30", "balance": str(cib - 5000)}, button="Adjust balance")

    # A year of Vodafone Cash in one big file, with a mistake in one row.
    b.go("Vodafone Cash", "Import statement")
    o.notes["upload_form"] = b.page
    b.submit({}, button="Review statement", files={"file": ("vodafone-year.csv", _year_statement(), "text/csv")})
    o.notes["big_review"] = b.submit({"amount_model": "SEPARATE", "map_Date": Choose("Date"), "map_Inflow": Choose("Credit"),
                                      "map_Outflow": Choose("Debit"), "map_Counterparty": Choose("Description"),
                                      "map_Reference": Choose("Reference")}, button="Preview rows")
    o.notes["big_questions"] = o.notes["big_review"]
    o.notes["big_review"] = b.click("See every row")
    first = min(int(k.rsplit("_", 1)[1]) for k in b.page.form("ready rows").fields if k.startswith("notes_"))
    o.notes["import_error"] = b.submit({f"date_{first}": "31/31/2026"}, button="Post ready rows")

    # He saves in dollars: 50,000 pounds become 1,000 dollars at the bank (50.00, with a 50 pound fee) while the
    # market rate is 49.25. It is the last thing he does, so every figure above was read before the dollars existed
    # (a dollar account needs a dollar rate no older than 45 days, and he types one only now).
    b.open("/settings?section=currencies")
    b.submit({"action": "register", "code": "USD"}, action="/settings/currency")
    b.open("/settings?section=currencies&tab=rates")
    b.submit({"currency": "USD", "date": "2027-09-28", "rate": "49.25"}, action="/settings/fx-rate")
    b.go("Add account")
    b.submit({"name": "Dollar savings", "account_type": Choose("Bank"), "currency": "USD", "opening_balance": "0",
              "opening_balance_date": "2027-09-28"}, button="Add account")
    o.notes["convert_form"] = b.go("CIB Payroll", "Convert")
    o.notes["converted"] = b.submit({"date": "2027-09-29", "to_account_id": Choose("Dollar savings"), "sent": "50,000",
                                     "received": "1,000", "fee": "50", "notes": "Dollars from Banque Misr"},
                                    button="Convert")
    b.open("/settings?section=currencies&tab=rates")   # the day's rate, typed after the bank's own
    b.submit({"currency": "USD", "date": "2027-09-30", "rate": "49.40"}, action="/settings/fx-rate")
    o.ask("dollars", "I bought 1,000 dollars. What did they cost me and what are they worth?", "Investments", "Currencies")

    # Zakat: he picks his zakat day once, gives part of it from his pay account (spending in the Zakat category)
    # and reads what is still to pay. It is an estimate by the common rule, said once.
    o.notes["zakat_off"] = b.open("/settings")                    # zakat is off until he turns it on
    o.notes["zakat_on"] = b.submit({"on": "1"}, action="/zakat/enabled")
    o.ask("zakat_start", "Do I owe zakat?", "Transactions", "Accounts", "Zakat")
    o.notes["zakat_day"] = b.submit({"zakat_day": "2027-12-01"}, button="Save zakat day")
    o.notes["zakat_before"] = b.go("Transactions", "Accounts", "Zakat")
    o.notes["zakat_figures_before"] = o.c.zakat.assess("2027-09-30")
    o.enter("CIB Payroll", "2027-09-30", "Charity", "Zakat", "-1,000")
    o.ask("zakat", "And how much is still to pay?", "Transactions", "Accounts", "Zakat")
    o.notes["zakat_figures_after"] = o.c.zakat.assess("2027-09-30")
    o.ask("zakat_plan", "Does Cash planning know about it?", "Cash planning")


@pytest.fixture(scope="module")
def mohab(tmp_path_factory):
    pinned = os.environ.get("LIGHTNING_TODAY")
    with pytest.MonkeyPatch.context() as patch:
        # Records are stamped with the day Mohab made them, not the day the test runs.
        patch.setattr(dates, "_local_now", lambda: datetime.combine(dates.today(), time(12), timezone.utc))
        c = build(tmp_path_factory.mktemp("mohab") / "mohab.db")
        # This reference profile retains its explicit salary-based cushion. New profiles default to
        # spending, covered in test_emergency_basis; every action in the year still uses the screens.
        c.budgets.set_emergency_basis("income")
        try:
            person = Mohab(c)
            _live_the_year(person)
            yield person
        finally:
            c.db.close()
            os.environ["LIGHTNING_TODAY"] = pinned or ""


# ------------------------------------------------------------------ what Mohab found, question by question
# Each test: the route from the Overview, then what the page told him.

def route(mohab, key):
    """The pages he went through, without the period each one remembered in its address."""
    return [step.split("?")[0] for step in mohab.answers[key].trail]


def test_an_empty_lightning_says_where_to_start(mohab):
    answer = mohab.answers["start"]
    assert route(mohab, "start") == ["/"]
    assert answer.shows("Where does your salary land?", "Bank account", "Certificates", "Brokerage", "Gold and other things")


def test_six_accounts_with_their_balances(mohab):
    answer = mohab.answers["accounts"]
    assert route(mohab, "accounts") == ["/", "/accounts"]
    assert answer.figure("In your accounts") == D("141700")  # the retired "Total balance" (guideline 3.33 Accounts Lead)
    for name in ("CIB Payroll", "Cash wallet", "Vodafone Cash", "THNDR", "NBE 3-year certificate", "Gold at home"):
        assert answer.shows(name)


def test_the_overview_says_what_to_set_up_next_and_then_gets_out_of_the_way(mohab):
    setup = mohab.answers["setup"]
    assert route(mohab, "setup") == ["/"]
    # Accounts are in; moving money into the NBE certificate is not history yet (review 2026-10-04: the
    # step ticked on the CD purchase alone). History, salary, the emergency fund and the budget are next.
    assert setup.shows("Get set up", "1 of 5 done", "Bring in your history", "Add your salary and bills",
                       "Set an emergency fund", "Make a budget")
    # With the CIB statement half reviewed, the step points back to it instead of ticking.
    assert mohab.answers["import_waiting"].shows("Bring in your history", "cib-jul-sep.csv is waiting for your review",
                                                 "Finish the import")
    assert not mohab.answers["needs_you"].shows("Get set up")  # all five done by October


def test_dates_typed_as_day_and_month_become_full_dates(mohab):
    assert mohab.answers["opening"].shows("2026-07-01")


def test_the_import_posts_what_he_decided_and_skips_the_card_payment(mohab):
    assert mohab.notes["questions"].shows("Suggested categories", "Eating out")
    assert mohab.notes["review"].shows("Known merchant", "Use suggestion")
    assert mohab.notes["import"].shows("42 posted · 1 skipped · 0 duplicates")


def test_what_he_owns_leaves_out_moms_money(mohab):
    position = mohab.answers["position"]
    assert route(mohab, "position") == ["/"]
    assert position.shows("Excludes money held for others")
    assert position.figure("What you own Excludes money held for others") == D("250565")  # reports show whole pounds
    assert position.figure("Gold") == D("57195")  # 8 g + 4.3 g of 21K at 4,650
    moms = mohab.answers["moms_money"]
    assert route(mohab, "moms_money") == ["/", "/transactions", "/money-from-others"]
    assert moms.shows("Mom CIB Payroll 10,000")


def test_what_he_owes_and_when_the_car_is_paid_off(mohab):
    answer = mohab.answers["owe"]
    assert route(mohab, "owe") == ["/", "/plan/loans"]
    assert answer.figure("Loans still to pay") == D("52500")
    assert answer.shows("Paid off on 2028-06-05", "3 of 24 paid")


def test_safe_to_spend_until_payday(mohab):
    answer = mohab.answers["safe"]
    assert route(mohab, "safe") == ["/", "/plan"]
    # 20,000 of a 270,000 emergency target: the top-up the budget asks for (250,000 over 24 months,
    # 10,417) is kept back too, as Saving for goals is (owner request 2026-10-05: one plan).
    # Audit 2026-10-15: the 400 of cash in THNDR is kept apart from spendable cash (40,937 before).
    assert answer.figure("Safe to spend today") == D("40486")  # BU-3: a plan 51 rounder than before
    assert answer.shows("Expected by payday")  # the secondary line (owner, 2026-11-18); the chip says today
    assert answer.shows("Budget until payday −1,360 Emergency fund top-up −10,417 Safe to spend today 40,486")


def test_free_cash_shows_what_was_taken_off(mohab):
    answer = mohab.answers["free_cash"]
    assert answer.shows("Cash you own 72,663 Kept apart −400 THNDR EGP 400 Reserves −20,000 Emergency fund 20,000")
    assert answer.figure("Free cash Forecast") == D("52263")  # the rows above say what was taken off


def test_september_spending_by_category(mohab):
    answer = mohab.answers["where"]
    assert route(mohab, "where") == ["/", "/birdview/expenses"]
    assert answer.shows("Spent 23,390 EGP −1,364 · 6% Against 2026-08", "Housing & rent 12,000 · 51%")
    # Rent did not change and food moved by 5 EGP: both read 0%, never "+0%" or "−0%".
    assert answer.shows("Housing & rent 12,000 12,000 0%", "Food & groceries 4,666 4,671 0%")


def test_the_budget_says_what_is_over(mohab):
    answer = mohab.answers["plan"]
    assert route(mohab, "plan") == ["/", "/budget"]
    # Each category over plan is a Needs you row under the Lead (guideline 3.33, A09), the largest with a way to cover it.
    # BU-3: his first plan offers round limits (68 is 50, 4,666 is 4,700, 671 is 650, 1,480 is 1,500, 15 is 50).
    # BU-2 (3H2): Transportation 40 over its 50 is small (under 100): it reads rose and "over" on its bar and raises
    # no Needs you row (an overspend needs 100 or more and 5% of its plan for that); Food is now inside its 4,700.
    assert not answer.shows("Needs you ·")
    assert answer.shows("Transportation 90 of 50 40 over") and answer.shows("Food & groceries 4,671 of 4,700 29 left")
    assert answer.shows("Eating out 634 of 650 16 left", "Fees & charges 15 of 50 35 left", "Shopping 0 of 1,300")
    # Each "80 of 67 · 13 over" adds up as he reads it: plans built from his spending are whole EGP.
    for spent, planned, gap, word in re.findall(r"([\d,]+) of ([\d,]+) ([\d,]+) (over|left)", answer.screen.text):
        spent, planned, gap = (money(x) for x in (spent, planned, gap))
        assert gap == (spent - planned if word == "over" else planned - spent), (spent, planned, gap, word)


def test_investments_lead_with_the_periods_result(mohab):
    answer = mohab.answers["investing"]
    assert route(mohab, "investing") == ["/", "/investments"]
    # 5,673 from prices and the dividend, plus the certificate's 1,833 interest paid into CIB
    assert answer.shows("Portfolio value 2026-09") and answer.shows("+7,506 Net gain or loss")  # the Lead's comparison (3.33)


def test_data_checks_pass_after_setup(mohab):
    assert route(mohab, "checks") == ["/", "/settings", "/checks"]  # Your data opens first (owner, 2026-10-29)
    assert mohab.answers["checks"].shows("8 checks passed")


def test_adding_an_investment_confirms_it_by_name(mohab):
    message = mohab.notes["new_fund"].text
    assert "Azimut money market fund" in message and "FND:AZMM" not in message


def test_needs_you_lists_the_bills_that_are_due(mohab):
    due = mohab.notes["due_todo"]
    assert due.shows("Landlord", "Car loan", "Pay")


def test_paying_from_the_overview_moves_net_worth_only_by_the_salary(mohab):
    before = mohab.answers["needs_you"].figure("Net worth Excludes money held for others")
    after = mohab.answers["paid_from_overview"].figure("Net worth Excludes money held for others")
    assert after - before == D("45000")  # rent and the loan were already owed
    paid = mohab.notes["paid_todo"]
    assert not paid.shows("Landlord") and not paid.shows("Car loan")
    # Confirming those payments does not dismiss independent certificate receipt decisions.
    assert paid.shows("interest arrived")


def test_a_mistake_is_fixed_in_place_and_a_double_entry_deleted(mohab):
    register = mohab.answers["fixed"]
    assert register.shows("2026-10-26 Carrefour Food & groceries −4,060")  # r59 P3: no Notes column
    assert "−4,600" not in register.screen.text
    assert register.screen.text.count(register.screen.said("2026-10-10 Talabat Eating out")) == 1


def test_the_atm_fee_is_only_inside_others(mohab):
    # Four, then Other (guideline 3.6): the fees (the monthly 15 and the ATM's 25) are inside Other, with
    # Eating out 670, Utilities & bills 1,480 and Gifts & donations 2,000.
    assert mohab.answers["atm"].shows("Other 4,190")


def test_a_refund_lowers_money_out(mohab):
    assert mohab.answers["refund"].shows("Spent 32,701 EGP +9,311 · 40% Against 2026-09")


def test_where_it_went_adds_up_to_money_out(mohab):
    # Fixed 2026-10-04: the refund-only category is its own row, and shares are of what was spent.
    text = mohab.answers["refund"].screen.text
    table = text[text.find("Show the numbers Category Spent Share"):text.find("Is this period unusual?")]
    body, footer = table[:table.rfind(" Spent ")], table[table.rfind(" Spent "):]
    rows = re.findall(r"([−+]?[\d,]+(?:\.\d\d)?) [−]?[\d.]+%", body)
    assert sum(money(m) for m in rows) == D("32701") == money(footer)
    assert "Refunds took 1,299 off money out: Shopping" in text
    assert "Housing & rent 12,000 · 37%" in text      # 12,000 of 32,701, not of 34,000


def test_a_repair_paid_from_the_emergency_fund(mohab):
    answer = mohab.answers["emergency"]
    assert route(mohab, "emergency") == ["/", "/plan/reserves"]  # Safety opens on Reserves
    assert answer.shows("13,500 of 270,000")


def test_checking_october_against_the_bank_balance(mohab):
    answer = mohab.answers["reconcile"]
    assert route(mohab, "reconcile") == ["/", "/accounts/1", "/accounts/1/reconcile"]
    assert answer.figure("Difference") == 0
    assert answer.shows("It matches")   # one typed balance, no line-by-line clearing


def test_a_dividend_is_listed_under_dividends_collected(mohab):
    assert route(mohab, "dividend")[:2] == ["/", "/investments"]
    assert mohab.answers["dividend"].shows("2026-11-20", "Commercial International Bank")


def test_the_dividends_list_says_how_much(mohab):
    assert mohab.answers["dividend"].shows("300")  # IV-11AJ4: whole EGP, as the approved mockup shows


def test_a_reimbursed_work_expense_leaves_no_spending(mohab):
    text = mohab.answers["work"].screen.text
    assert mohab.answers["work"].shows("Spent 23,415 EGP 0 · 0% Against 2026-11")  # the same as November
    assert "Work" not in text[text.find("Where did it go?"):text.find("Is this period unusual?")]


def test_the_bonus_shows_in_money_in(mohab):
    answer = mohab.answers["bonus"]
    assert answer.shows("Bonus 90,000")


def test_average_monthly_income_ignores_the_bonus_and_counts_early_pay_when_due(mohab):
    assert mohab.answers["bonus_budget"].figure("Average monthly income") == D("45000")


def test_an_early_payday_is_suggested_and_settles_once_confirmed(mohab):
    assert re.search(r"ACME Egypt Income [^+]* 1 due", mohab.answers["january_pay"].screen.text)
    assert not re.search(r"ACME Egypt Income [^+]* \d+ due", mohab.answers["january_pay_after"].screen.text)


def test_salary_paid_early_is_offered_for_linking_not_counted_twice(mohab):  # 7K
    assert mohab.notes["early_salary_todo"].shows("ACME Egypt", "arrived early")


def test_a_yearly_bill_is_spread_over_the_months_left(mohab):
    answer = mohab.answers["set_aside"]
    assert route(mohab, "set_aside") == ["/", "/plan"]
    assert answer.shows("Saving for goals −2,250")


def test_a_raise_waits_for_mohab_to_confirm_it(mohab):
    # A different amount is suggested, never matched on its own: he chooses it.
    assert re.search(r"ACME Egypt Income [^+]* 1 due", mohab.answers["raise"].screen.text)


def test_recurring_offers_the_raise_for_later_months(mohab):
    assert mohab.notes["raise_offered"]


def test_after_the_raise_the_plan_is_at_50000(mohab):
    assert re.search(r"ACME Egypt Income [^+]*\+50,000", mohab.answers["raise_after"].screen.text)


def test_an_early_paid_january_is_not_a_month_that_saved_too_little(mohab):
    # January's pay came on 24 December: the Overview says what happened, and Needs you does not call it
    # a month that missed the savings target (less than half the usual income came in).
    answer = mohab.answers["january_saved"]
    assert answer.shows("Savings rate Watch — 21,582 more went out than the 1,833 that came in")  # r60 P2: the chip says Watch
    assert not answer.shows("saved less than your target")


def test_financial_health_says_the_early_paid_january_in_words(mohab):
    # As the Overview does: a rate of −1,177% says nothing when the pay landed in December.
    answer = mohab.answers["raise_target"]
    assert answer.shows("Savings rate — Needs you 21,582 more went out than the 1,833 that came in 2027-01")
    assert not answer.shows("1177")


def test_needs_you_offers_the_raise_to_the_plan(mohab):
    # Recurring says 50,000 and his average still 45,000: plan with it, save the difference, or wait.
    offer = mohab.answers["income_up"]
    assert route(mohab, "income_up") == ["/", "/todo", "/budget", "/budget/raise"]
    assert offer.shows("Recurring expects 50,000 EGP a month; your average is 45,000",
                       "What should the plan do with 5,000 EGP more a month?",
                       "Most you can plan becomes 36,313 EGP; your 20% target stays",
                       "Keep today’s plan and raise your savings target to 28.0%")
    # 20% of 45,000 is 9,000; with the 5,000 raise he keeps 14,000 of 50,000.
    assert mohab.notes["raise_saved"].shows("Savings target raised to 28.0%: the plan stays and saves the difference. "
                                            "Most you can plan this month is now 31,313; this month's plan fits.")
    assert mohab.answers["raise_target"].shows("Good from At least 28.0%")


def test_a_plan_below_both_loans_is_named_and_fixed(mohab):
    answer = mohab.answers["loans_planned"]
    assert answer.shows("Loan payments is planned below its bills Planned 2,500 EGP; bills and loan payments "
                        "scheduled this month come to 4,500. Change the plan")
    assert mohab.notes["loans_replanned"].shows("Budget saved.")
    assert not mohab.answers["loans_planned_after"].shows("planned below its bills")


def test_safe_to_spend_keeps_the_rest_of_the_savings_target(mohab, monkeypatch):
    # His 28% target is 13,533 of 48,333; the emergency top-up already holds back 11,521 of it.
    monkeypatch.setenv("LIGHTNING_TODAY", "2027-04-30")
    gross = mohab.c.budgets.owned_spending("2027-04-01", "2027-04-30")
    funding = mohab.c.budgets.funding.by_category("2027-04-01", "2027-04-30")
    summary = mohab.c.budgets.plan_summary("2027-04", schedule=mohab.c.schedules.view())
    # The year-long Vodafone statement (the last thing he does) posts its ready rows: 7,219 EGP of them fall in April.
    vodafone = D("7219")
    assert sum(gross.values(), D(0)) == D("34415") + vodafone
    assert sum((row["reserve"] for row in funding.values()), D(0)) == D("9000")
    assert (summary["planned"], summary["spent"], summary["left"]) == (D("26750"), D("25415") + vodafone, D("1335") - vodafone)
    assert route(mohab, "safe_keeps_saving") == ["/", "/plan"]
    answer = mohab.answers["safe_keeps_saving"]
    assert answer.shows("Free cash 312,505", "Emergency fund top-up", "Rest of savings target", "Safe to spend today")
    section = answer.screen.html.split('id="plan-build"', 1)[1].split('</details>', 1)[0]
    rows = re.findall(r'<span class="chart-fall-label">([^<]+)</span>.*?'
                      r'<b class="chart-fall-value">([^<]+)</b>', section, re.S)
    values = [int(value.replace(',', '').replace('−', '-')) for _, value in rows]
    raw = mohab.notes["safe_raw_forecast"]
    assert [name for name, _ in rows[:-1]] == [name for name, _ in raw.safe_to_spend_parts]
    assert rows[-1][0] == "Safe to spend today" and values[0] == 312505
    assert sum(values[:-1]) == values[-1]
    assert raw.safe_to_spend == sum((value for _, value in raw.safe_to_spend_parts), D(0))
    from lightning.core.money import quantize
    expected = 297637  # BU-3: the round plan is 51 more than the exact one
    assert dict(raw.safe_to_spend_parts)["Budget until payday"] == -1335
    assert values[-1] == quantize(raw.safe_to_spend, 0) == expected
    assert quantize(dict(raw.safe_to_spend_parts)["Emergency fund top-up"], 0) == -11521
    assert quantize(dict(raw.safe_to_spend_parts)["Rest of savings target"], 0) == -2013
    for displayed, (_, actual) in zip(values, raw.safe_to_spend_parts):
        assert abs(D(displayed) - actual) < 1



def test_a_goal_the_plan_cannot_reach_says_when_and_what_else_works(mohab):
    answer = mohab.answers["laptop"]
    assert answer.shows("New laptop", "30,000 · a month", "Set aside")      # why, behind its "?" (never a block of text)
    why = html.unescape(re.search(r'New laptop.{0,200}?data-tip="([^"]+)"', answer.screen.html, re.S).group(1))
    assert why == answer.screen.said("Due 2027-06-30 · it needs 30,000 EGP a month and "
                        "your plan leaves 23,250 for it. Setting aside 23,250 a month, it is ready in July 2027. "
                        "Set aside 60,000 of your 338,923 free cash now, or give it a later date.")
    assert mohab.notes["laptop_set_aside"].shows("Updated cash assigned to New laptop.")
    assert not mohab.answers["laptop_after"].shows("30,000 · a month")
    assert mohab.answers["laptop_late"].shows("New laptop", "60,000 · past its date")
    assert mohab.notes["laptop_done"].shows("Completed New laptop; its assigned cash is free again.")


def test_installments_are_owed_like_a_loan(mohab):
    answer = mohab.answers["owe_more"]
    assert answer.figure("Loans still to pay") == D("61500")
    assert answer.shows("Phone installments", "Last payment 2028-03-15")


def test_eid_gifts_given_are_spending_and_gifts_received_are_not(mohab):
    assert mohab.answers["eid"].shows("Spent 26,415 EGP", "Gifts & donations 5,000 · 19%")


def test_a_tag_in_a_note_gathers_eid(mohab):
    """He wrote #Eid and #eid in two notes; the tag's link opens both, with their money in and out."""
    assert route(mohab, "eid_tag")[-1] == "/transactions"
    assert mohab.answers["eid_tag"].shows("Tagged #eid · 2 transactions · Money in 1,000.00 · Money out 3,000.00",
                                         "For the nephews")


def test_a_sale_shows_its_gain_after_fees(mohab):
    """An amount-only sale removes 75 units, with gains based on net proceeds after fees (BT-12AO)."""
    answer = mohab.answers["sale"]
    assert route(mohab, "sale")[:2] == ["/", "/investments"]   # then the holding itself
    assert answer.shows("Gain from sales +1,025", "Total return +2,375")  # 7,100 − 75/150 of 12,150


def test_the_insurance_is_paid_from_its_goal(mohab):
    assert mohab.answers["insurance"].shows("Car insurance", "9,000 spent · 0 still set aside")


def test_the_rent_rise_is_offered_and_taken(mohab):
    assert mohab.answers["rent"].shows("Last paid 13,200 Use 13,200 from now on")
    # IV-12Q4: one list, the row itself (the doubled bar list above it is gone)
    assert re.search(r"Landlord Subscription · [^−]*Housing & rent[^−]*−13,200", mohab.answers["rent_after"].screen.text)


def test_the_rent_rise_reaches_the_budget(mohab):
    assert mohab.answers["rent_planned"].shows("Housing & rent is planned below its bills Planned 12,000 EGP; "
                                               "bills and loan payments scheduled this month come to 13,200.")
    assert mohab.notes["rent_replanned"].shows("Budget saved.")
    assert not mohab.answers["rent_planned_after"].shows("planned below its bills")


def test_the_trip_goal_keeps_what_was_not_spent(mohab):
    text = mohab.answers["trip"].screen.text
    assert re.search(r"Sahel trip .*?800\b", text)


def test_end_of_service_is_not_monthly_pay(mohab):
    assert mohab.answers["end_of_service"].figure("Average monthly income") == D("50000")


def test_between_jobs_the_next_pay_is_the_new_employer(mohab):
    answer = mohab.answers["next_pay"]
    # NF-7AR: with no payday left in September the calendar opens on October, and its payday day lists Valeo.
    assert answer.shows("Safe to spend today", "Expected by payday", "2027-10-01", "Payday")
    assert "Valeo" in answer.screen.text and "55,000" in answer.screen.text


def test_looks_recurring_offers_fixed_monthly_spending_but_not_investment_income(mohab):
    answer = mohab.answers["looks_recurring"]
    assert route(mohab, "looks_recurring") == ["/", "/plan", "/plan/recurring"]
    offered = re.findall(r"<b>([^<]+)</b><small class=\"muted\">\d+ months", answer.screen.html)
    assert {"Mom", "Talabat", "Seoudi"} <= set(offered)
    assert "NBE" not in offered  # certificate interest is already in the forecast
    assert mohab.notes["not_recurring"].shows("Mom will not be suggested again.")
    assert not re.search(r"<b>Mom</b><small", mohab.notes["not_recurring"].html)


def test_search_finds_a_page_through_a_typo(mohab):
    assert route(mohab, "search") == ["/", "/search", "/plan/loans"]  # the typed search is a form, not a page in the trail
    assert mohab.answers["search"].shows("Loans still to pay")


def test_is_my_debt_under_control(mohab):
    """Cash planning › Loans leads with three ratios, each with the two amounts it divides, and those
    amounts are the Overview's own (2026-09-30: the car loan has 21 payments of 2,500 left)."""
    debt, overview = mohab.answers["debt"], mohab.answers["free_cash"]
    assert route(mohab, "debt") == ["/", "/plan", "/plan/loans"]
    assert [overview.figure(x) for x in ("What you owe", "Net worth", "Cash you own")] == [D("-52500"), D("198065"), D("72663")]
    assert debt.shows("Debt to net worth Good 26.5 % 52,500 owed against 198,065 net worth Your limit 30%",
                      "Debt to cash 2026-09-30 72.3 % 52,500 owed against 72,663 cash you own",
                      "Loan payments to income Good 5.6 % 2,500 a month of 45,000 income Your limit 20%")


def test_how_much_of_my_income_is_already_promised(mohab):
    """Cash planning › Recurring: bills and subscriptions a month plus the car loan's 2,500, of income."""
    fixed = mohab.answers["fixed_costs"]
    assert route(mohab, "fixed_costs") == ["/", "/plan", "/plan/recurring"]
    assert fixed.figure("Bills and subscriptions") + D("2500") == D("15630")
    assert fixed.shows("Fixed costs to income Good 34.7 % 15,630 a month of 45,000 income Your limit 50%")


def test_what_is_left_to_pay_this_month_and_on_which_days(mohab):
    """Cash planning › Upcoming (NF-7AR), 6 October after paying rent and the car: what is left is the internet
    and the electricity, the month's total is Recurring's 15,630, and the day list opens on the next bill."""
    upcoming = mohab.answers["upcoming"]
    assert route(mohab, "upcoming") == ["/", "/plan", "/plan/upcoming"]
    assert upcoming.figure("Left to pay in October") == D("1130")    # WE Internet 650 + North Cairo Electricity 480
    assert upcoming.shows("1,130 left to pay in October, on 2 days.", "14,500 paid of 15,630 due in October",
                          "Payday 1 Nov", "20 Oct WE Internet Bills · Due 650")


def test_the_emergency_fund_in_months(mohab):
    answer = mohab.answers["last"]
    assert answer.shows("Emergency fund covers 0.3 months")


def test_the_emergency_fund_in_months_of_spending(mohab):
    answer = mohab.answers["last_in_spending"]
    # 13,500 left in the fund after the repair, over June to August's spending (no one-offs, no investing)
    assert answer.shows("Emergency fund covers 0.4 months", "Of average monthly spending. The aim is six.",
                        "2027-06 to 2027-08 · 3 months with spending", "Counted in months of spending")
    assert answer.figure("Average monthly spending") == D("31348")


def test_the_year_on_the_overview(mohab):
    answer = mohab.answers["year"]
    assert answer.figure("Savings rate") == D("50.5")  # r60 P2: no chip repeats the header's period
    # Answer first (guideline 3.33): the change is the Net worth Lead's comparison, "+383,284 in these dates".
    assert answer.shows("2026-10-01 to 2027-09-30")
    assert money(re.search(r'class="lead-compare"><b[^>]*>([^<]+)</b>', answer.screen.html).group(1)) == D("383284")  # dated receipts: 42,000 debt paydown belongs to this year
    assert answer.figure("Loans still to pay") == D("34500")


def test_the_years_spending(mohab):
    assert mohab.answers["year_spending"].shows("Spent 333,266 EGP", "Housing & rent 148,800 · 45%")


def test_the_years_investments(mohab):
    # 1,025 from the sale + 225 price change + 300 dividends + 12 × 1,833.33 of certificate interest
    assert mohab.answers["year_investing"].shows("2026-10-01 to 2027-09-30", "+23,550 Net gain or loss")  # the Lead (3.33)
    # The interest lands on CIB Payroll from NBE, the certificate's bank, and is still the certificate's return.
    assert mohab.answers["flat"].shows("100,000 100,000 +27,500 +27.5%")
    holdings = mohab.answers["flat"].screen.html.split('id="holdings-table"', 1)[1].split('</table>', 1)[0]
    assert '<small' not in holdings and 'data-horizon-edit' not in holdings


def test_data_checks_pass_after_a_year(mohab):
    assert mohab.answers["year_checks"].shows("8 checks passed")


def test_cash_ownership_and_external_expense_keep_the_account_total(mohab):
    flow = mohab.notes["cash_ownership"]
    assert flow["assignment"].shows("Ownership change")
    assert flow["expense"].shows("Expense paid for you", "Food & groceries", "Mom")
    assert flow["gross_before"] == flow["gross_after_assignment"] == flow["gross_after_expense"]


# ------------------------------------------------------------------ what users reported (user feedback, batch 001)
# The pain points from feedback batch 001, met by Mohab on his way through the year.
# Fixed points are checked like any other answer; each named gap has a direct screen assertion.

def _review_choices(screen: Screen, prefix: str) -> list[str]:
    """The choices one row's category picker offers (every row offers the same)."""
    form = screen.form("ready rows")
    first = next(name for name in form.fields if name.startswith(prefix))
    return [label for _, label in form.options[first]]


def test_leaving_an_import_keeps_it_waiting_on_the_overview(mohab):
    assert route(mohab, "import_waiting") == ["/"]
    assert mohab.notes["import_todo"].shows("cib-jul-sep.csv", "rows wait", "Finish")


def test_import_csv_leads_back_to_the_waiting_import(mohab):
    assert mohab.notes["import_again"].shows("cib-jul-sep.csv is waiting for you", "Continue the review", "Discard it")


def test_one_decision_per_name_in_the_import(mohab):
    # 43 rows from three months of CIB are 17 names: he answers 17 times, not 43.
    assert mohab.notes["import_decisions"] == 17


def test_the_import_asks_its_questions_before_its_rows(mohab):
    # 43 rows open as a few questions with a count each; the rows are one click away (NF-7AB1).
    page = mohab.notes["questions"]
    assert 'class="import-summary"' in page.html and '<div class="import-line' not in page.html
    assert page.shows("Needs you", "See every row")


def test_thndr_can_be_where_a_transfer_went(mohab):
    assert re.search(r'<option value="THNDR" data-pick="account:\d+"', mohab.notes["review"].html)


def test_an_unanswered_category_starts_empty(mohab):
    # Nothing to delete before choosing: an empty "Choose a category"; "Uncategorized" is still a choice.
    form = mohab.notes["review"].form("ready rows")
    categories = {name: value for name, value in form.fields.items() if re.fullmatch(r"category_\d+", name)}
    assert categories and all(value == "" for value in categories.values())
    assert "Uncategorized" in _review_choices(mohab.notes["review"], "category_")


def test_category_choices_sit_under_their_group(mohab):
    # Guideline 3.6: the L1 as a header with its categories under it, never "L1 › L2".
    html = mohab.notes["review"].html
    select = html[html.index('name="category_'):]
    select = select[:select.index("</select>")]
    groups = dict(re.findall(r'<optgroup label="([^"]+)">(.*?)</optgroup>', select, re.S))
    assert ">Transportation<" in groups["Personal"] and ">Transportation<" in groups["Work"]
    assert "›" not in select


def test_a_saved_change_says_so_in_a_status_message(mohab):
    assert re.search(r'class="flash"[^>]*role="status"', mohab.notes["prices_saved"].html)


def test_certificate_keeps_its_purchase_value_without_month_end_price_prompts(mohab):
    certificate = next(asset for asset in mohab.c.assets.investments(active_only=True)
                       if asset.name == "NBE 3-year certificate · 22%")
    screen = mohab.b.go("Investments", "Prices")
    assert certificate.name in screen.text and f'name="p_{certificate.id}"' not in screen.html
    assert f'name="value_{certificate.id}"' not in screen.html
    assert all(row["asset_id"] != certificate.id for row in mohab.c.reevaluations.pending_prices())


def test_an_emergency_target_above_his_cash_is_flagged(mohab):
    assert mohab.answers["emergency_target"].shows("more than the cash you own")


def test_old_prices_are_flagged_and_fresh_ones_are_not(mohab):
    # Honest numbers: a year on, his fund, shares and gold still carry September 2026 prices.
    assert mohab.notes["all_time_todo"].shows("Prices", "out of date", "Update")
    assert not mohab.notes["position_todo"].shows("out of date")   # priced the same evening


def test_the_savings_rate_for_all_time(mohab):
    assert mohab.answers["all_time"].figure("Savings rate") == D("50.3")  # r60 P2


def test_the_overview_says_which_parts_follow_the_period(mohab):
    answer = mohab.answers["past_month"]
    assert answer.shows("Your position", "As of 2026-10-31")  # the flows and Month by month moved to Spending (owner, 2026-10-21)
    assert answer.shows("Through 2026-10-31")


def test_your_position_follows_the_period_end(mohab):
    # Feedback ticket 80 (2026-10-14): a card that ignores the period beside a chart that follows it confused.
    assert mohab.answers["past_month"].shows("Your position As of 2026-10-31")


def test_where_money_went_folds_small_categories_into_other(mohab):
    assert mohab.answers["year_spending"].shows("Where money in went", "Other")  # on Spending (owner, 2026-10-21)


def test_a_month_of_spending_is_shown_day_by_day(mohab):
    assert mohab.answers["where"].shows("Day by day")


def test_a_year_of_spending_is_shown_month_by_month(mohab):
    assert not mohab.answers["year_spending"].shows("Day by day")


def test_categories_say_which_way_money_moves_and_whether_it_repeats(mohab):
    assert mohab.answers["categories"].shows("− Expense + Income ± Both Recurring Outside the budget")


def test_categories_need_no_sign_key(mohab):
    assert not mohab.answers["categories"].shows("− expense · + income · ± both")


def test_a_monthly_investing_goal_is_kept(mohab):
    screen = mohab.answers["invest_monthly"].screen
    assert any("month" in name for form in screen.forms for name in form.fields)
    mohab.b.open(screen.path)
    # IV-11AJ4: one amount; "Invest this every month" makes it the goal, and the planner opens on it.
    mohab.b.submit({"amount": "3000", "every_month": "1"}, button="Show the split")
    saved = mohab.b.open("/investments/planner")
    assert any(name == "amount" and value == "3000" for form in saved.forms for name, value in form.fields.items())
    assert saved.shows("Invest this every month")
    assert any(form.multi.get("every_month") == ["1"] for form in saved.forms)  # the box stays ticked


def test_selected_rows_can_be_edited_together(mohab):
    assert mohab.answers["bulk"].shows("Set category")
    rows = mohab.notes["bulk_rows"]
    assert rows >= 12   # one Talabat order a month, and the doubled one he deleted is gone
    done = mohab.notes["bulk_done"]
    assert done.shows(f"Food & groceries is now the category of {rows} rows.")
    assert done.shows("Talabat Food & groceries") and "Talabat Eating out" not in done.text


def test_food_over_plan_two_months_running_gets_room_from_shopping(mohab):
    # Talabat is Food now (the bulk change above), so July and August ran up to 450 over its round 4,700 plan (BU-3): one move fixes September on.
    answer = mohab.answers["food_over"]
    assert answer.shows("Food & groceries over plan two months running Over its plan in July and August, by up to "
                        "450 EGP. Move 450 from Shopping, which had that left both months. Move it")
    popup = mohab.notes["move_popup"]  # NF-12AJ: two months running starts on the usual plan; this month alone is offered too
    assert popup.shows("Move plan to Food & groceries", "Cover this month September 2027 only",
                       "Change my usual plan Every month from September 2027")
    assert 'value="usual" checked' in popup.html
    assert mohab.notes["moved"].shows("Moved plan from Shopping to Food & groceries from 2027-09 on.")
    assert not mohab.answers["food_over_after"].shows("over plan two months running")


def test_a_fund_can_be_valued_by_its_total(mohab):
    screen = mohab.answers["fund_value"].screen
    field = next(field for block in re.findall(r"(?s)<tr\b.*?</tr>", screen.html)
                 if "Azimut" in re.sub(r"<[^>]+>", " ", block)
                 for field in re.findall(r'<(?:input|select|textarea)\b[^>]*\bname="([^"]+)"', block)
                 if field.startswith("value_"))
    mohab.b.open(screen.path)
    saved = mohab.b.submit({"date": "2027-09-30", field: "20000"}, button="Save prices")
    assert saved.shows("Saved 1 price")
    asset_id = int(field.removeprefix("value_"))
    values = [p.value for p in mohab.c.investments.portfolio("2027-09-30").open if p.asset_id == asset_id]
    assert abs(sum(values) - D("20000")) < D("0.01")


def test_other_investments_are_in_the_investment_analysis(mohab):
    assert route(mohab, "flat") == ["/", "/investments"]
    assert mohab.answers["flat"].shows("Real estate", "400,000")  # named, not lost under Other Investments (owner, 2026-12-22)
    # Recording the flat is not growth: the investments line and the net worth chart both say so.
    assert re.search(r"Holdings value change .*?excluding 400,000 you already owned", mohab.answers["flat"].screen.text)
    assert mohab.answers["flat_jump"].shows("2027-09 includes 400,000 of opening balances: yours before, so not a change.")


def test_the_flat_can_be_given_a_new_value(mohab):
    page = mohab.notes["flat_page"]
    assert any("value" in (text or "").casefold() for form in page.forms for text, *_ in form.buttons)
    account_id = int(re.search(r"/accounts/(\d+)", page.path).group(1))
    mohab.b.open(page.path)
    saved = mohab.b.submit({"date": "2027-09-30", "value": "425000"}, button="Update value")
    assert saved.shows("Dated estimated value saved")
    assert mohab.c.reporting.account_value(account_id, "2027-09-30") == D("425000")


def test_a_300_row_statement_with_seven_columns_reaches_review(mohab):
    form = mohab.notes["big_review"].form("ready rows")
    # The review draws the first rows and offers the rest (IT-7AA8); unseen rows post with their suggestions.
    drawn = sum(name.startswith("notes_") for name in form.fields)
    assert 0 < drawn < 300 and "Show more rows" in mohab.notes["big_review"].text


def test_a_review_with_errors_still_has_a_way_on_and_a_way_back(mohab):
    screen = mohab.notes["import_error"]
    # The ready rows post; the row with the bad date, and every row still undecided, stay in review.
    assert screen.shows("Import updated: 168 posted", "Some rows still need review")
    assert screen.form("ready rows")
    assert screen.link("Finish later").href == "/accounts/3"


def test_a_waiting_import_can_be_discarded(mohab):
    assert mohab.notes["import_error"].shows("Discard this import")


def test_several_statements_can_be_uploaded_together(mohab):
    assert re.search(r'<input[^>]*type="file"[^>]*\bmultiple\b', mohab.notes["upload_form"].html)


def test_a_small_difference_from_the_bank_is_one_adjustment(mohab):
    check = mohab.notes["wallet_check"]
    assert check.shows("A small difference", "Lightning is 30.00 EGP above your bank", "Post adjustment of −30.00")
    assert mohab.notes["wallet_adjusted"].shows("Balance adjustment", "The account now matches your bank")
    assert mohab.notes["wallet_adjusted"].shows("2027-09-30 Balance adjustment Bank showed",  # r59 P3: the note sits under the payee
                                                "Unaccounted spending −30 Edit 42,950")
    assert mohab.notes["wallet_rechecked"].shows("It matches")


def test_a_big_difference_from_the_bank_is_reviewed_not_adjusted(mohab):
    check = mohab.notes["cib_check"]
    assert check.shows("Too big to adjust", "Review 2027-09 row by row", "Import the statement again")
    assert not any("Post adjustment" in (text or "") for form in check.forms for text, *_ in form.buttons)
    review = check.link("Review 2027-09 row by row").href
    assert review.startswith("/accounts/1?date_from=2027-09-01&date_to=2027-09-30&return_to=/accounts/1/reconcile")


def test_settings_prepares_one_owned_ai_analysis_workbook(mohab):
    from io import BytesIO
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    screen = mohab.b.go("Settings", "Your data")
    assert screen.shows("Your data", "Ask an AI") and 'href="/settings/ask-ai"' in screen.html  # IV-12Y5: its one home
    screen = mohab.b.open("/settings/ask-ai")
    assert screen.shows("Ask an AI", "All time", "This year", "Month", "Custom",
                        "Copy for AI", "Save as a file", "Hide names", "Digest", "Standard", "Full",
                        "Review my period", "Where did the money go", "Check my budget",
                        "What changed my net worth", "My own question", "Export for AI analysis")
    screen = mohab.b.submit(button="All time", action=r"/settings/ask-ai$")
    assert screen.shows("2026-07-01 to 2027-09-30", "transactions")
    assert "Rules for your answer" not in screen.html and "data-ai-prompt" not in screen.html
    form = screen.form(button="Export for AI analysis", action=r"/settings/ai-analysis")
    response = mohab.b.client.post(form.action, data=form.fields)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert 'filename="lightning-analysis-2026-07-01-to-2027-09-30.xlsx"' in response.headers["content-disposition"]
    with ZipFile(BytesIO(response.content)) as workbook:
        xml = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        root = ET.fromstring(workbook.read("xl/workbook.xml"))
        assert [sheet.attrib["name"] for sheet in root.findall(f".//{{{xml}}}sheet")] == [
            "Summary", "Transactions", "Investment history", "Categories"]
        transaction_sheet = ET.fromstring(workbook.read("xl/worksheets/sheet2.xml"))
        roles = {row.findall(f"{{{xml}}}c")[12].find(f"{{{xml}}}is/{{{xml}}}t").text
                 for row in transaction_sheet.findall(f".//{{{xml}}}row")[1:]
                 if len(row.findall(f"{{{xml}}}c")) > 6}
        assert {"transfer", "refund", "investment contribution", "investment sale", "dividend",
                "ownership change", "expense paid externally"} <= roles


def test_ask_ai_brief_of_mohabs_year_agrees_with_the_reports_in_every_preset_and_size(mohab):
    """7W: the file a person pastes into an AI tool says what the reports say, in every preset and size, and hides names on request."""
    from lightning.workflows.ask_ai import PRESETS, SIZES, money

    mohab.b.open("/settings/ask-ai")
    screen = mohab.b.submit(button="All time", action=r"/settings/ask-ai$")
    form = screen.form(button="Export for AI analysis", action=r"/settings/ai-analysis")
    flow = mohab.c.reporting.cash_flow("2026-07-01", "2027-09-30")
    sizes = {}
    for preset in PRESETS:
        for size in SIZES:
            response = mohab.b.client.post("/settings/ask-ai", data={**form.fields, "preset": preset, "size": size})
            assert response.status_code == 200, (preset, size, response.text[:200])
            text = response.text
            assert f"## Your task: {PRESETS[preset][0]}" in text
            assert f"| Money in | {money(flow.inflows)} |" in text and f"| Net flow | {money(flow.net)} |" in text
            bridge = mohab.c.reporting.bridge("2026-07-01", "2027-09-30")
            assert f"(unexplained difference: {money(bridge.difference)})" in text and bridge.difference == 0
            assert text.count("```") in (0, 2) and "Rules for your answer" in text
            sizes[(preset, size)] = int(response.headers["x-brief-tokens"])
    for preset in PRESETS:
        assert sizes[(preset, "digest")] < sizes[(preset, "standard")] <= sizes[(preset, "full")]
    # A year of real use stays a size an AI tool can take in one go; the full brief is what to watch.
    assert sizes[("review", "digest")] < 5_000 and sizes[("review", "standard")] < 20_000
    masked = mohab.b.client.post("/settings/ask-ai", data={**form.fields, "preset": "spending", "size": "full", "hide_names": "1"}).text
    plain_text = mohab.b.client.post("/settings/ask-ai", data={**form.fields, "preset": "spending", "size": "full"}).text
    # The biggest spenders are named in the brief; every real name in the rows (payees, employers, accounts) is gone when hidden.
    top = [name for name, _ in mohab.c.reporting.spending_by_counterparty("2026-07-01", "2027-09-30")[:3]]
    assert top and all(name in plain_text for name in top)
    lines = mohab.c.reporting.q.ai_analysis_lines("2026-07-01", "2027-09-30")
    categories = " ".join(mohab.c.categories.display_name(item.id) for item in mohab.c.categories.tree())
    real = {name for line in lines for name in (line["counterparty"], line["account_name"])
            if name and len(name) > 3 and name not in categories}      # a category name stays: it is the person's own word
    assert real
    assert not sorted(name for name in real if name in masked), "a real name survived hide names"
    assert "Payee 1" in masked and "Names are replaced by labels" in masked


# ------------------------------------------------------------------ the same number on every tab, for every period
# Owner request 2026-10-04: check time horizons, and that a figure shown on several tabs reads the same on each.

def _figure(html: str, pattern: str):
    found = re.search(pattern, html, re.S)
    if not found:
        return None
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", found.group(1)))
    return text.strip()


@pytest.mark.parametrize("period", ["period=month&month=2027-09", "period=month&month=2026-12", "period=ytd&month=2027-09",
                                    "period=all&month=2027-09", "period=custom&date_from=2026-10-01&date_to=2027-09-30",
                                    "period=custom&date_from=2027-02-01&date_to=2027-03-31"])
def test_a_figure_reads_the_same_on_every_tab(mohab, period):
    mohab.on("2027-09-30")
    get = lambda path: mohab.b.client.get(f"{path}?{period}").text
    overview, expenses, investments, budget = get("/"), get("/birdview/expenses"), get("/investments"), get("/budget")
    flat = lambda html: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    money_out = {"Overview": _figure(overview, r"<summary><span>Money out</span><b>([^<]+)</b>"),
                 "Expense analysis": _figure(expenses, r'aria-label="Spent".*?stat-tile-value[^>]*>([^<]+)<'),
                 # Budget's Spent covers only months with a plan, so it matches Money out within one month.
                 "Budget": _figure(flat(budget), r"Spent ([\d,]+) ") if "period=month" in period else None}
    assert len({money(v).copy_abs() for v in money_out.values() if v}) == 1, money_out
    money_in = {"Overview": _figure(overview, r"<summary><span>Money in</span><b>([^<]+)</b>"),
                "Investments": _figure(flat(investments), r"Money in ([\d,]+)")}
    assert len({money(v) for v in money_in.values() if v}) == 1, money_in
    savings = {"Overview": _figure(overview, r'<span class="kc-label">Savings rate</span>.*?class="kc-figure[^"]*">(.*?)</span>'),
               "Investments": _figure(flat(investments), r"Savings.*? ([\d.,−—-]+ ?%?) Savings rate")}
    assert len({v.replace(" ", "").rstrip("%") for v in savings.values() if v}) <= 1, savings  # one home now (3.33)
    gain = {"Overview": _figure(overview, r"<span>Net gain or loss</span><b[^>]*>([^<]+)</b>"),
            "Investments": _figure(investments, r'class="lead-compare"><b[^>]*>([^<]+)</b>')}  # the Lead's comparison (3.33)
    assert len({v.strip() for v in gain.values() if v}) == 1, gain
    # Investments' Brokerage cash is the ledger's at the selected period end (Your position follows the period since
    # feedback ticket 80). 3AM3: the Overview's What you own links to its parts' homes instead of listing accounts.
    cash_day = ("2026-12-31" if "month=2026-12" in period else
                "2027-03-31" if "2027-03-31" in period else "2027-09-30")
    period_cash = mohab.c.reporting.owned_brokerage_cash(cash_day)
    assert 'href="/accounts"' in overview and 'href="/investments"' in overview
    investment_cash = _figure(flat(investments), r"Brokerage cash (?:not in [a-z ]+ )?([\d,]+)")  # r38: its note says it is not in Portfolio value
    assert investment_cash is not None
    assert money(investment_cash) == period_cash
    # The Overview no longer has an Investments summary row; holdings and their period figures live on Investments.



def test_a_rule_files_a_new_phone_as_shopping_and_keeps_the_monthly_bill(mohab):
    assert mohab.notes["rule_saved"].shows("Rule saved.", "Payee contains Vodafone · Amount between 1,000 and 50,000",
                                           "Shopping")
    assert route(mohab, "rule_filed") == ["/", "/accounts/1"]
    answer = mohab.answers["rule_filed"]
    assert answer.shows("2027-09-30 Vodafone new phone Shopping −12,000",  # r59 P3: the note under the payee
                        "2027-09-30 Vodafone Utilities & bills −350")


# ------------------------------------------------------------------ US stocks (v1.1)
def test_a_nasdaq_etf_is_bought_with_dollars_in_a_dollar_account(mohab):
    c, notes = mohab.c, mohab.notes
    assert notes["usd_account"].shows("Dollar brokerage")
    etf = next(a for a in c.assets.investments() if a.code == "FND:QQQM")
    assert (etf.currency, etf.mic, etf.market_key) == ("USD", "XNAS", "US:QQQM")
    account = next(a for a in c.accounts.list() if a.name == "Dollar brokerage")
    assert account.currency == "USD" and c.reporting.account_balance(account.id) == D("800")  # 3,000 less the 2,200 paid, fee included
    assert c.investments.holding(account.id, etf.id, "2027-09-30") == D("10")
    assert notes["etf_bought"].shows("Invesco NASDAQ 100 ETF")
    assert mohab.answers["usd_investments"].screen.shows("Invesco NASDAQ 100 ETF")


def test_his_dollar_brokerage_can_join_his_pound_broker_as_its_dollar_pocket(mohab):
    """NF-5G (owner 2026-11-04): a separate dollar brokerage is offered as THNDR's USD pocket from its own ⋯ menu,
    and the import of an Interactive Brokers statement is one click from it. Read only: his year stays as it is."""
    screen = mohab.b.go("Transactions", "Accounts", "Dollar brokerage")
    assert screen.shows("Make it a pocket of THNDR", "Import an Interactive Brokers statement")

def test_the_buy_form_says_what_a_us_listing_needs_and_refuses_the_wrong_account(mohab):
    assert notes_exchange(mohab.notes["etf_in_pounds_choice"]) == ("Nasdaq", "USD")
    assert "held in this broker's USD pocket" in mohab.notes["etf_in_pounds_choice"]["note"]
    assert mohab.notes["etf_in_dollars_choice"]["note"] == ""
    # One row per broker (2026-10-16): an EGP broker can hold a USD pocket, but it has no dollars yet.
    assert mohab.notes["etf_in_pounds"].shows("is priced in USD;", "has no USD cash for it")


def notes_exchange(choice):
    return choice["exchange"], choice["currency"]

def test_dollars_he_bought_show_their_cost_value_and_spread(mohab):
    """Buying dollars (50,000 pounds for 1,000 dollars at 50.00, the market at 49.25, then 49.40) is one Convert from
    his pay account; the Currencies tab says what they cost, what they are worth and what the bank kept."""
    assert mohab.notes["convert_form"].shows("You sent", "You received", "Fee")
    assert mohab.notes["converted"].shows("Saved CNV")
    assert route(mohab, "dollars") == ["/", "/investments", "/accounts/currencies"]
    answer = mohab.answers["dollars"]
    assert answer.shows("USD", "Held", "1,000.00 USD", "Average rate", "50.00",
                        "Value", "49,400 EGP", "Unrealized FX gain", "−600", "Spread paid", "750",
                        "1 USD = 49.40 EGP", "Dollar savings")
    register = mohab.b.go("Dollar savings")
    assert register.shows("1,000.00", "USD", "50,000")
    detail = mohab.b.click("Details")
    assert detail.shows("1 USD = 50.000000 EGP", "Spread paid", "750", "Fee", "50 EGP")  # A06.1 (r39): whole amounts show no ".00"


# ------------------------------------------------------------------ gam'eya (savings circle)
def test_a_gameya_third_instalment_waits_under_needs_you_once(mohab):
    answer = mohab.answers["gameya_due"]
    assert answer.shows("Office gam'eya", "2,000 · due 2027-09-05")
    from_todo = [l for l in answer.screen.links if l.href.startswith("/gameya/") and "record-instalment" in l.href]
    assert len(from_todo) == 1  # one decision row (guideline 3.33, A09)
    assert mohab.notes["gameya_terms"].shows("Gam'eya terms saved", "Nothing was posted")
    assert mohab.notes["gameya_page"].shows("Instalment 3 of 10", "2 of 10")


def test_taking_the_pot_early_changes_what_he_owes_but_not_his_net_worth(mohab):
    before, after = mohab.answers["gameya_before"], mohab.answers["gameya_after"]
    assert after.figure("Net worth") == before.figure("Net worth")
    assert after.shows("Gam'eya still to pay", "14,000")
    assert D("14000") == mohab.c.position.at("2027-09-30").gameya_still_to_pay
    assert mohab.c.position.at("2027-09-30").gameya_paid_in == 0


def test_the_circle_page_says_who_owes_whom_and_what_is_next(mohab):
    assert route(mohab, "gameya_circle")[0] == "/"
    answer = mohab.answers["gameya_circle"]
    assert answer.shows("Office gam'eya", "run by Um Ali", "You owe the circle", "14,000", "3 of 10",
                        "Next instalment", "2027-10-05", "Your turn", "2027-09-05", "received")
    assert not answer.shows("Record payout")     # recorded: the form is gone


def test_cash_planning_lists_the_instalments_still_to_pay(mohab):
    answer = mohab.answers["gameya_plan"]
    assert answer.shows("Gam'eya instalments", "2,000")
    events = [e for e in mohab.c.deposits.future_events("2027-09-30", "2028-04-30") if e.source == "GAMEYA"]
    assert [e.kind for e in events] == ["INSTALLMENT"] * 7 and events[0].date == "2027-10-05"
    assert mohab.c.gameya.progress(next(a.id for a in mohab.c.accounts.list() if a.name == "Office gam'eya"),
                                   "2027-09-30").paid == 3

# ------------------------------------------------------------------ zakat
def test_zakat_is_an_estimate_from_his_position_and_what_he_gave_lowers_what_is_still_to_pay(mohab):
    assert mohab.notes["zakat_off"].shows("Show zakat") and not mohab.notes["zakat_off"].shows("Zakat settings")
    assert mohab.notes["zakat_on"].shows("Zakat is on.")
    assert route(mohab, "zakat_start") == ["/", "/transactions", "/accounts", "/zakat"]
    assert mohab.answers["zakat_start"].shows("Your zakat day", "What counts", "Cash you own", "Debts due now",
                                              "a scholar answers your own case")
    assert mohab.notes["zakat_day"].shows("Zakat day saved.", "zakat day 2027-12-01")
    before, after = mohab.notes["zakat_before"], mohab.answers["zakat"].screen
    first, then = mohab.notes["zakat_figures_before"], mohab.notes["zakat_figures_after"]
    assert before.shows("Zakatable wealth", "Nisab", "Zakat due", "Paid this zakat year", "Still to pay",
                        "2026-12-12 to 2027-12-01", "lunar year")
    assert first.zakat_due and first.zakat_due > 0 and first.paid == 0 and first.still_to_pay == first.zakat_due
    assert before.shows(f"{first.zakat_due:,.0f}", f"{first.nisab:,.0f}", f"{first.zakatable_wealth:,.0f}")
    assert then.paid == 1000 and then.zakatable_wealth == first.zakatable_wealth - 1000   # the gift left his cash too
    assert then.still_to_pay == then.zakat_due - 1000 and after.shows(f"{then.still_to_pay:,.0f}")
    plan = mohab.answers["zakat_plan"]
    assert plan.shows("Zakat", "2027-12-01", "An estimate at today’s figures")


def test_money_back_is_linked_to_the_expense_it_pays_back(mohab):
    assert mohab.notes["repayment_review"].shows("Transportation, not paid back", "Uber")
    linked = mohab.notes["claim_linked"]
    assert linked.path.startswith("/reimbursements") and linked.shows("Paid back", "Uber")


def test_a_register_view_is_saved_and_summarised(mohab):
    assert mohab.notes["view_saved"].shows("Eid")
    assert mohab.notes["view_report"].shows("Eid", "Money out")


def test_investing_targets_are_kept(mohab):
    assert mohab.notes["target_High risk"].shows("Target saved") and mohab.notes["target_Medium risk"].shows("Target saved")


def test_paying_the_phone_early_shortens_it(mohab):
    assert mohab.notes["early_preview"].shows("Still to pay afterwards")
    assert mohab.notes["early_paid"].shows("Loan payment recorded")



# ------------------------------------------------------------------ the starter workbook (NF-7AC4)
def test_the_starter_workbook_fills_an_empty_lightning_and_hands_the_codes_back(tmp_path):
    """A second person on an empty Lightning, Settings only: opens Move your data, takes the starter workbook, fills in
    two accounts, a category and entries by name, reads the review, adds them, and finds the codes in the file that comes
    back. Re-uploading that file adds nothing twice."""
    from io import BytesIO
    from openpyxl import Workbook
    from lightning.workflows.starter_workbook import HEADERS
    from lightning.workflows.workbook_import import read_workbook
    os.environ["LIGHTNING_TODAY"] = "2026-09-30"
    c = build(tmp_path / "starter.db")
    try:
        o = Mohab(c)
        b = o.b
        b.go("Settings")
        b.click("Import your data")
        page = b.click("Open the starter workbook")
        assert page.shows("Download the starter workbook", "Upload your workbook")
        book = Workbook()
        book.active.title = "Read me"
        for name, rows in (("Accounts", [(None, "CIB Payroll", "Bank account", "EGP", 12500, "2026-07-01", None),
                                         (None, "Wallet", "Cash", "EGP", 800, "2026-07-01", None)]),
                           ("Categories", [(None, "Personal", "Pets", "Spending", None)]),
                           ("Entries", [(None, "2026-07-28", "CIB Payroll", "Salary", "ACME", 30000, "EGP", "July", None),
                                        (None, "2026-07-30", "Wallet", "Food & groceries", "Corner shop", -185.5, "EGP", None, None),
                                        (None, "2026-08-02", "CIB Payroll", "Pets", "Vet", -420, "EGP", None, None),
                                        (None, "2026-08-03", "Wallet", "Mystery", "x", -5, "EGP", None, None)])):
            sheet = book.create_sheet(name)
            sheet.append(HEADERS[name])
            for row in rows:
                sheet.append(list(row))
        out = BytesIO()
        book.save(out)
        review = b.submit({}, button="Review workbook", files={"workbook": ("mine.xlsx", out.getvalue(), "application/octet-stream")})
        assert review.shows("Review what will be added", "Entries to add", "Rows that cannot be placed",
                            "The category is not on the Categories sheet or in Lightning.")
        assert c.db.scalar("SELECT COUNT(*) FROM accounts WHERE name = 'CIB Payroll'") == 0   # nothing yet
        done = b.submit({}, button="Add them")
        assert done.shows("Your data is in", "Download your workbook with codes")
        link = re.search(r'href="(/exports/starter/result/[^"]+)"', done.html).group(1)
        codes = read_workbook(b.client.get(link).content)["Codes"]
        mine = {(r[0], r[1]): r[2] for r in codes[1:]}
        assert mine[("Category", "Pets")] == "EXP.PERSONAL.PETS" and mine[("Account", "CIB Payroll")]
        accounts = b.open("/accounts")
        assert accounts.shows("CIB Payroll", "Wallet")
        assert c.transactions.opening_balance(next(a for a in c.accounts.list() if a.name == "CIB Payroll").id) == D("12500")
    finally:
        c.db.close()


def test_mohab_asks_search_three_questions(mohab):
    # NF-7AQ4: a category with a month, a payee with a year, and a word that matches nothing, on PC and phone.
    from lightning.workflows.answers import answer
    c = mohab.c
    spending = {g.code: g.value for g in c.reporting.spending_by_category("2026-09-01", "2026-09-30")}
    food = answer(c, "food 2026-09", dates.today())
    assert food and food["total"] == spending["EXP.PERSONAL.FOOD"]
    payee = c.reporting.spending_by_counterparty("2026-01-01", "2026-12-31")[0][0]
    paid = answer(c, f"{payee} 2026", dates.today())
    assert paid and paid["name"] == payee and paid["total"] > 0
    from fastapi.testclient import TestClient
    client = TestClient(create_app(c))
    pc = client.get("/search", params={"q": "food 2026-09"}).text
    assert 'class="search-answer"' in pc and "Open in Transactions" in pc
    nothing = client.get("/search", params={"q": "qqqqzz"}).text
    assert 'class="search-answer"' not in nothing


def test_his_dollar_purchase_returns_are_in_pounds(mohab):
    """BT-12AN: the fee is a small loss, not a fictitious 98% loss from comparing dollars with pounds."""
    screen = mohab.answers["usd_purchase_return"].screen
    assert route(mohab, "usd_purchase_return")[-1].startswith("/investments/holding/")
    table = screen.html.split('Each purchase', 1)[1].split('<tbody>', 1)[1].split('</tbody>', 1)[0]
    cells = [re.sub('<[^>]+>', '', td).strip() for td in re.findall(r'<td[^>]*>(.*?)</td>', table, re.S)]
    assert money(cells[2]) == D('108900')
    assert money(cells[3]) == D('108653')
    assert money(cells[4]) == D('-0.2')

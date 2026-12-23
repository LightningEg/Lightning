"""How Lightning works (IV-11N1, redrawn in IV-11AU): the scenes a new person can see before any profile exists.

The owner's order (2026-11-20, 2026-12-23): why your numbers are safe, recording is quick (a bank SMS logs itself),
where the money went, Safe to spend, then Net worth. The figures are one invented month, so they agree with each other;
every total is worked out here, never in the template, the way real figures are (AGENTS §4). Labels are English keys that
the page translates.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

D = Decimal


@dataclass(frozen=True)
class Row:
    label: str
    amount: Decimal


@dataclass(frozen=True)
class Card:
    key: str              # its name here
    stop: str             # its scene in templates/onboarding/nile.html
    question: str         # the one question it answers, its heading
    answer: str           # one line under it
    lead_label: str = ""  # the example's figure name
    lead: Decimal = D("0")
    rows: tuple[Row, ...] = ()
    left: tuple[Decimal, ...] = ()   # Safe to spend: what is left after each row, before the last
    own: Decimal = D("0")
    owe: Decimal = D("0")
    pc_answer: str = ""   # the line on the PC, where it differs


@dataclass(frozen=True)
class Reason:
    icon: str
    label: str
    line: str


# Why your numbers are safe (owner, 2026-12-23). Each is a fact of the code: no sign-up and no analytics; one SQLCipher
# file opened by the password; a public repository. "Public", never "open source": the licence is source-available.
REASONS = (
    Reason("person", "No account", "No email, no phone number, no tracking. We don’t know who you are."),
    Reason("lock", "Locked", "Encrypted on your device. Only your password opens it. Even we can’t."),
    Reason("code", "Public code", "Anyone can read how Lightning works, and check that this is true."))


def _sum(rows) -> Decimal:
    return sum((r.amount for r in rows), D("0"))


def cards() -> tuple[Card, ...]:
    safety = Card("safety", "vault", "Are my numbers safe?", REASONS[0].line)

    paid = (Row("Carrefour", D("-1240")),)
    quick = Card("quick", "pay", "How do I record my money?", "Your bank texts. Lightning writes it down.",
                 lead=-_sum(paid), rows=paid, pc_answer="Your phone logs bank texts. Here, drop in a statement.")

    spent = (Row("Groceries", D("4200")), Row("Bills", D("2800")), Row("Transport", D("1650")))
    went = Card("went", "sort", "Where did my money go?", "Every payment finds its place.",
                "Spent this month", _sum(spent), spent)

    month = (Row("This month", D("10500")), Row("Bills", D("-2800")), Row("Budget", D("-4700")),
             Row("Savings", D("-2000")))
    safe = Card("safe", "safe", "What can I spend today?", "Bills, budget and savings are set aside first.",
                "Safe to spend", _sum(month), month, left=tuple(_sum(month[:n]) for n in (1, 2, 3)))

    own, owe = D("83000"), D("40000")
    worth = Card("worth", "build", "What do I have?", "All you own, less what you owe.",
                 "Net worth", own - owe, own=own, owe=owe)
    return safety, quick, went, safe, worth


def scenes() -> dict[str, Card]:
    """The cards by name, for the scenes that draw their figures."""
    return {card.key: card for card in cards()}

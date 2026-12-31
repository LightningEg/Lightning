"""Mohab's year on the PC as it ships in V2 (owner, 2026-12-23): the same year, the same answers, through the new side
menu. The five main pages answer first; a question that needs the detail is asked on the page in tables under them, so
every step of tests/test_mohab_year.py must still be possible and every figure the same."""
from __future__ import annotations

import pytest

import tests.test_mohab_year as year
from tests.screens import Browser
from tests.test_mohab_year import *  # noqa: F401,F403  the year's own questions, asked again here
from tests.test_mohab_year import mohab  # noqa: F401

# Where the older menu's first page of a section is now, by the words in the new menu.
MENU = {"Transactions": ("Activity",), "Cash planning": ("Plan", "Forecast"), "Safety": ("Plan", "Reserves"), "Budget": ("Spending", "Budget"),
        "Spending": ("Spending", "Spending in tables"), "Investments": ("Investments", "Holdings"), "Overview": ("Home", "Month report"),
        "Accounts": ("Accounts",)}
UNDER_MONEY = ("Accounts", "Held for others", "Zakat")
TABLES = {"/": "/overview", "/plan": "/plan/forecast", "/investments": "/investments/holdings", "/birdview/expenses": "/birdview/expenses/detail"}
OLDER = {"/money": "/transactions"} | {new: old for old, new in TABLES.items()}


def _older(path: str) -> str:
    where, mark, query = path.partition("?")
    return OLDER.get(where, where) + mark + query


class V2Browser(Browser):
    def __init__(self, app):
        super().__init__(app)
        asked = self.client.get

        def get(url, **kwargs):
            """An address the year types is the page in tables; a link it clicks is followed as it is."""
            where, mark, query = url.partition("?")
            if where in TABLES and app.state.container.accounts.list():
                url = TABLES[where] + mark + query
            return asked(url, **kwargs)
        self.client.get = get

    def open(self, path):
        page = super().open(path)
        self.trail = [_older(page.path)]
        return page

    def go(self, *texts, start="/"):
        if texts[:1] == ("Transactions",) and texts[1:2] and texts[1] in UNDER_MONEY:
            texts = ("Money", *texts[1:])
        return super().go(*texts, start=start)

    def click(self, text):
        """The year's own trail: a section opened through its main page counts once, under its older address."""
        trail = list(self.trail)
        for step in MENU.get(text, (text,)):
            page = super().click(step)
        if 'id="holds-heading"' in page.html:   # a broker leads with what it holds (Mohamed, 2026-12-31); its rows are one tap further
            page = super().click("Everything in this account")
        self.trail = trail + [_older(page.path)]
        return page


def v2_app(c):
    from lightning.ui.pc import mount_pc
    from lightning.ui.web import create_app
    app = create_app(c)
    mount_pc(app)
    return app


@pytest.fixture(scope="module", autouse=True)
def the_v2_pc():
    """Every page of this file is the PC as it ships: V2's pages and menu."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(year, "create_app", v2_app)
        patch.setattr(year, "Browser", V2Browser)
        yield

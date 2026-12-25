"""A page to go back to, given in the address, is a page of this app or it is not used."""
from __future__ import annotations

from html import unescape
import re

from fastapi.testclient import TestClient
import pytest

from lightning.ui.inside import is_inside
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app

OUTSIDE = ["//evil.test/x", "/\\evil.test/x", "/\t/evil.test/x", "https://evil.test/x", "javascript:alert(1)"]


def test_only_a_path_of_this_app_is_inside():
    assert not any(map(is_inside, [*OUTSIDE, "", "money"]))
    assert all(map(is_inside, ["/", "/money?month=2026-12", "/transactions?search=a\\b", "/activity#t-3"]))


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def on_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)
    return app


@pytest.mark.parametrize("surface", ["pc", "phone"])
def test_no_page_links_out_to_an_address_it_was_given(c, setup, surface):
    accounts, cats = setup
    c.transactions.record_inflow("2026-09-15", accounts["cib"].id, "10000", cats["EXP.WORK.SALARY"].id)
    client = TestClient(_phone(c) if surface == "phone" else create_app(c))
    pages = ["/", "/money", "/budget", "/accounts/add-transaction", f"/accounts/{accounts['cib'].id}/transaction/new",
             "/transactions/1/edit-popup", "/transactions/1/sheet", "/investments/add", "/accounts/new"]
    for page in pages:
        for outside in OUTSIDE:
            text = client.get(page, params={"return_to": outside, "back": outside}).text
            links = [unescape(link) for link in re.findall(r'href="([^"]*)"', text)]
            assert outside not in links, (page, outside)


def test_a_date_called_to_does_not_choose_where_the_phone_goes(c):
    client = TestClient(_phone(c))
    for page, phone_page in (("/overview", "/money/report"), ("/investments/holdings", "/investments")):
        for to in ("2026-12-31", "//evil.test"):
            reply = client.get(page, params={"to": to}, follow_redirects=False)
            assert reply.status_code == 307 and reply.headers["location"].split("?")[0] == phone_page

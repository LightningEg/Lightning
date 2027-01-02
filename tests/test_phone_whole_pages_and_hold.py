"""Small faults of the phone's pages: a hold where nothing can be selected, a page asked for twice, and a boat that kept
the main thread at work."""
import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.test_phone_nav_browser import _go, phone  # noqa: F401  (the phone with its own router, on Home)

WHOLE = re.compile(r"/budget/everyday|/settings/themes|/accounts/\d+/import/\d+")
ROWS = "main a.phone-txn[data-txn]"


def _hold(page):
    """Press the first payment for longer than a hold takes, then lift the finger."""
    row = page.locator(ROWS).first
    row.scroll_into_view_if_needed()
    box = row.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(750)


@pytest.mark.parametrize("path", ["/", "/activity?month=2026-09", "/search?q=a"])
def test_a_hold_does_nothing_where_no_payment_can_be_selected(phone, path):  # noqa: F811
    page = phone.page
    if path != "/":
        _go(page, path)
    assert page.locator(ROWS).count() and not page.locator("[data-hold-ready]").count()
    before = page.evaluate("location.href")
    _hold(page)
    assert page.evaluate("location.href") == before and phone.same() and not phone.errors


def test_a_hold_still_starts_selecting_on_the_register(phone):  # noqa: F811
    page = phone.page
    _go(page, "/transactions?month=2026-09")
    held = page.locator(ROWS).first.get_attribute("data-txn")
    _hold(page)
    page.wait_for_selector(".transaction-select:checked")
    assert page.locator(".transaction-select:checked").evaluate_all("(ticks) => ticks.map((t) => t.value)") == [held]


@pytest.mark.parametrize("start, target", [("/budget", "/budget/everyday"), ("/settings", "/settings/themes")])
def test_a_page_that_loads_whole_is_asked_for_once(phone, start, target):  # noqa: F811
    page = phone.page
    _go(page, start)
    asked = []
    page.on("request", lambda r: asked.append(r.method) if r.url.split("?")[0] == phone.origin + target else None)
    page.locator(f"main a[href='{target}']").first.click()
    page.wait_for_function("(to) => location.pathname === to && document.readyState === 'complete'", arg=target)
    assert not phone.same()   # it does load whole; when it no longer has to, its links lose data-no-swap
    assert asked == ["GET"]
    page.go_back()
    page.wait_for_function("(to) => location.pathname === to", arg=start)


def test_every_link_to_a_page_that_loads_whole_says_so(c, setup):
    accounts, _ = setup
    bank = accounts["cib"].id
    batch, _ = c.bank_imports.stage(bank, "bank.csv", b"Date,Counterparty,Amount\n2026-09-10,SOME SHOP,-50\n")
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def on_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    client, met = TestClient(app), set()
    for path in ("/", "/todo", "/budget", "/birdview/expenses", "/settings", "/search?q=theme", "/import", f"/accounts/{bank}",
                 f"/accounts/{bank}/import", f"/accounts/{bank}/import/{batch}"):
        for link in re.findall(r"<a\b[^>]*>", client.get(path).text):
            href = unescape((re.search(r'href="([^"]*)"', link) or ["", ""])[1])
            whole = WHOLE.fullmatch(href.partition("#")[0].partition("?")[0])
            if whole and not re.search(r"\bdata-(popup-open|swap)\b", link):   # a sheet, and a choice its own page answers
                assert "data-no-swap" in link, (path, link)
                met.add(re.sub(r"\d+", "N", whole[0]))
    assert met == {"/budget/everyday", "/settings/themes", "/accounts/N/import/N"}


@pytest.mark.parametrize("theme", ["papyrus", "cotton"])
def test_the_boat_on_home_moves_by_its_transform_alone(phone, theme):  # noqa: F811
    """Animating translate and rotate themselves runs on the main thread, all the time Home is open."""
    page = phone.page
    page.evaluate("(theme) => { document.documentElement.dataset.theme = theme; }", theme)
    moves = lambda: page.evaluate("(theme) => { const boat = document.querySelector(`.lx-ground.is-${theme} .lx-boat`);"  # noqa: E731
                                  " return [boat, boat.querySelector('.z-bob')].map((e) => getComputedStyle(e).animationName); }", theme)
    assert moves() == ["none", "lx-bob-in"]
    page.emulate_media(reduced_motion="reduce")
    assert moves() == ["none", "none"]


@pytest.mark.parametrize("first_loads_whole", [False, True])
def test_the_last_tap_wins_when_its_page_loads_whole(phone, first_loads_whole):  # noqa: F811
    """Theme always loads whole. Tapped while another page is on its way, it opens, and Back returns to the page that was on
    screen: the page still coming is dropped, and never seen."""
    page, start, first, last = phone.page, "/settings", "/sms", "/settings/themes"
    _go(page, start)
    page.locator("main").evaluate("(main, to) => main.insertAdjacentHTML('afterbegin', `<a id=first href='${to}'>first</a>`)", first)
    held = {first: [], last: []}

    def hold(route):   # the first answer of each page waits; asked again, a page comes at once
        waiting = held[route.request.url.split("?")[0].removeprefix(phone.origin)]
        waiting.append(route)
        if len(waiting) > 1:
            route.continue_()

    def let_go(path):
        answer = held[path][0].fetch()
        body = answer.text()
        if path == first and first_loads_whole:   # as phone/base.html writes it while prices are being fetched
            assert 'id="busy-toast"' in body
            body = body.replace('id="busy-toast"', 'id="busy-toast" data-watch="/prices/state"', 1)
        held[path][0].fulfill(response=answer, body=body)

    page.route(lambda url: url.split("?")[0].removeprefix(phone.origin) in held, hold)
    page.locator("#first").click()
    page.locator(f"main a[href='{last}']").first.click(no_wait_after=True)
    for _ in range(200):   # until both pages are asked for
        if held[first] and held[last]:
            break
        page.wait_for_timeout(50)
    let_go(first)
    page.wait_for_timeout(500)
    let_go(last)
    page.wait_for_timeout(500)
    page.wait_for_function("(to) => location.pathname === to && document.readyState === 'complete'", arg=last)
    assert len(held[first]) == 1   # the page left behind is not asked for again
    page.go_back()
    page.wait_for_function("(to) => location.pathname === to && !document.querySelector('main[aria-busy]')", arg=start)

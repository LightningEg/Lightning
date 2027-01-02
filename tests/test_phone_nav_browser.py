"""The phone keeps its frame between pages (IT-3AO2, phone-nav.js): a tab, a link in the content or the month stepper
swaps only the app bar, the content and the tab bar, and what the new page needs still works. A page that brings its
own script loads whole, and back returns to the page before."""
from types import SimpleNamespace

import pytest

from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.ui.phone.router import mount_phone
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture
def phone(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-12")  # the plan runs on past October, so both months show the stepper
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-phone-nav-session", csrf="test-phone-nav-csrf")
    app = create_app(c)
    mount_phone(app)  # the phone app's own router: Home, Budget, Activity and Money (3AY10); Activity opens from Money (IV-11M1)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    gate = SessionGate(app, session)
    gate.phone = True
    host = Host(lambda cfg: Guard(gate, cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
                page = browser.new_page(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(host.launch_url)
                page.goto(host.origin + "/")
                page.evaluate("window.__sameFrame = true")
                yield SimpleNamespace(page=page, origin=host.origin, errors=errors,
                                      same=lambda: page.evaluate("window.__sameFrame === true"))
    finally:
        host.stop()


def test_tabs_links_and_the_month_stepper_swap_the_page_and_keep_working(phone):
    page = phone.page
    page.click(".phone-tabbar a[href='/birdview/expenses']")
    page.wait_for_function("() => location.pathname === '/birdview/expenses' && document.title.startsWith('Spending')")
    assert phone.same() and page.locator(".phone-tab.is-chosen").inner_text().strip() == "Spending"
    page.locator("main a[href^='/budget?month=']").first.click()   # V2: every limit is inside Spending
    page.wait_for_function("() => location.pathname === '/budget' && document.title.startsWith('Budget')")
    assert phone.same() and page.locator(".phone-tab.is-chosen").inner_text().strip() == "Spending"

    # Budget' month stepper is two plain links: each swaps the page and the address carries the month.
    arrived = "(m) => new URLSearchParams(location.search).get('month') === m && !document.querySelector('main[aria-busy]')"
    shown = lambda: page.locator(".rv-step > b").first.inner_text().strip()  # noqa: E731
    now = shown()
    this = page.evaluate("() => new URLSearchParams(location.search).get('month')")   # the link here already carries a month
    page.click(".rv-step a[aria-label='Earlier month']")
    page.wait_for_function("(m) => { const month = new URLSearchParams(location.search).get('month'); return month && month !== m; }", arg=this)
    earlier = page.evaluate("() => new URLSearchParams(location.search).get('month')")
    page.wait_for_function(arrived, arg=earlier)
    before = shown()
    assert before != now and before.split()[-1] == earlier[:4] and before.split()[0].isalpha() and phone.same()  # the month in words (IV-3BK)
    page.click(".rv-step a[aria-label='Later month']")  # the stepper of the swapped page works too
    page.wait_for_function("(m) => new URLSearchParams(location.search).get('month') > m", arg=earlier)
    page.wait_for_function(arrived, arg=this)
    assert phone.same() and shown() == now

    page.go_back()
    page.wait_for_function("(m) => document.querySelector('.rv-step > b')?.textContent.trim() === m", arg=before)
    assert phone.same()

    page.click(".phone-tabbar a[href='/plan']")   # IV-11M1: the Plan slot
    page.wait_for_function("() => location.pathname === '/plan'")
    assert phone.same() and page.locator(".phone-tab.is-chosen").inner_text().strip() == "Plan"
    page.click(".phone-tabbar a[href='/money']")
    page.wait_for_function("() => location.pathname === '/money' && !document.querySelector('main[aria-busy]')")
    page.locator("main a[href='/activity']").first.click()   # Activity opens from Money, which stays chosen
    page.wait_for_function("() => location.pathname === '/activity'")
    assert phone.same() and page.locator(".phone-tab.is-chosen").inner_text().strip() == "Money"
    _go(page, "/activity?month=2026-09")  # a month with rows (the sample's data ends before today)
    assert page.locator(".phone-txn[data-txn]").count()

    # The register keeps its period sheet, press and hold, and row sheets behind a link that carries a filter.
    _go(page, "/transactions?period=month")
    page.click("summary.phone-period-now")  # a choice in the period sheet swaps too
    page.locator(".phone-period-panel a.phone-row").filter(has_text="All time").click()
    page.wait_for_function("() => document.querySelector('.phone-period-now')?.textContent.includes('All time')"
                           " && document.querySelector('.phone-txn[data-txn]')")
    rows = page.locator(".phone-txn[data-txn]").count()
    assert rows and page.locator(".phone-txn[data-hold-ready]").count() == rows  # press and hold is set up on them
    page.locator(".phone-txn[data-popup-open]").first.click()
    page.wait_for_selector("#app-popup[open] #app-popup-content .phone-txn-sheet")  # a row opens its sheet to look at first (3AD2)
    page.go_back()
    page.wait_for_function("() => !document.querySelector('#app-popup[open]') && location.pathname === '/transactions'")

    page.click(".phone-tabbar a[href='/money']")
    page.wait_for_function("() => location.pathname === '/money'")
    page.locator("main a[href='/plan/loans?return_to=/money']").first.click()
    page.wait_for_function("() => location.pathname === '/plan/loans'")
    assert phone.same() and page.locator(".phone-tab.is-chosen").inner_text().strip() == "Money"   # opened from Money, it stays in Money (IV-11R)
    page.click(".phone-back")
    page.wait_for_function("() => location.pathname === '/money'")
    assert phone.errors == []


def _go(page, href):
    # The address moves at the tap, so the page may still be coming; and a newer answer may redraw it and take the link along.
    page.wait_for_function("() => !window.lightningNav || lightningNav.shown() === location.pathname + location.search")
    page.evaluate("(href) => { document.getElementById('go')?.remove(); const a = document.createElement('a');"
                  " a.href = href; a.id = 'go'; a.textContent = 'Go'; document.querySelector('main').prepend(a); a.click(); }", href)
    page.wait_for_function("(href) => location.pathname === href.split('?')[0] && document.readyState === 'complete'"
                           " && !document.querySelector('main[aria-busy]')", arg=href)


def test_a_swapped_page_runs_its_own_scripts_and_only_those(phone):
    """Reserves brings an inline script: it runs again on each visit (no clash with the last visit's names); a script
    without the response's nonce does not run, as on a full load; a script that listens on the whole document makes
    the page load whole."""
    page = phone.page
    listen = {"on": False}

    def add_scripts(route):
        response = route.fetch()
        nonce = response.headers["content-security-policy"].split("'nonce-")[1].split("'")[0]
        extra = (f'<script nonce="{nonce}">window.__good = (window.__good || 0) + 1;</script>'
                 '<script nonce="not-this-one">window.__bad = true;</script>')
        if listen["on"]:
            extra += f'<script nonce="{nonce}">document.addEventListener("click", () => {{}});</script>'
        route.fulfill(response=response, body=response.text().replace("</main>", extra + "</main>"))

    page.route("**/plan/reserves", add_scripts)
    _go(page, "/plan/reserves")
    assert phone.same() and page.evaluate("[window.__good, window.__bad]") == [1, None]
    _go(page, "/money")
    _go(page, "/plan/reserves")
    assert phone.same() and page.evaluate("window.__good") == 2
    page.wait_for_timeout(500)   # the answer behind the kept page has come
    listen["on"] = True
    _go(page, "/money")
    _go(page, "/plan/reserves")   # drawn from the last visit at once; what the server sends now cannot be, so it loads whole
    page.wait_for_function("() => window.__sameFrame === undefined && document.readyState === 'complete'")
    assert phone.errors == []


def test_each_slot_keeps_its_own_stack_and_back_walks_the_slot_then_home(phone):
    """3AY4 (r25 › Cross-cutting 5): a slot's pages stack above Home; switching slots drops the last slot's pages, tapping
    the chosen slot returns to its top, and Back walks the slot, then Home."""
    page = phone.page
    at = lambda path: page.wait_for_function(  # noqa: E731
        "(p) => location.pathname === p && !document.querySelector('main[aria-busy]')", arg=path)
    page.click(".phone-tabbar a[href='/money']"); at("/money")
    page.click("a[href='/money/accounts']"); at("/money/accounts")
    page.click(".phone-tabbar a[href='/money']"); at("/money")          # the chosen slot: back to its top
    page.click("a[href='/money/accounts']"); at("/money/accounts")
    page.click(".phone-tabbar a[href='/plan']"); at("/plan")            # another slot: Money's pages are dropped
    page.go_back(); at("/")                                              # Back: Home, not Money's accounts
    page.click(".phone-tabbar a[href='/money']"); at("/money")
    page.click("a[href='/money/accounts']"); at("/money/accounts")
    page.go_back(); at("/money")                                         # Back walks the slot ...
    page.go_back(); at("/")                                              # ... then Home
    assert phone.same() and not phone.errors


TABS = ("/", "/birdview/expenses", "/plan", "/money")


def _at(page, path):
    page.wait_for_function("(p) => location.pathname === p && document.readyState === 'complete'"
                           " && !document.querySelector('main[aria-busy]') && !sessionStorage.getItem('lightning-tab')"
                           " && !document.querySelector('#app-popup[open]')", arg=path, timeout=8000)


def _tab(page, href, home="/"):
    """One press of a tab: its own page is on screen, at the top, and Back leads to Home, never to an old subpage."""
    page.click(f".phone-tabbar a[href='{href}']")
    _at(page, href)
    assert page.locator(".phone-tab.is-chosen").get_attribute("href") == href
    assert page.locator("main.phone-content").inner_text().strip()
    assert page.evaluate("window.scrollY") == 0
    if href != "/":
        page.go_back()
        _at(page, home)
        assert page.locator(".phone-tab.is-chosen").get_attribute("href") == "/"


def _whole(page, href):
    """A page that loads whole: a saved form's answer, a page with its own set-up, a reminder."""
    page.evaluate("(href) => { location.href = href; }", href)
    _at(page, href.split("?")[0])


@pytest.mark.parametrize("arabic", [False, True], ids=["english", "arabic"])
def test_a_tab_opens_its_page_in_one_press_however_deep_you_are(phone, arabic):
    """Mohamed, 2026-12-25: Home pressed on a subpage went back one step. Every page that loaded whole, and every
    save, added an entry the tab's count did not see."""
    page = phone.page
    if arabic:
        page.evaluate("""async () => { const t = document.querySelector('meta[name="lightning-session"]').content;
          await fetch('/settings/locale', {method: 'POST', body: new URLSearchParams({__session: t, locale: 'ar'})}); }""")
        page.goto(phone.origin + "/")
        assert page.evaluate("document.documentElement.dir") == "rtl"
    for href in TABS:
        for whole in (False, True):   # swapped in, or loaded whole
            step = _whole if whole else _go
            page.click(".phone-tabbar a[href='/money']")
            _at(page, "/money")
            step(page, "/investments")
            step(page, "/investments/targets")
            page.evaluate("window.scrollTo(0, 400)")
            _tab(page, href)
            page.click(".phone-tabbar a[href='/']")
            _at(page, "/")
    assert phone.errors == []


def test_a_tab_opens_its_page_after_a_save_in_a_sheet(phone):
    """A sheet's save reloads the page under it; its entry then said nothing of where Home was."""
    page = phone.page
    for href in ("/", "/plan", "/money"):
        page.click(".phone-tabbar a[href='/money']")
        _at(page, "/money")
        _go(page, "/investments")
        _go(page, "/investments/targets")
        page.evaluate("() => { history.replaceState(null, '', location.href); location.reload(); }")   # as popup.js does
        page.wait_for_load_state("load")
        _at(page, "/investments/targets")
        _tab(page, href)
    # with a sheet open: closing it leaves the page, and a tab then opens in one press
    page.click(".phone-tabbar a[href='/money']")
    _at(page, "/money")
    _go(page, "/activity?month=2026-09")
    page.locator(".phone-txn[data-popup-open]").first.click()
    page.wait_for_selector("#app-popup[open] #app-popup-content .phone-txn-sheet")
    page.evaluate("document.querySelector('[data-popup-close]').click()")
    _tab(page, "/")
    assert phone.errors == []


@pytest.mark.parametrize("start", ["/sms", "/home", "/money/bills"])
def test_a_tab_works_when_the_app_opened_on_another_page(phone, start):
    """A shared SMS or a reminder opens the app on its own page, with no Home under it."""
    href = phone.origin + start
    context = phone.page.context.browser.new_context(storage_state=phone.page.context.storage_state(),
                                                     viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    page = context.new_page()
    for tab in TABS:
        page.goto("about:blank")
        page.goto(href)
        _go(page, "/investments")
        _tab(page, tab, home="/home" if start == "/home" else "/")
    context.close()
    page = phone.page   # and over the page that was open: loadUrl adds the entry
    _go(page, "/investments")
    page.goto(href)
    _tab(page, "/")


def test_a_tab_never_goes_back_past_the_profile_gate(phone):
    page = phone.page
    page.route("**/profiles", lambda route: route.fulfill(content_type="text/html", body="<p>Unlock</p>"))
    page.goto(phone.origin + "/profiles")
    page.goto(phone.origin + "/plan")
    _go(page, "/investments")
    _tab(page, "/money")


def test_a_tab_asks_before_it_drops_what_was_typed(phone):
    page = phone.page
    page.click(".phone-tabbar a[href='/money']")
    _at(page, "/money")
    _go(page, "/plan/purchases/new")
    field = page.locator("#pp-name")
    field.click()
    _tab(page, "/")   # touched, nothing typed: no question
    _go(page, "/plan/purchases/new")
    field.fill("Fridge")
    page.click(".phone-tabbar a[href='/']")
    page.wait_for_selector("dialog.ask-dialog[open]")
    page.click("dialog.ask-dialog [data-ask='no']")
    assert page.evaluate("location.pathname") == "/plan/purchases/new" and field.input_value() == "Fridge"
    page.click(".phone-tabbar a[href='/']")
    page.click("dialog.ask-dialog [data-ask='yes']")
    _at(page, "/")
    assert phone.errors == []


def _tap_low(page, selector):
    """Bring the control to the middle of the screen, tap it, and say where the page was and is, and how far it can go."""
    page.locator(selector).first.wait_for()
    place = page.evaluate("""(s) => { document.querySelector(s).scrollIntoView({ block: "center", behavior: "instant" });
        return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(scrollY)))); }""", selector)
    assert place > 60, (selector, place)
    page.evaluate("document.querySelector('main').dataset.old = '1'")
    page.locator(selector).first.click()
    page.wait_for_function("() => !document.querySelector('main[data-old]') && !document.querySelector('main[aria-busy]')")
    page.wait_for_timeout(80)
    now, most = page.evaluate("[scrollY, document.documentElement.scrollHeight - innerHeight]")
    return place, now, most


@pytest.mark.parametrize("path, control", [
    ("/birdview/expenses?period=month&month=2026-09", ".rv-card .rv-seg a:not([aria-current])"),   # Last month | Your usual
    ("/spending/compare?period=month&month=2026-09", ".rv-other[href*='all=1']"),                  # the rest of the list
    ("/plan/reserves", "a[href='/plan/reserves?edit=emergency']"),                                  # a field to change
])
def test_a_control_leaves_the_page_where_it_was(phone, path, control):
    page = phone.page
    page.set_viewport_size({"width": 360, "height": 560})
    page.goto(phone.origin + path)
    if "birdview" in path:
        page.click("[data-card='against-heading']")
        page.wait_for_timeout(500)
    place, now, most = _tap_low(page, control)
    assert abs(now - min(place, most)) <= 2, (place, now, most)
    if "birdview" in path:   # the chosen one again: nothing moves
        page.click(".rv-card .rv-seg a[aria-current]")
        page.wait_for_timeout(150)
        assert abs(page.evaluate("scrollY") - now) <= 2
    assert not phone.errors


@pytest.mark.parametrize("path, link", [
    ("/settings", "a[href='/settings?section=currencies']"),            # another section at the same path
    ("/investments", ".rv-other[href*='holdings=all']"),                # everything you hold
    ("/accounts/1?preset=all_time", ".phone-more-link"),                # the next page of a list
    ("/birdview/expenses?period=month&month=2026-09", ".rv-other[href^='/birdview/expenses/month']"),
])
def test_a_new_page_still_opens_at_its_top(phone, path, link):
    page = phone.page
    page.set_viewport_size({"width": 360, "height": 560})
    page.goto(phone.origin + path)
    _, now, _ = _tap_low(page, link)
    assert now == 0 and not phone.errors


def test_a_settings_row_keeps_its_name_whole_beside_a_long_value(phone):
    page = phone.page
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(phone.origin + "/settings")
    broken = page.evaluate("""() => [...document.querySelectorAll("[data-settings] .phone-row")].filter((row) => {
        const value = row.querySelector(":scope > b:not(.phone-row-pick)"), name = row.querySelector(":scope > span:not(.phone-txn-av)");
        if (!value || value.querySelector("bdi") || !row.getClientRects().length) return false;  // a code or a version stays short
        value.prepend("Royal Obsidian & Gold ");
        const words = name.textContent.trim().split(/\\s+/), lines = Math.round(name.getBoundingClientRect().height / parseFloat(getComputedStyle(name).lineHeight));
        return lines > words.length || row.scrollWidth > row.clientWidth + 1;
    }).map((row) => row.textContent.trim())""")
    assert broken == []


@pytest.mark.parametrize("upper, lower", [((.87, .13), (.7, .23, .07)), ((.54, .46), (.82, .14, .04)), ((.999, .001), (.98, .01, .01))])
def test_where_it_went_keeps_every_name_and_amount_whole(phone, upper, lower):
    """One huge category, tiny ones, long names and seven digits on a narrow phone: no box is a sliver or cuts a word."""
    page = phone.page
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(phone.origin + "/birdview/expenses?period=month&month=2026-09")
    boxes = page.evaluate("""(wide) => { const boxes = [...document.querySelectorAll(".rv-tree .rv-tile")], tree = document.querySelector(".rv-tree").getBoundingClientRect();
        const names = ["Rent, housing and maintenance", "Groceries", "Transport and petrol", "Gifts and donations", "Other"];
        boxes.forEach((box, i) => { box.style.setProperty("--box", wide[i]); box.querySelector("b").textContent = names[i];
            box.querySelector(".fig").textContent = i ? "4,380" : "1,214,500"; });
        return boxes.map((box) => { const at = box.getBoundingClientRect(), name = box.querySelector("b"), words = name.firstChild, one = document.createRange();
            const split = [...words.textContent.matchAll(/\\S+/g)].some((word) => { one.setStart(words, word.index); one.setEnd(words, word.index + word[0].length); return one.getClientRects().length > 1; });
            return { wide: at.width, high: at.height, split, inside: at.right <= tree.right + 1 && at.left >= tree.left - 1
                && [name, box.querySelector(".fig")].every((part) => { const r = part.getBoundingClientRect(); return r.left >= at.left && r.right <= at.right && r.top >= at.top && r.bottom <= at.bottom; }) }; }); }""",
        [*upper, *lower])
    assert len(boxes) == 5 and all(b["wide"] >= 70 and b["high"] >= 78 and b["inside"] and not b["split"] for b in boxes), boxes
    assert boxes[0]["wide"] > boxes[1]["wide"] and boxes[2]["wide"] > boxes[4]["wide"]

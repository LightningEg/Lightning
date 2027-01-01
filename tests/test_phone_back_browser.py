"""Back and the tabs on the phone always do what was pressed last (the owner, 2026-12-31: "I would press on the home map and
it does not go there, sometimes I would press back and it does not go there"). The page answers the phone's Back itself
(phone-nav.js, window.lightningBack; MainActivity.goBack asks it), a sheet leaves no step behind, and no page is drawn from
before a save."""
import pytest

from tests.test_phone_nav_browser import _at, _go, phone  # noqa: F401  (the fixture)


def _back(page):
    """The phone's Back as MainActivity does it: the page says what it is, and only then is the browser stepped back."""
    say = page.evaluate("window.lightningBack()")
    if say == "back":
        page.go_back(wait_until="commit")
    return say


def _tab(page, href):
    page.click(f".phone-tabbar a[href='{href}']")
    _at(page, href)


def _depth(page):
    return page.evaluate("navigation.currentEntry.index")


def _sheet(page, href):
    page.evaluate("(href) => { document.getElementById('sheet')?.remove(); const a = document.createElement('a'); a.href = href;"
                  " a.id = 'sheet'; a.textContent = 'Open'; a.dataset.popupOpen = ''; document.querySelector('main').prepend(a); }", href)
    page.click("#sheet")
    page.wait_for_selector("#app-popup[open] #app-popup-content form")


def _slow(page, pattern, seconds):
    """The first answer comes late, as from a busy phone. In the page, so the test goes on meanwhile."""
    page.evaluate("""([pattern, ms]) => { const ask = window.fetch; let once = true;
        window.fetch = async (input, init) => { const answer = ask(input, init);
            answer.catch(() => {});
            if (once && new RegExp(pattern).test(new URL(input, location.href).pathname)) { once = false; await new Promise((go) => setTimeout(go, ms)); }
            return answer; }; }""", [pattern, seconds * 1000])


def _expense(page, name, amount="12.50"):
    page.fill("dialog input[name=amount]", amount)
    page.locator("dialog input[name=counterparty]").evaluate("(input, name) => { input.value = name; }", name)
    page.locator("dialog select[name=category_id]").evaluate("""select => {
        select.value = [...select.options].find(o => o.dataset.movement === 'OUTFLOW' && !o.disabled).value;
        select.dispatchEvent(new Event('change', {bubbles: true})); }""")
    page.locator("dialog form:has(input[name=amount])").evaluate("form => form.requestSubmit()")
    page.wait_for_function("() => !document.querySelector('#app-popup[open]') && !history.state?.lightningPopup")


def test_a_tab_pressed_while_another_page_is_coming_wins(phone):  # noqa: F811
    page = phone.page
    page.wait_for_timeout(50)
    _slow(page, "^/plan$", 0.6)
    page.click(".phone-tabbar a[href='/plan']")
    assert page.locator(".phone-tab.is-chosen").get_attribute("href") == "/plan"   # lit at the tap, not when it comes
    page.click(".phone-tabbar a[href='/']")
    page.wait_for_timeout(1000)
    assert page.evaluate("[location.pathname, document.title.split(' ')[0]]") == ["/", "Home"]
    assert page.locator(".phone-tab.is-chosen").get_attribute("href") == "/" and phone.same() and phone.errors == []


def test_back_before_the_page_came_stays_and_does_not_leave(phone):  # noqa: F811
    page = phone.page
    _slow(page, "^/plan$", 0.6)
    page.click(".phone-tabbar a[href='/plan']")
    assert _back(page) == "back"
    page.wait_for_timeout(900)
    assert page.evaluate("[location.pathname, document.title.split(' ')[0]]") == ["/", "Home"]
    assert _back(page) == "leave"


def test_back_from_every_tab_is_home_then_out(phone):  # noqa: F811
    page = phone.page
    for href in ("/birdview/expenses", "/plan", "/money"):
        _tab(page, href)
        assert _back(page) == "back"
        _at(page, "/")
        assert _back(page) == "stay"   # Home came this moment: a second press meant the page before, not to leave
        page.wait_for_timeout(450)
        assert _back(page) == "leave"


def test_one_save_in_a_sheet_costs_no_extra_back(phone):  # noqa: F811
    page = phone.page
    _tab(page, "/money")
    _go(page, "/activity")
    depth = _depth(page)
    for name in ("Corner Kiosk", "Zamalek Flowers"):
        _sheet(page, "/accounts/1/transaction/new")
        _expense(page, name)
        page.get_by_text(name).first.wait_for()   # the page under the sheet shows it, without loading again
        assert phone.same() and _depth(page) == depth and page.evaluate("location.pathname + location.search") == "/activity"
        assert page.locator(".phone-flash:visible form[action='/history/undo']").count() == 1   # Saved, with Undo
    assert _back(page) == "back"
    _at(page, "/money")
    assert phone.errors == []


def test_a_figure_from_before_a_save_is_never_drawn(phone):  # noqa: F811
    """Pages are kept so a tab opens at once; a save empties them."""
    page = phone.page
    _tab(page, "/money")
    _tab(page, "/")
    page.wait_for_timeout(2500)   # the other tabs are fetched ahead
    held = []
    page.route("**/money", lambda route: held.append(route))   # nothing comes from the server from now on
    page.click(".phone-tabbar a[href='/money']")
    page.wait_for_function("() => document.title.startsWith('Money')", timeout=1500)   # drawn from what was kept
    held.pop().continue_()   # what was asked for behind it
    page.unroute("**/money")
    _tab(page, "/")
    before = page.evaluate("fetch('/money').then((r) => r.text())")
    _sheet(page, "/accounts/1/transaction/new")
    _expense(page, "Large kiosk", "4321")
    seen = page.evaluate("""() => new Promise((done) => {
        document.addEventListener('lightning:page', () => done(document.querySelector('main').innerText), { once: true });
        document.querySelector(".phone-tabbar a[href='/money']").click(); })""")
    now = page.locator("main.phone-content").inner_text()
    assert seen == now and before != page.evaluate("fetch('/money').then((r) => r.text())")


def test_two_taps_on_a_row_open_one_sheet_and_back_closes_it(phone):  # noqa: F811
    page = phone.page
    _go(page, "/activity?month=2026-09")
    depth = _depth(page)
    page.locator(".phone-txn[data-popup-open]").first.evaluate("(row) => { row.click(); row.click(); }")
    page.wait_for_selector("#app-popup[open] #app-popup-content .phone-txn-sheet")
    page.wait_for_timeout(300)
    assert _depth(page) == depth + 1
    assert _back(page) == "stay"
    page.wait_for_function("() => !document.querySelector('#app-popup[open]') && !history.state?.lightningPopup")
    assert page.evaluate("location.pathname") == "/activity" and _depth(page) == depth


@pytest.mark.parametrize("then", ["back", "tab"])
def test_a_sheet_no_longer_wanted_never_opens(phone, then):  # noqa: F811
    page = phone.page
    _go(page, "/activity?month=2026-09")
    _slow(page, "^/transactions/[0-9]+", 0.5)
    page.locator(".phone-txn[data-popup-open]").first.click()
    if then == "back":
        assert _back(page) == "stay"   # the sheet was the last thing asked for: only that is dropped
        path = "/activity"
    else:
        page.locator(".phone-tabbar a[href='/plan']").evaluate("(tab) => tab.click()")
        path = "/plan"
    page.wait_for_timeout(1000)
    assert page.locator("dialog[open]").count() == 0 and page.evaluate("location.pathname") == path


def test_back_closes_what_is_open_one_thing_at_a_time(phone):  # noqa: F811
    page = phone.page
    _go(page, "/transactions?period=month")
    page.click("summary.phone-period-now")
    assert page.locator(".phone-period-sheet[open]").count() == 1
    assert _back(page) == "stay" and page.locator(".phone-period-sheet[open]").count() == 0
    assert page.evaluate("location.pathname") == "/transactions"
    # the Add sheet: its list of categories, then the sheet
    _sheet(page, "/accounts/1/transaction/new")
    page.locator('dialog .add-tile[data-open="category"]').click()
    assert page.locator("dialog [data-choices] button:visible").count() > 3
    assert _back(page) == "stay" and page.locator("dialog [data-choices] button:visible").count() == 0
    assert page.locator("#app-popup[open]").count() == 1
    assert _back(page) == "stay"
    page.wait_for_function("() => !document.querySelector('#app-popup[open]')")
    assert page.evaluate("location.pathname") == "/transactions"


def test_back_over_something_typed_asks_and_keeps_it(phone):  # noqa: F811
    page = phone.page
    _go(page, "/activity?month=2026-09")
    depth = _depth(page)
    _sheet(page, "/accounts/1/transaction/new")
    page.fill("dialog input[name=amount]", "77")
    for _ in range(2):   # by the browser's own step, as an older app does
        page.go_back(wait_until="commit")
        page.locator("dialog[open] button", has_text="Keep editing").click()
        page.wait_for_function("() => history.state?.lightningPopup")
        assert page.input_value("dialog input[name=amount]") == "77" and _depth(page) == depth + 1
    assert _back(page) == "stay"
    assert _back(page) == "stay"   # Back on the question is Keep editing
    assert page.input_value("dialog input[name=amount]") == "77"
    assert _back(page) == "stay"
    page.locator("dialog[open] button", has_text="Discard").click()
    page.wait_for_function("() => !document.querySelector('dialog[open]')")
    assert page.evaluate("location.pathname") == "/activity" and _depth(page) == depth


def test_the_arrow_goes_back_instead_of_adding_a_step(phone):  # noqa: F811
    page = phone.page
    _tab(page, "/money")
    _go(page, "/money/accounts")
    depth = _depth(page)
    page.click(".phone-back")
    _at(page, "/money")
    assert _depth(page) == depth - 1 and phone.same()
    assert _back(page) == "back"   # and Back does not return to the page just left
    _at(page, "/")


def test_a_link_in_a_sheet_opens_its_page_in_the_sheets_place(phone):  # noqa: F811
    page = phone.page
    _tab(page, "/money")
    depth = _depth(page)
    _sheet(page, "/accounts/1/transaction/new")
    page.evaluate("""() => { const a = document.createElement('a'); a.href = '/plan/reserves'; a.id = 'in-sheet'; a.textContent = 'Reserves';
        document.getElementById('app-popup-content').prepend(a); }""")
    page.click("#in-sheet")
    _at(page, "/plan/reserves")
    assert phone.same() and _depth(page) == depth + 1
    assert _back(page) == "back"
    _at(page, "/money")


def test_a_form_on_the_page_saves_in_place_and_once(phone):  # noqa: F811
    page = phone.page
    _tab(page, "/money")
    _go(page, "/activity")
    _sheet(page, "/accounts/1/transaction/new")
    _expense(page, "Undone kiosk")
    page.get_by_text("Undone kiosk").first.wait_for()
    depth, posts = _depth(page), []
    page.on("request", lambda request: posts.append(request.url) if request.method == "POST" and "/history/" in request.url else None)
    page.locator(".phone-flash:visible form[action='/history/undo'] button").evaluate("(button) => { button.click(); button.click(); }")
    page.wait_for_function("() => !document.querySelector('main').innerText.includes('Undone kiosk')")
    assert len(posts) == 1 and phone.same() and _depth(page) == depth and phone.errors == []


def test_prices_being_fetched_do_not_make_every_tab_load_whole(phone, monkeypatch):  # noqa: F811
    """While month-end prices ran, each tab loaded the whole app again."""
    page = phone.page
    asked = []

    def status(route):
        asked.append(1)
        note = '<div class="quiet-note" data-quiet-note role="status">Prices are in</div>'
        route.fulfill(json={"running": len(asked) < 2, "note": "" if len(asked) < 2 else note})

    def running(route):
        response = route.fetch()
        route.fulfill(response=response, body=response.text().replace(
            '<div id="busy-toast"', '<div data-watch="/investments/prices/online/status" data-watch-label="Fetching" id="busy-toast"'))
    page.route("**/investments/prices/online/status", status)
    for path in ("**/plan", "**/money"):
        page.route(path, running)
    _tab(page, "/plan")
    _tab(page, "/money")
    assert phone.same()
    page.locator("[data-quiet-note]", has_text="Prices are in").wait_for(timeout=8000)
    page.wait_for_timeout(2500)
    assert len(asked) == 2 and page.locator("[data-quiet-note]").count() == 1   # one watcher, and said once


def test_a_page_that_loads_whole_takes_the_place_of_one_still_coming(phone):  # noqa: F811
    """Themes always loads whole. Pressed while another page was coming, that page stayed under it, never seen, for Back to
    open; or arrived late and took its place."""
    page = phone.page
    _go(page, "/settings")
    depth = _depth(page)
    page.evaluate("""() => { for (const [id, href] of [['slow', '/plan/reserves'], ['whole', '/settings/themes']]) {
        const a = document.createElement('a'); a.id = id; a.href = href; a.textContent = id;
        if (id === 'whole') a.dataset.noSwap = ''; document.querySelector('main').prepend(a); } }""")
    _slow(page, "^/plan/reserves$", 0.8)
    page.click("#slow")
    page.click("#whole")
    page.wait_for_function("() => location.pathname === '/settings/themes' && document.readyState === 'complete'")
    page.wait_for_timeout(1000)
    assert page.evaluate("location.pathname") == "/settings/themes" and _depth(page) == depth + 1
    page.go_back()
    _at(page, "/settings")


def test_back_twice_at_once_never_steps_past_home(phone):  # noqa: F811
    """While Home loaded whole, a second press went on to the page before the profile opened."""
    page = phone.page
    page.evaluate("() => { const a = document.createElement('a'); a.id = 'whole'; a.href = '/settings/themes'; a.dataset.noSwap = '';"
                  " a.textContent = 'x'; document.querySelector('main').prepend(a); }")
    page.click("#whole")
    page.wait_for_function("() => location.pathname === '/settings/themes' && document.readyState === 'complete'")
    page.go_back()
    _at(page, "/")
    _go(page, "/plan/reserves")
    says = page.evaluate("[lightningBack(), lightningBack()]")   # the second before the first one's step has landed
    assert says == ["back", "stay"]
    page.go_back()
    _at(page, "/")
    page.wait_for_timeout(400)
    assert _back(page) == "leave"


@pytest.mark.parametrize("how", ["form", "redraw"])
def test_a_tab_pressed_while_a_save_is_answered_wins(phone, how):  # noqa: F811
    """The save's answer drew the page that was left, or stopped the tab's page: the tab was lit and the old page stayed."""
    page = phone.page
    _go(page, "/settings")
    _slow(page, "^/plan$" if how == "redraw" else "^/reminders/settings$", 0.7)
    if how == "form":
        page.locator("main form[action='/reminders/settings'] input[type=checkbox]").evaluate("(box) => box.click()")
        page.wait_for_timeout(100)
    page.click(".phone-tabbar a[href='/plan']")
    if how == "redraw":
        page.wait_for_timeout(100)
        page.evaluate("lightningNav.refresh()")   # what a swiped row's Undo and a sheet's save do
    page.wait_for_timeout(1500)
    assert page.evaluate("[location.pathname, lightningNav.shown(), document.title.split(' ')[0]]") == ["/plan", "/plan", "Plan"]
    assert page.locator(".phone-tab.is-chosen").get_attribute("href") == "/plan" and phone.same() and phone.errors == []
    if how == "form":
        assert "Reminder preference saved" in page.locator("main .phone-flash").inner_text()   # said on the page that is there


def test_two_switches_one_after_the_other_are_both_saved(phone):  # noqa: F811
    page = phone.page
    _go(page, "/settings")
    read = "() => [...document.querySelectorAll('main form.has-chip input[type=checkbox]')].slice(0, 2).map((box) => box.checked)"
    before = page.evaluate(read)
    _slow(page, "^/reminders/settings$", 0.5)
    page.evaluate("() => { const boxes = document.querySelectorAll('main form.has-chip input[type=checkbox]'); boxes[0].click();"
                  " setTimeout(() => boxes[1].click(), 100); }")
    page.locator("main .phone-flash").wait_for()
    page.wait_for_timeout(300)
    page.reload()
    assert len(before) == 2 and page.evaluate(read) == [not box for box in before]


def test_what_a_page_saves_by_itself_empties_the_kept_pages(phone):  # noqa: F811
    """A bank message is saved as Home opens: a tab drew its figures from before it, and a touch kept them there."""
    page = phone.page
    _tab(page, "/money")
    _tab(page, "/")
    page.wait_for_timeout(2500)   # the other tabs are fetched ahead
    money = "() => document.querySelector('main').innerText"
    _sheet(page, "/accounts/1/transaction/new")
    page.evaluate("""() => { const form = document.querySelector('dialog form:has(input[name=amount])'), select = form.category_id;
        select.value = [...select.options].find((o) => o.dataset.movement === 'OUTFLOW' && !o.disabled).value;
        const data = new FormData(form); data.set('amount', '4321'); data.set('counterparty', 'Large kiosk');
        const send = new XMLHttpRequest(); send.open('POST', form.action, false); send.send(data); }""")   # past the page's own fetch
    assert _back(page) == "stay"
    page.wait_for_timeout(300)
    page.evaluate("fetch('/plan')")   # any later answer says that the records moved
    page.wait_for_timeout(500)
    seen = page.evaluate("""() => new Promise((done) => {
        document.addEventListener('lightning:page', () => done(document.querySelector('main').innerText), { once: true });
        document.querySelector(".phone-tabbar a[href='/money']").click(); })""")   # as it was first drawn
    page.reload()
    assert seen == page.evaluate(money)


def test_a_late_answer_is_drawn_after_a_touch_too(phone):  # noqa: F811
    """A page drawn from memory whose answer differs: a finger on the screen put it off for good."""
    page = phone.page
    _tab(page, "/money")
    _tab(page, "/")
    page.wait_for_timeout(2500)
    page.evaluate("""() => { const ask = window.fetch; window.fetch = async (input, init) => { const answer = await ask(input, init);
        if (new URL(input, location.href).pathname !== '/money') return answer;
        await new Promise((go) => setTimeout(go, 400));
        const text = (await answer.text()).replace('</h1>', ' as it is now</h1>');
        return { ok: true, url: answer.url, headers: answer.headers, text: async () => text }; }; }""")
    page.click(".phone-tabbar a[href='/money']")
    page.touchscreen.tap(8, 300)
    page.get_by_text("as it is now").first.wait_for(timeout=4000)
    assert phone.same() and phone.errors == []


def test_spending_opens_on_the_month_that_was_picked(phone):  # noqa: F811
    """Spending kept from before a month was picked was drawn first, with the other month's figures."""
    page = phone.page
    _tab(page, "/birdview/expenses")
    _tab(page, "/")
    page.wait_for_timeout(2500)
    _go(page, "/birdview/expenses?period=month&month=2026-08")
    _tab(page, "/plan")
    page.evaluate("() => { window.__drawn = []; document.addEventListener('lightning:page', () => window.__drawn.push(location.search)); }")
    page.click(".phone-tabbar a[href='/birdview/expenses']")
    page.wait_for_timeout(1500)
    drawn = page.evaluate("window.__drawn")
    assert drawn and all("month=2026-08" in each for each in drawn)


def test_a_sheet_closed_before_its_save_is_answered_stays_closed(phone):  # noqa: F811
    """Save and add another, then Back: the next sheet opened by itself and took the page's place in the stack."""
    page = phone.page
    _tab(page, "/money")
    _go(page, "/activity")
    _sheet(page, "/accounts/1/transaction/new")
    page.fill("dialog input[name=amount]", "12.50")
    page.locator("dialog input[name=counterparty]").evaluate("(input) => { input.value = 'Quick kiosk'; }")
    page.locator("dialog select[name=category_id]").evaluate("""select => {
        select.value = [...select.options].find(o => o.dataset.movement === 'OUTFLOW' && !o.disabled).value; }""")
    _slow(page, "/transaction", 0.8)
    page.evaluate("""() => { const form = document.querySelector('dialog form:has(input[name=amount])'), again = document.createElement('input');
        again.type = 'hidden'; again.name = 'again'; again.value = '1'; form.append(again); form.dataset.popupReturn = 'popup'; form.requestSubmit(); }""")
    page.wait_for_timeout(100)
    if _back(page) == "stay" and page.locator(".ask-dialog").count():
        page.click(".ask-dialog [data-ask=yes]")
    page.wait_for_timeout(1800)
    assert not page.locator("#app-popup[open]").count() and page.evaluate("location.pathname") == "/activity"
    assert "Quick kiosk" in page.locator("main").inner_text()
    assert _back(page) == "back"
    _at(page, "/money")


def test_what_was_typed_stays_when_a_save_cannot_be_sent(phone):  # noqa: F811
    page = phone.page
    _go(page, "/settings")
    page.evaluate("""() => { const form = document.createElement('form'); form.method = 'post'; form.action = '/categories';
        form.innerHTML = '<input name="name"><button>Save</button>'; document.querySelector('main').prepend(form); }""")
    page.route("**/categories", lambda route: route.abort())
    page.fill("main input[name=name]", "Typed once")
    page.locator("main form[action='/categories'] button").click()
    page.locator(".ask-dialog", has_text="Could not save").wait_for()
    assert page.input_value("main input[name=name]") == "Typed once"


POCKETS = """() => [...document.querySelectorAll('main form')].filter((form) => /allocate$/.test(form.getAttribute('action')))"""


def _set_aside(page, which, amount):
    page.evaluate("([which, amount]) => { const form = (" + POCKETS + ")()[which]; form.noValidate = true; form.elements.add.value = amount;"
                  " form.querySelector('button[type=submit], button:not([type])').click(); }", [which, amount])


def test_back_to_a_page_whose_save_was_answered_meanwhile_shows_it(phone):  # noqa: F811
    """A save, a link, then Back before the link's page came: the page stayed as it was before the save, without a word."""
    page = phone.page
    _go(page, "/plan/reserves")
    read = "() => document.querySelector('main').innerText.replace(/\\s+/g, ' ').match(/Set aside.*?([\\d,]{4,})/)[1]"
    before = page.evaluate(read)
    _slow(page, "^/activity$", 1.5)
    _set_aside(page, 1, "10")
    page.evaluate("() => { const a = document.createElement('a'); a.href = '/activity'; document.querySelector('main').prepend(a); a.click(); }")
    page.wait_for_timeout(700)   # the save is answered, Activity is not
    assert _back(page) == "back"
    page.wait_for_function("(before) => (" + read + ")() !== before", arg=before, timeout=4000)
    assert "Updated cash" in page.locator("main .phone-flash").inner_text() and phone.errors == []


def test_a_second_tap_on_a_tab_keeps_its_newer_answer(phone):  # noqa: F811
    page = phone.page
    _tab(page, "/money")
    _tab(page, "/")
    page.wait_for_timeout(2500)
    page.evaluate("""() => { const ask = window.fetch; window.fetch = (input, init) => new Promise((done, fail) => {
        const signal = init?.signal; signal?.addEventListener('abort', () => fail(new DOMException('x', 'AbortError')));
        ask(input, init).then(async (answer) => { if (new URL(input, location.href).pathname !== '/money') return done(answer);
          await new Promise((go) => setTimeout(go, 500));
          const text = (await answer.text()).replace('</h1>', ' as it is now</h1>');
          done({ ok: true, url: answer.url, headers: answer.headers, text: async () => text }); }, fail); }); }""")
    page.click(".phone-tabbar a[href='/money']")
    page.wait_for_timeout(100)
    page.click(".phone-tabbar a[href='/money']")
    page.get_by_text("as it is now").first.wait_for(timeout=4000)


def test_a_refused_save_is_said_when_another_one_follows_it(phone):  # noqa: F811
    page = phone.page
    _go(page, "/plan/reserves")
    _set_aside(page, 0, "99999999")
    _set_aside(page, 1, "10")
    page.locator(".ask-dialog", has_text="more than the cash you have").wait_for()
    page.click(".ask-dialog [data-ask=yes]")
    assert "Updated cash" in page.locator("main .phone-flash").inner_text()


@pytest.mark.parametrize("then", ["back", "link"])
def test_a_page_loading_whole_is_dropped_by_the_next_press(phone, then):  # noqa: F811
    page = phone.page
    _go(page, "/settings")
    depth = _depth(page)
    page.route("**/settings/themes", lambda route: (page.wait_for_timeout(1200), route.continue_()))
    says = page.evaluate("""(then) => new Promise((done) => { const link = (href, whole) => { const a = document.createElement('a'); a.href = href;
        if (whole) a.dataset.noSwap = ''; document.querySelector('main').prepend(a); a.click(); };
        link('/settings/themes', true);
        setTimeout(() => done(then === 'back' ? lightningBack() : link('/activity')), 200); })""", then)
    page.wait_for_timeout(1800)
    assert page.evaluate("location.pathname") == ("/settings" if then == "back" else "/activity") and phone.same()
    assert _depth(page) == depth + (then == "link") and says == ("stay" if then == "back" else None)


def test_back_asked_too_late_does_nothing_more(phone):  # noqa: F811
    """The app steps back by itself when the page is busy for a second; its question, answered later, took a second step."""
    page = phone.page
    _go(page, "/activity")
    _sheet(page, "/accounts/1/transaction/new")
    assert page.evaluate("lightningBack(Date.now() - 1000)") == "" and page.locator("#app-popup[open]").count() == 1
    assert page.evaluate("lightningBack(Date.now())") == "stay"
    page.locator("#app-popup").wait_for(state="hidden")


def test_back_closes_a_list_or_an_explanation_and_not_the_sheet_under_it(phone):  # noqa: F811
    page = phone.page
    _go(page, "/investments/targets")
    page.locator("details.phone-sheet-row > summary").first.click()
    page.locator("details.phone-sheet-row[open] .info-tip").first.click()
    page.locator("#lightning-info-tooltip").wait_for()
    assert _back(page) == "stay" and page.locator("#lightning-info-tooltip").is_hidden()
    assert page.locator("details.phone-sheet-row[open]").count() == 1
    assert _back(page) == "stay"
    _go(page, "/counterparties")
    page.locator("details.phone-sheet-row > summary").nth(1).click()
    page.locator("details.phone-sheet-row[open] input[aria-haspopup=listbox]").first.click()
    page.locator("[role=listbox]:visible").first.wait_for()
    assert _back(page) == "stay" and not page.locator("[role=listbox]:visible").count()
    assert page.locator("details.phone-sheet-row[open]").count() == 1
    assert _back(page) == "stay" and not page.locator("details.phone-sheet-row[open]").count()


@pytest.mark.parametrize("address", ["/accounts/1", "/budget/everyday"])   # drawn here, and always loaded whole
def test_back_opens_a_page_where_it_was_left(phone, address):  # noqa: F811
    page = phone.page
    _go(page, address)
    page.evaluate("() => { document.querySelector('main').style.paddingBottom = '900px'; scrollTo(0, 180); }")
    page.wait_for_function("() => scrollY === 180")
    page.wait_for_timeout(100)
    page.evaluate("() => { const a = document.createElement('a'); a.href = '/counterparties'; document.querySelector('main').append(a); a.click(); }")
    page.wait_for_function("() => window.lightningNav?.shown() === '/counterparties'")
    _back(page)
    page.wait_for_function("(address) => location.pathname === address && window.lightningNav?.shown() === address", arg=address)
    page.wait_for_function("() => scrollY > 0", timeout=4000)
    assert page.evaluate("scrollY") == 180


def test_delete_in_a_sheet_waits_for_the_answer_and_undo_stays_in_reach(phone):  # noqa: F811
    """A sheet sent its form before "Delete?" was answered: Cancel deleted it too. Then "Loading…" lay over Undo."""
    page = phone.page
    posts = []
    page.on("request", lambda request: posts.append(request.url) if request.method == "POST" and "/delete" in request.url else None)
    _go(page, "/activity?month=2026-09")
    row = page.locator(".phone-txn[data-popup-open]").first
    number = row.get_attribute("data-txn")
    row.click()
    delete = page.locator("#app-popup .phone-txn-delete button")
    delete.click()
    page.click(".ask-dialog[open] [data-ask=no]")
    page.wait_for_timeout(400)
    assert posts == [] and delete.is_visible()
    delete.click()
    page.click(".ask-dialog[open] [data-ask=yes]")
    undo = page.locator("main .phone-flash button", has_text="Undo")
    undo.wait_for()
    assert len(posts) == 1 and not page.locator(f"main .phone-txn[data-txn='{number}']").count()
    page.wait_for_timeout(1000)   # "Loading…" came after 0.6 s, and stayed
    assert page.locator("#busy-toast").is_hidden()
    undo.click()
    page.locator(f"main .phone-txn[data-txn='{number}']").wait_for()
    assert phone.same() and phone.errors == []


@pytest.mark.parametrize("how", ["back", "arrow"])
def test_back_asks_before_it_drops_what_was_typed(phone, how):  # noqa: F811
    """A tab asked "Discard your changes?"; Back and the arrow threw it away (the owner, 2027-01-01: ask)."""
    page = phone.page
    _tab(page, "/plan")
    _go(page, "/rules/new")
    leave = (lambda: page.evaluate("window.lightningBack()")) if how == "back" else (lambda: page.click(".phone-back"))
    field = page.locator("main form [name=counterparty]").first
    field.click()
    field.press_sequentially("Corner shop")
    leave()
    if how == "back" and not page.locator(".ask-dialog[open]").count():
        leave()   # the list of choices under the field closes first
    page.click(".ask-dialog[open] [data-ask=no]")
    page.wait_for_timeout(400)
    assert page.evaluate("location.pathname") == "/rules/new" and field.input_value() == "Corner shop"
    leave()
    page.click(".ask-dialog[open] [data-ask=yes]")
    page.wait_for_function("() => location.pathname !== '/rules/new' && lightningNav.shown() === location.pathname + location.search")
    assert not page.locator(".ask-dialog[open]").count() and phone.errors == []


def test_back_leaves_at_once_when_nothing_typed_is_left(phone):  # noqa: F811
    page = phone.page
    _tab(page, "/plan")
    _go(page, "/rules/new")
    field = page.locator("main form [name=counterparty]").first
    field.click()
    field.press_sequentially("x")
    field.press("Backspace")
    page.keyboard.press("Escape")
    assert _back(page) == "back"
    page.wait_for_function("() => lightningNav.shown() === '/plan'")

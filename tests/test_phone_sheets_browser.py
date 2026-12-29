"""The phone's sheets in a real browser (3R): a sheet holds only its form, Save says what is missing, a learned
category is filled in, the raise offer is a page card that stays, and the tab bar steps aside for the keyboard."""
from __future__ import annotations

import re

import pytest
from tests.browser_support import require_chromium, chromium_executable, fill_new_profile

pytest.importorskip("playwright.sync_api")
CHROMIUM = chromium_executable()

TOKEN = "() => document.querySelector('meta[name=lightning-session]').content"
OPEN_SHEET = """(url) => { const a = document.createElement('a'); a.href = url; a.setAttribute('data-popup-open', '');
  document.body.append(a); a.click(); a.remove(); }"""


@pytest.fixture(scope="module")
def playwright_chromium():
    require_chromium()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        yield p.chromium


def _signed_in_page(chromium, root, phone):
    """A browser page on a dummy profile with the sample household: the phone frame (phone) or the PC one."""
    from lightning.runtime.app import profile_app
    from lightning.runtime.devices import Devices
    from lightning.runtime.http import Host

    host = Host(lambda c: profile_app(c, root / "docs", devices=Devices(root / "app", port=0), phone=phone)).start()
    try:
        browser = chromium.launch(executable_path=str(CHROMIUM), args=["--no-sandbox"])
        options = dict(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True) if phone \
            else dict(viewport={"width": 1366, "height": 800})
        page = browser.new_page(**options)
        page.goto(host.launch_url)
        page.goto(host.origin + "/profiles/new")
        fill_new_profile(page, "Sheets", "a dummy phone password")
        recovery = re.search(r"\d{4}-\d{4}-\d{4}", page.content()).group(0)
        if page.locator("form[action='/profiles/confirm'] input[name=recovery][type=text]").count():
            page.fill("input[name=recovery]", recovery)
        page.click("form[action='/profiles/confirm'] button[type=submit]")
        page.goto(host.origin + "/")
        page.evaluate("""async () => {
          const token = document.querySelector('meta[name=lightning-session]').content;
          await fetch('/demo', {method: 'POST', body: new URLSearchParams({__session: token})});
        }""")
        yield page, host.origin
        browser.close()
    finally:
        host.stop()


@pytest.fixture(scope="module")
def phone_page(playwright_chromium, tmp_path_factory):
    yield from _signed_in_page(playwright_chromium, tmp_path_factory.mktemp("phone-sheets"), True)


@pytest.fixture(scope="module")
def pc_page(playwright_chromium, tmp_path_factory):
    yield from _signed_in_page(playwright_chromium, tmp_path_factory.mktemp("pc-sheets"), False)


def _wait(page, expression, seconds=3):
    """Poll a page expression (wait_for_function evaluates a string, which the page's CSP refuses)."""
    for _ in range(int(seconds * 20)):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"still false after {seconds} s: {expression}")


def _open_entry_sheet(page, origin):
    page.goto(origin + "/accounts/1")
    page.evaluate(OPEN_SHEET, "/accounts/1/transaction/new")
    page.wait_for_selector("dialog[open] input[name=amount]")


def test_a_sheet_holds_only_its_form_and_hides_the_tab_bar(phone_page):
    page, origin = phone_page
    _open_entry_sheet(page, origin)
    assert page.locator("dialog .phone-page-actions, dialog .section-bar, dialog .history-form").count() == 0
    assert "sheet-open" in page.evaluate("document.documentElement.className")
    assert page.evaluate("getComputedStyle(document.querySelector('.phone-tabbar')).display") == "none"
    page.evaluate("document.querySelector('[data-popup-close]').click()")
    page.wait_for_selector("dialog[open]", state="detached")
    assert "sheet-open" not in page.evaluate("document.documentElement.className")
    assert page.evaluate("getComputedStyle(document.querySelector('.phone-tabbar')).display") != "none"


def test_save_without_a_category_says_what_is_missing(phone_page):
    page, origin = phone_page
    _open_entry_sheet(page, origin)
    page.fill("dialog input[name=amount]", "12")
    select = page.locator("dialog select[name=category_id]")
    page.click("dialog .add-foot .phone-save")
    assert page.locator("dialog[open]").count() == 1  # not saved
    tile = page.locator('dialog .add-tile[data-open="category"]')
    assert tile.get_attribute("aria-expanded") == "true"                       # it shows the categories instead of a message
    assert page.locator("dialog [data-choices] button:visible").count() > 3
    page.check("dialog input[name=kind][value=transfer]", force=True)  # a transfer needs no category
    assert select.evaluate("el => el.disabled") and not tile.is_visible()


def test_a_counterparty_with_a_learned_category_fills_it_in(phone_page):
    page, origin = phone_page
    _open_entry_sheet(page, origin)
    category = page.evaluate("""() => document.querySelector('dialog [name=category_id] option[data-movement=OUTFLOW]').value""")
    name = page.evaluate("""async ([category]) => {
      const token = document.querySelector('meta[name=lightning-session]').content;
      await fetch('/counterparties', {method: 'POST', body: new URLSearchParams({__session: token,
        counterparty_action: 'create', name: 'Corner Kiosk', default_category_id: category})});
      return 'Corner Kiosk'; }""", [category])
    page.evaluate("document.querySelector('[data-popup-close]').click()")
    page.wait_for_selector("dialog[open]", state="detached")
    _open_entry_sheet(page, origin)
    assert page.locator("dialog [name=category_id]").evaluate("el => el.value") == ""
    page.click('dialog .add-tile[data-open="payee"]:visible')
    page.fill("dialog [data-pane=pick] [data-find]", name)
    page.locator("dialog [data-choices] button:visible", has_text=name).first.click()
    assert page.locator("dialog [name=category_id]").evaluate("el => el.value") == category
    page.fill("dialog input[name=amount]", "31.50")
    page.click("dialog button.phone-save:not([type=button])")
    page.wait_for_selector("dialog[open]", state="detached")
    page.get_by_text("Corner Kiosk").first.wait_for()  # the saved row is on the page


def test_second_submit_while_saving_posts_only_one_transaction(phone_page):
    page, origin = phone_page
    _open_entry_sheet(page, origin)
    form = page.locator("dialog form:has(input[name=amount])")
    form.locator("input[name=amount]").fill("12.34")
    form.locator("input[name=counterparty]").evaluate("input => { input.value = 'Double tap check'; }")
    form.locator("select[name=category_id]").evaluate("""select => {
        select.value = [...select.options].find(o => o.dataset.movement === 'OUTFLOW' && !o.disabled).value;
        select.dispatchEvent(new Event('change', {bubbles: true}));
    }""")
    action = form.evaluate("f => f.action")
    posts = []
    def count(request):
        if request.method == "POST" and request.url == action:
            posts.append(request.url)
    page.on("request", count)
    try:
        form.evaluate("f => { f.requestSubmit(); f.requestSubmit(); }")
        page.wait_for_selector("dialog[open]", state="detached")  # the form says the name too, before anything is saved
        page.get_by_text("Double tap check").first.wait_for()     # the saved row is on the page
        assert len(posts) == 1
    finally:
        page.remove_listener("request", count)


def test_the_keyboard_hides_the_tab_bar(phone_page):
    page, origin = phone_page
    page.goto(origin + "/search")
    page.locator("main input[type=search], main input[type=text]").first.focus()
    page.set_viewport_size({"width": 390, "height": 450})  # what the keyboard does to the viewport
    _wait(page, "document.documentElement.classList.contains('keyboard-open')")
    assert page.evaluate("getComputedStyle(document.querySelector('.phone-tabbar')).display") == "none"
    page.evaluate("document.activeElement.blur()")
    page.set_viewport_size({"width": 390, "height": 800})
    _wait(page, "!document.documentElement.classList.contains('keyboard-open')")
    assert page.evaluate("getComputedStyle(document.querySelector('.phone-tabbar')).display") != "none"


def test_the_raise_offer_is_a_page_card_that_stays(phone_page):
    page, origin = phone_page
    page.goto(origin + "/budget?period=month")  # the old Budget carries the raise offer; a query steps past the new one
    page.evaluate("""async () => {
      const token = document.querySelector('meta[name=lightning-session]').content;
      const form = new DOMParser().parseFromString(await (await fetch('/plan/items/new')).text(), 'text/html');
      const account = form.querySelector('[name=account_id]').value;
      const category = [...form.querySelectorAll('[name=category_id] option')].find((o) => o.value).value;
      await fetch('/plan/items', {method: 'POST', body: new URLSearchParams({__session: token, kind: 'INCOME',
        name: 'Salary', amount: '60000', frequency: 'MONTHLY', interval_count: '1', start_date: '2026-11-01',
        account_id: account, category_id: category, past_due: 'later'})}); }""")
    page.goto(origin + "/budget?period=month")  # the old Budget carries the raise offer; a query steps past the new one
    card = page.locator("section:has(#raise-heading)").last   # the offer, inside What changed (V2)
    assert page.locator("#raise-heading").count() == 1 and page.locator(".flash.raise-prompt").count() == 0
    assert card.evaluate("el => getComputedStyle(el).position") != "fixed"
    top = page.locator(".phone-appbar").bounding_box()
    assert card.bounding_box()["y"] >= top["y"] + top["height"]  # below the top bar, never over it
    page.wait_for_timeout(5500)  # past the 5 second timer that removes plain messages
    assert card.locator("button.btn.primary").is_visible()  # Choose: raise the plan or save the difference


def test_the_pc_popup_says_what_is_missing_and_fills_a_learned_category(pc_page):
    page, origin = pc_page
    _open_entry_sheet(page, origin)
    assert page.locator("dialog .section-bar, dialog .history-form").count() == 0
    page.fill("dialog input[name=amount]", "12")
    page.click("dialog button[type=submit]")
    assert page.locator("dialog[open]").count() == 1
    focused = page.evaluate("() => [document.activeElement.tagName, document.activeElement.validationMessage]")
    assert focused == ["INPUT", "Choose an option from the list."]
    category = page.evaluate("document.querySelector('dialog [name=category_id] option[data-movement=OUTFLOW]').value")
    page.evaluate("""async (category) => {
      const token = document.querySelector('meta[name=lightning-session]').content;
      await fetch('/counterparties', {method: 'POST', body: new URLSearchParams({__session: token,
        counterparty_action: 'create', name: 'Corner Kiosk', default_category_id: category})}); }""", category)
    _open_entry_sheet(page, origin)
    page.fill("dialog input[name=counterparty]", "Corner Kiosk")
    page.locator("dialog .counterparty-option", has_text="Corner Kiosk").first.click()
    assert page.locator("dialog [name=category_id]").evaluate("el => el.value") == category
    page.fill("dialog input[name=amount]", "31.50")
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog[open]", state="detached")
    page.get_by_text("Corner Kiosk").first.wait_for()  # the saved row is on the page


def test_the_pc_popup_lists_what_money_in_pays_back(pc_page):
    """NF-12AT: after the 31.50 kiosk expense above, money in under its category offers it; the ticked one is linked on save."""
    page, origin = pc_page
    _open_entry_sheet(page, origin)
    assert not page.locator("dialog [data-pays-back]").is_visible()
    page.fill("dialog input[name=amount]", "31.50")
    page.fill("dialog input[name=counterparty]", "Corner Kiosk")
    page.locator("dialog .counterparty-option", has_text="Corner Kiosk").first.click()
    assert not page.locator("dialog [data-pays-back]").is_visible()          # money out pays nothing back
    page.locator("dialog .planner-mode-seg label", has_text="Money in").click()
    row = page.locator("dialog .pays-back-list label", has_text="Corner Kiosk").first
    row.wait_for()
    row.click()
    page.locator("dialog [data-pays-line]", has_text="Corner Kiosk").wait_for()
    page.click("dialog button[type=submit]")
    page.wait_for_selector("dialog[open]", state="detached")
    page.wait_for_load_state("networkidle")   # the page behind refreshes after a save
    page.goto(origin + "/reimbursements")
    page.locator("a.pays-back-row", has_text="Corner Kiosk").wait_for()


def test_phone_date_uses_picker_without_typing_hint(phone_page, pc_page):
    page, origin = phone_page
    _open_entry_sheet(page, origin)
    field = page.locator('dialog[open] #popup-date')
    _wait(page, "() => !document.querySelector('dialog[open] #popup-date')?.getAttribute('placeholder')")
    assert not field.get_attribute('placeholder')
    field.click()
    assert field.get_attribute('readonly') is not None
    assert page.locator('.date-popup:visible').count() == 1
    pc, pc_origin = pc_page
    _open_entry_sheet(pc, pc_origin)
    assert pc.locator('dialog[open] #popup-date').get_attribute('placeholder') == 'yyyy-mm-dd'


def test_a_day_chosen_from_a_rows_sheet_fills_its_field(playwright_chromium, c, setup):
    """IV-11AO1: the calendar floats over the sheet; tapping a day used to close the sheet and choose nothing."""
    from lightning.runtime.http import Host
    from lightning.ui.web import create_app

    flat = c.account_flows.open_account("Flat", "OTHER_ASSET", "2025-01-01", "0")
    c.accounts.save_other_asset_details(c.accounts.get(flat.id), "flat", "2025-03-01", "1800000", "")
    app = create_app(c)

    @app.middleware("http")
    async def layout(request, call_next):
        request.state.phone = True
        return await call_next(request)

    host = Host(lambda _: app).start()
    try:
        browser = playwright_chromium.launch(executable_path=str(CHROMIUM), args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True)
        page.goto(host.launch_url)
        page.goto(f"{host.origin}/accounts/{flat.id}#purchase-details")
        sheet = page.locator("#purchase-details")
        sheet.locator("[data-open-date-picker]").first.tap()
        day = page.locator(".date-popup-day").nth(10)
        chosen = day.get_attribute("data-day")
        day.tap()
        assert sheet.evaluate("el => el.open") and sheet.locator("[data-smart-date]").first.input_value() == chosen
        browser.close()
    finally:
        host.stop()


def test_an_open_sheet_covers_the_sections_after_it(phone_page):
    """Click audit, 2026-12-24: the car loan's sheet opened under the gam'eya's card, which drew over Edit and Done."""
    page, origin = phone_page
    page.goto(origin + "/plan/loans")
    # A long section after the loans, whatever circles the sample household is in.
    page.evaluate("""() => { const s = document.createElement('section'); s.className = 'phone-section';
      s.innerHTML = '<header class="phone-section-head"><h2>After</h2></header>' + '<p>Words</p>'.repeat(30);
      document.querySelector('.phone-section:has(.phone-sheet-row)').after(s); }""")
    page.locator(".phone-section .phone-sheet-row > summary").first.tap()
    covered = page.evaluate("""() => { const p = document.querySelector('.phone-sheet-row[open] > .phone-sheet-panel');
      const b = p.getBoundingClientRect(), out = [];
      for (let y = b.top + 40; y < innerHeight - 4; y += 24) for (const x of [40, innerWidth / 2, innerWidth - 40]) {
        const e = document.elementFromPoint(x, y); if (!p.contains(e)) out.push(`${x},${y}: ${e && e.outerHTML.slice(0, 80)}`); }
      return out; }""")
    assert not covered, covered[:3]


def test_a_what_if_error_can_be_read(phone_page):
    """Click audit, 2026-12-24: the sky's white words were on the error's own pale rose."""
    page, origin = phone_page
    page.goto(origin + "/plan/scenarios?what=purchase&purchase=6000&purchase_date=")
    words, ground = page.evaluate("""() => { const s = getComputedStyle(document.querySelector('.phone-content > .flash.error'));
      return [s.color, s.backgroundColor].map(c => c.match(/[0-9.]+/g).slice(0, 3).map(Number)); }""")

    def light(rgb):
        parts = [v / 255 / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4 for v in rgb]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]
    low, high = sorted((light(words), light(ground)))
    assert (high + .05) / (low + .05) >= 4.5, (words, ground)


def test_a_theme_is_tried_from_the_library_on_every_page_until_it_is_taken_off(phone_page):
    """Owner, 2026-12-29: a card opens into its theme's world, and Try it first wears it on the real Home. The bar that
    says so stays on the screen, clear of the Add button, on the next page too, and its × takes the theme off."""
    page, origin = phone_page

    def theme():
        return page.evaluate("document.documentElement.dataset.theme")
    page.goto(origin + "/settings")
    before = theme()
    page.click("a[href='/settings/themes']")
    page.click(".lx-card[data-item=cotton]")
    page.wait_for_selector(".lx-river:not([hidden])")
    assert "Cotton" in page.locator(".lx-name h2").all_inner_texts() and page.is_visible("[data-main]")
    page.evaluate("document.documentElement.dataset.theme = 'cotton'")
    assert page.evaluate("getComputedStyle(document.querySelector('.lx-card[data-item=nile] .rv-scene')).visibility") == "visible", \
        "a worn Cotton hides Home's scene, never another card's"
    page.click("[data-second]")
    page.wait_for_url(lambda url: "/settings" not in url)
    assert theme() == "cotton" and page.inner_text(".trying-bar span") == "Trying Cotton"
    bar, disc = page.evaluate("""() => ['.trying-bar', '.phone-add-disc'].map(s => { const b = document.querySelector(s).getBoundingClientRect();
      return {left: b.left, right: b.right, top: b.top, bottom: b.bottom}; })""")
    assert 0 <= bar["left"] and bar["right"] <= 390 and bar["bottom"] <= disc["top"], (bar, disc)
    page.goto(origin + "/plan")
    assert theme() == "cotton"
    page.click(".trying-bar button")
    assert theme() == before and page.locator(".trying-bar").count() == 0
    page.goto(origin + "/settings/themes")
    page.click(".lx-card[data-item=nile]")
    page.wait_for_selector(".lx-river:not([hidden])")
    page.go_back()
    page.wait_for_selector(".lx-river", state="hidden")
    assert page.url.endswith("/settings/themes"), "back closes the world onto its card, not the library"

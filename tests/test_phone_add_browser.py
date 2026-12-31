"""J1 on the phone (IV-3AY7): from Home, a payment is saved in three taps (Add, Save, the category it then asks for) with
the amount typed, and the person is back on Home. A real browser, the real sheet and script (guideline C09.8)."""
from types import SimpleNamespace

import pytest

from lightning.core.dates import fmt_date, today
from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium

SAVE = ".add-sheet .add-foot .phone-save"


@pytest.fixture
def phone(c):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-add-session", csrf="test-add-csrf")
    app = create_app(c)
    mount_phone(app)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    gate = SessionGate(app, session)
    gate.phone = True
    host = Host(lambda cfg: Guard(gate, cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
                page = browser.new_page(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True)
                page.goto(host.launch_url)
                yield page, host
    finally:
        host.stop()


def test_a_payment_takes_three_taps_from_home(phone, c):
    page, host = phone
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    page.goto(host.origin + "/home")
    taps = 0
    page.locator("a.phone-add").tap(); taps += 1
    page.wait_for_selector("#popup-amount")
    page.fill("#popup-amount", "42")
    page.locator(SAVE).tap(); taps += 1                                       # no category yet: Save asks for it
    assert page.locator('.add-tile[data-open="category"]').get_attribute("aria-expanded") == "true"
    page.locator("[data-choices] button:visible").first.tap(); taps += 1       # and choosing finishes the save
    page.wait_for_url("**/home*")
    page.wait_for_selector(".phone-flash")
    assert taps == 3 and c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 1


def _usual(page):
    """The names of the usual expense categories, in the order the picker offers them."""
    ids = page.locator("#popup-category").get_attribute("data-usual-out").split(",")
    return [page.locator(f'#popup-category option[value="{i}"]').text_content().strip() for i in ids]


def _enable_dictation_stub(page):
    page.evaluate("""() => {
        window.lightningVoiceAvailable = true;
        window.dispatchEvent(new Event("voiceavailable"));
        document.addEventListener("click", e => {
            const mic = e.target.closest("[data-voice-mic]");
            if (!mic) return;
            e.preventDefault();
            const id = new URL(mic.href).searchParams.get("id");
            window.lightningVoiceResult(id, window.testPhrase);
        });
    }""")


def test_mohab_dictates_cash_then_confirms_the_amount(phone, c):
    page, host = phone
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    scripts = []
    page.on("request", lambda request: scripts.append(request.url.split("?")[0].rsplit("/", 1)[-1]))
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    assert not {"voice-sheet.js", "voice-expense.js"}.intersection(scripts)
    _enable_dictation_stub(page)
    category = _usual(page)[0]
    page.evaluate("label => window.testPhrase = label + ' yesterday'", category)
    page.locator("[data-voice-mic]").tap()
    assert page.locator("[data-voice-status]").inner_text() == "How much did you spend?"
    assert scripts.count("voice-sheet.js") == scripts.count("voice-expense.js") == 1
    day = page.locator("#popup-date").input_value()
    chosen = page.locator("#popup-category").input_value()
    assert chosen
    page.evaluate("window.testPhrase = '50 dollars'")
    page.locator("[data-voice-mic]").tap()
    assert "How many Egyptian pounds" in page.locator("[data-voice-status]").inner_text()
    assert page.locator("#popup-amount").input_value() == ""
    page.evaluate("window.testPhrase = 'ميه وخمسين'")
    page.locator("[data-voice-mic]").tap()
    assert page.locator("#popup-amount").input_value() == "150"
    assert page.locator("#popup-category").input_value() == chosen
    assert page.locator("#popup-date").input_value() == day
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before
    page.fill("#popup-amount", "149")
    page.locator(SAVE).tap()
    page.wait_for_url("**/home*")
    page.wait_for_selector(".phone-flash")
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 1

def test_category_choices_survive_an_amount_follow_up(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    _enable_dictation_stub(page)
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    first, second = _usual(page)[:2]
    page.evaluate("text => window.testPhrase = text", f"{first} or {second} yesterday")
    page.locator("[data-voice-mic]").tap()
    assert page.locator("[data-voice-status]").inner_text() == "How much did you spend?"
    assert page.locator("[data-voice-choices] button").count() == 0
    page.evaluate("window.testPhrase = 'eighty'")
    page.locator("[data-voice-mic]").tap()
    assert page.locator("[data-voice-status]").inner_text() == "Which category fits this expense?"
    page.locator("[data-voice-choices]").get_by_role("button", name=second, exact=True).tap()
    assert page.locator("#popup-category option:checked").text_content().strip() == second
    assert page.locator("#popup-amount").input_value() == "80"


def test_typing_an_amount_preserves_category_options_until_kind_changes(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    form = page.locator("dialog[open] [data-transaction-form] form").first
    category = form.locator('[name="category_id"]')
    amount = form.locator('[name="amount"]')
    category.evaluate("""el => {
        window.optionWrites = 0;
        new MutationObserver(records => window.optionWrites += records.length)
            .observe(el, {subtree: true, attributeFilter: ['hidden']});
    }""")
    amount.press_sequentially("120")
    assert page.evaluate("window.optionWrites") == 0

    form.locator('[name="kind"][value="in"]').evaluate("radio => radio.click()")
    category.evaluate("""el => {
        el.value = [...el.options].find(o => o.dataset.movement === 'INFLOW').value;
        el.dispatchEvent(new Event('change', {bubbles:true}));
    }""")
    assert form.locator('[name="estimate_date"]').is_disabled()
    form.locator('[name="kind"][value="out"]').evaluate("radio => radio.click()")
    assert category.input_value() == ""
    assert form.locator('[name="estimate_date"]').is_enabled()
    form.locator('[name="kind"][value="transfer"]').evaluate("radio => radio.click()")
    assert category.is_disabled() and form.locator('[name="to_account_id"]').is_enabled()


def test_the_keys_a_tile_s_choices_and_the_rare_options_take_turns(phone):
    """C09.8: one place under the wave. A tile opens its choices where the keys were, with a search that filters as you
    type; choosing or closing brings the keys back. Save is on the first screen, and above the tab bar on the page."""
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    pad, pick, more = (page.locator(f'[data-pane="{name}"]') for name in ("pad", "pick", "more"))
    assert pad.is_visible() and pick.is_hidden() and more.is_hidden()
    assert page.locator('[name="kind"][value="out"]').is_checked()             # Add opens on Expense
    for key in ("4", "2"):
        pad.locator(f'[data-key="{key}"]').tap()
    assert page.input_value("#popup-amount") == "42"
    page.locator('.add-tile[data-open="payee"]:visible').tap()
    assert pad.is_hidden() and pick.is_visible()
    shown = page.locator("[data-choices] button:visible")
    everyone = shown.count()
    page.locator("[data-pane='pick'] [data-find]").fill("seou")
    shown.filter(has_text="Seoudi").wait_for()
    assert shown.count() < everyone
    shown.filter(has_text="Seoudi").first.tap()
    assert pad.is_visible() and page.input_value("#popup-counterparty") == "Seoudi"
    assert page.locator('[data-value="payee"]').inner_text() == "Seoudi"
    assert page.input_value("#popup-category")                                 # and Lightning filled its category
    page.locator('.add-tile[data-open="payee"]:visible').tap()
    page.locator("[data-pane='pick'] [data-find]").fill("Corner shop")
    page.locator("[data-choices] button", has_text="New: Corner shop").tap()   # not there: add it
    assert page.input_value("#popup-counterparty") == "Corner shop"
    page.locator("[data-more-tools]").tap()
    assert more.is_visible() and pad.is_hidden()
    page.locator("[data-more-tools]").tap()
    assert pad.is_visible()
    save = page.locator(SAVE).bounding_box()
    assert save["y"] + save["height"] <= 640  # the sheet: Save on the first screen
    page.goto(host.origin + "/accounts/add-transaction?return_to=/home")  # the same form as a page keeps the tab bar
    save = page.locator(SAVE).bounding_box()
    bar = page.locator(".phone-tabbar").bounding_box()
    assert save["y"] + save["height"] <= bar["y"]


def test_a_new_category_is_made_where_it_is_missed(phone, c):
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    page.fill("#popup-amount", "75")
    page.locator('.add-tile[data-open="category"]').tap()
    page.locator("[data-pane='pick'] [data-find]").fill("Pottery class")
    page.locator("[data-choices] button", has_text="New: Pottery class").tap()
    page.locator('[data-value="category"]', has_text="Pottery class").wait_for()
    page.locator(SAVE).tap()
    page.wait_for_selector(".phone-flash")
    saved = c.transactions.get(c.db.scalar("SELECT MAX(id) FROM transactions"))
    assert c.categories.get(saved.lines[0].category_id).name == "Pottery class"


def test_voice_tap_recovery_and_late_result(phone):
    """Exercise the real sheet with the native WebView callbacks under test control."""
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    page.evaluate("""() => {
        Object.defineProperty(crypto, "randomUUID", {value:undefined});
        window.lightningVoiceAvailable = true;
        window.dispatchEvent(new Event("voiceavailable"));
        document.addEventListener("click", e => {
            const link = e.target.closest("[data-voice-mic], [data-voice-cancel]");
            if (!link) return;
            e.preventDefault();
            if (link.hasAttribute("data-voice-cancel")) window.cancelledVoice = link.href;
        });
    }""")
    mic = page.locator("[data-voice-mic]")
    status = page.locator("[data-voice-status]")
    mic.wait_for()
    page.clock.install()
    page.locator("[data-more-tools]").tap()
    page.locator("[data-voice-language]").select_option("ar-EG")
    page.locator("#popup-amount").tap()

    def tap():
        link = mic.get_attribute("href")
        assert link.startswith("/_voice/record?id=") and link.endswith("&lang=ar-EG")
        mic.tap()
        assert "Starting" in status.inner_text()
        return link.split("id=")[1].split("&")[0]

    first = tap()
    page.clock.fast_forward(4100)
    assert "timed out" in status.inner_text()
    cancelled = tap()
    mic.tap()
    page.evaluate("id => lightningVoiceResult(id, '999', '')", cancelled)
    assert page.input_value("#popup-amount") == ""
    assert page.evaluate("window.cancelledVoice") == host.origin + "/_voice/cancel?id=" + cancelled
    assert mic.inner_text() == "Speak expense"
    second = tap()
    assert first != second
    page.evaluate("id => lightningVoiceState(id, 'starting')", second)
    page.clock.fast_forward(5000)
    assert "Starting" in status.inner_text()
    page.evaluate("id => lightningVoiceState(id, 'listening')", second)
    assert "Listening" in status.inner_text()
    page.evaluate("id => lightningVoiceResult(id, '999', '')", first)
    assert page.input_value("#popup-amount") == ""
    page.clock.fast_forward(33000)
    assert "timed out" in status.inner_text()
    for reason, message in [("tap", "again"), ("permission", "microphone"), ("language", "language"),
                            ("audio", "recording"), ("busy", "busy"), ("unavailable", "settings")]:
        page.evaluate("([id, reason]) => lightningVoiceResult(id, '', reason)", [tap(), reason])
        assert message in status.inner_text()
    discarded = tap()
    page.evaluate("id => lightningVoiceState(id, 'listening')", discarded)
    page.get_by_role("button", name="Cancel recording").tap()
    assert page.evaluate("window.cancelledVoice") == host.origin + "/_voice/cancel?id=" + discarded
    stalled = tap()
    page.evaluate("id => lightningVoiceState(id, 'processing')", stalled)
    page.clock.fast_forward(9100)
    assert "timed out" in status.inner_text()
    last = tap()
    page.evaluate("id => lightningVoiceState(id, 'listening')", last)
    assert mic.get_attribute("href") == "/_voice/finish?id=" + last
    mic.tap()
    page.evaluate("id => lightningVoiceState(id, 'listening')", last)
    assert "Processing" in status.inner_text()
    page.evaluate("id => lightningVoiceResult(id, '١٥٠', '')", last)
    assert page.input_value("#popup-amount") == "150"
    page.clock.fast_forward(33000)
    assert "timed out" not in status.inner_text()


def test_quick_add_share_and_spoken_entry_wait_for_save(phone, c):
    page, host = phone
    page.set_default_timeout(20000)
    page.goto(host.origin + "/home")
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    page.locator("a.phone-add").tap()
    page.wait_for_selector(".add-sheet")
    assert page.locator("[data-keypad]").is_visible()
    assert page.locator('[data-tool="smart"], [data-smart-text]').count() == 0
    for key in ("4", "8", "0", ".", "0", "0", "0"):
        page.locator(f'[data-key="{key}"]').tap()
    assert page.input_value("#popup-amount") == "480.00"
    page.locator("[data-more-tools]").tap()
    page.locator('[data-tool="split"]').tap()
    page.locator('[data-step="1"]').tap()
    page.locator("[data-share-total]").filter(has_text="160.00").wait_for()
    page.locator("[data-use-tool]").tap()
    assert page.input_value("#popup-amount") == "160.00"
    assert page.locator("[data-keypad]").is_visible()
    _enable_dictation_stub(page)
    page.evaluate("window.testPhrase = 'Uber 150 yesterday'")
    page.locator("[data-voice-mic]").tap()
    assert page.input_value("#popup-amount") == "150"
    assert page.input_value("#popup-counterparty") == "Uber"
    # The sample uses more than one category for Uber. Choosing one never posts a payment.
    choices = page.locator("[data-voice-choices] button")
    assert len(set(choices.all_text_contents())) == 2
    choices.first.tap()
    assert page.input_value("#popup-category")
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before
    assert page.locator(".add-sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.locator("[data-more-tools]").tap()
    page.fill("#popup-notes", "Shared ride")
    page.locator(SAVE).tap()
    page.wait_for_selector(".phone-flash")
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 1


def test_phone_review_and_category_return(phone, c):
    page, host = phone
    page.set_default_timeout(20000)
    account = next(x for x in c.accounts.list(active_only=True) if x.account_type.value == "BANK")
    category = c.categories.get_by_code("EXP.WORK.TRANSPORT")
    c.transactions.record_outflow("2026-09-10", account.id, "360", category.id)
    c.transactions.record_inflow("2026-09-15", account.id, "360", category.id)
    for url in ("/home", "/sms", f"/accounts/{account.id}/import", "/todo", "/reimbursements"):
        page.goto(host.origin + url)
        if url == "/todo":
            page.locator(".rv-group > summary").first.tap()
            page.locator(".todo-item button").first.tap()
            page.locator(".todo-hidden").wait_for()
            page.locator(".todo-hidden button").first.tap()
            page.locator(".todo-hidden").wait_for(state="detached")   # no eval: the page's own policy refuses it
            page.locator(".rv-group .todo-item").first.wait_for(state="attached")
        if url == "/reimbursements":
            page.locator("#suggested-pairs .row-act").first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), url
    claim = next(x["id"] for x in c.reimbursements.list_claims())
    page.goto(host.origin + "/todo")
    page.goto(host.origin + f"/reimbursements#claim-{claim}")                  # a link to one claim opens that claim
    page.locator(f"#claim-{claim}[open] .claim-body").wait_for()
    page.set_viewport_size({"width": 320, "height": 640})
    page.locator("#recovery-totals > summary").tap()
    name = page.locator("#recovery-totals .phone-row > span:not(.row-ic)").first
    assert name.bounding_box()["width"] >= 100                                 # the button leaves the name its room
    page.locator(f'.recovery-add[href*="category_id={category.id}&"]').tap()
    page.wait_for_selector("#popup-amount")
    assert page.locator("#popup-amount").input_value() == ""
    assert page.locator("#popup-category").input_value() == str(category.id)


def test_dusk_sheet_keeps_the_selected_category_and_amount_in_view(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    _enable_dictation_stub(page)
    page.locator("a.phone-add").tap()
    page.locator("[data-voice-mic]").wait_for()
    page.locator('.add-tile[data-open="payee"]:visible').tap()
    page.locator("[data-pane='pick'] [data-find]").fill("Uber")
    page.locator("[data-choices] button:visible", has_text="Uber").first.tap()
    page.locator('.add-tile[data-open="category"]').tap()
    chip = page.locator("[data-choices] button:visible").first
    category = chip.inner_text().strip()
    chip.tap()
    assert page.locator("#popup-category option:checked").text_content().strip() == category
    assert page.locator('[data-value="category"]').inner_text() == category
    assert not page.locator("[data-choices]").is_visible()
    page.locator("#popup-amount").tap()
    for digit in "3601":
        page.locator(f'[data-key="{digit}"]').tap()
    page.locator('[data-key="back"]').tap()
    assert page.input_value("#popup-amount") == "360"
    assert page.locator("[data-keypad] button").count() == 12
    assert page.locator("[data-voice-language]").is_hidden()
    assert page.locator('.add-tile[data-open="payee"] img:visible').is_visible()
    for width, height in [(320, 640), (390, 844)]:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_function("w => innerWidth === w", arg=width)
        assert page.locator(".add-sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
        amount = page.locator("#popup-amount").bounding_box()
        mic = page.locator("[data-voice-mic]").bounding_box()
        assert amount["x"] + amount["width"] <= mic["x"]
        assert abs(amount["y"] + amount["height"]/2 - mic["y"] - mic["height"]/2) < 12
        assert page.locator("[data-key='1']").bounding_box()["height"] >= 44


def test_mic_tap_uses_local_navigation_and_preserves_draft(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    page.evaluate("window.lightningVoiceAvailable = true")
    page.locator("a.phone-add").tap()
    page.locator('[data-key="5"]').first.tap()
    mic = page.locator("[data-voice-mic]")
    mic.wait_for()
    # A WebView that misses the interception returns 204. Let the actual tap navigate.
    page.route("**/_voice/**", lambda route: route.fulfill(status=204))
    # Simulate a WebView that drops the touch-generated compatibility click.
    mic.evaluate("""element => element.addEventListener("touchend", e => e.preventDefault(), {passive:false})""")
    with page.expect_request("**/_voice/record?*") as sent:
        mic.tap()
    assert sent.value.url.startswith(host.origin + "/_voice/record?id=")
    assert sent.value.is_navigation_request()
    status = page.locator("[data-voice-status]")
    assert status.is_visible() and "Starting" in status.inner_text()
    status.filter(has_text="timed out").wait_for(timeout=7000)
    assert page.input_value("#popup-amount") == "5"
    assert mic.is_visible()


def _speech(page):
    """Android's side under test control: every command is answered 204, as the app does, and noted."""
    page.set_default_timeout(20000)
    page.evaluate("window.lightningVoiceAvailable = true; window.dispatchEvent(new Event('voiceavailable'))")
    commands = []
    page.route("**/_voice/**", lambda route: (commands.append(route.request.url.split("/_voice/")[1]), route.fulfill(status=204)))

    def press(then, *args):
        mic = page.locator("[data-voice-mic]")
        link = mic.get_attribute("href").split("id=")[1].split("&")[0]
        mic.tap()
        for call in then:
            page.evaluate(call, [link, *args])
        return page.locator("[data-voice-status]").inner_text()
    return press, commands


LISTEN = "([id]) => lightningVoiceState(id, 'listening')"
HEAR = "([id, text]) => lightningVoiceResult(id, text, '')"


@pytest.mark.parametrize("locale, sentence", [("en", "150 pounds, fuel, yesterday"), ("ar", "١٥٠ جنيه، بنزين، امبارح")])
def test_the_sentence_to_say_shows_until_it_works_and_again_after_a_miss(phone, c, locale, sentence):
    page, host = phone
    c.settings.set("locale", locale)
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    press, _ = _speech(page)
    page.locator("[data-voice-mic]").wait_for()
    assert not page.get_by_text(sentence).is_visible()                       # nothing is baked into the sheet
    today = page.input_value("#popup-date")
    assert sentence in press([LISTEN])                                       # the first time, once the mic is on
    page.evaluate("text => { const id = new URL(document.querySelector('[data-voice-mic]').href).searchParams.get('id');"
                  " lightningVoiceResult(id, text, ''); }", sentence)
    assert page.input_value("#popup-amount") == "150" and page.input_value("#popup-date") < today
    chosen = page.locator("#popup-category option:checked")
    assert chosen.inner_text().strip() in ("Transportation", "المواصلات")    # the taught sentence fills a new profile
    assert sentence not in press([LISTEN])                                   # it worked: not shown again
    page.locator("[data-voice-mic]").tap()
    page.evaluate("() => { const id = new URL(document.querySelector('[data-voice-mic]').href).searchParams.get('id');"
                  " lightningVoiceResult(id, '', 'silence'); }")
    assert sentence in page.locator("[data-voice-status]").inner_text()      # a miss: the sentence is back
    assert sentence in press([LISTEN])


def test_a_new_sentence_replaces_the_old_one_and_a_complete_one_does_not_wait(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    press, commands = _speech(page)
    mic = page.locator("[data-voice-mic]")
    mic.wait_for()
    names = page.evaluate("new URL(document.querySelector('[data-voice-mic]').href).searchParams.get('names')").split("|")
    assert {"Talabat", "طلبات", "Carrefour"} <= set(names)                   # what the phone is told to expect
    assert "Which category" in press([LISTEN, "([id]) => lightningVoiceResult(id, '90 gibberish', '')"])
    # The sheet asked one thing; a whole sentence is a new expense, its day and amount too, not only the answer.
    press([LISTEN, "([id]) => lightningVoiceResult(id, '150 lunch 2 days ago', '')"])
    assert page.input_value("#popup-amount") == "150"
    two_days_ago = page.evaluate("""() => { const day = new Date(document.querySelector('[data-voice-today]').dataset.voiceToday + 'T12:00:00Z');
        day.setUTCDate(day.getUTCDate() - 2); return day.toISOString().slice(0, 10); }""")
    assert page.input_value("#popup-date") == two_days_ago and page.locator("#popup-category").input_value()
    page.wait_for_timeout(100)
    commands.clear()
    press([LISTEN, "([id]) => lightningVoiceHeard(id, '80 lunch', true)"])   # the day may still come: keep listening
    page.wait_for_timeout(150)
    assert [command.split("?")[0] for command in commands] == ["record"]
    page.evaluate("() => { const id = new URL(document.querySelector('[data-voice-mic]').href).searchParams.get('id');"
                  " lightningVoiceHeard(id, '80 lunch yesterday', true); }")
    page.wait_for_timeout(150)
    assert [command.split("?")[0] for command in commands] == ["record", "finish"]


def test_a_close_guess_is_offered_and_one_tap_takes_it(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    press, _ = _speech(page)
    page.locator("[data-voice-mic]").wait_for()
    assert "Did you mean" in press([LISTEN, "([id]) => lightningVoiceResult(id, '150 casion yesterday', '')"])
    assert page.input_value("#popup-counterparty") == "" and page.input_value("#popup-amount") == "150"
    page.locator("[data-voice-choices]").get_by_role("button", name="Kazyon", exact=True).tap()
    assert page.input_value("#popup-counterparty") == "Kazyon" and page.input_value("#popup-category")
    assert "Review" in page.locator("[data-voice-status]").inner_text()
    assert page.locator("[data-voice-choices] button").count() == 0


def test_the_mic_shows_that_it_hears(phone):
    """White, at the end of the row; its bars and rings move with the voice and lie flat without one (owner, 2026-12-23)."""
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    _speech(page)
    mic = page.locator("[data-voice-mic]")
    mic.wait_for()
    state = lambda: page.locator("[data-voice-entry]").get_attribute("data-voice-state")
    bar = lambda: page.locator(".voice-wave i").nth(2).evaluate(
        "e => new Promise(done => setTimeout(() => done(e.getBoundingClientRect().height), 260))")
    sheet, disc = page.locator(".add-row").bounding_box(), mic.bounding_box()
    assert abs(sheet["x"] + sheet["width"] - disc["x"] - disc["width"]) < 2 and min(disc["width"], disc["height"]) >= 48
    link = mic.get_attribute("href").split("id=")[1].split("&")[0]
    mic.tap()
    assert state() == "starting"
    page.evaluate("id => lightningVoiceState(id, 'listening')", link)
    assert state() == "listening"
    page.evaluate("id => lightningVoiceHeard(id, '150', false)", link)       # no loudness from this phone: a beat a word
    level = "document.querySelector('.voice-wave').style.getPropertyValue('--voice')"
    assert page.evaluate(level) == ".8"
    page.wait_for_timeout(300)
    assert page.evaluate(level) == "0"
    page.evaluate("id => lightningVoiceLevel(id, -2)", link)
    quiet = bar()
    page.evaluate("id => lightningVoiceLevel(id, 9)", link)
    assert bar() > quiet * 2.5
    page.evaluate("id => lightningVoiceHeard(id, '150 Talabat', false)", link)
    status = page.locator("[data-voice-status]")
    assert status.inner_text() == "150 Talabat" and page.input_value("#popup-amount") == ""
    assert page.locator("[data-voice-wave], .voice-wave").evaluate("e => getComputedStyle(e).pointerEvents") == "none"
    mic.tap()                                                                 # Stop: the wave rests while Android finishes
    assert state() == "processing" and mic.get_attribute("href").startswith("/_voice/finish")
    page.evaluate("id => lightningVoiceResult(id, '150 Talabat', '')", link)
    assert state() == "" and page.input_value("#popup-counterparty") == "Talabat"
    assert "is-heard" not in status.get_attribute("class")


def test_a_missing_language_offers_its_download_and_the_other_one(phone):
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    press, commands = _speech(page)
    page.locator("[data-voice-mic]").wait_for()
    page.locator("[data-more-tools]").tap()
    page.locator("[data-voice-language]").select_option("ar-EG")
    said = press(["([id]) => lightningVoiceResult(id, '', 'download')"])
    assert "Arabic speech isn’t on this phone yet" in said
    page.get_by_role("button", name="Download Arabic").tap()
    page.wait_for_timeout(100)
    assert commands[-1].startswith("download?id=") and commands[-1].endswith("&lang=ar-EG")
    fetched = commands[-1].split("id=")[1].split("&")[0]
    page.evaluate("id => lightningVoiceState(id, 'download-ready')", fetched)
    assert "Arabic is ready" in page.locator("[data-voice-status]").inner_text()
    press(["([id]) => lightningVoiceResult(id, '', 'language')"])
    page.get_by_role("button", name="Speak English").tap()
    assert page.locator("[data-voice-language]").input_value() == "en-US"


def test_a_mic_tap_does_not_look_like_leaving_the_page(phone):
    """Its link asks Android something and stays here: no "Opening…" waiting behind the sheet, and the lock keeps watch."""
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    press, commands = _speech(page)
    page.locator("[data-voice-mic]").wait_for()
    press([LISTEN])
    page.wait_for_timeout(600)
    assert commands and commands[0].startswith("record?")
    assert not page.evaluate("[...document.querySelectorAll('.busy-text')].some(e => e.getClientRects().length)")
    page.unroute("**/_voice/**")
    page.route("**/profiles/health", lambda route: route.fulfill(json={"locked": True}))
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    # The answer stays "locked", so the page it goes to checks again and moves again: arriving is the evidence, not its load.
    page.wait_for_url("**/profiles", wait_until="commit")


def test_income_names_what_it_pays_back_in_its_sheet(phone, c):
    """NF-12AT: the row appears only for Income in an expense category; ticks change the button's words from the server."""
    page, host = phone
    page.set_default_timeout(20000)
    trip = c.categories.get_by_code("EXP.PERSONAL.TRANSPORT")
    page.goto(host.origin + "/accounts/add-transaction?kind=in&return_to=%2Fhome")
    row = page.locator("[data-pays-back]")
    assert row.is_hidden()
    page.fill("#popup-amount", "30000")
    page.evaluate("""id => { const s = document.querySelector('[name=category_id]'); s.value = id;
      s.dispatchEvent(new Event('change', { bubbles: true })); }""", str(trip.id))
    row.wait_for(state="visible")
    row.locator(":scope > summary").tap()
    ticks = page.locator(".pays-back-list label")
    done = page.locator("[data-pays-done]")
    box = done.bounding_box()
    assert box["y"] + box["height"] <= 640                                            # in sight under a long list
    ticks.nth(0).tap()
    page.locator("[data-pays-done]", has_text="Link ").wait_for()
    assert "left to pick" in page.locator("[data-pays-balance]").text_content()       # NF-12BE: what is left, from the server
    ticks.nth(1).tap()
    page.locator("[data-pays-done]", has_text="2 expenses").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    done.tap()
    assert row.locator("[data-pays-line]").text_content() == "2 expenses"
    page.locator('label:has([name="kind"][value="out"])').first.tap()                 # an expense pays nothing back
    row.wait_for(state="hidden")
    assert not page.locator('[name="pays_back"]').count()


def test_invest_starts_from_what_you_own_and_filters_as_you_type(phone, c):
    """C09.8 (owner, 2026-12-24): pick the holding, pick what happened, then the same amount, tiles and keys."""
    page, host = phone
    page.goto(host.origin + "/home")
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    page.locator(".add-tabs a").tap()
    own = page.locator('[data-pane="own"]')
    own.wait_for()
    rows = page.locator("[data-own-list] button:visible")
    everything = rows.count()
    own.locator("[data-find]").fill("comi")
    rows.filter(has_text="COMI").wait_for()
    assert rows.count() < everything
    rows.filter(has_text="COMI").first.tap()
    page.locator("[data-actions] button:visible", has_text="Sell").tap()
    page.locator('[data-sell="all"]').tap()                                   # every unit held, without typing it
    held = page.input_value('[name="amount"]').replace(",", "")
    assert float(held) > 0
    page.wait_for_function("() => Number(document.querySelector('[name=\"total\"]').value.replace(/,/g, '')) > 0")   # the money, from the latest price
    page.fill('[name="amount"]', str(float(held) + 1))
    page.locator("[data-held].is-over").wait_for()
    page.locator(SAVE).tap()
    page.locator("[data-add-hint]:visible").wait_for()                        # more than is held is not sent
    page.fill('[name="amount"]', "10")
    page.wait_for_function("(n) => document.querySelector('[data-value=\"left\"]').textContent.includes(n)", arg=f"{float(held) - 10:g}")
    assert page.locator(".add-sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.locator(SAVE).tap()
    page.wait_for_selector(".phone-flash")
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 1
    assert page.locator("#app-popup").is_hidden()                             # closed, back where it was opened


def test_half_tapped_before_the_answer_is_half_of_the_person_just_chosen(phone, c):
    """The units held come from the server: a quick tap waits for them, never takes the last person's."""
    page, host = phone
    comi = next(a for a in c.assets.investments() if a.short_name == "COMI")
    holding = next(h for h in c.investments.portfolio(fmt_date(today())).open if h.asset_id == comi.id)
    nadia = c.counterparties.create("Nadia")
    c.investments.add_holding(holding.account_id, comi.id, "888", "8880", fmt_date(today()), "", getattr(nadia, "id", nadia))
    page.add_init_script("""const real = window.fetch; window.fetch = (url, ...rest) => String(url).includes("/add/invest/preview")
        ? new Promise((done) => setTimeout(done, 700)).then(() => real(url, ...rest)) : real(url, ...rest);""")
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    page.locator(".add-tabs a").tap()
    page.locator('[data-pane="own"] [data-find]').fill("comi")
    page.locator("[data-own-list] button:visible", has_text="COMI").first.tap()
    page.locator("[data-actions] button:visible", has_text="Sell").tap()
    page.locator('[data-sell="half"]').wait_for()
    page.locator("[data-people] button", has_text="Nadia").tap()
    page.locator('[data-sell="half"]').tap()
    page.wait_for_function("() => document.querySelector('[data-value=\"left\"]').textContent.includes('444')")
    assert page.input_value('[name="amount"]') == "444"


def test_arabic_amounts_are_drawn_in_the_keys_digits_and_kept_as_numbers(phone, c):
    """Owner, 2026-12-27: the keys said ٤٢٠ and the amount 420. Only the face changes; what is saved does not."""
    page, host = phone
    c.settings.set("locale", "ar")
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    for key in "420":
        page.locator(f'.add-pad [data-key="{key}"]').tap()
    assert page.input_value("#popup-amount") == "420"
    face = page.evaluate("() => getComputedStyle(document.querySelector('#popup-amount')).fontFamily")
    assert face.startswith('"Lightning Arabic Fields"')
    assert page.evaluate("async () => { await document.fonts.ready; return [...document.fonts].some(f => f.family.includes('Lightning Arabic Fields') && f.status === 'loaded'); }")


def test_one_split_holds_both_ways_to_share_a_bill(phone, c):
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.fill("#popup-amount", "300")
    page.locator("[data-more-tools]").tap()
    assert not page.locator("[data-pane='more'] [data-people-split]").count()
    page.locator('[data-tool="split"]').tap()
    assert page.locator("[data-use-tool]").is_visible() and not page.locator(SAVE).is_visible()
    page.locator("[data-people-split] > summary").tap()
    assert page.locator('[name="share_person"]').first.is_visible() and page.locator(SAVE).is_visible()
    assert not page.locator("[data-use-tool]").is_visible()


def test_a_sheets_x_takes_no_room_from_the_rows_under_it(phone, c):
    page, host = phone
    page.goto(host.origin + "/sms#sms-saving-sheet")
    page.locator("#sms-saving-sheet .phone-sheet-panel").wait_for(state="visible")
    widths = page.evaluate("""() => { const p = document.querySelector('#sms-saving-sheet .phone-sheet-panel'), s = getComputedStyle(p);
        return [p.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight), p.querySelector('.phone-form').offsetWidth]; }""")
    assert widths[0] == widths[1]

"""IV-11AJ2 (approved mockup 2026-12-18): a category opened from Spending stays in Spending. On the phone it says
‹ Spending and keeps Spending chosen; its payment opens and ‹ comes back to it; ‹ again returns to Spending on the month it
was opened from, where it was scrolled to."""
from urllib.parse import urlsplit

import pytest

from lightning.core.dates import add_months, month_of, parse_date, today
from lightning.runtime.http import Host
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture
def phone(c):
    """The phone app as the runtime builds it: its own screens first (mount_phone), in a phone-sized browser."""
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    app = create_app(c)
    mount_phone(app)

    async def view(scope, receive, send):
        if scope['type'] == 'http':
            scope.setdefault('state', {})['phone'] = True
        await app(scope, receive, send)
    host = Host(lambda _: view).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=require_chromium(), args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 390, 'height': 560})
        page.goto(host.launch_url)
        yield page, host.origin
        browser.close()
    host.stop()


def _month_of_spending(c):
    bank = c.account_flows.open_account('CIB', 'BANK', '2025-01-01', '90000')
    last = add_months(parse_date(today()).replace(day=1), -1)
    for i, code in enumerate(('EXP.PERSONAL.FOOD', 'EXP.PERSONAL.UTILITIES', 'EXP.WORK.SOFTWARE', 'EXP.PERSONAL.FOOD')):
        cat = c.categories.get_by_code(code)
        c.transactions.record_outflow(str(last.replace(day=2 + i)), bank.id, str(900 - i * 100), cat.id,
                                      counterparty=('Carrefour', 'Electricity', 'Github', 'Koshary')[i])
    return month_of(last)


# The address moves at the tap; this is when the page itself is on screen.
DRAWN = "() => lightningNav.shown() === location.pathname + location.search"


def test_phone_category_from_spending_comes_back_to_the_month_and_place(c, phone):
    month = _month_of_spending(c)  # last month: not the month Spending opens on, so keeping it is seen
    page, origin = phone
    page.goto(f'{origin}/birdview/expenses?period=month&month={month}')
    row = page.locator('main a[href*="/sheet"]').first
    row.scroll_into_view_if_needed()
    page.mouse.wheel(0, 120)
    page.wait_for_timeout(200)
    place = page.evaluate('scrollY')
    assert place > 0
    row.click()
    page.wait_for_url(lambda u: urlsplit(u).path.endswith('/sheet'))
    sheet = page.locator('#app-popup-content')
    assert sheet.is_visible()  # the category opens over Spending, which stays chosen under it
    assert page.locator('.phone-tab.is-chosen').inner_text().strip() == 'Spending'
    sheet.locator('a.phone-txn').first.click()
    page.wait_for_url(lambda u: urlsplit(u).path.startswith('/transactions/'))
    page.wait_for_function(DRAWN)
    assert page.locator('.phone-back:visible').first.inner_text().strip() == 'Category'
    assert page.locator('.phone-tab.is-chosen').inner_text().strip() == 'Spending'
    page.locator('.phone-back:visible').first.click()
    page.wait_for_url(lambda u: urlsplit(u).path.startswith('/budget/category/'))
    page.wait_for_function(DRAWN)
    assert page.locator('.phone-back:visible').first.inner_text().strip() == 'Spending'
    assert page.locator('.phone-tab.is-chosen').inner_text().strip() == 'Spending'
    page.locator('.phone-back:visible').first.click()
    page.wait_for_url(lambda u: urlsplit(u).path == '/birdview/expenses')
    page.wait_for_function(DRAWN)
    assert f'month={month}' in page.url
    page.wait_for_timeout(400)
    assert abs(page.evaluate('scrollY') - place) <= 2, (page.evaluate('scrollY'), place)


def test_pc_category_from_spending_closes_back_onto_the_same_month_and_place(c):
    """On the PC the category opens as a sheet over Spending; closing it leaves Spending where it was."""
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    month = _month_of_spending(c)
    app = create_app(c)
    host = Host(lambda _: app).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=require_chromium(), args=['--no-sandbox'])
            page = browser.new_page(viewport={'width': 1280, 'height': 700})
            page.goto(host.launch_url)
            page.goto(f'{host.origin}/birdview/expenses?period=month&month={month}')
            link = page.locator('main a[href*="/budget/category/"]').first
            link.scroll_into_view_if_needed()
            place = page.evaluate('scrollY')
            link.click()  # the Biggest card's link too: a sheet, never a bare page (IV-11AJ2)
            page.locator('#app-popup-content').wait_for(state='visible')
            page.keyboard.press('Escape')
            page.wait_for_url(lambda u: urlsplit(u).path == '/birdview/expenses')
            page.wait_for_timeout(300)
            assert f'month={month}' in page.url and abs(page.evaluate('scrollY') - place) <= 2
            browser.close()
    finally:
        host.stop()

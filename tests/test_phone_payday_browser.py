"""The phone payday review previews bills and funding without assigning cash."""

import re
import pytest

pytest.importorskip('playwright')
from playwright.sync_api import sync_playwright
from lightning.runtime.http import Host
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


def test_phone_payday_preview_and_enable(c, setup, monkeypatch):
    executable = require_chromium()
    monkeypatch.setenv('LIGHTNING_TODAY', '2026-12-01')
    accounts, cats = setup
    food = cats['EXP.PERSONAL.FOOD'].id
    c.budgets.set_budget(food, '2026-12', '500', schedule=c.schedules.view())
    c.planning.create(kind='BILL', name='Preview rent', amount='100', frequency='ONCE',
                      start_date='2026-12-05', account_id=accounts['cib'].id, category_id=food)
    c.planning.create(kind='INCOME', name='Next salary', amount='2000', frequency='ONCE',
                      start_date='2026-12-20', account_id=accounts['cib'].id,
                      category_id=cats['EXP.WORK.SALARY'].id)
    app = create_app(c)
    async def phone_app(scope, receive, send):
        scope.setdefault('state', {})['phone'] = True
        await app(scope, receive, send)
    host = Host(lambda _: phone_app).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable)
            for language in ('en', 'ar'):
                c.settings.set('locale', language)
                c.settings.set('cash_funding_enabled', '0')
                context = browser.new_context(viewport={'width': 320, 'height': 800}, is_mobile=True, has_touch=True)
                context.add_cookies([{'name': 'lightning_ui_locale', 'value': language, 'url': host.origin}])
                page = context.new_page()
                before = c.db.scalar('SELECT count(*) FROM cash_funding')
                for width in (320, 360):
                    page.set_viewport_size({'width': width, 'height': 800})
                    page.goto(host.origin + '/payday')
                    assert page.locator('html').get_attribute('lang') == ('ar-EG' if language == 'ar' else 'en')
                    assert page.get_by_text('Preview rent', exact=False).count() == 1
                    # NF-12AW: one list whose rows open their amounts; entry amounts at currency precision, never disabled.
                    page.locator('#payday-budget > summary').click()
                    values = page.eval_on_selector_all('input[type=text][form="payday-confirm"]', 'els => els.map(e => e.value)')
                    assert values and all(__import__('re').fullmatch(r'-?[\d,]+(\.\d{1,2})?', v) for v in values), values
                    assert page.locator('#payday-budget input[name^="category_"]').first.is_enabled()
                    assert page.locator('form[action="/payday/apply"] button[type=submit]').count() == 1
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                # An amount typed in the sheet shows in the list once the sheet closes, and nothing is saved by that.
                box = page.locator('#payday-budget input[name^="category_"]').first
                box.fill('1')
                page.locator('#payday-budget [data-payday-use]').click()
                page.wait_for_load_state('networkidle')
                assert page.locator('#payday-budget input[name^="category_"]').first.input_value() == '1'
                assert c.db.scalar('SELECT count(*) FROM cash_funding') == before and not c.funding.enabled
                context.close()
            browser.close()
    finally:
        host.stop()


def test_phone_linked_reserve_and_payment_fit(c, setup, monkeypatch):
    from test_reserve_bills import prepared
    executable = require_chromium()
    monkeypatch.setenv('LIGHTNING_TODAY', '2026-12-01')
    _, _, bill, reserve = prepared(c, setup)
    app = create_app(c)
    async def phone_app(scope, receive, send):
        scope.setdefault('state', {})['phone'] = True
        await app(scope, receive, send)
    host = Host(lambda _: phone_app).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable)
            for language in ('en', 'ar'):
                c.settings.set('locale', language)
                context = browser.new_context(viewport={'width': 320, 'height': 800}, is_mobile=True, has_touch=True)
                context.add_cookies([{'name': 'lightning_ui_locale', 'value': language, 'url': host.origin}])
                page = context.new_page()
                for width in (320, 360):
                    page.set_viewport_size({'width': width, 'height': 800})
                    page.goto(host.origin + '/plan/reserves')
                    goal = page.locator(f'#reserve-{reserve}')
                    goal.locator('> summary').click()
                    edit = goal.locator('.goal-acts > details').filter(has=page.locator('form[action$="/edit"]'))
                    edit.locator('> summary').click()
                    assert edit.locator('.goal-more').get_attribute('open') is not None   # a linked bill is in view
                    assert edit.locator('select[name=planned_item_id]').input_value() == str(bill)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    for path in ('/plan/recurring', f'/plan/items/{bill}/pay?due=2026-12-20'):
                        page.goto(host.origin + path)
                        text = page.locator('body').inner_text()
                        assert ('محجوز للفاتورة دي' if language == 'ar' else 'Saved for this bill') in text
                        assert ('٨٠٠' if language == 'ar' else '800') in text and 'Cover fund' in text
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                context.close()
            browser.close()
    finally:
        host.stop()


def test_a_goal_takes_money_and_its_sheet_closes(c, setup, monkeypatch):
    """NF-12AW: tap a goal, Add money, type, save: the sheet closes and the row shows the new amount; Delete asks once more."""
    executable = require_chromium()
    monkeypatch.setenv('LIGHTNING_TODAY', '2026-12-01')
    goal = c.reserves.create('New laptop', '30000', due_date='2027-03-31')['id']
    app = create_app(c)
    async def phone_app(scope, receive, send):
        scope.setdefault('state', {})['phone'] = True
        await app(scope, receive, send)
    host = Host(lambda _: phone_app).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable)
            page = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True).new_page()
            page.goto(host.origin + '/plan/reserves')
            row = page.locator(f'#reserve-{goal}')
            row.locator('> summary').tap()
            row.locator('.goal-acts summary', has_text='Add money').tap()
            row.locator('input[name=add]').fill('500')
            row.locator('form button', has_text='Add money').tap()
            page.locator(f'#reserve-{goal}:not([open]) > summary', has_text=re.compile(r'\b500\s*of 30,000')).wait_for()
            assert c.reserves.get(goal)['allocated'] == 500
            page.locator('main .flash').first.wait_for()
            page.reload()
            row.locator('> summary').tap()
            row.locator('.goal-acts summary', has_text='Delete').tap()
            assert c.reserves.list_active()
            row.locator('form[action$="/delete"] button').tap()
            page.locator(f'#reserve-{goal}').wait_for(state='detached')
            assert c.reserves.list_active() == []
            browser.close()
    finally:
        host.stop()

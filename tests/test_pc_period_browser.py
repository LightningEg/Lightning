"""The PC period control keeps month navigation inside one track and submits the chosen period."""
from types import SimpleNamespace

import pytest

from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


def test_pc_period_track_submits_months_and_custom_ranges(c, monkeypatch):
    pytest.importorskip('playwright')
    from playwright.sync_api import expect, sync_playwright
    chromium = require_chromium()
    monkeypatch.setenv('LIGHTNING_TODAY', '2026-10-15')
    monkeypatch.setenv('LIGHTNING_PRICES_OFFLINE', '1')
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token='test-pc-period-session', csrf='test-pc-period-csrf')
    app = create_app(c)

    @app.get('/profiles/health')
    async def health():
        return {'locked': False, 'session': session.token}

    host = Host(lambda cfg: Guard(SessionGate(app, session), cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=['--no-sandbox']) as browser:
                # Reduced motion: the app then skips its page-to-page animation, so resizing right after a click
                # cannot abort a running transition ("Viewport size changed" on slow CI).
                page = browser.new_page(viewport={'width': 1366, 'height': 768}, reduced_motion='reduce')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(host.launch_url)
                page.goto(host.origin + '/?period=month&month=2026-10')
                control = page.locator('.site-period-control')
                assert control.locator('.period-buttons .month-stepper').count() == 1
                assert control.locator(':scope > .month-stepper').count() == 0
                control.locator('[data-month-shift="-1"]').click()
                assert 'month=2026-09' in page.url and 'period=month' in page.url
                face = control.locator('[data-month-face]')  # r38: the month reads as a month and opens the picker
                assert face.inner_text() == 'Sep 2026' and control.locator('[data-month-select]').get_attribute('type') == 'hidden'
                face.press('Enter')
                assert page.locator('.month-popup').is_visible()
                page.locator('.month-popup [data-value="2026-08"]').click()
                assert 'month=2026-08' in page.url and 'period=month' in page.url
                face.click()  # r60 (owner, 2026-12-05): All time, This year and Custom open from the month's picker
                assert page.locator('.month-popup-periods button').all_inner_texts() == ['All time', 'This year', 'Custom']
                page.locator('.month-popup-periods [data-period=custom]').click()
                assert 'period=custom' in page.url
                control.locator('[name=date_from]').click()
                page.locator('.month-popup [data-value="2026-07"]').click()
                control.locator('[name=date_to]').click()
                page.locator('.month-popup [data-value="2026-09"]').click()
                control.locator('button.btn[value=custom]').click()
                assert 'period=custom' in page.url and 'date_from=2026-07' in page.url and 'date_to=2026-09' in page.url
                control.locator('[data-month-face]').click()  # back to a month from the same picker
                assert control.locator('[data-month-face]').inner_text().strip() == 'Custom'
                page.locator('.month-popup [data-value="2026-10"]').click()
                assert 'period=month' in page.url and 'month=2026-10' in page.url
                expect(control.locator('[data-month-shift="1"]')).to_be_disabled()  # app.js turns it off after the page shows
                c.settings.set('locale', 'ar')
                page.set_viewport_size({'width': 1440, 'height': 900})
                page.goto(host.origin + '/?period=month&month=2026-10')
                assert page.locator('html').get_attribute('dir') == 'rtl'
                assert page.locator('.period-buttons .month-stepper').count() == 1
                assert control.locator('[data-month-face]').inner_text() == 'أكتوبر ٢٠٢٦'
                control.locator('[data-month-shift="-1"]').click()
                assert 'period=month' in page.url and 'month=2026-09' in page.url
                c.settings.set('locale', 'en')
                page.goto(host.origin + '/birdview/expenses?period=custom&date_from=2026-07&date_to=2026-09')
                page.locator('[data-ask-open]').click()                # a month picked inside a window, which sits above the page
                asked = page.locator('dialog[data-ask-ai]')
                asked.locator('[name=date_from]').click()
                page.keyboard.press('Escape')                          # closes the picker, not the window under it
                assert page.locator('.month-popup').count() == 0 and asked.is_visible()
                asked.locator('[name=date_from]').click()
                page.locator('.month-popup [data-value="2026-08"]').click()
                assert asked.locator('[name=date_from]').input_value() == '2026-08' and asked.is_visible()
                assert not errors
    finally:
        host.stop()

"""r24, IV-11AJ2: on the phone Compare periods fits at 320 and 360. The four date fields gave way to the month control
(approved mockup 2026-12-18); Month · Quarter · Year and By category · By payee are two rows of choices, each on one line."""
from test_bulk_action_safety import ui  # noqa: F401  (the shared browser fixture)


def test_compare_choices_fit_at_320_and_360(c, ui):
    page, origin = ui(phone=True)
    for width in (320, 360):
        page.set_viewport_size({'width': width, 'height': 800})
        page.goto(f'{origin}/spending/compare')
        assert page.locator('input[type=date]').count() == 0 and page.locator('.phone-period').count() == 1
        for nav, n in (('.phone-segment:not(.phone-segment-by)', 3), ('.phone-segment-by', 2)):
            links = page.locator(f'{nav} a')
            assert links.count() == n
            tops = {round(links.nth(i).bounding_box()['y']) for i in range(n)}
            assert len(tops) == 1, (width, nav)  # one line
            for i in range(n):
                assert links.nth(i).evaluate('(e) => e.scrollWidth <= e.clientWidth + 1'), (width, nav, i)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.click('.phone-segment-by a:has-text("By payee")')
        page.wait_for_url('**by=payee**')   # the address changes at the tap; the page follows
        page.wait_for_function("() => !document.querySelector('main[aria-busy]')")
        assert page.locator('.phone-segment-by a[aria-current]').inner_text().strip() == 'By payee'

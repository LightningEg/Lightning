"""Check every main page in the phone frame at 360 and 320 px wide (guideline C12): nothing may scroll
sideways or be clipped past the viewport. Starts the phone app on a dummy profile with the sample household. Needs Playwright and Chromium.

    python tools/phone_check.py [--arabic] [--theme id] [--shots folder] [--only /a,/b]   # prints pages with sideways overflow or clipped elements

--theme wears a paid theme (maintainer review, LIGHTNING_THEME_REVIEW) so the same pages are measured in it (3AY12).
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PAGES = ("/home", "/todo", "/catch-up", "/activity", "/activity?tab=review", "/budget/flexible", "/money", "/money/accounts", "/money/bills", "/money/report", "/settings/licences", "/pc?for=/checks", "/add/bills", "/plan/purchases/new", "/exports/all", "/setup/salary", "/", "/birdview/expenses", "/financial-health", "/budget", "/plan", "/plan/recurring", "/plan/loans",
         "/plan/reserves", "/accounts/currencies", "/investments", "/investments?holdings=all", "/investments/planner", "/investments/prices", "/accounts", "/transactions",
         "/money-from-others", "/zakat", "/settings", "/categories", "/counterparties", "/checks", "/profiles",
         "/profiles/devices", "/accounts/1", "/accounts/1/transaction/new", "/accounts/add-transaction", "/sms", "/search", "/search?q=food",
         # 3AY15-17: the phone's own pages for what the PC templates drew
         "/plan/items/4/sheet", "/plan/items/4/edit", "/plan/scenarios", "/plan/purchases/new", "/budget/fill", "/budget/category/5/sheet",
         "/investments/holding/11?account=4", "/investments/targets", "/investments/assets", "/investments/reevaluations", "/investments/new?kind=buy",
         "/rules", "/rules/new", "/exports/import", "/exports/starter", "/needs-you", "/import", "/reports", "/spending/compare", "/spending/calendar",
         "/accounts/6", "/accounts/new", "/accounts/1/convert", "/counterparties/1", "/transactions/10", "/transactions/deleted",
         "/settings?section=budget", "/settings?section=zakat", "/settings?section=currencies", "/settings?section=financial-health")
SMS = ("تم خصم 147.87 EGP من بطاقة الخصم المباشر رقم 2093 عند Uber                  Dow يوم 06/10/26 الساعه 11:13 "
       "المتاح 3512.40EGP للمزيد إتصل ب ١٩٦٢٣")
WIDEST = """() => { const w = innerWidth; let worst = null, right = w;
  for (const el of document.querySelectorAll('body *')) { const r = el.getBoundingClientRect();
    if (r.width && r.right > right + 0.5) { right = r.right; worst = el; } }
  if (!worst) return null;
  return {right: Math.round(right), tag: worst.tagName.toLowerCase(), cls: worst.className && worst.className.baseVal === undefined ? worst.className : '', text: (worst.innerText || '').slice(0, 40)}; }"""

# Unlike scrollWidth, this catches content cut by overflow:hidden on the frame.
# Ignore concealed details, off-canvas controls and horizontally scrollable regions.
CLIPPED = """() => {
  const found = [];
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) ||
        (r.left >= -0.5 && r.right <= innerWidth + 0.5)) continue;
    if (!el.matches('input:not([type=hidden]), select, textarea, button, a') &&
        !Array.from(el.childNodes).some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim())) continue;
    let clipped = false, ignore = false;
    for (let parent = el.parentElement; parent; parent = parent.parentElement) {
      const ps = getComputedStyle(parent), pr = parent.getBoundingClientRect();
      if (parent.tagName === 'DETAILS' && !parent.open && !el.closest('summary')) { ignore = true; break; }
      if ((ps.overflowX === 'auto' || ps.overflowX === 'scroll') && parent.scrollWidth > parent.clientWidth) {
        ignore = true; break;
      }
      if (ps.overflowX === 'hidden' || ps.overflowX === 'clip') {
        if (r.right <= pr.left || r.left >= pr.right) { ignore = true; break; }
        if (r.left < pr.left - 0.5 || r.right > pr.right + 0.5) clipped = true;
      }
    }
    if (!clipped || ignore) continue;
    found.push({left: Math.round(r.left), right: Math.round(r.right), tag: el.tagName.toLowerCase(),
      text: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().slice(0, 40)});
  }
  return found.slice(0, 10);
}"""


# IV-11AM4: a white card keeps its words and controls off its edge. `.phone-section` once had a card's look with no
# padding of its own, so a card without a header ("New SMS payments") drew its button against the border.
CRAMPED = """() => {
  const found = new Set(), near = 10;
  for (const card of document.querySelectorAll('.phone-section, .phone-card')) {
    const c = card.getBoundingClientRect();
    if (!c.width || !c.height || /^rgba\\(.*, 0\\)$|^transparent$/.test(getComputedStyle(card).backgroundColor)) continue;
    const skip = e => e.closest('[hidden], script, style, option, datalist, template, svg, .sr-only, .info-tip, dialog')
      || !e.checkVisibility({visibilityProperty: true, opacityProperty: true}) || e.closest('.phone-section, .phone-card') !== card;
    const see = (r, what) => { if (!r.width || !r.height) return;
      const gaps = {top: r.top - c.top, bottom: c.bottom - r.bottom, left: r.left - c.left, right: c.right - r.right};
      for (const side in gaps) if (gaps[side] < near && gaps[side] > -4)
        found.add(`"${what.trim().replace(/\\s+/g, ' ').slice(0, 30)}" is ${Math.round(gaps[side])}px from the ${side} of its card`); };
    const words = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    for (let n; (n = words.nextNode());) { if (!n.textContent.trim() || skip(n.parentElement)) continue;
      const range = document.createRange(); range.selectNodeContents(n); see(range.getBoundingClientRect(), n.textContent); }
    for (const e of card.querySelectorAll('button, .btn, input:not([type=hidden]), select, textarea'))
      if (!skip(e) && !e.matches('.phone-row')) see(e.getBoundingClientRect(), e.textContent || e.name || e.tagName);
  }
  return [...found].slice(0, 10);
}"""

# 3BG1: no arrow is drawn as a text glyph (it points backwards in Arabic); the SVG chevron is flipped by the stylesheet.
GLYPH = """() => [...document.querySelectorAll('body *')].filter(el => el.checkVisibility() && !['SCRIPT', 'STYLE'].includes(el.tagName) &&
  [...el.childNodes].some(n => n.nodeType === Node.TEXT_NODE && /^\\s*[›‹]\\s*$/.test(n.textContent)))
  .map(el => (el.closest('a, button, summary') || el).outerHTML.slice(0, 80))"""
# 3BG2 (C05.1): a link or button you tap is 44 px tall on these pages (a checkbox may sit inside a 44 px label).
TALL_PAGES = ("/settings",)
SHORT = """() => [...document.querySelectorAll('main a, main button, main summary')].filter(el => {
  const r = el.getBoundingClientRect(); if (!r.width || !r.height || !el.checkVisibility()) return false;
  if (el.closest('.phone-tabbar, nav, [hidden]')) return false;
  if (el.closest('label') && el.closest('label').getBoundingClientRect().height >= 43.5) return false;
  return r.height < 43.5; }).map(el => (el.innerText || el.getAttribute('aria-label') || el.outerHTML).trim().slice(0, 40))"""


def run(shots: Path | None = None, *, arabic: bool = False, theme: str = "", only: tuple[str, ...] = ()) -> list[str]:
    from playwright.sync_api import sync_playwright
    from lightning.runtime.app import profile_app
    from lightning.runtime.devices import Devices
    from lightning.runtime.http import Host

    problems: list[str] = []
    if theme:
        import os
        os.environ["LIGHTNING_THEME_REVIEW"] = "1"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        host = Host(lambda c: profile_app(c, root / "docs", devices=Devices(root / "app", port=0), phone=True)).start()
        try:
            with sync_playwright() as p:
                chromium = Path("/opt/pw-browsers/chromium")
                browser = p.chromium.launch(executable_path=str(chromium) if chromium.exists()
                                           else shutil.which("chromium"))
                page = browser.new_page(viewport={"width": 360, "height": 800}, device_scale_factor=2, is_mobile=True,
                                        has_touch=True)
                page.goto(host.launch_url)
                page.goto(host.origin + "/profiles/new")
                page.fill("input[name=name]", "Mohab")
                for field in ("password", "confirm"):
                    page.fill(f"input[name={field}]", "a dummy phone password")
                page.fill("input[name=answer]", "Dummy")
                if page.locator("select[name=question]").count():
                    page.select_option("select[name=question]", index=1)
                elif page.locator("input[name=question]").count():
                    page.fill("input[name=question]", "Dummy question?")
                page.click("form[action='/profiles/new'] button[type=submit]")
                key = re.search(r"\d{4}-\d{4}-\d{4}", page.content()).group(0)
                if page.locator("form[action='/profiles/confirm'] input[name=recovery][type=text]").count():
                    page.fill("input[name=recovery]", key)
                page.click("form[action='/profiles/confirm'] button[type=submit]")
                page.goto(host.origin + "/")
                page.evaluate("""async () => { const t = document.querySelector('meta[name=lightning-session]').content;
                    await fetch('/demo', {method: 'POST', body: new URLSearchParams({__session: t})}); }""")
                review = page.evaluate("""async (sms) => { const t = document.querySelector('meta[name=lightning-session]').content;
                    await fetch('/sms/paste', {method: 'POST', body: new URLSearchParams({__session: t, messages: sms})});
                    const r = await fetch('/sms/assign', {method: 'POST', body: new URLSearchParams({__session: t, ending: '2093', account_id: '1'})});
                    return new URL(r.url).pathname; }""", SMS)
                circle = page.evaluate("""async () => { const t = document.querySelector('meta[name=lightning-session]').content;
                    await fetch('/zakat/enabled', {method: 'POST', body: new URLSearchParams({__session: t, on: '1'})});
                    const r = await fetch('/accounts/new', {method: 'POST', body: new URLSearchParams({__session: t,
                        name: "Office gam'eya", account_type: 'GAMEYA', currency: 'EGP'})});
                    const found = new URL(r.url).pathname.match(/gameya\\/(\\d+)/);
                    if (!found) return '';
                    await fetch('/gameya/' + found[1] + '/terms', {method: 'POST', body: new URLSearchParams({__session: t,
                        organiser: 'Um Ali', members: '10', installment: '2000', first_date: '2026-08-05', my_turn: '3',
                        funding_account_id: '1', payout_account_id: '1', payout: '', interest: 'none', annual_rate: '0'})});
                    return '/gameya/' + found[1]; }""")
                if arabic:
                    page.evaluate("""async () => { const t = document.querySelector('meta[name=lightning-session]').content;
                        await fetch('/settings/locale', {method: 'POST', body: new URLSearchParams({__session: t, locale: 'ar'})}); }""")
                if theme:
                    page.evaluate("""async (id) => { const t = document.querySelector('meta[name=lightning-session]').content;
                        await fetch('/settings/theme', {method: 'POST', body: new URLSearchParams({__session: t, theme: id})}); }""", theme)
                if theme:
                    page.goto(host.origin + "/money")
                    worn = page.evaluate("() => document.documentElement.dataset.theme")
                    if worn != theme:
                        problems.append(f"theme {theme} was not worn: the page wears {worn!r}")
                pages = (*PAGES, review, *([circle] if circle else []))  # the bank import's review, as an SMS reaches it; a gam'eya circle
                if only:
                    pages = only
                for width in (360, 320):
                    page.set_viewport_size({"width": width, "height": 800})
                    if width == 320:  # J1 (3AY7): with the number keyboard up (about 340 px left) Save is still on screen
                        page.set_viewport_size({"width": 320, "height": 340})
                        page.goto(host.origin + "/accounts/add-transaction")
                        page.focus("#popup-amount")
                        box = page.locator(".phone-save-bar .phone-save").first.bounding_box()
                        if not box or box["y"] < 0 or box["y"] + box["height"] > 340:
                            problems.append(f"320 /accounts/add-transaction: Save is off screen with the keyboard open ({box})")
                        page.set_viewport_size({"width": 320, "height": 800})
                    for path in pages:
                        response = page.goto(host.origin + path)
                        if response is None or response.status >= 400:
                            problems.append(f"{width} {path}: HTTP {response.status if response else '?'}")
                            continue
                        over = page.evaluate("() => document.documentElement.scrollWidth - innerWidth")
                        if over > 0:
                            problems.append(f"{width} {path}: {over}px sideways; widest {page.evaluate(WIDEST)}")
                        # Every row that opens a sheet (D1, 3AN12) opens it and the sheet fits too.
                        for index in range(page.locator(".phone-sheet-row > summary:visible").count()):
                            page.locator(".phone-sheet-row > summary:visible").nth(index).click()
                            page.wait_for_timeout(400)
                            wide = page.evaluate("() => { const p = document.querySelector('.phone-sheet-row[open] .phone-sheet-panel');"
                                                 " return document.documentElement.scrollWidth - innerWidth"
                                                 " + (p && p.scrollWidth > p.clientWidth + 1 ? 1 : 0); }")
                            if wide > 0:
                                problems.append(f"{width} {path}: sheet {index + 1} scrolls sideways")
                            page.evaluate("() => document.querySelectorAll('.phone-sheet-row[open]').forEach((d) => { d.open = false; })")
                        if arabic and not (page.locator("html").get_attribute("lang") or "").startswith("ar"):
                            problems.append(f"{width} {path}: Arabic locale was not applied")
                        if path == "/profiles":
                            masthead = page.locator(".masthead")
                            if masthead.count() and not masthead.evaluate("""e => {
                                const toggle = e.querySelector('.gate-language button');
                                return toggle && toggle.getBoundingClientRect().height >= 48 &&
                                  [...e.children].every(c => { const r = c.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; });
                            }"""):
                                problems.append(f"{width} {path}: clipped profile header or small language switch")
                        if path == "/counterparties" and page.locator(".alias-details").count():
                            page.locator(".alias-details").first.evaluate("el => el.open = true")
                        if path == "/accounts/currencies":
                            sheet = page.locator(".phone-period-sheet").first
                            if sheet.count():
                                sheet.evaluate("e => e.open = true")
                                custom = sheet.locator(".phone-period-custom > span").first
                                if not custom.count() or not custom.is_visible() or not custom.evaluate("""e => {
                                    const r = e.getBoundingClientRect();
                                    return r.left >= 0 && r.right <= innerWidth && e.scrollWidth <= e.clientWidth;
                                }"""):
                                    problems.append(f"{width} {path}: clipped custom period")
                                sheet.evaluate("e => e.open = false")
                        if path == "/plan":
                            headings = page.evaluate("""() => [...document.querySelectorAll('.phone-flat-rows h2, .phone-flat-rows h3')]
                                .filter(e => { const r = e.getBoundingClientRect(), p = e.closest('.phone-flat-rows').getBoundingClientRect();
                                    return r.left < p.left - .5 || r.right > p.right + .5 || e.scrollWidth > e.clientWidth + 1; })
                                .map(e => e.textContent.trim())""")
                            if headings:
                                problems.append(f"{width} {path}: clipped headings {headings}")
                        if path == "/investments?holdings=all":
                            views = page.locator(".phone-invest-views")
                            if views.count():
                                clipped_views = views.evaluate("""e => [...e.querySelectorAll('a')]
                                    .filter(a => a.scrollWidth > a.clientWidth || a.getBoundingClientRect().right > innerWidth)
                                    .map(a => a.textContent.trim())""")
                                if clipped_views:
                                    problems.append(f"{width} {path}: clipped views {clipped_views}")
                        glyphs = page.evaluate(GLYPH)
                        if glyphs:
                            problems.append(f"{width} {path}: text arrow glyphs {glyphs[:3]}")
                        if path in TALL_PAGES:
                            short = page.evaluate(SHORT)
                            if short:
                                problems.append(f"{width} {path}: links under 44 px tall {short[:6]}")
                        for cramped in page.evaluate(CRAMPED):
                            problems.append(f"{width} {path}: {cramped}")
                        clipped = page.evaluate(CLIPPED)
                        if clipped:
                            problems.append(f"{width} {path}: clipped past viewport {clipped}")
                        if shots is not None and width == 360:
                            shots.mkdir(parents=True, exist_ok=True)
                            name = path.strip("/").replace("/", "-").replace("?", "-").replace("=", "-") or "overview"
                            page.screenshot(path=str(shots / f"{name}.png"), full_page=True)
                browser.close()
        finally:
            host.stop()
    return problems


if __name__ == "__main__":
    shots = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
    only = tuple(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else ()
    found = run(shots, arabic="--arabic" in sys.argv, only=only, theme=sys.argv[sys.argv.index("--theme") + 1] if "--theme" in sys.argv else "")
    print("\n".join(found) or "Nothing scrolls sideways or clips past the viewport at 360 or 320.")
    sys.exit(1 if found else 0)

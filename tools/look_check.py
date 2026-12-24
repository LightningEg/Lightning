"""Walk every page of Lightning in a browser and report what looks wrong. Three measures, each with its own skill:

    python tools/look_check.py fit   [--pc] [--arabic] [--width 320] [--big] [--shots DIR]   # skill nothing-out-of-bounds
    python tools/look_check.py bare  [--pc]                                                  # skill no-bare-text
    python tools/look_check.py fills [--pc]                                                  # skill no-gray-no-pale-blue
    python tools/look_check.py all   [--pc]                                                  # the three in one walk

fit    words outside the tile, button or cell they belong to, words over other words, chart marks past their card.
bare   something to press that looks like plain text: no button, row, chip or icon.
fills  a field, strip, tray, chip or button filled with gray or pale blue.
It opens the sample year in a temporary profile, follows the links from the main pages (one page of each kind), and
measures each page as it opens and again with every fold and sheet open. The phone unless --pc. --big writes figures
of seven digits into every tile first. --only /a,/b measures just those pages. Exit status 1 when something is found.
Needs Playwright and Chromium.
"""
from __future__ import annotations

import collections
import os
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SKIP = re.compile(r"/(delete|logout|download|restore|void|undo|lock|switch|close)\b|\.(css|js|png|svg|ico|ics|csv|json|xlsx|zip|db|woff2?)(\?|$)"
                  r"|/template\b|^/exports/views/|^/static|^/profiles|^/settings/licences|^/pc\b")
PC_PAGES = ("/", "/birdview/expenses", "/financial-health", "/budget", "/budget/plan", "/plan", "/plan/recurring", "/plan/loans", "/plan/reserves",
            "/plan/upcoming", "/investments", "/investments/planner", "/investments/prices", "/investments/add", "/accounts", "/accounts/1",
            "/transactions", "/money-from-others", "/zakat", "/settings", "/categories", "/counterparties", "/checks", "/reports",
            "/spending/compare", "/spending/calendar", "/reimbursements", "/payday", "/sms", "/import", "/rules", "/money",
            "/birdview/expenses/month", "/overview", "/birdview/expenses/detail", "/plan/forecast", "/investments/holdings")

SHARED = r"""
 const seen = e => e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});
 const name = e => { const c = typeof e.className === 'string' ? e.className : (e.className && e.className.baseVal) || '';
   return e.tagName.toLowerCase() + (c.trim() ? '.' + c.trim().split(/\s+/).join('.') : ''); };
 const alpha = c => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return c === 'transparent' ? 0 : 1; const p = m[1].split(/[ ,\/]+/); return p.length > 3 ? +p[3] : 1; };
 const painted = cs => alpha(cs.backgroundColor) > .02 || cs.backgroundImage !== 'none' ||
   (parseFloat(cs.borderLeftWidth) > 0 && parseFloat(cs.borderRightWidth) > 0 && alpha(cs.borderLeftColor) > 0);
 const hidden = e => { for (; e && e !== document.body; e = e.parentElement) { const r = e.getBoundingClientRect(); if (Math.min(r.width, r.height) < 3 && getComputedStyle(e).overflow !== 'visible') return true; } return false; };
 const bars = '.phone-appbar, .phone-tabbar, .phone-save-bar, .flash, .phone-flash, [class*=select-bar], dialog, .sr-only, script, style, template, option, datalist, .rv-seg';
"""

# Words are measured line by line: a wrapped sentence's own box covers more than its words do.
FIT = "() => {" + SHARED + r"""
 const found = new Set(), lines = [], folds = document.querySelector('.phone-sheet-row[open], main details[open]');
 const say = (what, e, words, by) => found.add(`${what}: "${words.trim().replace(/\s+/g, ' ').slice(0, 40)}" ${by}px, ${name(e).slice(0, 90)}`);
 const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
 for (let n; (n = walk.nextNode());) {
   const p = n.parentElement;
   if (!n.textContent.trim() || !p || p.closest(bars) || !seen(p) || hidden(p)) continue;
   const range = document.createRange(); range.selectNodeContents(n);
   // a big figure's line box is a third taller than its digits (V2's answers, 40px and up): measure the digits
   const tall = parseFloat(getComputedStyle(p).fontSize), ink = tall >= 40 && !/[A-Za-z\u0600-\u065f\u0670-\u06ef]/.test(n.textContent);
   const rects = [...range.getClientRects()].filter(r => r.width > 1 && r.height > 1).map(r => { const mid = r.top + r.height / 2, half = ink ? tall * .42 : r.height / 2; return {left: r.left, right: r.right, width: r.width, top: mid - half, bottom: mid + half, height: half * 2}; });
   if (!rects.length) continue;
   for (const r of rects) lines.push([p, r, n.textContent]);
   const left = Math.min(...rects.map(r => r.left)), right = Math.max(...rects.map(r => r.right)), top = Math.min(...rects.map(r => r.top)), bottom = Math.max(...rects.map(r => r.bottom));
   for (let box = p; box && box !== document.body; box = box.parentElement) {
     const cs = getComputedStyle(box);
     if (/auto|scroll/.test(cs.overflowX) || cs.position === 'fixed') break;
     if (cs.display === 'inline' || cs.display === 'contents' || (box instanceof SVGElement && box.tagName !== 'svg')) continue;
     const b = box.getBoundingClientRect(), across = Math.round(Math.max(right - b.right, b.left - left)), down = Math.round(Math.max(bottom - b.bottom, b.top - top));
     if (/hidden|clip/.test(cs.overflowX)) { if (across > 1 && b.width > 12 && cs.textOverflow !== 'ellipsis') say('cut', box, n.textContent, across); break; }
     if (b.width > 20 && (painted(cs) || box.tagName === 'svg')) { if (across > 1 || down > 4) say('outside its box', box, n.textContent, Math.max(across, down)); break; }
   }
 }
 if (!folds) for (let i = 0; i < lines.length; i++) for (let j = i + 1; j < Math.min(lines.length, i + 14); j++) {
   const [p, a, s] = lines[i], [q, b, t] = lines[j];
   if (p === q) continue;
   const x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
   if (x > 2 && y > 6) say('over other words', q, s.trim().slice(0, 18) + ' / ' + t.trim().slice(0, 18), Math.round(x));
 }
 for (const e of document.querySelectorAll('figure svg *, figure i, figure span, [class*=chart] i, [class*=bar] > i, [class*=meter] > i')) {
   const card = e.closest('.card, .phone-section, .phone-hero, .phone-kpi, .overview-block, .stat-tile');
   if (!card || e.closest('defs, clipPath, mask') || !seen(e)) continue;
   let held = false; for (let a = e.parentElement; a && a !== card.parentElement; a = a.parentElement) held = held || /auto|scroll|hidden|clip/.test(getComputedStyle(a).overflowX);
   const r = e.getBoundingClientRect(), c = card.getBoundingClientRect(), past = Math.round(Math.max(r.right - c.right, c.left - r.left, r.bottom - c.bottom, c.top - r.top));
   if (!held && r.width && past > 1) say('chart mark past its card', e, '', past);
 }
 const wide = document.documentElement.scrollWidth - innerWidth;
 if (wide > 0) found.add(`the page scrolls sideways: ${wide}px`);
 return [...found]; }"""

# What counts as dressed: its own fill or edge, an icon, a list row (chevron or two parts), or a name inside a table.
BARE = "() => {" + SHARED + r"""
 const found = new Set();
 for (const e of document.querySelectorAll('main a[href], main button, main summary')) {
   const words = (e.innerText || '').trim(), r = e.getBoundingClientRect();
   if (!words || r.width < 2 || !seen(e) || e.closest(bars) || painted(getComputedStyle(e))) continue;
   if (e.querySelector('svg, img, [class*=tile], [class*=chevron]') || e.closest('table, h1, h2, h3, nav, [data-name-link]')) continue;
   const around = [...e.parentElement.childNodes].filter(n => n.nodeType === 3 && /[A-Za-z\u0600-\u06ff]/.test(n.textContent)), before = n => n.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING;
   if (around.some(before) && around.some(n => !before(n))) continue;   // a name in the middle of a sentence
   if ([...e.children].some(c => painted(getComputedStyle(c))) || e.querySelector('b, strong, small') || (e.tagName === 'SUMMARY' && ['::before', '::after'].some(p => { const m = getComputedStyle(e, p); return m.content !== 'none' && m.display !== 'none'; }))) continue;   // a fold with its own chevron
   if ([...e.children].some(c => getComputedStyle(c, '::before').content !== 'none')) continue;
   let card = null; for (let a = e.parentElement; a && a.tagName !== 'MAIN'; a = a.parentElement) if (painted(getComputedStyle(a))) { card = a; break; }
   const cs = getComputedStyle(e), line = cs.textDecorationLine.includes('underline');
   if (card && !line && (+cs.fontWeight < 700 || e.closest('[class*=menu], [class*=row]'))) continue;   // a menu's lines and a row's name
   found.add(`${line ? 'underlined words' : 'plain words'}${card ? '' : ', on the bare page'}: "${words.replace(/\s+/g, ' ').slice(0, 50)}", ${name(e).slice(0, 60)} in ${name(e.parentElement).slice(0, 60)}`);
 }
 return [...found]; }"""

# Exempt: thin tracks (the empty part of a meter), azure circles and the transfer mark (money you hold, A03), a chart's
# own cells, and a switch that is off.
FILLS = "() => {" + SHARED + r"""
 const found = new Set();
 for (const e of document.querySelectorAll('body *')) {
   const r = e.getBoundingClientRect(); if (r.width < 18 || r.height < 18 || !seen(e)) continue;
   const cs = getComputedStyle(e), m = cs.backgroundColor.match(/rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)/);
   if (!m || (m[4] !== undefined && +m[4] < .5)) continue;
   const [R, G, B] = [+m[1], +m[2], +m[3]], max = Math.max(R, G, B), min = Math.min(R, G, B), d = max - min;
   if (max < 200 || min >= 245) continue;
   const sat = d / max, hue = !d ? 0 : max === R ? 60 * (((G - B) / d + 6) % 6) : max === G ? 60 * ((B - R) / d + 2) : 60 * ((R - G) / d + 4);
   const icon = /(^|-)(av|ic|icon|tile|key|i)(\.|$|-)/.test(name(e)), blue = hue >= 185 && hue <= 240 && sat < .2;
   if (blue && icon) continue;
   if (/(^|[.-])(transfer|cal-day|tm-tile|hz-\w+)(\.|$|-)/.test(name(e)) || e.matches('input[type=checkbox]')) continue;   // data and an off switch
   if (blue || sat < .052) found.add(`${blue ? 'pale blue' : 'gray'} #${[R, G, B].map(x => x.toString(16).padStart(2, '0')).join('').toUpperCase()}: ${name(e).slice(0, 90)}`);
 }
 return [...found]; }"""

# Seven digits in every figure, as someone with a flat and gold has; a tile that sizes by length (--len) hears of it.
BIG = r"""() => { const walk = document.createTreeWalker(document.querySelector('main') || document.body, NodeFilter.SHOW_TEXT), hits = [];
 for (let n; (n = walk.nextNode());) if (n.parentElement.closest('.fig, [data-fig], [class*=-value], [class*=lead], [class*=rung], .num') &&
   /^\s*[−+\-]?\d{1,3}(,\d{3})+\s*$/.test(n.textContent)) hits.push(n);
 for (const n of hits) { const sign = (n.textContent.trim().match(/^[−+\-]/) || [''])[0]; n.textContent = sign + '9,876,543';
   if (n.parentElement.style.getPropertyValue('--len')) n.parentElement.style.setProperty('--len', n.textContent.length); } }"""

MEASURES = {"fit": (FIT,), "bare": (BARE,), "fills": (FILLS,), "all": (FIT, BARE, FILLS)}


def _kind(path: str) -> str:
    """Two addresses of the same page, for another account or month, are one kind."""
    path = re.sub(r"[?&]return_to=[^&]*|[?&]back=[^&]*", "", path)
    bare, _, query = path.partition("?")
    return re.sub(r"\d+", "N", bare) + "?" + ",".join(sorted(part if re.match(r"(section|tab|what)=", part) else part.split("=")[0] for part in query.split("&") if part))


def walk(page, origin: str, measure: str, *, seeds: tuple[str, ...], big: bool = False, follow: bool = True,
         shots: Path | None = None, limit: int = 1000, filters: int = 15) -> tuple[dict[str, list[str]], int]:
    """What `measure` finds on each page, and how many pages were opened. One page opens with at most `filters` combinations
    of its filters: Transactions alone has hundreds, all the same page."""
    todo, done, kinds, found, opened, same = collections.deque(seeds), set(), set(), {}, 0, collections.Counter()
    while todo and opened < limit:
        path = todo.popleft().split("#")[0].replace("&amp;", "&")
        kind = _kind(path)
        if path in done or SKIP.search(path) or (path not in seeds and kind in kinds):
            continue
        done.add(path)
        kinds.add(kind)
        same[kind.split("?")[0]] += 1
        if same[kind.split("?")[0]] > filters and path not in seeds:
            continue
        try:
            response = page.goto(origin + path, wait_until="load")
        except Exception as error:  # a file to save, not a page
            if "Download is starting" in str(error):
                continue
            raise
        if response is None or response.status >= 500:
            found[path] = [f"the page fails: HTTP {response.status if response else '?'}"]
            continue
        if response.status >= 400:   # an address of a record this profile lacks
            continue
        opened += 1
        page.evaluate("() => document.fonts.ready")
        if big:
            page.evaluate(BIG)
        hits = [hit for js in MEASURES[measure] for hit in page.evaluate(js)]
        if shots is not None:
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shots / (re.sub(r"[^A-Za-z0-9]+", "-", path).strip("-")[:80] + ".png")), full_page=True)
        page.evaluate("() => document.querySelectorAll('main details').forEach(d => { d.open = true; })")
        hits += [hit for js in MEASURES[measure] for hit in page.evaluate(js) if hit not in hits]
        if hits:
            found[path] = hits
        if follow:
            todo.extend(page.evaluate("() => [...document.querySelectorAll('a[href^=\"/\"]')].map(a => a.getAttribute('href'))"))
    if todo and opened >= limit:
        print(f"Stopped at {limit} pages; more were waiting.", file=sys.stderr)
    return found, opened


def open_sample(container, *, phone: bool):
    """The sample year behind the app's own front door, as the desktop shell serves it."""
    from lightning.runtime.app import SessionGate
    from lightning.runtime.http import Guard, Host
    from lightning.runtime.roles import SessionRole
    from lightning.samples import load_mohab_2026
    from lightning.ui.pc import mount_pc
    from lightning.ui.phone.router import mount_phone
    from lightning.ui.web import create_app

    load_mohab_2026(container)
    session = SimpleNamespace(container=container, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="look-check-session", csrf="look-check-csrf")
    app = create_app(container)
    if phone:
        mount_phone(app)
    else:
        mount_pc(app)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    gate = SessionGate(app, session)
    gate.phone = phone
    return Host(lambda cfg: Guard(gate, cfg)).start()


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in MEASURES:
        print(__doc__)
        return 2
    value = lambda flag, default="": argv[argv.index(flag) + 1] if flag in argv else default  # noqa: E731
    os.environ.setdefault("LIGHTNING_PRICES_OFFLINE", "1")
    from playwright.sync_api import sync_playwright
    from lightning.bootstrap import build
    from tests.browser_support import chromium_executable
    from tools.phone_check import PAGES

    phone, only = "--pc" not in argv, tuple(filter(None, value("--only").split(",")))
    width = int(value("--width", "360" if phone else "1366"))
    with tempfile.TemporaryDirectory() as folder:
        container = build(Path(folder) / "look.db")
        host = open_sample(container, phone=phone)
        try:
            with sync_playwright() as p, p.chromium.launch(executable_path=chromium_executable()) as browser:
                page = browser.new_page(viewport={"width": width, "height": 800}, is_mobile=phone, has_touch=phone, device_scale_factor=2 if phone else 1)
                page.goto(host.launch_url)
                if "--arabic" in argv:
                    page.evaluate("""async () => { const t = document.querySelector('meta[name=lightning-session]').content;
                        await fetch('/settings/locale', {method: 'POST', body: new URLSearchParams({__session: t, locale: 'ar'})}); }""")
                found, opened = walk(page, host.origin, argv[0], seeds=only or (PAGES if phone else PC_PAGES), big="--big" in argv,
                                     follow=not only, shots=Path(value("--shots")) if "--shots" in argv else None)
        finally:
            host.stop()
            container.db.close()
    by_hit = collections.defaultdict(list)
    for path, hits in found.items():
        for hit in hits:
            by_hit[hit].append(path)
    for hit, paths in sorted(by_hit.items(), key=lambda item: -len(item[1])):
        print(f"{hit}\n    {len(paths)} page(s): {', '.join(paths[:3])}")
    print(f"{opened} pages, {len(by_hit)} finding(s).")
    return 1 if by_hit else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

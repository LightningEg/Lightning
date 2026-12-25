// node map.js url [phone] -> visible clickable elements with position (y) and target
const { chromium } = require('playwright');
(async () => {
  const [url, phone] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: phone ? { width: 390, height: 800 } : { width: 1366, height: 768 } });
  await p.goto(url, { waitUntil: 'networkidle' });
  const items = await p.evaluate(() => [...document.querySelectorAll('a,button,summary,[role=button],input[type=submit]')]
    .filter(e => e.offsetParent !== null && !e.closest('nav.sidebar,aside,.phone-tabbar'))
    .map(e => { const r = e.getBoundingClientRect(); return `${Math.round(r.y + scrollY)}\t${e.tagName.toLowerCase()}\t${(e.innerText || e.value || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 60)}\t${e.getAttribute('href') || e.getAttribute('formaction') || ''}`; }));
  console.log(items.join('\n'));
  await b.close();
})();

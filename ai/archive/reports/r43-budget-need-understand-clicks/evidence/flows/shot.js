// node shot.js name url [phone]  -> shots/name.png (viewport) and shots/name-full.png
const { chromium } = require('playwright');
(async () => {
  const [name, url, phone] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: phone ? { width: 390, height: 800 } : { width: 1366, height: 768 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(url, { waitUntil: 'networkidle' });
  await p.screenshot({ path: `shots/${name}.png` });
  await p.screenshot({ path: `shots/${name}-full.png`, fullPage: true });
  const h = await p.evaluate(() => document.documentElement.scrollHeight);
  console.log(name, 'height', h, errs.length ? 'ERR ' + errs.join('|') : '');
  await b.close();
})();

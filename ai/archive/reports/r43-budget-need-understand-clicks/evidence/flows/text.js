const { chromium } = require('playwright');
(async () => { const [url, phone] = process.argv.slice(2); const b = await chromium.launch();
  const p = await b.newPage({ viewport: phone ? { width: 390, height: 800 } : { width: 1366, height: 768 } });
  await p.goto(url, { waitUntil: 'networkidle' });
  console.log(await p.evaluate(() => (document.querySelector('main') || document.body).innerText)); await b.close(); })();

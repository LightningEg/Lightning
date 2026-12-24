// node flow.js name base [phone] step... ; step = click:<text> | css:<selector> | fill:<selector>=<value> | go:<path> | shot
// Counts clicks and typed fields; screenshots after each step into shots/<name>-<n>.png
const { chromium } = require('playwright');
(async () => {
  const [name, base, phone, ...steps] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: phone === '1' ? { width: 390, height: 800 } : { width: 1366, height: 768 } });
  let clicks = 0, typed = 0, n = 0; const t0 = Date.now();
  for (const s of steps) {
    const [k, ...rest] = s.split(':'); const v = rest.join(':');
    if (k === 'go') { await p.goto(base + v, { waitUntil: 'networkidle' }); }
    else if (k === 'click') { await p.getByText(v, { exact: false }).locator('visible=true').first().click(); clicks++; }
    else if (k === 'role') { await p.getByRole('link', { name: v }).or(p.getByRole('button', { name: v })).locator('visible=true').first().click(); clicks++; }
    else if (k === 'css') { await p.locator(v).locator('visible=true').first().click(); clicks++; }
    else if (k === 'fill') { const [sel, val] = v.split('='); await p.locator(sel).locator('visible=true').first().fill(val); typed++; }
    else if (k === 'scroll') { await p.mouse.wheel(0, +v); }
    if (k !== 'scroll') { await p.waitForLoadState('networkidle'); await p.waitForTimeout(300); }
    n++; await p.screenshot({ path: `shots/${name}-${n}.png` });
    console.log(n, s, '->', p.url().replace(base, ''));
  }
  console.log(`${name}: ${clicks} clicks, ${typed} fields`);
  await b.close();
})().catch(e => { console.log('FAIL', e.message.split('\n')[0]); process.exit(1); });

// © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI. SPDX-License-Identifier: GPL-3.0-or-later
// GLB-03, WEB-01: every page opens from file:// (no server) on a desktop and a phone profile without errors;
// the Numbers page computes every operation of every representation and width, and every result agrees with
// the page's independent BigInt implementation. Prints one JSON line; exit 0 only when all hold.
const { chromium, devices } = require('playwright');
const path = require('path');
const docs = path.resolve(process.argv[2] || 'docs');
(async () => {
  const browser = await chromium.launch();
  const out = { pages: {}, numbers: [], errors: [] };
  for (const [profile, opts] of [['desktop', { viewport: { width: 1280, height: 900 } }], ['phone', devices['Pixel 7']]]) {
    const ctx = await browser.newContext(opts);
    const page = await ctx.newPage();
    page.on('pageerror', (e) => out.errors.push(`${profile} pageerror ${e.message}`));
    page.on('console', (m) => { if (m.type() === 'error') out.errors.push(`${profile} console ${m.text()}`); });
    for (const f of ['index.html', 'status.html', 'isa.html', 'numbers.html', 'substrates.html']) {
      await page.goto('file://' + path.join(docs, f));
      await page.waitForLoadState('load');
      const h = await page.evaluate(() => ({ title: document.title, scrollW: document.documentElement.scrollWidth, w: window.innerWidth,
        rows: document.querySelectorAll('tbody tr').length, cards: document.querySelectorAll('.card').length }));
      out.pages[`${profile}:${f}`] = h;
      if (profile === 'phone' && h.scrollW > h.w + 1) out.errors.push(`phone ${f}: page scrolls sideways (${h.scrollW} > ${h.w})`);
    }
    if (profile === 'desktop') {
      await page.goto('file://' + path.join(docs, 'numbers.html'));
      const combos = await page.evaluate(() => Object.entries(window.REPSYNTH.numeric).flatMap(([k, v]) => v.widths.map((w, i) => [k, i])));
      for (const [sid, wi] of combos) {
        for (const [a, b] of [['1234', '-567'], ['0', '0'], ['-1', '1'], ['999999', '-999999'], ['7', '3']]) {
          await page.selectOption('#sid', sid);
          await page.selectOption('#width', String(wi));
          await page.fill('#a', a); await page.fill('#b', b);
          await page.click('#go');
          await page.waitForFunction(() => /results agree|DISAGREE|Error/.test(document.getElementById('out').textContent));
          const t = await page.$eval('#out p', (e) => e.textContent);
          const m = t.match(/(\d+) of (\d+) results agree/);
          const ok = !!m && m[1] === m[2];
          out.numbers.push({ sid, width: wi, a, b, text: t, ok });
          if (!ok) out.errors.push(`numbers ${sid} width ${wi} a=${a} b=${b}: ${t}`);
        }
      }
    }
    await ctx.close();
  }
  await browser.close();
  console.log(JSON.stringify(out));
  process.exit(out.errors.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

// Isolated Chromium regression. Serve the production build from disk; no network or orders.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const origin = 'http://catalog-qa.invalid';
  const dist = path.resolve('_site');
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, channel: process.env.PW_CHANNEL || undefined, headless: true });
  try {
    for (const width of [390, 1440]) {
      const page = await browser.newPage({viewport:{width,height:900},serviceWorkers:'block'});
      await page.route('**/*', async route => {
        const req=route.request(), url=new URL(req.url());
        if (req.method() !== 'GET' || url.origin !== origin) return route.abort();
        const file = path.resolve(dist, '.' + decodeURIComponent(url.pathname));
        if (!file.startsWith(dist + path.sep)) return route.abort();
        return route.fulfill({path:file}).catch(() => route.fulfill({status:404,body:''}));
      });
      await page.goto(origin+'/catalog.html');
      if(width<=700)await page.locator('#mobile-filter-toggle').click();
      const min=page.locator('#price-from'), max=page.locator('#price-to');
      const slider=page.locator('#price-to-range');
      const status=page.locator('#result-count');
      const fullMax=await max.inputValue();
      const set=async (input,value) => {await input.fill(value);await input.press('Tab');};
      await set(max,'0');
      assert.equal(await max.inputValue(),'0');
      assert.equal(await slider.inputValue(),'0');
      await status.getByText('Знайдено: 0 товарів',{exact:true}).waitFor();
      await set(max,'');
      assert.equal(await max.inputValue(),fullMax);
      await status.getByText(/Знайдено: [1-9]/).waitFor();
      await set(max,'150.25');
      assert.equal(await max.inputValue(),'150.25');
      assert.equal(await slider.inputValue(),'150.25');
      assert(await page.locator('#product-grid .product-price').evaluateAll(nodes =>
        nodes.every(node => /^від\s/.test(node.textContent) && Number(node.textContent.replace(/\D/g,'')) <= 150)));
      await set(min, String(Number(fullMax)+1000));
      assert.equal(await min.inputValue(),fullMax);
      assert.equal(await max.inputValue(),fullMax);
      await set(max,'-10');
      assert.equal(await min.inputValue(),'0');
      assert.equal(await max.inputValue(),'0');
      await status.getByText('Знайдено: 0 товарів',{exact:true}).waitFor();
      await page.locator('#filter-reset').click();
      assert.equal(await max.inputValue(),fullMax);
      await status.getByText(/Знайдено: [1-9]/).waitFor();
      console.log(width+'px: zero, clear, fractional value, out-of-range input and reset OK');
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode=1;});

const assert = require('node:assert/strict');
const {chromium} = require('playwright');

(async () => {
  const base = new URL(process.env.QA_ORIGIN || 'http://127.0.0.1:4187/');
  assert.match(base.origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, args:['--no-sandbox']});
  try {
    for (const width of [390, 1440]) {
      const page = await browser.newPage({viewport:{width,height:900},serviceWorkers:'block'});
      await page.route('**/*', route => {
        const req = route.request();
        return new URL(req.url()).origin===base.origin && req.method()==='GET' ? route.continue() : route.abort();
      });
      await page.goto(new URL('catalog.html',base).href);
      const grid = page.locator('#product-grid');
      const code = grid.getByText('Код ALT-CAM: 920-858',{exact:true});
      const heading = grid.getByRole('heading',{name:'Відеодзвінок Ajax Doorbell graphite RAL 7024',exact:true});
      const search = page.getByRole('searchbox',{name:'Пошук товарів'});
      const status = page.locator('#result-count');
      await code.waitFor();
      assert.equal(await grid.getByRole('heading',{level:3}).count(),12);
      for (const q of ['920-858','920858','Ajax Doorbell graphite']) {
        await search.fill(q);
        await status.getByText('Знайдено: 1 товар',{exact:true}).waitFor();
        await heading.waitFor();
        assert.equal(await code.count(),1);
        assert.equal(await grid.getByRole('heading',{level:3}).count(),1);
      }
      console.log(`${width}px: visible code, unformatted code and name found the same item`);
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});

const {chromium, devices} = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  if (process.argv.length < 3) throw new Error('Pass local filenames without .html');
  const base = process.env.QA_ORIGIN || 'http://127.0.0.1:4186/';
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+\/$/);
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, args:['--no-sandbox','--disable-dev-shm-usage']});
  try {
    for (const file of process.argv.slice(2)) {
      const context = await browser.newContext({...devices['Pixel 5'], serviceWorkers:'block'});
      await context.route('**/*',route => route.request().url().startsWith(base) ? route.continue() : route.abort());
      const page = await context.newPage(); const cdp = await context.newCDPSession(page);
      await cdp.send('Network.enable');
      await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
      await cdp.send('Network.emulateNetworkConditions',{offline:false,latency:150, downloadThroughput:200000, uploadThroughput:93750, connectionType:'cellular4g'});
      await cdp.send('Emulation.setCPUThrottlingRate',{rate:4});
      await page.addInitScript(() => {
        window.qaLcp = null;
        new PerformanceObserver(l => {const e=l.getEntries().at(-1); window.qaLcp={time:e.startTime,tag:e.element?.tagName};}).observe({type:'largest-contentful-paint', buffered:true});
      });
      const t = await page.goto(base+file+'.html',{waitUntil:'load'});
      assert(t.ok());
      await page.locator('#product-grid article').first().waitFor();
      await page.waitForFunction(() => window.qaLcp?.time > 0);
      const result = await page.evaluate(() => {
        const nav = performance.getEntriesByType('navigation')[0];
        return {lcp:window.qaLcp, fcp:performance.getEntriesByName('first-contentful-paint')[0]?.startTime, domReady:nav.domContentLoadedEventEnd, load:nav.loadEventEnd,
          logo:performance.getEntriesByType('resource').find(r=>/mark.*\.(webp|png)/.test(r.name))?.transferSize};
      });
      console.log(JSON.stringify({file,...result}));
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});

/* Run after npm run build. PW_EXECUTABLE_PATH and QA_SCREENSHOT_DIR are optional. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { chromium } from 'playwright';

const root = path.resolve('_site'), evidence = process.env.QA_SCREENSHOT_DIR;
const mime = {'.html':'text/html; charset=utf-8','.js':'application/javascript',
  '.css':'text/css','.png':'image/png','.webp':'image/webp','.svg':'image/svg+xml',
  '.mp4':'video/mp4','.woff2':'font/woff2'};
const server = http.createServer(async (req, res) => {
  try {
    const route = new URL(req.url, 'http://localhost').pathname;
    const file = path.resolve(root, '.'+(route.endsWith('/')?route+'index.html':route));
    if (!file.startsWith(root+path.sep)) throw Error();
    res.setHeader('Content-Type',mime[path.extname(file)]||'application/octet-stream');
    res.end(await fs.readFile(file));
  } catch { res.writeHead(404); res.end(); }
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const base = 'http://127.0.0.1:'+server.address().port;
const selectors = ['.ga-settings','.cw-launch','.cw-panel','.calc-fab','.mobile-call',
  '.messenger-dock','.aic-panel','.aic-fab','.aic-offer'];
let browser;
if(evidence) await fs.mkdir(evidence,{recursive:true});
try {
  browser = await chromium.launch({headless:true,
    ...(process.env.PW_EXECUTABLE_PATH?{executablePath:process.env.PW_EXECUTABLE_PATH}:{}),
    ...(process.env.PW_CHANNEL?{channel:process.env.PW_CHANNEL}:{})});
  for(const [width,height] of [[320,740],[360,740],[390,844]]) {
    const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:1,isMobile:true,
      hasTouch:true,reducedMotion:'reduce'});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>route.request().url().startsWith(base)?route.continue():route.abort());
    await page.goto(base,{waitUntil:'load'});
    await page.locator('.ga-consent').waitFor();
    await page.locator('.cw-launch').waitFor({state:'attached'});
    const checkLayout=async()=>{
      const result=await page.evaluate(()=>{
        const h1=document.querySelector('h1'), word='відеоспостереження';
        const walker=document.createTreeWalker(h1,NodeFilter.SHOW_TEXT);
        let node,rects=[];
        while(node=walker.nextNode()){
          const start=node.textContent.toLowerCase().indexOf(word);
          if(start<0)continue;
          const r=document.createRange();r.setStart(node,start);r.setEnd(node,start+word.length);
          rects=[...r.getClientRects()].map(rect=>({left:rect.left,right:rect.right}));break;
        }
        return {rects,overflow:document.documentElement.scrollWidth>innerWidth};
      });
      assert.equal(result.rects.length,1,`H1 word split at ${width}px`);
      assert(result.rects[0].left>=0 && result.rects[0].right<=width,`H1 word outside viewport at ${width}px`);
      assert.equal(result.overflow,false,`Horizontal overflow at ${width}px`);
    };
    // The runner and mobile devices can use different Cyrillic fallback fonts.
    // Exercise several actual family stacks without depending on a network font.
    await checkLayout();
    for(const family of ['Arial, sans-serif','system-ui, sans-serif','DejaVu Sans, sans-serif']){
      await page.locator('h1').evaluate((el,f)=>{el.style.fontFamily=f;},family);
      await checkLayout();
    }
    await page.locator('h1').evaluate(el=>el.style.removeProperty('font-family'));
    const hidden=async()=>{
      await checkLayout();
      for(const selector of selectors)for(const item of await page.locator(selector).all())
        assert.equal(await item.isVisible(),false,`${selector} visible over consent at ${width}px`);
    };
    const shown=async()=>{
      assert(await page.locator('.cw-launch').isVisible(),'Contact launcher did not return');
      assert(await page.locator('.ga-settings').isVisible(),'Cookie settings did not return');
      const call=await page.locator('.cw-mobile-action[href^="tel:"]').boundingBox(), launch=await page.locator('.cw-launch').boundingBox();
      if(call && launch) assert(call.x+call.width<=launch.x+1,'Phone and chat dock buttons overlap');
      await checkLayout();
    };
    const capture=async suffix=>{
      if(evidence) await page.screenshot({path:path.join(evidence,`${width}x${height}-${suffix}.png`),animations:'disabled'});
    };
    await hidden();await capture('consent-open');
    await page.locator('.ga-consent [data-no]').click();await shown();await capture('consent-dismissed');
    await page.locator('.ga-settings').click();await hidden();await capture('consent-reopened');
    await page.locator('.ga-consent [data-yes]').click();await shown();
    assert.deepEqual(errors,[],`Page errors at ${width}px`);
    await page.close();console.log(`${width}×${height}: word intact, no page overflow, consent hides/restores floating controls`);
  }
} finally {await browser?.close();await new Promise(resolve=>server.close(resolve));}

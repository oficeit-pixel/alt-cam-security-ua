// Reproduce word-order search and stale Nova Poshta responses against the built UI.
// All network is intercepted, no real contact, order or address data.
const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('playwright');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_BIN?{executablePath:process.env.CHROMIUM_BIN,args:['--no-sandbox']}:{channel:process.env.PW_CHANNEL||undefined})});
 try{
  for(const width of [390,1440]){
   const root=path.resolve('_site'), origin='http://catalog-delivery.test',ctx=await browser.newContext({viewport:{width,height:900},serviceWorkers:'block'});
   const errors=[],requests=[];
   await ctx.addInitScript(()=>{localStorage.setItem('altcam-analytics-consent','no');localStorage.setItem('altcam-cart',JSON.stringify([{id:'viatec-21242',type:'product',quantity:1}]));});
   await ctx.route('**/*',async route=>{
    const u=new URL(route.request().url());
    if(u.origin===origin){
     const f=path.resolve(root,'.'+u.pathname);
     if(!f.startsWith(root+path.sep))return route.abort();
     return route.fulfill({path:f}).catch(()=>route.abort());
    }
    if(u.pathname==='/api/nova-poshta/cities'){
     const q=u.searchParams.get('q');requests.push(q);
     if(q==='network-error')return route.abort();
     if(q==='Old')await delay(900);
     return route.fulfill({json:{data:[{Addresses:[{Ref:q,Present:q}]}]}});
    }
    if(u.pathname==='/api/nova-poshta/warehouses'){
     const q=u.searchParams.get('q');requests.push(q);
     if(q==='slow')await delay(900);
     return route.fulfill({json:{data:[{Ref:q,Description:'Відділення '+q}]}});
    }
    if(u.pathname==='/api/catalog/prices')return route.fulfill({json:{}});
    return route.abort();
   });
   const page=await ctx.newPage();page.on('pageerror',e=>errors.push(e.message));
   await page.goto(origin+'/catalog.html',{waitUntil:'domcontentloaded'});
   await page.locator('#product-grid article').first().waitFor();
   const search=page.locator('#catalog-search');
   await search.fill('graphite   Doorbell Ajax');
   await page.waitForFunction(()=>document.querySelector('#result-count').textContent.includes('Знайдено')&&document.querySelector('#product-grid article[data-product-id="yugtorg-40450"]'));
   await search.fill('454607');
   await page.waitForFunction(()=>document.querySelectorAll('#product-grid article').length===1&&document.querySelector('#product-grid article').dataset.productId==='viatec-21242');
   await page.locator('#cart-open').click();
   const city=page.locator('#delivery-city'),place=page.locator('#delivery-place');
   await page.locator('[name=delivery][value=branch]').check();
   await city.fill('Old');await page.waitForTimeout(500);assert(requests.includes('Old'));
   await city.fill('New');await page.locator('#city-suggestions button').filter({hasText:'New'}).waitFor();
   await page.waitForTimeout(700);assert.equal(await page.locator('#city-suggestions button').allTextContents().then(x=>x.join('')),'New');
   await page.locator('#city-suggestions button').click();
   await place.fill('slow');await page.waitForTimeout(450);assert(requests.includes('slow'));
   await city.fill('Other');await page.locator('#city-suggestions button').filter({hasText:'Other'}).click();
   await page.waitForTimeout(700);assert.equal(await place.inputValue(),'');assert.equal(await page.locator('#place-suggestions button').count(),0);
   await place.fill('5');await page.locator('#place-suggestions button').click();assert.match(await place.inputValue(),/5/);
   await page.locator('[name=delivery][value=courier]').check();assert.equal(await place.inputValue(),'');assert.equal(await page.locator('#place-suggestions button').count(),0);
   await city.fill('network-error');await page.waitForTimeout(700);assert.equal(await page.locator('#city-suggestions button').count(),0);
   assert.deepEqual(errors,[]);
   await ctx.close();console.log('Catalog normalized multi-term search, exact code, stale city/place, mode change and failure PASS',width);
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

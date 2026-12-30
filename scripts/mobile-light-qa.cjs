// Isolated QA of real built pages. No live CRM, analytics or order submissions.
const {chromium}=require('playwright'),fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve('_site'),origin='http://mobile-light.test';
(async()=>{
 const b=await chromium.launch({headless:true,...(process.env.CHROMIUM_BIN?{executablePath:process.env.CHROMIUM_BIN,args:['--no-sandbox']}:{channel:process.env.PW_CHANNEL||undefined})});
 try{
 for(const width of [360,390,1440]){
 const mobile=width<700,ctx=await b.newContext({viewport:{width,height:width===360?740:844},hasTouch:mobile,isMobile:mobile,reducedMotion:'reduce'}),errors=[],requests=[],writes=[];
 let rejectIndex=false,descRequests=0,adminIndexRequests=0;
 await ctx.addInitScript(()=>localStorage.setItem('altcam-analytics-consent','no'));
 await ctx.route('**/*',async route=>{
   const req=route.request(),u=new URL(req.url());requests.push(u.pathname);
   if(u.hostname==='alt-cam-crm-api.onrender.com'){
     const headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'GET,OPTIONS,PUT'};
     if(req.method()==='OPTIONS')return route.fulfill({status:204,headers});
     if(req.method()!=='GET'){writes.push([req.method(),u.pathname,req.postDataJSON()]);return route.fulfill({headers,json:{ok:true}});}
     const mapping={'/api/catalog/prices':{},'/api/admin/me':{user:{id:1,name:'QA',role:'chief'}},'/api/admin/dashboard':{orders:0,new_orders:0,revenue:0,events_30d:0,popular:[],attention_orders:[],recent_orders:[]},'/api/admin/prices':{prices:[]}};
     return route.fulfill({status:mapping[u.pathname]?200:404,headers,json:mapping[u.pathname]||{}});
   }
   if(u.origin!==origin)return route.abort();
   const name=decodeURIComponent(u.pathname.endsWith('/')?u.pathname+'index.html':u.pathname),file=path.resolve(root,'.'+name);
   if(!file.startsWith(root+path.sep))return route.abort();
   if(/admin-catalog-.*\.json$/.test(name)){adminIndexRequests++;if(rejectIndex)return route.fulfill({status:503,body:'offline'});}
   if(/catalog-descriptions-.*\.json$/.test(name)){descRequests++;const rows=JSON.parse(await fs.readFile(file,'utf8'));rows.find(row=>row[0]==='viatec-21242')[1]+=' qa-mobile-tail';return route.fulfill({json:rows});}
   return route.fulfill({path:file}).catch(()=>route.abort());
 });
 const p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));p.on('console',m=>{if(m.type()==='error'&&/Content Security Policy|violates the following/i.test(m.text()))errors.push(m.text());});
 await p.goto(origin+'/',{waitUntil:'domcontentloaded'});await p.locator('.cw-launch').waitFor();
 if(mobile){
   const bar=await p.locator('.cw-mobile-bar').boundingBox(),cta=await p.locator('.hero-content .hero-actions .btn-primary').boundingBox();
   assert(bar&&cta&&cta.y+cta.height<=bar.y,'main CTA must fit above dock '+width);
   assert.equal(await p.locator('.cw-mobile-action').count(),2);
   const rects=await p.locator('.cw-mobile-bar a,.cw-mobile-bar button').evaluateAll(els=>els.map(x=>{const r=x.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,height:r.height};}));
   assert(rects.every(r=>r.height>=44&&Math.abs(r.top-rects[0].top)<=1));for(let i=1;i<rects.length;i++)assert(rects[i-1].right<=rects[i].left);
   assert.equal(await p.locator('.ga-settings').evaluate(e=>getComputedStyle(e).position),'static');
   assert.equal(await p.locator('.mobile-call').isHidden(),true);
 }
 assert(!requests.includes('/assets/alt-cam-mark.png'),'oversized logo must not be fetched');
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await p.goto(origin+'/catalog.html',{waitUntil:'domcontentloaded'});await p.locator('#product-grid .product-card').first().waitFor();
 assert.equal(await p.locator('#product-grid .product-card').count(),12);
 assert.equal(await p.locator('#catalog-filters').isVisible(),!mobile);
 if(mobile){
  assert(await p.locator('#products').evaluate(e=>e.previousElementSibling.classList.contains('catalog-hero')));
  const card=await p.locator('#product-grid .product-card').first().boundingBox();assert(card.height<410&&card.y<1900,'compact product listing '+JSON.stringify(card));
  await p.locator('#mobile-filter-toggle').click();assert(await p.locator('#brand-filter').isVisible());assert.equal(await p.locator('#mobile-filter-toggle').getAttribute('aria-expanded'),'true');
  await p.locator('#mobile-filter-apply').click();assert.equal(await p.locator('#catalog-filters').isHidden(),true);
 }else assert(await p.locator('#products').evaluate(e=>e.previousElementSibling.classList.contains('trust')));
 assert.equal(descRequests,0);
 await p.locator('#catalog-search').fill('454-607');
 await p.waitForFunction(()=>{const rows=[...document.querySelectorAll('#product-grid [data-product-id]')];return rows.length===1&&rows[0].dataset.productId==='viatec-21242';});
 assert.equal(descRequests,0,'exact public code must not fetch all descriptions');
 await Promise.all([p.waitForResponse(r=>/catalog-descriptions-.*\.json$/.test(new URL(r.url()).pathname)),p.locator('#catalog-search').fill('qa-mobile-tail')]);await p.waitForFunction(()=>document.querySelectorAll('#product-grid [data-product-id]').length===1&&document.querySelector('#product-grid [data-product-id]')?.dataset.productId==='viatec-21242'&&document.querySelector('#result-count')?.textContent.includes('Знайдено'));
 assert.equal(descRequests,1,'full description search remains supported');
 await p.goto(origin+'/admin/',{waitUntil:'domcontentloaded'});await p.locator('#login-form').waitFor();
 assert.equal(adminIndexRequests,0);assert(!requests.includes('/catalog-data.js'),'admin never loads old full script');
 assert.equal(await p.locator('#price-products button').count(),0);
 await p.evaluate(()=>sessionStorage.setItem('altcam-admin-token','QA-TOKEN'));await p.reload({waitUntil:'domcontentloaded'});await p.locator('#app').waitFor();
 assert.equal(adminIndexRequests,0,'empty dashboard need not download index');
 rejectIndex=true;await p.locator('[data-view="prices"]').click();await p.locator('#price-status').getByText(/Не вдалося завантажити/).waitFor();
 assert(await p.locator('#price-product-search').isDisabled());
 rejectIndex=false;await p.locator('[data-view="dashboard"]').click();await p.locator('[data-view="prices"]').click();await p.waitForFunction(()=>!document.querySelector('#price-product-search').disabled);
 assert.equal(adminIndexRequests,2);
 await p.locator('#price-product-search').fill('454-607');await p.locator('#price-products button').first().waitFor();assert((await p.locator('#price-products button').count())<=30);
 await p.locator('#price-products button').filter({hasText:/454-607$/}).first().click();
 assert.equal(await p.locator('[name="product_id"]').inputValue(),'viatec-21242');
 await p.locator('#price-form [name="price"]').fill('1234.50');
 await p.locator('#price-form > button').click();await p.locator('#price-status').getByText('Ціну збережено.',{exact:true}).waitFor();
 assert.equal(writes.length,1);assert.deepEqual(writes[0].slice(0,2),['PUT','/api/admin/prices']);assert.equal(writes[0][2].product_id,'viatec-21242');
 assert.equal(adminIndexRequests,2,'index reused');
 await p.locator('#logout').click();assert(await p.locator('#app').isHidden());assert.equal(await p.locator('#price-products button').count(),0);
 assert.deepEqual(errors,[]);console.log('Mobile light QA: action dock, compact catalog, exact code, full search, lazy admin index + retry + mock price save PASS',width);await ctx.close();
 }
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

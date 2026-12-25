// Isolated browser journeys: never delivers a production lead.
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_BIN?{executablePath:process.env.CHROMIUM_BIN,args:['--no-sandbox']}:{channel:process.env.PW_CHANNEL||(process.platform==='win32'?'msedge':undefined)})}),results=[];
 try {for(const viewport of [{width:390,height:844},{width:1440,height:900}]){
  const context=await browser.newContext({viewport,reducedMotion:'reduce'}),requests=[],errors=[],missing=[];
  await context.addInitScript(()=>localStorage.setItem('altcam-analytics-consent','no'));
  let descriptionRequests=0,searchProductId='';
  await context.route('**/*',async route=>{
   const u=new URL(route.request().url());
   if(u.pathname==='/api/lead'){requests.push(route.request().postDataJSON());return route.fulfill({json:{ok:true,lead_id:'QA',order_number:'QA-OFFLINE'}});}
   if(u.origin!=='http://final.test')return route.fulfill({status:200,body:'',contentType:u.pathname.endsWith('.css')?'text/css':'application/json'});
   const name=decodeURIComponent(u.pathname.endsWith('/')?u.pathname+'index.html':u.pathname),file=path.resolve('_site','.'+name);
   if(!file.startsWith(path.resolve('_site')+path.sep))return route.abort();
   if(/catalog-descriptions-.*\.json$/.test(name)){
    descriptionRequests++;
    if(descriptionRequests===1)return route.fulfill({status:503,body:'Offline QA'});
    const rows=JSON.parse(await fs.readFile(file,'utf8'));rows.find(row=>String(row[0])===searchProductId)[1]+=' qa-tail-characteristic';
    return route.fulfill({json:rows});
   }
   try{await route.fulfill({path:file});}catch{missing.push(name);await route.fulfill({status:404,body:''});}
  });
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error'&&/Content Security Policy|violates the following/i.test(m.text()))errors.push(m.text());});
  await page.goto('http://final.test/',{waitUntil:'networkidle'});
  assert.equal(await page.locator('script[src^="calculator-"]').count(),1,'Atomic calculator bundle');
  assert.equal(await page.locator('#calc-discount-label').innerText(),'Знижка 5%');
  await page.locator('[name="videoIndoor"]').fill('64');
  assert.equal(await page.locator('#calc-discount-label').innerText(),'Знижка 5% + 5% від залишку');
  await page.locator('[name="videoIndoor"]').fill('2');
  assert.equal(await page.locator('#calc-discount-label').innerText(),'Знижка 5%');
  assert.match(await page.locator('#power-discount-label').textContent(),/^Знижка 5%/);
  assert.match(await page.locator('#ajax-discount-label').textContent(),/^Знижка 5%/);
  await page.locator('#send-calculation').click();
  assert.equal(await page.locator('.cw-launch').isVisible(),false,'Widget cannot cover estimate');
  await page.keyboard.press('Escape');
  assert(await page.locator('#quote-modal').isHidden(),'Escape closes estimate');
  assert(await page.locator('#send-calculation').evaluate(el=>el===document.activeElement),'Focus returns to calculator');
  for(const [tab,button] of [['video','send-calculation'],['power','send-power-calculation'],['ajax','send-ajax-calculation']]){
   await page.locator(`[data-calc-tab="${tab}"]`).click();await page.locator('#'+button).click();
   await page.locator('[name="quoteName"]').fill('Тест QA');await page.locator('[name="quotePhone"]').fill('0630000000');
   const before=requests.length;await page.locator('#quote-confirm-form button[type="submit"]').click();
   await page.waitForFunction(()=>!document.querySelector('#quote-confirm-form').dataset.leadBusy);
   assert.equal(requests.length,before+1,tab+' submission');assert.equal(requests.at(-1).source_form,'calculator');
   await page.locator('button[data-close-quote]').click();
  }
  await page.locator('#lead-form [name="name"]').fill('Тест QA');await page.locator('#lead-form [name="phone"]').fill('0630000000');
  await page.locator('#lead-form button[type="submit"]').first().click();
  await page.waitForFunction(()=>!document.querySelector('#lead-form').dataset.leadBusy);assert.equal(requests.at(-1).source_form,'hero');
  for(const name of ['quizObject','quizCameras','quizNight','quizPhoneView']){
   await page.locator('label').filter({has:page.locator(`[name="${name}"]`)}).first().click();await page.locator('#quiz-next').click();
  }
  await page.locator('[name="quizName"]').fill('Тест QA');await page.locator('[name="quizContact"]').fill('0630000000');
  const quizBefore=requests.length;await page.locator('#quiz-next').click();
  await page.waitForFunction(()=>!document.querySelector('#security-quiz').dataset.leadBusy);
  assert.equal(requests.length,quizBefore+1);assert.equal(requests.at(-1).source_form,'quiz');
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.goto('http://final.test/catalog.html',{waitUntil:'networkidle'});
  assert.equal(descriptionRequests,0,'Initial listing does not download full descriptions');
  const cards=page.locator('#product-grid [data-product-id]');
  const schemas=await cards.locator('script[type="application/ld+json"]').evaluateAll(nodes=>nodes.map(n=>JSON.parse(n.textContent)));
  assert.equal(schemas.length,await cards.count());
  for(const schema of schemas){assert.equal(schema['@type'],'Product');assert(schema.name&&schema.url);assert(!('offers' in schema)&&!('availability' in schema));}
  searchProductId=await cards.first().getAttribute('data-product-id');
  const initialCode=(await cards.first().locator('.product-code').innerText()).replace('Код ALT-CAM: ','');
  await page.locator('#catalog-search').fill('qa-tail-characteristic');
  await page.locator('#result-count button').waitFor();
  await page.locator('#result-count button').click();
  await page.waitForFunction(()=>document.querySelector('#result-count').textContent==='Знайдено: 1 товар');
  assert.equal(descriptionRequests,2,'Failed fetch is retried and full-text search works');
  await page.locator('#catalog-search').fill(initialCode);
  await page.waitForFunction(id=>{const rows=[...document.querySelectorAll('#product-grid [data-product-id]')];return rows.length===1&&rows[0].dataset.productId===id;},searchProductId);
  await page.locator('#catalog-search').fill('');
  assert(await page.locator('.catalog-header nav').isVisible(),'Catalog navigation stays available on mobile');
  const selectedId=await page.locator('[data-add]').first().getAttribute('data-add');
  for(let i=0;i<3;i++){await page.locator('[data-add]').nth(i).click();await page.locator('#cart-close').click();}
  await page.reload({waitUntil:'networkidle'});await page.locator('#cart-open').click();
  assert.equal(await page.locator('.cw-launch').isVisible(),false,'Widget cannot cover cart');
  await page.locator('#order-name').fill('Тест QA');await page.locator('#order-phone').fill('0630000000');await page.locator('[name="delivery"][value="pickup"]').check();
  const before=requests.length;await page.locator('#cart-order').click();await page.waitForFunction(()=>!document.querySelector('#checkout-form').dataset.leadBusy);
  assert.equal(requests.length,before+1,'cart submission');assert.equal(requests.at(-1).source_form,'cart');
  await page.waitForFunction(()=>document.querySelector('#order-status').textContent.includes('прийнято'));
  await page.goto('http://final.test/catalog.html?product='+encodeURIComponent(selectedId),{waitUntil:'networkidle'});
  assert(await page.locator('#cart').evaluate(el=>el.classList.contains('is-open')),'Product CTA opens checkout');
  assert.equal(await page.locator('.cart-item').count(),1);
  await page.reload({waitUntil:'networkidle'});
  assert.equal(await page.locator('.cart-item').count(),1,'Reload must not add the product twice');
  await page.keyboard.press('Escape');
  assert(!(await page.locator('#cart').evaluate(el=>el.classList.contains('is-open'))),'Escape closes cart');
  assert.deepEqual(errors,[]);assert.deepEqual(missing,[]);
  results.push({viewport,forms:requests.map(x=>x.source_form),jsErrors:errors,missingLocalResources:missing});await context.close();
 }}finally{await browser.close();}
 await fs.mkdir('outputs/final-qa',{recursive:true});await fs.writeFile('outputs/final-qa/journeys.json',JSON.stringify(results,null,2));console.log(JSON.stringify(results,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});

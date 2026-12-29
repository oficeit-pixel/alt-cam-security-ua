const assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm');
const {chromium}=require('playwright');
(async()=>{
 const base=new URL(process.env.QA_ORIGIN||'http://127.0.0.1:4187/');
 assert.match(base.origin,/^http:\/\/127\.0\.0\.1:\d+$/);
 const c={window:{}};vm.runInNewContext(fs.readFileSync('_site/catalog-data.js','utf8'),c);
 const rows=c.window.ALTCAM_CATALOG.filter(p=>!/^(?:viatec|югторг|yugtorg|nadzor)$/i.test(p.brand||''));
 const groups=new Map();
 for(const row of rows){const key=row.altcam_code.slice(0,7);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);}
 const shared=[...groups].find(([,group])=>group.length>1&&group.every(p=>p.altcam_code.length>7));
 assert(shared,'expected at least one current collision fixture');
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,args:['--no-sandbox']});
 try{
 for(const width of [390,1440]){
  const page=await browser.newPage({viewport:{width,height:900},serviceWorkers:'block'});
  await page.route('**/*',route=>{const req=route.request();return new URL(req.url()).origin===base.origin&&req.method()==='GET'?route.continue():route.abort();});
  await page.goto(new URL('catalog.html',base).href);
  const grid=page.locator('#product-grid'),search=page.getByRole('searchbox',{name:'Пошук товарів'}),status=page.locator('#result-count');
  await grid.locator('article').first().waitFor();
  assert.equal(await grid.locator('article').count(),12);
  const schemas=await grid.locator('script[type="application/ld+json"]').evaluateAll(nodes=>nodes.map(n=>JSON.parse(n.textContent)));
  assert.equal(schemas.length,12);for(const schema of schemas){assert.equal(schema['@type'],'Product');assert(schema.name&&schema.url);assert(!('offers' in schema)&&!('availability' in schema));}
  assert(await grid.getByText('Уточнюйте наявність',{exact:false}).count()>0);
  const sample=rows.find(p=>p.altcam_code.length===7);
  assert(sample);
  async function lookup(query,expected){
   await search.fill(query);
   await page.waitForFunction(ids=>{const cards=[...document.querySelectorAll('#product-grid article')];return cards.length===ids.length&&cards.every(c=>ids.includes(c.dataset.productId));},expected.map(p=>p.id));
   const found=await grid.locator('article').evaluateAll(cards=>cards.map(c=>({id:c.dataset.productId,code:c.querySelector('.product-code').textContent})));
   for(const row of expected)assert(found.some(x=>x.id===row.id&&x.code==='Код ALT-CAM: '+row.altcam_code));
  }
  for(const q of [sample.altcam_code,sample.altcam_code.replaceAll('-','')])await lookup(q,[sample]);
  await lookup(shared[0],shared[1]);await lookup(shared[0].replaceAll('-',''),shared[1]);
  for(const row of shared[1])for(const q of [row.altcam_code,row.altcam_code.replaceAll('-','').toLowerCase()])await lookup(q,[row]);
  for(const row of rows.filter(p=>p.altcam_code_aliases?.length)){
   await lookup(row.altcam_code,[row]);for(const alias of row.altcam_code_aliases)await lookup(alias,[row]);
  }
  await search.fill('Ajax Doorbell graphite');
  const target=rows.find(p=>p.id==='viatec-16852');
  if(target)await grid.locator('article[data-product-id="viatec-16852"]').waitFor();
  await search.fill('немає-такого-qa-20261225');await status.getByText('Знайдено: 0 товарів',{exact:true}).waitFor();
  console.log(width+'px: stable unique codes, shared legacy lookup, full disambiguation, name and empty result OK');
  await page.close();
 }
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

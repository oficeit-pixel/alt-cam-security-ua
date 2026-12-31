import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {INDEX_LIMIT,readWhitelist} from './product-index.mjs';
const out=path.resolve('_site'), seen=new Set();
for(const name of ['pages','products']){
 const map=await fs.readFile(path.join(out,`sitemap-${name}.xml`),'utf8');
 for(const entry of map.matchAll(/<url><loc>(.*?)<\/loc>(?:<lastmod>(.*?)<\/lastmod>)?<\/url>/g)){
  const url=new URL(entry[1]);
  assert.equal(url.origin,'https://alt-cam.net.ua');
  assert(!seen.has(url.href));seen.add(url.href);
  assert(!/admin|blanks|oauth|social-posts|videospheterezhennia/.test(url.pathname));
  if(entry[2])assert(Number.isFinite(Date.parse(entry[2])));
  assert(!url.search&&!url.hash);
  const relative=url.pathname.slice(1)+(url.pathname.endsWith('/')?'index.html':'');
  const html=await fs.readFile(path.join(out,relative),'utf8');
  assert(html.includes(`rel="canonical" href="${url.href}"`),relative);
  assert.match(html,/<title>[^<]+<\/title>/);
  assert.match(html,/<meta[^>]+name="description"[^>]+content="[^"]+"/);
  assert(!/<meta[^>]+content="[^"]*noindex/.test(html),relative);
 }
}
assert(seen.size>10);
const report=JSON.parse(await fs.readFile(path.join(out,'product-seo-report.json'),'utf8'));
const catalogContext={window:{}};
vm.runInNewContext(await fs.readFile(path.join(out,'catalog-data.js'),'utf8'),catalogContext);
const catalogRows=catalogContext.window.ALTCAM_CATALOG;
const codesByRoute=new Map(catalogRows.map(row=>[row.page_url,row.altcam_code]));
assert.equal(catalogRows.length,codesByRoute.size);
assert.equal(new Set(codesByRoute.values()).size,catalogRows.length,'all ALT-CAM codes unique');
assert([...codesByRoute.values()].every(code=>/^\d{3}-\d{3}(?:-[A-F0-9]{6,64})?$/.test(code)));
const productUrls=[...seen].filter(url=>new URL(url).pathname.startsWith('/products/'));
assert.equal(productUrls.length,report.indexed);
assert.equal(report.indexed+report.noindex,report.total);
assert.equal(report.limit,INDEX_LIMIT);
assert(report.indexed<=INDEX_LIMIT&&report.indexed<=report.whitelistCount);
assert.deepEqual(new Set(productUrls),new Set(report.paths.map(route=>'https://alt-cam.net.ua'+route)));
const whitelistUrls=new Set(readWhitelist().map(row=>row.url));
assert(productUrls.every(url=>whitelistUrls.has(url)));
let noindexCount=0;
const productDirectories=await fs.readdir(path.join(out,'products'),{withFileTypes:true});
const routes=productDirectories.filter(entry=>entry.isDirectory());
const archived=new Set(report.archivedPaths||[]);
assert.equal(archived.size,report.archived);
assert.equal(routes.length,report.total+report.archived,'all current and archived routes remain present');
let archiveCount=0;
for(const route of routes){
 const url='https://alt-cam.net.ua/products/'+route.name+'/';
 const html=await fs.readFile(path.join(out,'products',route.name,'index.html'),'utf8');
 assert(html.includes(`rel="canonical" href="${url}"`),url);
 if(archived.has('/products/'+route.name+'/')){
  assert(html.includes('data-product-archive="true"'),url);
  assert(html.includes('content="noindex,follow"'),url);assert(!seen.has(url),url);
  assert(html.includes('href="/catalog.html"'),url);
  assert(!html.includes('"@type":"Product"')&&!html.includes('"offers"')&&!html.includes('href="/catalog.html?product='),url);
  archiveCount++;continue;
 }
 const code=codesByRoute.get('/products/'+route.name+'/');assert(code&&html.includes('Код ALT-CAM: '+code),url);
 assert(html.includes('href="/catalog.html?product='),url);
 if(!seen.has(url)){assert(html.includes('content="noindex,follow"'),url);noindexCount++;}
 else assert(!html.includes('content="noindex,follow"'),url);
}
assert.equal(noindexCount,report.noindex);assert.equal(archiveCount,report.archived);
for(const url of productUrls){
 const html=await fs.readFile(path.join(out,new URL(url).pathname,'index.html'),'utf8');
 const schema=JSON.parse(html.match(/<script type="application\/ld\+json">(.*?)<\/script>/s)[1]);
 assert.equal(schema['@type'],'Product');assert(schema.name&&schema.description);
 assert.equal(schema.offers,undefined);assert.equal(schema.url,url);
}
for(const relative of ['admin.html','admin/index.html','blanks/index.html','tiktok-oauth-callback.html','social-posts/calendar/photo-publications-autopost.html']){
 assert((await fs.readFile(path.join(out,relative),'utf8')).includes('content="noindex,nofollow"'),relative);
}
const robots=await fs.readFile(path.join(out,'robots.txt'),'utf8');
assert(robots.includes('Sitemap: https://alt-cam.net.ua/sitemap.xml'));
assert(!/^Disallow:\s*\/catalog\.html/m.test(robots));
assert(!/^Disallow:\s*\/(?:admin|blanks|tiktok-oauth|social-posts)/m.test(robots));
const catalog=await fs.readFile(path.join(out,'catalog.html'),'utf8');
assert.equal((catalog.match(/rel="canonical"/g)||[]).length,1);
assert(!/href=["'](?:\.\/|\/)?index\.html["']/.test(catalog));
assert(catalog.includes('rel="canonical" href="https://alt-cam.net.ua/catalog.html"'));
assert(catalog.includes('"@type":"CollectionPage"'));assert(!catalog.includes('"@type":"Store"'));
const list=catalog.match(/<section[^>]*id="product-model-index"[\s\S]*?<\/section>/)?.[0];
assert(list,'static indexed model list missing');
assert(list.includes('<details><summary>')&&!list.includes('<details open'),'list must not displace mobile first paint');
assert(catalog.indexOf('id="product-model-index"')>catalog.indexOf('id="product-grid"'));
assert.deepEqual(new Set([...list.matchAll(/href="(\/products\/[a-f0-9]{16}\/)"/g)].map(x=>'https://alt-cam.net.ua'+x[1])),new Set(productUrls));
console.log(`Sitemap audit passed: ${seen.size} existing canonical pages`);

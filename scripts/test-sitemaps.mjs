import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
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
const productUrls=[...seen].filter(url=>new URL(url).pathname.startsWith('/products/'));
assert.equal(productUrls.length,report.indexed);
assert.equal(report.indexed,report.total);
assert.equal(report.limit,null);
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
assert(catalog.includes('rel="canonical" href="https://alt-cam.net.ua/catalog.html"'));
assert(catalog.includes('"@type":"CollectionPage"'));assert(!catalog.includes('"@type":"Store"'));
console.log(`Sitemap audit passed: ${seen.size} existing canonical pages`);

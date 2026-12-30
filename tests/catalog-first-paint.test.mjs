import { readFileSync,statSync } from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';

const out = process.env.ALTCAM_BUILT_DIR || '_site';
const read = file => readFileSync(new URL('../'+out+'/'+file, import.meta.url), 'utf8');
const html = read('catalog.html');

test('catalog inlines its three stylesheets in the existing order, within 28 KB', () => {
  const styles = [...html.matchAll(/<style data-catalog-css="([^"]+)">([\s\S]*?)<\/style>/g)];
  assert.deepEqual(styles.map(s => s[1]), ['catalog.css','service-prices.css','regional-links.css']);
  assert(styles.reduce((bytes,s) => bytes+Buffer.byteLength(s[2]),0) < 28000);
  for (const [, file, css] of styles) assert.equal(css, read(file));
  assert.doesNotMatch(html, /<link[^>]+href="(?:\/)?(?:catalog|service-prices|regional-links)\.css/);
});

test('catalog preserves the static hero and does not block paint on JavaScript', () => {
  assert.match(html, /<section class="catalog-hero">[\s\S]*?<h1>Камери, домофони, Ajax/);
  const scripts = [...html.matchAll(/<script\b(?=[^>]*\bsrc=)[^>]*>/g)].map(m=>m[0]);
  assert(scripts.length>=9 && scripts.every(tag=>/\bdefer\b/.test(tag)));
  const assets = scripts.join('\n');
  assert(assets.indexOf('contacts.js') < assets.indexOf('lead-payload.js'));
  assert(assets.indexOf('lead-payload.js') < assets.search(/catalog-[0-9a-f]{12}\.js/));
  assert.match(html, /<img src="assets\/alt-cam-mark-102\.webp" alt="" aria-hidden="true" width="34" height="40">/);
  assert(statSync(new URL('../'+out+'/assets/alt-cam-mark-102.webp',import.meta.url)).size<15000);
  assert(statSync(new URL('../'+out+'/assets/alt-cam-mark.png',import.meta.url)).isFile());
});

test('mobile listing and admin index preserve public identity, price and image; no eager admin catalog',()=>{
 const jsonFromScript=src=>JSON.parse(src.slice(src.indexOf('=')+1,src.indexOf(';\nwindow.ALTCAM_CATALOG_DESCRIPTIONS=')));
 const previewFile=html.match(/src="(data\/catalog-preview-[a-f0-9]{12}\.js)"/)[1];
 const preview=JSON.parse(read(previewFile).replace(/^window\.ALTCAM_CATALOG_PREVIEW=/,'').replace(/;$/,''));
 const raw=read('catalog-data.js'),compressed=read(preview.src.slice(1));
 const legacy=jsonFromScript(raw),listing=jsonFromScript(compressed);
 assert.equal(legacy.length,listing.length);assert.equal(listing.length,preview.count);
 assert(Buffer.byteLength(compressed)<Buffer.byteLength(raw));
 for(let i=0;i<listing.length;i++){
  const {description:short,...item}=listing[i],{description:long,...old}=legacy[i];
  assert.deepEqual(item,old);assert.equal(short,String(long||'').slice(0,240));
 }
 const admin=read('admin.html'),adminDir=read('admin/index.html');
 for(const markup of [admin,adminDir]){
  assert.doesNotMatch(markup,/<script[^>]+src="(?:\/)?catalog-data\.js/);
  assert.match(markup,/<meta name="altcam-admin-catalog" content="data\/admin-catalog-[a-f0-9]{12}\.json">/);
 }
 const indexPath=admin.match(/name="altcam-admin-catalog" content="([^"]+)"/)[1];
 const indexText=read(indexPath),index=JSON.parse(indexText);
 assert(indexText.length<raw.length*.35);
 assert.equal(index.length,legacy.length);assert.equal(new Set(index.map(p=>p.id)).size,index.length);
 for(let i=0;i<index.length;i++){
  assert.equal(index[i].id,legacy[i].id);assert.equal(index[i].price,legacy[i].price);assert.equal(index[i].code,legacy[i].altcam_code);
 }
});

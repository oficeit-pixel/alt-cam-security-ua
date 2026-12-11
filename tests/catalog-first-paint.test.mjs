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

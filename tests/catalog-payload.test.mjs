import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {catalogPayload} from '../scripts/catalog-payload.mjs';
test('listing preserves identity, prices, images and full descriptions separately',()=>{
 const rows=[{id:'one',name:'Камера',price:1100,images:['https://example.test/a.jpg'],description:'a'.repeat(900)+'PoE'}];
 const original=JSON.stringify(rows),payload=catalogPayload(rows);
 assert.equal(JSON.stringify(rows),original);
 assert.equal(payload.listing[0].description.length,500);
 const compact={window:{}};vm.runInNewContext(payload.fullScript,compact);
 assert.equal(compact.window.ALTCAM_CATALOG[0].description.length,240);
 assert.equal(compact.window.ALTCAM_CATALOG[0].id,'one');assert.equal(compact.window.ALTCAM_CATALOG[0].price,1100);
 assert.equal(payload.listing[0].id,'one');assert.equal(payload.listing[0].price,1100);
 assert.deepEqual(payload.listing[0].images,rows[0].images);
 assert.equal(new Map(JSON.parse(payload.descriptions)).get('one'),rows[0].description);
 assert.equal(catalogPayload(rows).file,payload.file);
 assert.notEqual(catalogPayload([{...rows[0],description:'changed'}]).file,payload.file);
});

test('the independently versioned preview stays small, diverse and keeps IDs/prices',()=>{
 const products=['Камери відеоспостереження','Домофони та викличні панелі','Ajax та охоронна сигналізація']
  .flatMap((category,i)=>Array.from({length:10},(_,n)=>({id:`p-${i}-${n}`,sku:`sku-${i}-${n}`,category,brand:'Test',price:10+n,image:'/img.png',description:'a'.repeat(850)})));
 const hidden={id:'hidden',brand:'Viatec',price:100};
 const p=catalogPayload([...products,hidden]),scope={window:{}};
 vm.runInNewContext(p.preview,scope);
 const boot=scope.window.ALTCAM_CATALOG_PREVIEW;
 assert.equal(boot.featured.length,12);
 assert.equal(boot.count,31);assert.equal(boot.maxPrice,19);assert.equal(boot.src,'/data/'+p.fullFile);
 assert.equal(new Set(boot.featured.map(row=>row.category)).size,3);
 for(const row of boot.featured)assert.equal(row.price,products.find(p=>p.id===row.id).price);
 assert.equal(boot.counts.brands.Test,30);assert.equal(boot.counts.brands.Viatec,undefined);
 assert.equal(catalogPayload([...products,hidden]).previewFile,p.previewFile);
 assert.notEqual(catalogPayload(products).fullFile,p.fullFile);
});

import {legacyProductCode,productCodeMap} from '../scripts/product-public-code.mjs';
test('public codes are unique and deterministic across supplier order and removed products',()=>{
 const a={id:'yugtorg-47339',name:'Панель'},b={id:'yugtorg-45786',name:'Генератор'},c={id:'yugtorg-47401',name:'Камера'};
 assert.equal(legacyProductCode(a.id),'669-101');assert.equal(legacyProductCode(b.id),'669-101');
 const map=productCodeMap([a,b,c]);assert.equal(new Set(map.values()).size,3);
 assert.match(map.get(c.id),/^\d{3}-\d{3}-[A-F0-9]{12}$/);
 assert(map.get(a.id).startsWith('669-101-'));assert(map.get(b.id).startsWith('669-101-'));
 const reordered=productCodeMap([c,b,a]);for(const [id,code] of map)assert.equal(reordered.get(id),code);
 const archived=productCodeMap([a,c],[b.id]);assert.equal(archived.get(a.id),map.get(a.id));
 assert.throws(()=>productCodeMap([a,a]),/Duplicate product ID/);
 const payload=catalogPayload([a,b,c].map(p=>({...p,altcam_code:map.get(p.id)})));
 assert.equal(new Set(payload.listing.map(p=>p.altcam_code)).size,3);
});

test('published short codes and aliases survive added colliding IDs, removal and return',()=>{
 const a={id:'yugtorg-47339',name:'Panel'},b={id:'yugtorg-45786',name:'Generator'};
 const registry={codes:{[a.id]:'669-101'},aliases:{[a.id]:['669-101-ABCDEF']}};
 const first=productCodeMap([a],[],registry),next=productCodeMap([a,b],[],registry);
 assert.equal(first.get(a.id),next.get(a.id));assert.equal(next.get(a.id),'669-101');
 assert.match(next.get(b.id),/^669-101-[A-F0-9]{12}$/);
 assert.equal(productCodeMap([b],[a.id],registry).get(b.id),next.get(b.id));
 assert.equal(productCodeMap([b,a],[],registry).get(b.id),next.get(b.id));
 assert.throws(()=>productCodeMap([b],[],{codes:{[a.id]:'669-101',[b.id]:'669-101'},aliases:{}}),/Duplicate reserved/);
});

test('release registry restores the two changed public codes and reserves their live aliases',async()=>{
 const {readPublicCodeRegistry}=await import('../scripts/product-public-code.mjs');
 const registry=await readPublicCodeRegistry();
 const fixtures=[{id:'viatec-21242',name:'Camera'},{id:'yugtorg-11463',name:'Bracket'}];
 const map=productCodeMap(fixtures,[],registry);
 assert.equal(map.get(fixtures[0].id),'454-607');
 assert.equal(map.get(fixtures[1].id),'674-910');
 assert.deepEqual(registry.aliases[fixtures[0].id],['454-607-1120B6']);
 assert.deepEqual(registry.aliases[fixtures[1].id],['674-910-945597']);
});

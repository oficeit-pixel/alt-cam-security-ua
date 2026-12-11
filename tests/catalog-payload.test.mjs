import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {catalogPayload} from '../scripts/catalog-payload.mjs';
test('listing preserves identity, prices, images and full descriptions separately',()=>{
 const rows=[{id:'one',name:'Камера',price:1100,images:['https://example.test/a.jpg'],description:'a'.repeat(900)+'PoE'}];
 const original=JSON.stringify(rows),payload=catalogPayload(rows);
 assert.equal(JSON.stringify(rows),original);
 assert.equal(payload.listing[0].description.length,500);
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

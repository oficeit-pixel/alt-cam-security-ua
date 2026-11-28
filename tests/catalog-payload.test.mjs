import test from 'node:test';
import assert from 'node:assert/strict';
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

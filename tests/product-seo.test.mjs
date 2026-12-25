import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {selectIndexedProducts,productOffer,productPrice,loadInstallationRates} from '../scripts/product-seo.mjs';
import {buildProductPages,productPath} from '../scripts/build-product-pages.mjs';
import {finalizeSeo} from '../scripts/finalize-seo.mjs';
const good={id:'camera',name:'Камера',category:'Камери відеоспостереження',price:1234.5,description:'Докладний опис обладнання. '.repeat(20),available:true};
test('all public products are indexable regardless of category, price or description length',()=>{
 const items=Array.from({length:350},(_,i)=>({...good,id:`camera-${i}`}));
 items.push({...good,id:'thin',description:'Характеристики уточнюються.'},{...good,id:'free',price:0},{...good,id:'other',category:'Інструменти'});
 assert.equal(selectIndexedProducts(items).size,353);
 assert.deepEqual(selectIndexedProducts(items),selectIndexedProducts([...items].reverse()));
 assert(selectIndexedProducts(items).has('thin'));
 assert(selectIndexedProducts(items).has('free'));
 assert(selectIndexedProducts(items).has('other'));
 assert.equal(selectIndexedProducts([{id:'missing-name'},{name:'missing-id'}]).size,0);
});
test('imported estimates have no Offer even with supplier availability',()=>{
 for(const price of [0,-1,NaN,Infinity,null,'123'])assert.equal(productPrice({...good,price}),null);
 assert.equal(productPrice(good),1234.5);
 for(const available of [true,false,undefined])assert.equal(productOffer({...good,available},'url'),null);

});
test('rendered estimate is labeled; Product has only verified identity fields and no Offer; sitemap matches selection',async()=>{
 const out=await fs.mkdtemp(path.join(os.tmpdir(),'altcam-product-'));
 try{
  const items=[good,{...good,id:'thin',description:'Короткий опис'},{...good,id:'no-price',price:0},{...good,id:'unsafe',name:'</script><script>bad()</script>',price:0}].map(p=>({...p}));
  await buildProductPages(out,items);await finalizeSeo(out);
  const html=await fs.readFile(path.join(out,productPath(good.id),'index.html'),'utf8');
  const schema=JSON.parse(html.match(/<script type="application\/ld\+json">(.*?)<\/script>/s)[1]);
  assert.equal(schema['@type'],'Product');assert.equal(schema.offers,undefined);assert(schema.name.startsWith(good.name));assert(html.includes(schema.name));assert.equal(schema.category,good.category);
  assert(html.includes('Орієнтовна ціна: '+good.price.toLocaleString('uk-UA')+' ₴'));
  assert(html.includes(`${(await loadInstallationRates()).video.indoorCamera.one} ₴`));
  const noPrice=await fs.readFile(path.join(out,productPath('no-price'),'index.html'),'utf8');
  assert(noPrice.includes('"@type":"Product"'));assert(!noPrice.includes('"offers"'));assert(noPrice.includes('Ціна за запитом'));assert(!noPrice.includes('noindex,follow'));
  assert(noPrice.includes('"@type":"HomeAndConstructionBusiness"'));
  const map=await fs.readFile(path.join(out,'sitemap-products.xml'),'utf8');
  assert.equal((map.match(/<url>/g)||[]).length,4);assert(map.includes(productPath(good.id)));
 }finally{await fs.rm(out,{recursive:true,force:true});}
});

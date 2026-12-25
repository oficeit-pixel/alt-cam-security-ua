import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {selectIndexedProducts,productOffer,productPrice,loadInstallationRates} from '../scripts/product-seo.mjs';
import {approvedRecord,selectIndexReport,screenLanguage,nearDuplicate,readWhitelist,INDEX_LIMIT} from '../scripts/product-index.mjs';
import {productCopies} from '../scripts/product-copy.mjs';
import {buildProductPages,productPath} from '../scripts/build-product-pages.mjs';
import {finalizeSeo} from '../scripts/finalize-seo.mjs';
const good={id:'camera',name:'Камера ABC-123',model:'ABC-123',brand:'Ajax',category:'Камери відеоспостереження',image:'https://example.test/camera.jpg',price:1234.5,description:'Ця камера забезпечує чітке зображення під час спостереження за входом до приміщення. Пристрій підтримує віддалений перегляд через мережу. Корпус захищає внутрішні компоненти від пилу, а налаштування дозволяє обрати потрібний режим запису. Обладнання встановлюють відповідно до інструкції виробника.',available:true};
const policy={id:'unlisted',name:'Акумулятор BAT-2',model:'BAT-2',category:'Акумулятори',image:'https://example.test/battery.jpg',description:'Ємність акумулятора відповідає технічним характеристикам виробника. Підключення здійснюють згідно з документацією. Для зберігання обладнання потрібне сухе приміщення. Щоб забезпечити тривалий строк служби, рекомендовано дотримуватися припустимого температурного діапазону та налаштувань заряджання.'};
const rows=(items,ids)=>{const copies=productCopies(items);return ids.map(id=>approvedRecord(items.find(p=>p.id===id),copies.get(id),'Test approval'));};
test('whitelist is bounded, explicit, stable and fails closed on changed content',()=>{
 const items=[good,policy],manifest=rows(items,['camera']);
 assert.deepEqual(selectIndexedProducts(items,manifest),new Set(['camera']));
 assert.deepEqual(selectIndexedProducts([...items].reverse(),manifest),new Set(['camera']));
 assert.equal(selectIndexedProducts([{...good,description:good.description+' Текст змінено.'},policy],manifest).size,0);
 assert.equal(selectIndexReport([{...good,description:good.description+' Текст змінено.'},policy],undefined,manifest).withheld[0].reason,'content_changed');
 assert.deepEqual(selectIndexedProducts(items,[]),new Set());
 assert.throws(()=>selectIndexedProducts(items,Array(INDEX_LIMIT+1).fill(manifest[0])),/at most/);
 assert.throws(()=>selectIndexedProducts(items,[manifest[0],manifest[0]]),/Invalid/);
 assert.throws(()=>selectIndexedProducts(items,[{...manifest[0],url:'https://unrelated.example/'}]),/Invalid/);
 const production=readWhitelist();assert(production.length>0&&production.length<=INDEX_LIMIT);
});
test('gallery angle order is non-substantive; changes to primary image or membership still fail closed',()=>{
 const a='https://example.test/side.jpg',b='https://example.test/back.jpg',c='https://example.test/new.jpg';
 const item={...good,images:[a,b]},manifest=rows([item],['camera']);
 assert.deepEqual(selectIndexedProducts([{...item,images:[b,a],price:99,available:false}],manifest),new Set(['camera']));
 for(const changed of [{...item,image:a,images:[good.image,b]},{...item,images:[a,c]},{...item,images:[a]},{...item,images:[a,b,c]}]){
  assert.equal(selectIndexReport([changed],undefined,manifest).withheld[0].reason,'content_changed');
 }
});
test('short, duplicate, mixed Russian and near duplicate descriptions are not indexed',()=>{
 const duplicate={...good,id:'duplicate',name:'Камера DEF-1',model:'DEF-1',description:good.description.replace(/\./g,'!')};
 const short={...good,id:'thin',name:'Камера X-2',model:'X-2',description:'Характеристики уточнюються.'};
 const mixed={...good,id:'mixed',name:'Камера RUS-321',model:'RUS-321',description:good.description+' Эта модель позволяет выбрать режим.'};
 const russianWithoutExclusiveLetters={...good,id:'mixed2',name:'Камера RUS-322',model:'RUS-322',description:good.description+' Камера позволяет смотреть сигнал и обеспечивает работу.'};
 const near={...good,id:'near',name:'Камера ABC-321',model:'ABC-321',description:good.description.replace('чітке','якісне')+' Додаткові відомості наведено в документації.'};
 assert(screenLanguage(mixed.description));assert.equal(screenLanguage(russianWithoutExclusiveLetters.description),'russian_indicators');
 assert(!screenLanguage(good.description));assert(nearDuplicate(good.description,near.description));
 const duplicated=[good,duplicate,short,mixed,russianWithoutExclusiveLetters];
 const result=selectIndexReport(duplicated,undefined,rows(duplicated,duplicated.map(p=>p.id)));
 assert.equal(result.indexed.size,0);
 assert(result.withheld.some(r=>r.reason==='short_description'));
 assert(result.withheld.some(r=>r.reason==='duplicate_description'));
 assert(result.withheld.some(r=>r.reason==='russian_indicators'));
 const similar=[good,near];const similarReport=selectIndexReport(similar,undefined,rows(similar,['camera','near']));
 assert.deepEqual(similarReport.indexed,new Set(['camera']));assert.equal(similarReport.withheld[0].reason,'near_duplicate');
});
test('imported estimates have no Offer even with supplier availability',()=>{
 for(const price of [0,-1,NaN,Infinity,null,'123'])assert.equal(productPrice({...good,price}),null);
 assert.equal(productPrice(good),1234.5);
 for(const available of [true,false,undefined])assert.equal(productOffer({...good,available},'url'),null);
});
test('only whitelisted products enter sitemap; all routes, canonical and CTA remain accessible',async()=>{
 const out=await fs.mkdtemp(path.join(os.tmpdir(),'altcam-product-'));
 try{
  const items=[good,policy,{...good,id:'thin',name:'Камера THIN-1',model:'THIN-1',description:'Короткий опис'},{...good,id:'no-price',name:'Камера NP-1',model:'NP-1',price:0,description:'Ціна за запитом'},{...good,id:'unsafe',name:'</script><script>bad()</script>',description:'Невідомий товар',price:0}].map(p=>({...p}));
  await buildProductPages(out,items,{whitelist:rows(items,['camera'])});await finalizeSeo(out);
  const html=await fs.readFile(path.join(out,productPath(good.id),'index.html'),'utf8');
  const schema=JSON.parse(html.match(/<script type="application\/ld\+json">(.*?)<\/script>/s)[1]);
  assert.equal(schema['@type'],'Product');assert.equal(schema.offers,undefined);assert(schema.name.startsWith(good.name));assert(html.includes(schema.name));assert.equal(schema.category,good.category);
  assert(html.includes('Орієнтовна ціна: '+good.price.toLocaleString('uk-UA')+' ₴'));
  assert(html.includes(`${(await loadInstallationRates()).video.indoorCamera.one} ₴`));
  const noPrice=await fs.readFile(path.join(out,productPath('no-price'),'index.html'),'utf8');
  assert(noPrice.includes('"@type":"Product"'));assert(!noPrice.includes('"offers"'));assert(noPrice.includes('Ціна за запитом'));assert(noPrice.includes('noindex,follow'));
  assert(noPrice.includes('"@type":"HomeAndConstructionBusiness"'));
  const map=await fs.readFile(path.join(out,'sitemap-products.xml'),'utf8');
  assert.equal((map.match(/<url>/g)||[]).length,1);assert(map.includes(productPath(good.id)));
  for(const item of items){
   const page=await fs.readFile(path.join(out,productPath(item.id),'index.html'),'utf8');
   assert(page.includes(`rel="canonical" href="https://alt-cam.net.ua${productPath(item.id)}"`));
   assert(page.includes(`/catalog.html?product=${encodeURIComponent(item.id)}`));
   assert.equal(page.includes('noindex,follow'),item.id!==good.id);
   assert.equal(map.includes(productPath(item.id)),item.id===good.id);
  }
 }finally{await fs.rm(out,{recursive:true,force:true});}
});

test('archived product routes are preserved without stale sales claims; returning product takes priority',async()=>{
 const out=await fs.mkdtemp(path.join(os.tmpdir(),'altcam-archive-'));
 try{
  await buildProductPages(out,[good],{whitelist:rows([good],['camera']),archive:['gone',good.id]});await finalizeSeo(out);
  const old=await fs.readFile(path.join(out,productPath('gone'),'index.html'),'utf8');
  assert(old.includes('Архівна картка товару'));assert(old.includes('noindex,follow'));assert(old.includes('href="/catalog.html"'));
  assert(old.includes('rel="canonical" href="https://alt-cam.net.ua'+productPath('gone')+'"'));
  assert(!old.includes('"@type":"Product"')&&!old.includes('"offers"')&&!old.includes('?product='));
  const alive=await fs.readFile(path.join(out,productPath(good.id),'index.html'),'utf8');assert(alive.includes('"@type":"Product"'));assert(!alive.includes('data-product-archive'));
  const map=await fs.readFile(path.join(out,'sitemap-products.xml'),'utf8');assert(!map.includes(productPath('gone')));assert(map.includes(productPath(good.id)));
  const report=JSON.parse(await fs.readFile(path.join(out,'product-seo-report.json'),'utf8'));assert.equal(report.total,1);assert.equal(report.archived,1);
 }finally{await fs.rm(out,{recursive:true,force:true});}
});

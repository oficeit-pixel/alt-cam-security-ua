import fs from 'node:fs/promises';
import path from 'node:path';
import {productCopies,cleanProductText} from './product-copy.mjs';
import {productPrice, loadInstallationRates, installationBlock} from './product-seo.mjs';
import {INDEX_LIMIT,productPath,selectIndexReport} from './product-index.mjs';
import {buildArchivedProductRoutes} from './product-route-archive.mjs';
export {productPath};
const text=cleanProductText;
const esc=value=>text(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export async function buildProductPages(out,products,{whitelist,archive=[]}={}){
 const urls=[],seen=new Set(),rates=await loadInstallationRates();
 const copies=productCopies(products),review=selectIndexReport(products,copies,whitelist),indexed=review.indexed;
 await fs.mkdir('outputs/product-seo-audit',{recursive:true});
 await fs.writeFile('outputs/product-seo-audit/index-review.json',JSON.stringify({approved:review.accepted,withheld:review.withheld,screening:review.exclusions,eligible:review.eligible,limit:INDEX_LIMIT},null,2));
 await fs.writeFile('outputs/product-seo-audit/manual-review.json',JSON.stringify(products.flatMap(item=>{
  const reasons=copies.get(item.id).reasons;
  return reasons.length?[{id:item.id,sku:item.sku,name:item.name,reasons}]:[];
 }),null,2));
 for(const item of products){
  if(!item.id||!item.name)continue;
  const route=productPath(item.id);if(seen.has(route))throw Error('Duplicate product URL');seen.add(route);
  item.page_url=route;
  const copy=copies.get(item.id),title=copy.name,url='https://alt-cam.net.ua'+route;
  const images=copy.images;
  const description=copy.source||'Характеристики та сумісність обладнання уточнюйте перед замовленням.';
  const price=productPrice(item), sku=text(item.sku), category=text(item.category);
  const brand=/^(інший виробник|unknown|no.?name)$/i.test(text(item.brand))?'':text(item.brand);
  const schema=JSON.stringify({'@context':'https://schema.org','@type':'Product',name:title,description,
   ...(images.length?{image:images}:{}),...(brand?{brand:{'@type':'Brand',name:brand}}:{}),
   ...(sku?{sku}:{}),...(category?{category}:{}),url}).replace(/</g,'\\u003c');
  const html=`<!doctype html><html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(copy.title)}</title><meta name="description" content="${esc(copy.description)}"><meta property="og:title" content="${esc(copy.title)}"><meta property="og:description" content="${esc(copy.description)}">${images[0]?`<meta property="og:image" content="${esc(images[0])}">`:''}<meta name="twitter:card" content="summary_large_image"><link rel="canonical" href="${url}">${indexed.has(item.id)?'':'<meta name="robots" content="noindex,follow">'}<script type="application/ld+json">${schema}</script><style>body{margin:0;background:#17171a;color:#eee;font:16px/1.6 Arial}main{max-width:1100px;margin:auto;padding:24px}a{color:#fc0}h1{font-size:28px;line-height:1.3}.gallery{display:flex;overflow:auto;gap:16px}.gallery img{height:300px;width:360px;max-width:85vw;object-fit:contain;background:white;border-radius:12px}.cta{display:inline-block;padding:14px;background:#fc0;color:#111;border-radius:8px;text-decoration:none}.description{white-space:pre-wrap;overflow-wrap:anywhere}footer{margin-top:32px}</style></head><body><script src="/analytics.js"></script><main><nav aria-label="Хлібні крихти"><a href="/">ALT-CAM</a> / <a href="/catalog.html">Каталог</a> / <span>${esc(title)}</span></nav><h1>${esc(title)}</h1><p>${esc(brand)}${brand&&category?' · ':''}${esc(category)}${sku?` · Артикул: ${esc(sku)}`:''}${item.altcam_code?` · Код ALT-CAM: ${esc(item.altcam_code)}`:''}</p><div class="gallery">${images.map((src,i)=>`<a href="${esc(src)}" target="_blank" rel="noopener"><img src="${esc(src)}" alt="${esc(title)}${images.length>1?` — фото ${i+1}`: ''}" loading="lazy" width="360" height="300"></a>`).join('')}</div><p class="product-price">${price?`Орієнтовна ціна: ${price.toLocaleString('uk-UA')} ₴ · Уточнюйте наявність`:'Ціна за запитом'}</p><p>Ціну, наявність і продавця підтвердимо до оплати. Гарантія — за законом і умовами продавця</p><details><summary>Докладніше</summary><p>До оплати погоджуємо реквізити продавця, комплектацію, доставку та повернення. <a href="/delivery-and-returns.html">Умови</a>.</p></details><a class="cta" href="/catalog.html?product=${encodeURIComponent(item.id)}">Залишити заявку</a><h2>Опис</h2><p class="description">${esc(description)}</p><h2>Характеристики</h2><ul>${(Array.isArray(item.features)?item.features:[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>${installationBlock(item,rates)}<footer><a href="/delivery-and-returns.html">Доставка та повернення</a> · <a href="/#contacts">Консультація</a></footer></main></body></html>`;
  const dir=path.join(out,route);await fs.mkdir(dir,{recursive:true});await fs.writeFile(path.join(dir,'index.html'),html);urls.push(url);
 }
 const archivedPaths=await buildArchivedProductRoutes(out,products.filter(p=>p.id&&p.name).map(p=>p.id),archive);
 console.log('Product pages:',urls.length,'indexed:',indexed.size,'archived:',archivedPaths.length);
 await fs.writeFile(path.join(out,'product-seo-report.json'),JSON.stringify({total:urls.length,indexed:indexed.size,indexable:indexed.size,noindex:urls.length-indexed.size,limit:INDEX_LIMIT,whitelistCount:review.whitelistCount,archived:archivedPaths.length,archivedPaths,note:'Indexing permitted for reviewed whitelist only; Google index status is not measured here.',paths:products.filter(p=>indexed.has(p.id)).map(p=>p.page_url)},null,2));
}

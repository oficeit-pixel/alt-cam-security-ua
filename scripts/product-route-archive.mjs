import fs from 'node:fs/promises';
import path from 'node:path';
import {productPath} from './product-index.mjs';

// A historical route is not a current offer. Keep the URL without any stale
// name, price, availability, checkout or Product/Offer schema.
export async function readRouteArchive(){
 const parsed=JSON.parse(await fs.readFile(new URL('../data/product-route-archive.json',import.meta.url),'utf8'));
 if(!Array.isArray(parsed)||new Set(parsed).size!==parsed.length||parsed.some(id=>typeof id!=='string'||!id.trim()))throw Error('Invalid archived product IDs');
 return parsed;
}
export async function buildArchivedProductRoutes(out,activeIds,archive){
 const live=new Set(activeIds),rendered=[];
 for(const id of archive){
  if(live.has(id))continue;
  const route=productPath(id),dir=path.join(out,route),url='https://alt-cam.net.ua'+route;
  const html=`<!doctype html><html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Архівна картка товару | ALT-CAM</title><meta name="description" content="Позиція відсутня в актуальному каталозі ALT-CAM. Перегляньте каталог або зверніться за консультацією."><meta name="robots" content="noindex,follow"><link rel="canonical" href="${url}"><style>body{margin:0;background:#17171a;color:#eee;font:16px/1.6 Arial}main{max-width:720px;margin:auto;padding:24px}a{color:#fc0}.cta{display:inline-block;padding:12px;background:#fc0;color:#111;border-radius:8px;text-decoration:none}</style></head><body><main data-product-archive="true"><nav aria-label="Хлібні крихти"><a href="/">ALT-CAM</a> / <a href="/catalog.html">Каталог</a></nav><h1>Архівна картка товару</h1><p>Цієї позиції зараз немає в актуальному каталозі. Ми не можемо підтвердити її наявність чи ціну. Перегляньте актуальні товари або зверніться до менеджера для підбору альтернативи.</p><p><a class="cta" href="/catalog.html">Переглянути каталог</a></p><p><a href="/#contacts">Звернутися за консультацією</a></p></main></body></html>`;
  await fs.mkdir(dir,{recursive:true});
  await fs.writeFile(path.join(dir,'index.html'),html,{flag:'wx'});
  rendered.push(route);
 }
 return rendered;
}

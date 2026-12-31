const fallbackServices=[{id:'service-survey',title:'Обстеження та проєктування',description:'Зони контролю, кабельні траси, живлення та архів.',includes:['Консультація','Схема розміщення','Кошторис']}];
const services=Array.isArray(window.ALTCAM_SERVICES)?window.ALTCAM_SERVICES:fallbackServices;
if(new URLSearchParams(location.search).get('section')==='services') requestAnimationFrame(()=>document.getElementById('services')?.scrollIntoView());
const catalogPreview=window.ALTCAM_CATALOG_PREVIEW;
let fullCatalogReady=Array.isArray(window.ALTCAM_CATALOG), fullCatalogRequest=null;
const publicProducts=rows=>rows.filter(item=>!/^(?:viatec|югторг|yugtorg|nadzor)$/i.test(item.brand||''));
let allProducts=publicProducts(fullCatalogReady?window.ALTCAM_CATALOG:(catalogPreview?.featured||[]));
let allProductsById=new Map(allProducts.map(item=>[String(item.id),item]));
const RECOMMENDED_PRODUCT_IDS=['viatec-6975','viatec-6973','viatec-6974','viatec-2979','viatec-5239','viatec-10624','viatec-11351','viatec-19095','viatec-10170','viatec-4169','viatec-12721','viatec-10255','viatec-12726','viatec-12725','viatec-15423','viatec-16787','viatec-11806','viatec-8110','viatec-11228','viatec-20734','viatec-2367','viatec-2371','viatec-2324','viatec-2369','viatec-2392','viatec-2330','viatec-2331','viatec-11735','viatec-18470','viatec-18474','viatec-21283','viatec-8447','viatec-4453','viatec-12718','viatec-9154','viatec-20816','viatec-17360','viatec-3742','viatec-7867','viatec-7868','viatec-18321','viatec-3055','viatec-1797','viatec-1742','viatec-1781','viatec-3990','viatec-1764','viatec-13636','viatec-13709','viatec-5166','viatec-7255','viatec-18496','viatec-19255','viatec-21187'];
const CATEGORY_LABELS=['Комплекти відеоспостереження','Камери відеоспостереження','Відеореєстратори та накопичувачі','Комплекти домофонії','Домофони та викличні панелі','Системи контролю доступу','Ajax та охоронна сигналізація','Альтернативна енергетика','Літієві акумулятори','Зарядні пристрої','Аксесуари для енергосистем','Акумулятори та елементи живлення','Аварійне електроживлення','Адаптери та блоки живлення','Мережеве обладнання','Кабельна продукція','Кронштейни та монтажні коробки','Аксесуари та витратні матеріали для монтажу','Електрика','Інструменти','Аксесуари для систем безпеки'];
const CATEGORY_GROUPS={video:['Комплекти відеоспостереження','Камери відеоспостереження','Відеореєстратори та накопичувачі'],ajax:['Ajax та охоронна сигналізація'],access:['Комплекти домофонії','Домофони та викличні панелі','Системи контролю доступу'],energy:['Альтернативна енергетика','Літієві акумулятори','Зарядні пристрої','Аксесуари для енергосистем','Акумулятори та елементи живлення','Аварійне електроживлення','Адаптери та блоки живлення'],network:['Мережеве обладнання'],electrical:['Електрика','Інструменти'],install:['Кабельна продукція','Кронштейни та монтажні коробки','Аксесуари та витратні матеріали для монтажу','Аксесуари для систем безпеки']};
const GROUP_DESCRIPTIONS={
  '':['Усе обладнання','Обладнання для відеоспостереження, охорони, контролю доступу, резервного живлення, мереж і професійного монтажу.'],
  video:['Відеоспостереження','Камери, реєстратори, накопичувачі та готові комплекти для будинку, офісу, магазину й промислових об’єктів.'],
  ajax:['Ajax та охоронні системи','Централі, датчики, сирени й аксесуари для комплексного захисту приміщень та дистанційного контролю.'],
  access:['Домофонія та контроль доступу','Домофони, викличні панелі, замки, контролери та готові рішення для керованого входу.'],
  energy:['Енергетика та живлення','ДБЖ, акумулятори, зарядні пристрої, інвертори й сонячне обладнання для стабільної автономної роботи.'],
  network:['Мережеве обладнання','Комутатори, маршрутизатори, точки доступу та компоненти для надійної передачі даних.'],
  electrical:['Електрика та інструмент','Електротехнічні компоненти й професійний інструмент для монтажу та обслуговування систем.'],
  install:['Кабель і монтаж','Кабельна продукція, кронштейни, коробки, конектори та витратні матеріали для акуратного монтажу.']
};
const FILTER_PROFILES={
  video:{filters:['type','resolution','connection','placement','capability','price'],label:'Тип обладнання',types:[['camera','Камери',/камер/i],['recorder','Відеореєстратори',/реєстратор|\bnvr\b|\bdvr\b/i],['kit','Готові комплекти',/комплект/i]]},
  ajax:{filters:['type','price'],label:'Тип пристрою',types:[['hub','Централі',/централ|\bhub\b/i],['detector','Датчики',/датчик|detector|protect/i],['siren','Сирени',/сирен/i],['control','Керування',/брелок|клавіатур|button|spacecontrol/i]]},
  access:{filters:['type','connection','capability','price'],label:'Тип обладнання',types:[['intercom','Домофони',/домофон|монітор/i],['panel','Викличні панелі',/викличн|вызывн|door station/i],['lock','Замки',/замок|ригель/i],['controller','Контролери та зчитувачі',/контролер|зчитувач|считывател/i]]},
  energy:{filters:['type','capability','price'],label:'Тип живлення',types:[['ups','ДБЖ / UPS',/\bups\b|\bдбж\b|безперебійн/i],['battery','Акумулятори',/акумулятор|батаре/i],['inverter','Інвертори',/інвертор|инвертор/i],['charger','Зарядні пристрої',/зарядн/i],['solar','Сонячне обладнання',/соняч|solar|фотоелектр/i]]},
  network:{filters:['type','connection','price'],label:'Тип мережевого пристрою',types:[['switch','Комутатори',/комутатор|switch/i],['router','Маршрутизатори',/маршрутизатор|router/i],['access-point','Точки доступу',/точк.{0,8}доступ|access point/i],['converter','Медіаконвертери',/медіаконвертер|media converter/i]]},
  electrical:{filters:['type','price'],label:'Тип продукції',types:[['tool','Інструменти',/інструмент|викрут|кліщ|тестер|дрил|перфоратор/i],['protection','Захисна автоматика',/автомат|реле|захист|узо/i],['electrical','Електричні компоненти',/розетк|вимикач|клем|контактор/i]]},
  install:{filters:['type','placement','price'],label:'Тип монтажного матеріалу',types:[['twisted','Вита пара',/вит.{0,3}пар|utp|ftp|cat\.?\s*[5-8]/i],['coaxial','Коаксіальний кабель',/коаксі|rg[- ]?\d/i],['signal','Сигнальний кабель',/сигнальн/i],['bracket','Кронштейни та коробки',/кронштейн|коробк/i],['connector','Конектори',/конектор|роз.?єм|rj[- ]?45/i],['consumable','Витратні матеріали',/стяжк|ізолент|дюбел|гофр|термоусад/i]]}
};
const CONTEXT_OPTIONS={
  video:{connection:[['poe','PoE'],['wifi','Wi‑Fi'],['analog','Аналогове']],capability:[['night','Нічне бачення / ІЧ'],['audio','Аудіо / мікрофон'],['storage','Карта пам’яті / накопичувач']]},
  access:{connection:[['poe','PoE'],['wifi','Wi‑Fi']],capability:[['audio','Двостороннє аудіо'],['touch','Сенсорне керування']]},
  energy:{capability:[['backup','Резервне живлення'],['solar','Сонячна енергетика']]},
  network:{connection:[['poe','Підтримка PoE'],['wifi','Wi‑Fi']]}
};
const recommendedRank=new Map(RECOMMENDED_PRODUCT_IDS.map((id,index)=>[id,index]));
const compareUkrainian=new Intl.Collator('uk').compare;
const identity=item=>String(item.sku||item.id||item.slug||`${item.brand}|${item.model||item.name}`).trim().toLowerCase();
function publicCategory(item){return CATEGORY_LABELS.includes(item.category)?item.category:'Аксесуари для систем безпеки';}
function prepareProducts(rows,rank){
  const ranked=rank?[...rows].sort((a,b)=>(recommendedRank.get(String(a.id))??99999)-(recommendedRank.get(String(b.id))??99999)||compareUkrainian(String(a.name),String(b.name))):rows;
  const seen=new Set(), result=[];
  for(const item of ranked){
    const key=identity(item);
    if(key&&!seen.has(key)){
      seen.add(key);item.publicCategory=publicCategory(item);item.recommendationOrder=result.length;result.push(item);
    }
  }
  return result;
}
let products=prepareProducts(allProducts,fullCatalogReady);
const API=(window.ALTCAM_CONTACTS?.apiBase||'https://alt-cam-crm-api.onrender.com').replace(/\/$/,''),TELEGRAM='https://t.me/AltCamSecurityUaBot';
const CONTACTS=window.ALTCAM_CONTACTS||{};
const catalogPhone=document.querySelector('.js-catalog-phone');
const catalogTelegram=document.querySelector('.js-catalog-telegram');
if(CONTACTS.phone){catalogPhone.hidden=false;catalogPhone.href=`tel:${CONTACTS.phone}`;catalogPhone.textContent=CONTACTS.phoneLabel||CONTACTS.phone;}
if (catalogTelegram) catalogTelegram.href=CONTACTS.consultantUrl || TELEGRAM;
catalogPhone?.addEventListener('click',()=>track('click_phone',{location:'catalog_header'}));
catalogTelegram?.addEventListener('click',()=>track('click_telegram',{location:'catalog_header'}));
let sessionId=String(Date.now());try{sessionId=localStorage.getItem('altcam-session')||sessionId;localStorage.setItem('altcam-session',sessionId);}catch{}
let publicPrices={},cart=window.AltcamCart.read(),visibleCount=12,activeGroup='';
const $=selector=>document.querySelector(selector),grid=$('#product-grid'),search=$('#catalog-search'),category=$('#category-filter'),brand=$('#brand-filter'),sort=$('#sort-filter'),resolution=$('#resolution-filter'),connection=$('#connection-filter'),placement=$('#placement-filter'),capability=$('#capability-filter'),price=$('#price-filter'),loadMore=$('#load-more');
const typeField=document.createElement('fieldset');typeField.dataset.filter='type';typeField.innerHTML='<legend id="type-filter-label">Тип обладнання</legend><select id="type-filter" aria-labelledby="type-filter-label"><option value="">Усі типи</option></select>';brand.closest('label').after(typeField);const type=$('#type-filter');
resolution.closest('fieldset').dataset.filter='resolution';connection.closest('fieldset').dataset.filter='connection';placement.closest('fieldset').dataset.filter='placement';capability.closest('fieldset').dataset.filter='capability';price.closest('fieldset').dataset.filter='price';
const priceField=price.closest('fieldset'),catalogMaxPrice=Math.max(10000,Math.ceil((catalogPreview?.maxPrice||products.reduce((max,item)=>Math.max(max,Number(item.price)||0),0))/1000)*1000);price.hidden=true;priceField.insertAdjacentHTML('beforeend',`<div class="price-range"><div class="price-inputs"><label>Від<input id="price-from" type="number" min="0" max="${catalogMaxPrice}" step="0.01" value="0"></label><label>До<input id="price-to" type="number" min="0" max="${catalogMaxPrice}" step="0.01" value="${catalogMaxPrice}"></label></div><div class="range-sliders"><input id="price-from-range" type="range" min="0" max="${catalogMaxPrice}" step="0.01" value="0" aria-label="Мінімальна ціна"><input id="price-to-range" type="range" min="0" max="${catalogMaxPrice}" step="0.01" value="${catalogMaxPrice}" aria-label="Максимальна ціна"></div></div>`);const priceFrom=$('#price-from'),priceTo=$('#price-to'),priceFromRange=$('#price-from-range'),priceToRange=$('#price-to-range');
const entityDecoder=document.createElement('textarea');
const cleanCache=new Map();
const clean=value=>{const source=String(value||'');if(cleanCache.has(source))return cleanCache.get(source);let text=source;if(/[&<>]/.test(source)){entityDecoder.innerHTML=source;text=entityDecoder.value;}const result=text.replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();if(cleanCache.size<40000)cleanCache.set(source,result);return result;};
function inferFeatures(item){const text=clean(`${item.model||''} ${item.name} ${item.description}`),patterns=[/\b\d+(?:[.,]\d+)?\s*(?:Мп|MP)\b/ig,/\b(?:ІЧ|IR)\s*(?:до\s*)?\d+\s*м\b/ig,/\bIP\d{2}\b/ig,/\b(?:PoE|Wi[‑-]?Fi|HDCVI|HD[‑-]?TVI|AHD|ONVIF|ColorVu|AcuSense|Jeweller)\b/ig];return[...new Set(patterns.flatMap(pattern=>text.match(pattern)||[]))].slice(0,3);}
const featuresOf=item=>Array.isArray(item.features)&&item.features.length?item.features:inferFeatures(item);
const money=value=>new Intl.NumberFormat('uk-UA',{maximumFractionDigits:0}).format(value)+' ₴';
const searchTextCache=new WeakMap();
const normalizeSearch=value=>String(value).normalize('NFKC').toLowerCase().replace(/[‐‑‒–—−]/g,'-').replace(/[’‘ʼ`]/g,"'").replace(/\s+/g,' ').trim();
const textOf=item=>{if(!searchTextCache.has(item))searchTextCache.set(item,clean([item.name,item.model,item.brand,item.sku,item.id,item.description,...featuresOf(item)].join(' ')).toLowerCase());return searchTextCache.get(item);};
function matchesSearch(item,terms){const text=normalizeSearch(textOf(item));return terms.every(term=>text.includes(term));}
function populateCategories(){
  const selected=category.value, counts=new Map();
  if(fullCatalogReady)products.forEach(p=>counts.set(p.publicCategory,(counts.get(p.publicCategory)||0)+1));
  else for(const label of Object.keys(catalogPreview?.counts?.categories||{}))counts.set(publicCategory({category:label}),true);
  category.options.length=1;
  for(const label of CATEGORY_LABELS)if(counts.has(label))category.add(new Option(fullCatalogReady?`${label} (${counts.get(label)})`:label,label));
  category.value=Array.from(category.options).some(o=>o.value===selected)?selected:'';
}
populateCategories();
function scopedProducts(){return products.filter(item=>(!activeGroup||CATEGORY_GROUPS[activeGroup]?.includes(item.publicCategory))&&(!category.value||item.publicCategory===category.value));}
function refreshBrands(){const selected=brand.value,counts=new Map();if(fullCatalogReady)scopedProducts().forEach(item=>{if(item.brand)counts.set(item.brand,(counts.get(item.brand)||0)+1);});else for(const [name,count] of Object.entries(catalogPreview?.counts?.brands||{}))counts.set(name,count);brand.innerHTML='<option value="">Усі виробники</option>';[...counts.entries()].filter(([value,count])=>count>=9||value===selected).sort(([a],[b])=>compareUkrainian(a,b)).forEach(([value,count])=>brand.add(new Option(fullCatalogReady?`${value} (${count})`:value,value)));brand.value=[...brand.options].some(option=>option.value===selected)?selected:'';}
refreshBrands();
function track(event,data={}){if(!window.altcamAnalyticsAllowed?.())return;window.altcamAnalytics?.(event,data);const {lead_receipt,...internalData}=data;fetch(API+'/api/analytics',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({event,session_id:sessionId,page:location.pathname,data:internalData}),keepalive:true}).catch(()=>{});}
const viewedProducts=new Set();
const productObserver='IntersectionObserver' in window?new IntersectionObserver(entries=>entries.forEach(entry=>{if(entry.isIntersecting){const id=entry.target.dataset.productId;if(id&&!viewedProducts.has(id)){viewedProducts.add(id);track('product_view',{id});}productObserver.unobserve(entry.target);}}),{threshold:.55}):null;
function observeProducts(){document.querySelectorAll('[data-product-id]').forEach(card=>{if(productObserver&&!viewedProducts.has(card.dataset.productId))productObserver.observe(card);});}
function currentGroup(){if(activeGroup)return activeGroup;return Object.keys(CATEGORY_GROUPS).find(group=>CATEGORY_GROUPS[group].includes(category.value))||'';}
// A zero limit is a real price bound, not an empty field.
function priceBound(input, fallback){
  const value=input.valueAsNumber;
  return Number.isFinite(value)?Math.min(catalogMaxPrice,Math.max(0,value)):fallback;
}
function matchesAdvanced(item){const text=type.value||resolution.value||connection.value||placement.value||capability.value?textOf(item):'',amount=Number(publicPrices[item.id]||item.price||0),profile=FILTER_PROFILES[currentGroup()],min=priceBound(priceFrom,0),max=priceBound(priceTo,catalogMaxPrice);if(type.value&&profile&&!profile.types.find(option=>option[0]===type.value)?.[2].test(text))return false;if(resolution.value&&!new RegExp(`\\b${resolution.value}\\s*(мп|mp)\\b`,'i').test(text))return false;if(connection.value==='poe'&&!/\bpoe\b/i.test(text))return false;if(connection.value==='wifi'&&!/wi[‑-]?fi/i.test(text))return false;if(connection.value==='analog'&&!/(hdcvi|hdtvi|hd-tvi|ahd|аналог)/i.test(text))return false;if(placement.value==='outdoor'&&!/(вулич|зовніш|ip6[5-9]|outdoor)/i.test(text))return false;if(placement.value==='indoor'&&!/(внутріш|приміщ|indoor)/i.test(text))return false;if(capability.value==='night'&&!/(нічн|інфрачерв|\bіч\b|\bir\b)/i.test(text))return false;if(capability.value==='audio'&&!/(мікрофон|аудіо|audio|динамік)/i.test(text))return false;if(capability.value==='storage'&&!/(micro\s*sd|карта пам|\bhdd\b|\bssd\b|накопичувач)/i.test(text))return false;if(capability.value==='backup'&&!/(\bups\b|\bдбж\b|безперебійн|резервн)/i.test(text))return false;if(capability.value==='solar'&&!/(соняч|solar|\bmppt\b|\bpwm\b)/i.test(text))return false;if(capability.value==='touch'&&!/(сенсорн|touch)/i.test(text))return false;if((min>0||max<catalogMaxPrice)&&(!amount||amount<min||amount>max))return false;return true;}
function matchesContextOption(text,key,value){const patterns={connection:{poe:/\bpoe\b/i,wifi:/wi[‑-]?fi/i,analog:/(hdcvi|hdtvi|hd-tvi|ahd|аналог)/i},capability:{night:/(нічн|інфрачерв|\bіч\b|\bir\b)/i,audio:/(мікрофон|аудіо|audio|динамік)/i,storage:/(micro\s*sd|карта пам|\bhdd\b|\bssd\b|накопичувач)/i,backup:/(\bups\b|\bдбж\b|безперебійн|резервн)/i,solar:/(соняч|solar|\bmppt\b|\bpwm\b)/i,touch:/(сенсорн|touch)/i}};return patterns[key]?.[value]?.test(text)||false;}
function fillContextSelect(select,scopeKey,options,placeholder,key,scope){if(select.dataset.profile===scopeKey)return;select.dataset.profile=scopeKey;select.innerHTML='';select.add(new Option(placeholder,''));(options||[]).forEach(([value,label])=>{const count=scope.filter(item=>matchesContextOption(textOf(item),key,value)).length;if(count)select.add(new Option(`${label} (${count})`,value));});}
function renderCategoryIntro(){const group=currentGroup(),fallback=GROUP_DESCRIPTIONS[group]||GROUP_DESCRIPTIONS[''],selected=category.value,title=selected||fallback[0],description=selected?`Добірка «${selected}» із актуального асортименту ALT-CAM. Показані лише параметри, доречні для цієї категорії.`:fallback[1];$('#category-intro').innerHTML=`<b>${title}</b>${description}`;refreshBrands();const profile=FILTER_PROFILES[group],visible=new Set(profile?.filters||['price']),scopeKey=`${group}|${selected}`,scope=scopedProducts();document.querySelectorAll('.filter-sidebar [data-filter]').forEach(field=>{field.hidden=!visible.has(field.dataset.filter);if(field.hidden)field.querySelector('select').value='';});if(type.dataset.profile!==scopeKey){type.dataset.profile=scopeKey;type.innerHTML='<option value="">Усі типи</option>';if(profile){$('#type-filter-label').textContent=profile.label;profile.types.forEach(([value,label,pattern])=>{const count=scope.filter(item=>pattern.test(textOf(item))).length;if(count)type.add(new Option(`${label} (${count})`,value));});}}const options=CONTEXT_OPTIONS[group]||{};fillContextSelect(connection,scopeKey,options.connection,'Будь-яке','connection',scope);fillContextSelect(capability,scopeKey,options.capability,'Будь-яка','capability',scope);}
// Supplier prices and stock are reference data, not a confirmed public offer.
function productSchema(item){
 const name=clean(`${item.name||''} ${item.model||''}`),brand=clean(item.brand),sku=clean(item.sku),category=clean(item.category),description=clean(item.description);
 if(!name)return '';
 const images=productImages(item).flatMap(src=>{try{const url=new URL(src,'https://alt-cam.net.ua/');return url.protocol==='https:'?[url.href]:[];}catch{return [];}});
 return JSON.stringify({'@context':'https://schema.org','@type':'Product',name,
  ...(images.length?{image:images}:{}),...(brand&&brand!=='ALT-CAM'?{brand:{'@type':'Brand',name:brand}}:{}),
  ...(sku?{sku}:{}),...(category?{category}:{}),...(description?{description}:{}),
  ...(/^\/products\/[a-f0-9]{16}\/$/.test(item.page_url||'')?{url:'https://alt-cam.net.ua'+item.page_url}:{})}).replace(/</g,'\\u003c');
}
function productImages(item){return[...new Set([item.image,...(Array.isArray(item.images)?item.images:[])].map(clean).filter(Boolean))];}
function productGallery(item,title,modal=false){const images=productImages(item);if(!images.length)return'<div class="product-placeholder"><span>▣</span>Фото незабаром</div>';const thumbs=images.length>1?`<div class="product-thumbs">${images.map((url,index)=>`<button type="button" data-gallery-image="${url}" aria-label="Фото ${index+1}" class="${index?'':'is-active'}"><img src="${url}" alt="" loading="lazy"></button>`).join('')}</div>`:'';return`<div class="${modal?'product-modal-gallery':'product-card-gallery'}"><img class="product-main-image" src="${images[0]}" alt="${title}" loading="lazy">${thumbs}</div>`;}
function shortDescription(item){const text=clean(item.description),name=clean(`${item.name||''} ${item.model||''}`).toLowerCase();let fragments=text.split(/[;●\n]/).map(clean).filter(Boolean).filter((value,index,list)=>list.findIndex(other=>other.toLowerCase()===value.toLowerCase())===index).filter(value=>!name.includes(value.toLowerCase()));const result=fragments.slice(0,2).join(' · ')||clean(featuresOf(item).slice(0,3).join(' · '))||'Характеристики уточнюйте в інженера ALT-CAM.';return result.length>150?`${result.slice(0,147).replace(/\s+\S*$/,'')}…`:result;}
function internalCode(item){if(/^\d{3}-\d{3}(?:-[A-F0-9]{6,64})?$/.test(item.altcam_code||''))return item.altcam_code;let hash=2166136261;for(const char of String(item.id||item.sku||item.name)){hash^=char.charCodeAt(0);hash=Math.imul(hash,16777619);}const digits=String(100000+(hash>>>0)%900000);return`${digits.slice(0,3)}-${digits.slice(3)}`;}
function hoverFeatures(item){const values=[...featuresOf(item)];if(values.length<4)values.push(...clean(item.description).split(/[;●.]/));return[...new Set(values.map(clean).filter(value=>value.length>2&&value.length<90))].slice(0,6);}
// Supplier snapshots are not a real-time stock guarantee; match static product pages.
function availability(item){return{label:'Уточнюйте наявність',className:'is-order'};}
function productWord(count){const lastTwo=count%100,last=count%10;if(lastTwo>=11&&lastTwo<=14)return'товарів';if(last===1)return'товар';if(last>=2&&last<=4)return'товари';return'товарів';}
let descriptionsLoaded=fullCatalogReady&&!window.ALTCAM_CATALOG_DESCRIPTIONS, descriptionsRequest=null;
function ensureFullCatalog(){
  if(fullCatalogReady)return Promise.resolve();
  if(fullCatalogRequest)return fullCatalogRequest;
  fullCatalogRequest=new Promise((resolve,reject)=>{
    const script=document.createElement('script');
    const fail=()=>{clearTimeout(timer);script.remove();reject(new Error('Catalog listing unavailable'));};
    const timer=setTimeout(fail,25000);
    script.src=catalogPreview?.src||'catalog-data.js';
    script.onerror=fail;
    script.onload=()=>{
      if(!Array.isArray(window.ALTCAM_CATALOG)||(catalogPreview&&window.ALTCAM_CATALOG.length!==catalogPreview.count)){fail();return;}
      clearTimeout(timer);script.remove();
      allProducts=publicProducts(window.ALTCAM_CATALOG);
      allProductsById=new Map(allProducts.map(item=>[String(item.id),item]));
      products=prepareProducts(allProducts,true);
      fullCatalogReady=true;
      descriptionsLoaded=!window.ALTCAM_CATALOG_DESCRIPTIONS;
      populateCategories();
      window.AltcamUpdateCanonical?.(window.ALTCAM_CATALOG);
      resolve();
    };
    document.head.append(script);
  }).finally(()=>{fullCatalogRequest=null;});
  return fullCatalogRequest;
}
// Warm the HTTP cache only on a fast connection, without parsing the full listing on first paint.
function prefetchCatalog(){
  const net=navigator.connection;
  // Do not silently download the full listing on a phone, even on 4G.
  if(matchMedia('(max-width:760px)').matches||matchMedia('(pointer:coarse)').matches)return;
  if(!catalogPreview?.src||fullCatalogReady||fullCatalogRequest||document.hidden||!net||net.saveData||net.effectiveType!=='4g')return;
  const link=document.createElement('link');link.rel='prefetch';link.as='script';link.href=catalogPreview.src;document.head.append(link);
}
function loadDescriptions(){
  if(descriptionsLoaded)return Promise.resolve();
  if(descriptionsRequest)return descriptionsRequest;
  descriptionsRequest=(async()=>{
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);
    try{
      const response=await fetch(window.ALTCAM_CATALOG_DESCRIPTIONS,{signal:controller.signal});
      if(!response.ok)throw new Error('Catalog descriptions unavailable');
      const rows=await response.json();
      if(!Array.isArray(rows)||rows.length!==window.ALTCAM_CATALOG.length)throw new Error('Incomplete catalog descriptions');
      const map=new Map(rows);
      if(window.ALTCAM_CATALOG.some(p=>typeof map.get(p.id)!=='string'))throw new Error('Invalid catalog descriptions');
      window.ALTCAM_CATALOG.forEach(p=>{p.description=map.get(p.id);searchTextCache.delete(p);});
      cleanCache.clear();descriptionsLoaded=true;
    }finally{clearTimeout(timer);}
  })().finally(()=>{descriptionsRequest=null;});
  return descriptionsRequest;
}
const mobileCatalog=matchMedia('(max-width:700px)'), catalogSection=$('#products'), heroSection=$('.catalog-hero');
const desktopCatalogAnchor=document.createComment('catalog desktop position');catalogSection.before(desktopCatalogAnchor);
const filterPane=$('#catalog-filters'),filterToggle=$('#mobile-filter-toggle'),filterApply=$('#mobile-filter-apply');
function syncMobileCatalog(){
  // Reorder the actual DOM, not only CSS, so reading and keyboard order agree.
  if(mobileCatalog.matches)heroSection.after(catalogSection);else desktopCatalogAnchor.after(catalogSection);
  $('#category-details').open=!mobileCatalog.matches;
}
function setFiltersOpen(open){filterPane.classList.toggle('mobile-open',open);filterToggle.setAttribute('aria-expanded',String(open));}
function countActiveFilters(){const count=[category,brand,type,resolution,connection,placement,capability].filter(x=>x.value).length+Number(priceBound(priceFrom,0)>0||priceBound(priceTo,catalogMaxPrice)<catalogMaxPrice);filterToggle.textContent='Фільтри'+(count?' ('+count+')':'');}
filterToggle.addEventListener('click',()=>setFiltersOpen(filterToggle.getAttribute('aria-expanded')!=='true'));
filterApply.addEventListener('click',()=>{setFiltersOpen(false);filterToggle.focus({preventScroll:true});});
mobileCatalog.addEventListener('change',syncMobileCatalog);syncMobileCatalog();
let pendingCatalogRender=false;
function codeInfo(value){
 const match=/^(\d{3})[-–— ]?(\d{3})(?:[-–— ]?([a-f0-9]{6,64}))?$/i.exec(value);
 if(!match)return null;
 const code=match[1]+'-'+match[2]+(match[3]?'-'+match[3].toUpperCase():'');
 return {code,suffixed:!!match[3]};
}
function hasCodeMatch(info){
 if(!info||!fullCatalogReady)return false;
 return allProducts.some(p=>internalCode(p)===info.code||(p.altcam_code_aliases||[]).includes(info.code)||(!info.suffixed&&internalCode(p).slice(0,7)===info.code));
}
function requiresDescriptions(){
 if(type.value||resolution.value||connection.value||placement.value||capability.value)return true;
 const q=search.value.trim();if(!q)return false;
 const info=codeInfo(q);
 return !info||(fullCatalogReady&&!hasCodeMatch(info));
}
function renderProducts(){
  countActiveFilters();
  const needsDescriptions=requiresDescriptions();
  const hasPriceFilter=priceBound(priceFrom,0)>0||priceBound(priceTo,catalogMaxPrice)<catalogMaxPrice;
  const needsFull=!!search.value.trim()||needsDescriptions||hasPriceFilter||activeGroup||category.value||brand.value||sort.value!=='featured'||visibleCount>12||!catalogPreview;
  if((!fullCatalogReady&&needsFull)||(fullCatalogReady&&!descriptionsLoaded&&needsDescriptions)){
    if(pendingCatalogRender)return;
    pendingCatalogRender=true;grid.setAttribute('aria-busy','true');
    const status=$('#result-count');
    status.textContent='Завантажуємо повний каталог…';
    ensureFullCatalog().then(()=>requiresDescriptions()?loadDescriptions():undefined).then(()=>{
      pendingCatalogRender=false;renderProducts();
    }).catch(()=>{
      pendingCatalogRender=false;grid.removeAttribute('aria-busy');
      status.textContent='Не вдалося завантажити дані каталогу. ';
      const retry=document.createElement('button');retry.type='button';retry.textContent='Повторити';retry.onclick=renderProducts;status.append(retry);
    });return;
  }
  grid.hidden=false;grid.removeAttribute('aria-busy');
  renderCategoryIntro();
  const query=normalizeSearch(search.value),searchTerms=query.split(' ').filter(Boolean);
  const codeQuery=/^(\d{3})[-–— ]?(\d{3})(?:[-–— ]?([a-f0-9]{6,64}))?$/.exec(query);
  const publicCode=codeQuery?codeQuery[1]+'-'+codeQuery[2]+(codeQuery[3]?'-'+codeQuery[3].toUpperCase():''):'';
  // Exact full code takes precedence; a legacy shared code deliberately shows
  // all matching current products instead of guessing which one was intended.
  const exactCodeMatches=fullCatalogReady&&publicCode?allProducts.filter(item=>internalCode(item)===publicCode||(item.altcam_code_aliases||[]).includes(publicCode)):[];
  const codeMatches=exactCodeMatches.length?exactCodeMatches:fullCatalogReady&&publicCode&&!codeQuery[3]?allProducts.filter(item=>internalCode(item).slice(0,7)===publicCode):[];
  for(const item of codeMatches){item.publicCategory=publicCategory(item);item.recommendationOrder??=99999;}
  const candidates=codeMatches.length?codeMatches:products;
  let list=fullCatalogReady?candidates.filter(item=>(!activeGroup||(CATEGORY_GROUPS[activeGroup]||[]).includes(item.publicCategory))&&(!category.value||item.publicCategory===category.value)&&(!brand.value||item.brand===brand.value)&&(!query||codeMatches.length>0||matchesSearch(item,searchTerms))&&matchesAdvanced(item)):products;
  if(sort.value==='name')list.sort((a,b)=>compareUkrainian(clean(`${a.name} ${a.model||''}`),clean(`${b.name} ${b.model||''}`)));
  else if(sort.value==='price-asc')list.sort((a,b)=>(Number(publicPrices[a.id]||a.price)||Infinity)-(Number(publicPrices[b.id]||b.price)||Infinity));
  else if(sort.value==='price-desc')list.sort((a,b)=>(Number(publicPrices[b.id]||b.price)||0)-(Number(publicPrices[a.id]||a.price)||0));
  else if(fullCatalogReady){
    const priced=list.map(item=>Number(publicPrices[item.id]||item.price)||0).filter(Boolean).sort((a,b)=>a-b),median=priced.length?priced[Math.floor(priced.length/2)]:0;
    list=list.map(item=>{
      const amount=Number(publicPrices[item.id]||item.price)||0;
      const quality=(productImages(item).length?4:0)+(clean(item.description).length>60?2:0)+(featuresOf(item).length?2:0)+(availability(item).className?0:2);
      return {item,score:quality-(amount&&median?Math.abs(Math.log(amount/median)):4)};
    }).sort((a,b)=>b.score-a.score||a.item.recommendationOrder-b.item.recommendationOrder).map(row=>row.item);
  }
  $('#result-count').textContent=fullCatalogReady?`Знайдено: ${list.length} ${productWord(list.length)}`:'Добірка обладнання · шукайте по всьому каталогу';
  const visible=list.slice(0,visibleCount);
  grid.innerHTML=visible.length?visible.map(item=>{
    const amount=Number(publicPrices[item.id]||item.price||0);
    const title=clean(`${item.name}${item.model?` ${item.model}`:''}`);
    const image=productGallery(item,title);
    const details=hoverFeatures(item),stock=availability(item),code=internalCode(item),schema=productSchema(item);
    const detailItems=(details.length?details:['Точні параметри підкаже інженер ALT-CAM']).map(value=>`<li>${value}</li>`).join('');
    return`<article class="product-card" tabindex="0" data-product-id="${clean(item.id)}"><div class="product-image">${image}</div><div class="product-copy"><span class="product-brand">${clean(item.brand||'ALT-CAM')}</span><span class="product-code">Код ALT-CAM: ${code}</span><h3 title="${title}">${title}</h3><p class="product-summary">${shortDescription(item)}</p><strong class="product-price">${amount?'від '+money(amount):'Ціна за запитом'}</strong><span class="availability ${stock.className}">● ${stock.label}</span><span class="product-trust">✓ Підбір і супровід ALT-CAM</span><div class="product-actions"><button class="price-button" data-consult="${item.id}">Отримати точну ціну</button><button class="add-button" data-add="${item.id}">У кошик</button></div><button class="product-more" data-details="${item.id}">Докладніше</button>${schema?`<script type="application/ld+json">${schema}</script>`:''}</div><aside class="product-hover-panel"><b>Характеристики</b><ul>${detailItems}</ul><small>Перевіримо сумісність із вашою системою перед замовленням.</small></aside></article>`;
  }).join(''):'<div class="no-results"><b>Нічого не знайдено.</b><br>Скиньте фільтри або напишіть інженеру — підберемо аналог.</div>';
  loadMore.hidden=fullCatalogReady&&visible.length>=list.length;observeProducts();
}
const SOLUTIONS=[
{id:'solution-home-video',badge:'Популярне',title:'Відеоспостереження для приватного будинку — 4 камери',description:'Для будинку, двору, входу та периметра.',items:['4 камери','Реєстратор і HDD','Живлення та аксесуари','Налаштування доступу']},
{id:'solution-business-video',badge:'Для бізнесу',title:'Відеоспостереження для магазину / офісу',description:'Контроль торгового залу, входу, касової зони або офісних приміщень.',items:['Камери','Реєстратор','Накопичувач','Базове обладнання']},
{id:'solution-ajax',badge:'Під ключ',title:'Ajax охорона для квартири / будинку',description:'Захист від проникнення, відкриття дверей, руху та інших загроз.',items:['Hub Ajax','Датчики руху','Датчики відкриття','Сирена і застосунок']},
{id:'solution-intercom',badge:'Готове рішення',title:'Відеодомофон + контроль доступу',description:'Відеодзвінок і дистанційне відкриття дверей або хвіртки.',items:['Відеодомофон','Виклична панель','Електрозамок','Блок живлення']},
{id:'solution-ups',badge:'Робота без світла',title:'Система з резервним живленням UPS',description:'Відеоспостереження або охорона працюють під час відключення електроенергії.',items:['UPS','Акумулятор','Захист живлення','Розрахунок автономності']},
{id:'solution-complete',badge:'Максимальний захист',title:'ALT-CAM Complete',description:'Комплексна система безпеки для будинку або бізнесу.',items:['Камери','Ajax','Домофон і доступ','Резервне живлення']}
];
function renderSolutions(){$('#solutions-grid').innerHTML=SOLUTIONS.map(item=>`<article class="solution-card"><span class="solution-badge">${item.badge}</span><h3>${item.title}</h3><p>${item.description}</p><ul>${item.items.map(value=>`<li>${value}</li>`).join('')}</ul><strong class="solution-price">Обладнання — за розрахунком</strong><button data-solution="${item.id}" data-title="${item.title}">Отримати точний розрахунок</button></article>`).join('');}
function renderServices() {
  $('#service-grid').innerHTML=services.map((item,index)=>`<article class="service-item">
    <span class="service-number">${String(index+1).padStart(2,'0')} · ${clean(item.group||'Послуга')}</span>
    <h3>${clean(item.title)}</h3><p>${clean(item.description)}</p>
    <ul>${(item.includes||[]).map(value=>`<li>${clean(value)}</li>`).join('')}</ul>
    ${item.priceFrom?`<strong>від ${money(item.priceFrom)} <small>${clean(item.unit||'')}</small></strong>`:''}
    ${item.note?`<p class="service-price-note">${clean(item.note)}</p>`:''}
    ${(item.options||[]).length?`<details><summary>Варіанти робіт і ціни</summary><ul>${item.options.map(([name,value])=>`<li>${clean(name)} — ${clean(value)}</li>`).join('')}</ul></details>`:''}
    <p class="service-price-note">Остаточну вартість погоджуємо до початку робіт.</p>
    <button data-service="${clean(item.id)}">Додати до заявки</button>
  </article>`).join('');
}
function installationConfig(){return {indoor:window.AltcamCart.count($('#install-indoor').value),outdoor:window.AltcamCart.count($('#install-outdoor').value),nvr:$('#install-nvr').checked,mobile:$('#install-mobile').checked};}
const ELECTRICAL_INSTALLATION_REQUEST='Потрібне підключення або налаштування обладнання';
const electricalInstallationCategories=new Set(['Електрика',...CATEGORY_GROUPS.energy]);
function availableCartInstallations(){
  const available={camera:false,electrical:false};
  for(const entry of cart){
    if(entry.type==='service')continue;
    const item=findCartItem(entry);
    if(!item)continue;
    const category=publicCategory(item);
    if(CATEGORY_GROUPS.video.includes(category)||
       (CATEGORY_GROUPS.ajax.includes(category)&&/(?:^|[^\p{L}])(?:відеокамера|відеореєстратор|камера|bulletcam|turretcam|domecam)(?:$|[^\p{L}])/iu.test(item.name||''))){
      available.camera=true;
    }
    if(electricalInstallationCategories.has(category))available.electrical=true;
  }
  return available;
}
function selectedCartInstallations(available=availableCartInstallations()){
  return {camera:available.camera&&$('#needs-installation').checked,
          electrical:available.electrical&&$('#needs-electrical-installation').checked};
}
function installationEstimate(camera=selectedCartInstallations().camera){return camera?window.AltcamCart.install(installationConfig(),window.ALTCAM_RATES):0;}
$('#needs-electrical-installation').checked=false;
$('#needs-electrical-installation').addEventListener('change',renderCart);
for(const id of ['needs-installation','install-indoor','install-outdoor','install-nvr','install-mobile'])$('#'+id).addEventListener('change',()=>{renderCart();try{localStorage.setItem('altcam-installation',JSON.stringify({...installationConfig(),enabled:$('#needs-installation').checked}));}catch{}});
try{const v=JSON.parse(localStorage.getItem('altcam-installation')||'null');if(v){$('#needs-installation').checked=!!v.enabled;$('#install-indoor').value=window.AltcamCart.count(v.indoor);$('#install-outdoor').value=window.AltcamCart.count(v.outdoor);$('#install-nvr').checked=!!v.nvr;$('#install-mobile').checked=!!v.mobile;}}catch{}
window.addEventListener('storage',event=>{if(event.key==='altcam-cart'){cart=window.AltcamCart.read();renderCart();}});
function saveCart(){const saved=window.AltcamCart.write(cart);renderCart();if(!saved)$('#order-status').textContent='Кошик не зберігається у браузері. Не закривайте сторінку до надсилання заявки.';}
function add(id,type='product',name=''){const existing=cart.find(item=>item.id===id&&item.type===type);if(existing)existing.quantity=(existing.quantity||1)+1;else cart.push({id,type,name,quantity:1});saveCart();track('add_to_cart',{id,type});}
function findCartItem(entry){return entry.type==='service'?services.find(x=>x.id===entry.id):allProductsById.get(String(entry.id));}
function renderCart(){let total=0,unknown=false;const rows=cart.map(entry=>{const item=findCartItem(entry),name=item?.model||item?.title||item?.name||entry.name,quantity=entry.quantity||1,amount=Number(publicPrices[entry.id]||item?.price||item?.priceFrom||0);if(entry.type!=='service')total+=amount*quantity;if(!amount)unknown=true;return name?`<div class="cart-item"><div><b>${clean(name)}</b><br><small>${entry.type==='service'?'Послуга ALT-CAM':clean(item?.brand||'Готове рішення')}</small>${amount?`<em>${money(amount)}</em>`:''}</div><div class="cart-controls"><button type="button" data-qty="-1" data-id="${entry.id}">−</button><b>${quantity}</b><button type="button" data-qty="1" data-id="${entry.id}">+</button><button type="button" class="cart-remove" data-remove="${entry.id}">×</button></div></div>`:'';}).join('');$('#cart-items').innerHTML=rows||'<div class="cart-empty">Кошик порожній.<br>Додайте обладнання або послугу.</div>';$('#cart-count').textContent=cart.reduce((sum,x)=>sum+(x.quantity||1),0);const available=availableCartInstallations(),selected=selectedCartInstallations(available);
  $('#camera-installation-option').hidden=$('#install-estimate').hidden=$('#cart-camera-installation').hidden=!available.camera;
  $('#electrical-installation-option').hidden=!available.electrical;
  if(!available.electrical)$('#needs-electrical-installation').checked=false;
  const work=installationEstimate(selected.camera);
  if(selected.camera&&!work)unknown=true;
  $('#cart-equipment').textContent=money(total);
  $('#cart-installation').textContent=selected.camera&&!work?'за розрахунком':money(work);
  $('#cart-total').textContent=unknown&&!(total+work)?'за розрахунком':money(total+work)+(unknown?' + за розрахунком':'');
  window.AltcamCart.refresh();
}
let cartReturnFocus=null;
function openCart(){cartReturnFocus=document.activeElement;window.AltcamLead.warmup();$('#cart').classList.add('is-open');$('#cart').setAttribute('aria-hidden','false');$('#cart-close').focus();}
function closeCart(){$('#cart').classList.remove('is-open');$('#cart').setAttribute('aria-hidden','true');if(cartReturnFocus?.isConnected)cartReturnFocus.focus();}
document.addEventListener('keydown',event=>{
 if(!$('#cart').classList.contains('is-open'))return;
 if(event.key==='Escape'){event.preventDefault();closeCart();return;}
 if(event.key!=='Tab')return;
 const nodes=[...$('#cart').querySelectorAll('button,a[href],input,select,textarea,[tabindex="0"]')].filter(el=>!el.disabled&&el.getClientRects().length);
 const first=nodes[0],last=nodes.at(-1);
 if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
 else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
});
function requestConsultation(item){const question=$('#consult-question');question.value=`Потрібна точна ціна: ${clean(item.name)} ${clean(item.model)}; ID: ${clean(item.sku||item.id)}; категорія: ${clean(item.publicCategory)}; орієнтир: ${Number(publicPrices[item.id]||item.price)?money(Number(publicPrices[item.id]||item.price)):'за запитом'}.`;$('#consultation').scrollIntoView({behavior:'smooth'});setTimeout(()=>question.focus(),450);track('price_request_started',{id:item.id});}
function openProduct(item){const amount=Number(publicPrices[item.id]||item.price||0),title=clean(`${item.name}${item.model?` ${item.model}`:''}`),stock=availability(item),features=hoverFeatures(item),image=productGallery(item,title,true);$('#product-modal-content').innerHTML=`<div class="product-modal-grid"><div class="product-modal-image">${image}</div><div><span class="product-brand">${clean(item.brand||'ALT-CAM')}</span><span class="product-code">Код ALT-CAM: ${internalCode(item)}</span><h2 id="product-modal-title">${title}</h2><span class="availability ${stock.className}">● ${stock.label}</span><strong class="product-modal-price">${amount?'від '+money(amount):'Ціна за запитом'}</strong><p>${shortDescription(item)}</p><h3>Характеристики</h3><ul>${(features.length?features:['Точні параметри підкаже інженер ALT-CAM']).map(value=>`<li>${value}</li>`).join('')}</ul><div class="product-modal-actions"><button data-modal-add="${item.id}">У кошик</button><button data-modal-consult="${item.id}">Потрібен монтаж / підбір</button></div></div></div>`;const modal=$('#product-modal');modal.hidden=false;modal.setAttribute('aria-hidden','false');document.body.classList.add('modal-open');setTimeout(()=>modal.querySelector('.product-modal-close')?.focus(),0);track('product_details',{id:item.id});}
function closeProduct(){const modal=$('#product-modal');modal.hidden=true;modal.setAttribute('aria-hidden','true');document.body.classList.remove('modal-open');}
function resetPrice(){priceFrom.value=0;priceFromRange.value=0;priceTo.value=catalogMaxPrice;priceToRange.value=catalogMaxPrice;}
function resetDependentFilters(){[brand,type,resolution,connection,placement,capability].forEach(el=>el.value='');type.dataset.profile='';connection.dataset.profile='';capability.dataset.profile='';resetPrice();}
function reset(){clearTimeout(searchDebounce);search.value='';category.value='';sort.value='featured';activeGroup='';resetDependentFilters();document.querySelectorAll('[data-group]').forEach(button=>button.classList.toggle('is-active',button.dataset.group===''));visibleCount=12;renderProducts();}
let searchDebounce;search.addEventListener('input',()=>{visibleCount=12;clearTimeout(searchDebounce);if(!search.value.trim())renderProducts();else searchDebounce=setTimeout(renderProducts,220);});
search.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();clearTimeout(searchDebounce);renderProducts();}});
[brand,sort,type,resolution,connection,placement,capability].forEach(el=>el.addEventListener('change',()=>{visibleCount=12;renderProducts();}));
category.addEventListener('change',()=>{activeGroup='';resetDependentFilters();document.querySelectorAll('[data-group]').forEach(button=>button.classList.toggle('is-active',button.dataset.group===''));visibleCount=12;renderProducts();});
function updatePrice(source){let min=priceBound(source===priceFromRange?priceFromRange:priceFrom,0),max=priceBound(source===priceToRange?priceToRange:priceTo,catalogMaxPrice);if(min>max){if(source===priceFrom||source===priceFromRange)max=min;else min=max;}priceFrom.value=priceFromRange.value=min;priceTo.value=priceToRange.value=max;visibleCount=12;renderProducts();}
[priceFrom,priceTo].forEach(el=>el.addEventListener('change',()=>updatePrice(el)));[priceFromRange,priceToRange].forEach(el=>el.addEventListener('input',()=>updatePrice(el)));
$('#filter-reset').addEventListener('click',reset);loadMore.addEventListener('click',()=>{visibleCount+=12;renderProducts();});
$('#category-chips').addEventListener('click',event=>{const button=event.target.closest('[data-group]');if(!button)return;activeGroup=button.dataset.group;category.value='';resetDependentFilters();document.querySelectorAll('[data-group]').forEach(item=>item.classList.toggle('is-active',item===button));visibleCount=12;renderProducts();});
grid.addEventListener('error',event=>{if(event.target.tagName==='IMG')event.target.replaceWith(Object.assign(document.createElement('div'),{className:'product-placeholder',innerHTML:'<span>▣</span>Фото незабаром'}));},true);
function switchGalleryImage(button){const gallery=button.closest('.product-card-gallery,.product-modal-gallery'),main=gallery?.querySelector('.product-main-image');if(!main)return;main.src=button.dataset.galleryImage;gallery.querySelectorAll('[data-gallery-image]').forEach(item=>item.classList.toggle('is-active',item===button));}
grid.addEventListener('click',event=>{const gallery=event.target.closest('[data-gallery-image]');if(gallery){switchGalleryImage(gallery);return;}const consult=event.target.closest('[data-consult]');if(consult){const item=products.find(x=>String(x.id)===consult.dataset.consult);if(item)requestConsultation(item);return;}const button=event.target.closest('[data-add]');if(button){add(button.dataset.add);openCart();return;}const details=event.target.closest('[data-details]');if(details){const item=products.find(x=>String(x.id)===details.dataset.details);if(item)openProduct(item);return;}if(event.target.closest('.product-image,.product-copy h3')){const card=event.target.closest('[data-product-id]'),item=products.find(x=>String(x.id)===card?.dataset.productId);if(item)openProduct(item);}});
$('#product-modal').addEventListener('click',event=>{const mainImage=event.target.closest('.product-main-image');if(mainImage){mainImage.classList.toggle('is-zoomed');return;}const gallery=event.target.closest('[data-gallery-image]');if(gallery){switchGalleryImage(gallery);return;}if(event.target.closest('[data-modal-close]')){closeProduct();return;}const addButton=event.target.closest('[data-modal-add]');if(addButton){add(addButton.dataset.modalAdd);closeProduct();openCart();return;}const consultButton=event.target.closest('[data-modal-consult]');if(consultButton){const item=products.find(x=>String(x.id)===consultButton.dataset.modalConsult);if(item){closeProduct();requestConsultation(item);}}});document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!$('#product-modal').hidden)closeProduct();});
$('#solutions-grid').addEventListener('click',event=>{const button=event.target.closest('[data-solution]');if(button){const question=$('#consult-question');question.value=`Потрібен точний розрахунок рішення «${button.dataset.title}».`;$('#consultation').scrollIntoView({behavior:'smooth'});setTimeout(()=>question.focus(),450);}});
$('#service-grid').addEventListener('click',event=>{const button=event.target.closest('[data-service]');if(button){add(button.dataset.service,'service');openCart();}});$('#cart-items').addEventListener('click',event=>{const remove=event.target.closest('[data-remove]');if(remove){cart=cart.filter(x=>x.id!==remove.dataset.remove);saveCart();return}const qty=event.target.closest('[data-qty]');if(qty){const entry=cart.find(x=>x.id===qty.dataset.id);if(entry){entry.quantity=Math.max(1,(entry.quantity||1)+Number(qty.dataset.qty));saveCart();}}});$('#cart-open').addEventListener('click',openCart);$('#cart-close').addEventListener('click',closeCart);$('#cart-backdrop').addEventListener('click',closeCart);
// Never apply an asynchronous delivery suggestion from an older query or city.
let selectedCity=null,selectedPlace=null,cityTimer,placeTimer,cityVersion=0,placeVersion=0;
const cityInput=$('#delivery-city'),placeInput=$('#delivery-place'),citySuggestions=$('#city-suggestions'),placeSuggestions=$('#place-suggestions');
const deliveryType=()=>document.querySelector('[name=delivery]:checked').value;
function invalidateCity(){clearTimeout(cityTimer);cityVersion++;citySuggestions.replaceChildren();}
function invalidatePlace(){clearTimeout(placeTimer);placeVersion++;placeSuggestions.replaceChildren();selectedPlace=null;}
async function npSearch(kind,params){
 try{const response=await fetch(`${API}/api/nova-poshta/${kind}?${new URLSearchParams(params)}`);if(!response.ok)return[];const data=await response.json();return Array.isArray(data.data)?data.data:[];}catch{return[];}
}
function suggestions(container,rows,kind){
 container.replaceChildren(...rows.filter(row=>row.ref&&row.label).map(row=>{
  const button=document.createElement('button');button.type='button';button.dataset[kind+'Ref']=row.ref;button.dataset[kind]=row.label;button.textContent=row.label;return button;
 }));
}
cityInput.addEventListener('input',()=>{
 invalidateCity();invalidatePlace();selectedCity=null;placeInput.value='';
 const q=cityInput.value.trim(),version=cityVersion;if(!q||deliveryType()==='pickup')return;
 cityTimer=setTimeout(async()=>{
  const rows=await npSearch('cities',{q});
  if(version!==cityVersion||deliveryType()==='pickup')return;
  suggestions(citySuggestions,rows.flatMap(group=>Array.isArray(group?.Addresses)?group.Addresses:[]).map(x=>({ref:x?.DeliveryCity||x?.Ref,label:clean(x?.Present)})),'city');
 },350);
});
citySuggestions.addEventListener('click',event=>{
 const button=event.target.closest('[data-city-ref]');if(!button)return;
 invalidateCity();invalidatePlace();selectedCity={ref:button.dataset.cityRef,label:button.dataset.city};cityInput.value=selectedCity.label;placeInput.value='';
});
placeInput.addEventListener('input',()=>{
 invalidatePlace();const q=placeInput.value.trim(),version=placeVersion,cityRef=selectedCity?.ref,type=deliveryType();
 if(!cityRef||!['branch','locker'].includes(type)||!q)return;
 placeTimer=setTimeout(async()=>{
  const rows=await npSearch('warehouses',{city_ref:cityRef,q});
  if(version!==placeVersion||selectedCity?.ref!==cityRef||deliveryType()!==type)return;
  suggestions(placeSuggestions,rows.filter(x=>x?.Description&&(type==='locker'?/поштомат/i.test(x.Description):!/поштомат/i.test(x.Description))).slice(0,30).map(x=>({ref:x.Ref,label:clean(x.Description)})),'place');
 },350);
});
placeSuggestions.addEventListener('click',event=>{
 const button=event.target.closest('[data-place-ref]');if(!button)return;
 invalidatePlace();selectedPlace={ref:button.dataset.placeRef,label:button.dataset.place};placeInput.value=selectedPlace.label;
});
document.querySelectorAll('[name=delivery]').forEach(input=>input.addEventListener('change',()=>{
 const type=deliveryType();invalidateCity();invalidatePlace();placeInput.value='';
 if(type==='pickup'){selectedCity=null;cityInput.value='';}
 placeInput.placeholder=type==='courier'?'Вулиця, будинок, квартира *':type==='locker'?'Оберіть поштомат *':'Оберіть відділення *';$('#delivery-fields').hidden=type==='pickup';
}));
$('#checkout-form').addEventListener('submit',async event=>{event.preventDefault();const target=event.currentTarget;const submitButton=$("#cart-order");if(!cart.length||submitButton.disabled||target.dataset.leadBusy)return;const type=event.currentTarget.delivery.value,name=$('#order-name').value.trim(),phone=window.AltcamLead.normalizePhone($('#order-phone').value),email=$('#order-email').value.trim(),city=$('#delivery-city').value.trim(),place=$('#delivery-place').value.trim(),status=$('#order-status'),requestedServices=selectedCartInstallations(),needsInstallation=requestedServices.camera;const missingContact=!name||!/^\+380\d{9}$/.test(phone),missingDelivery=type!=='pickup'&&(!city||!place);if(email&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)){status.textContent='Перевірте адресу email.';return}const items=cart.map(entry=>{const item=findCartItem(entry);return{id:entry.id,type:entry.type,name:item?.model||item?.title||item?.name||entry.name,price:publicPrices[entry.id]||item?.price||item?.priceFrom||null,quantity:entry.quantity||1}}),labels={branch:'Нова пошта — відділення',locker:'Нова пошта — поштомат',courier:'Нова пошта — кур’єр',pickup:'Самовивіз: Вишгород, Кургузова 1А'},comment=$('#order-comment').value.trim(),orderComment=[comment,needsInstallation?`Монтаж камер: ${installationEstimate()} ₴; ${JSON.stringify(installationConfig())}. Матеріали та нестандартні роботи — окремо.`:''].filter(Boolean).join('\n');status.textContent='Оформлюємо…';target.dataset.leadBusy='true';submitButton.disabled=true;const originalLabel=submitButton.innerHTML;submitButton.textContent='Надсилаємо…';try{const consultation=window.AltcamCartLink?.checkoutContext?.();const webToken=consultation?'':await window.AltcamLead.checkoutThread();if(!webToken&&(missingContact||missingDelivery)){status.textContent='Вкажіть ім’я, повний телефон (+380…) і дані доставки. Вебчат для уточнення зараз недоступний.';if(!/^\+380\d{9}$/.test(phone)){$('#order-phone').setAttribute('aria-invalid','true');$('#order-phone').setAttribute('aria-describedby','order-status');$('#order-phone').focus();}return;}$('#order-phone').removeAttribute('aria-invalid');const result=await window.AltcamLead.post('/api/orders',{consultation,customer:{name,phone,email},delivery:{type,label:`${labels[type]}${type==='pickup'?'':`: ${city}, ${place}`}`,city:type==='pickup'?'':city,city_ref:type!=='pickup'&&selectedCity?.label===city?selectedCity.ref:undefined,place:type==='pickup'?'':place,place_ref:['branch','locker'].includes(type)&&selectedPlace?.label===place?selectedPlace.ref:undefined,comment:orderComment,...(requestedServices.electrical?{electrical_installation_requested:true}:{})},needs_installation:needsInstallation,installation:needsInstallation?installationConfig():null,items},webToken);status.textContent=`Замовлення ${result.order_number} прийнято. Менеджер зв’яжеться з вами.`;if(result.web_chat_linked===true){window.AltcamLead.rememberCheckoutThread(webToken);const chat=document.createElement('button');chat.type='button';chat.className='lead-telegram-continue';chat.textContent='Уточнити доставку в чаті';chat.addEventListener('click',()=>{closeCart();window.AltcamOpenOrderChat?.();});status.append(' ',chat);}const continueUrl=result.web_chat_linked?null:window.AltcamLead.telegramContinueLink?.(result)||CONTACTS.consultantUrl;if(continueUrl){const link=document.createElement('a');link.href=continueUrl;link.target='_blank';link.rel='noopener noreferrer';link.className='lead-telegram-continue';link.textContent=' Відстежувати замовлення в Telegram';status.append(link);}cart=[];saveCart();track('checkout_completed',{lead_receipt:window.AltcamLead.leadReceipt?.(result),order_number:result.order_number,needs_installation:needsInstallation,needs_electrical_installation:requestedServices.electrical});}catch{status.textContent='';window.AltcamLead.showResult(target,false,`Замовлення ALT-CAM\nІм’я: ${name}\nТелефон: ${phone}\n${items.map(i=>`${i.name} × ${i.quantity}`).join('\n')}\nДоставка: ${city}, ${place}\n${[requestedServices.electrical?ELECTRICAL_INSTALLATION_REQUEST:"",orderComment].filter(Boolean).join("\n")}`);}finally{delete target.dataset.leadBusy;submitButton.disabled=false;submitButton.innerHTML=originalLabel}});
$('#consult-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const target=event.currentTarget,form=new FormData(target);
  const payload=window.AltcamLead.buildLeadPayload('catalog_consultation',{name:form.get('name'),phone:form.get('phone'),message:form.get('question')});
  const message=`${payload.message}\nІм’я: ${payload.client.name}\nТелефон: ${payload.client.phone}`;
  const result=await window.AltcamLead.submit(target,event.submitter,message,()=>window.AltcamLead.post('/site-lead',payload));
  if(result){target.reset();track('consultation_sent',{lead_receipt:window.AltcamLead.leadReceipt?.(result)});}
});
async function loadPrices(){try{const response=await fetch(API+'/api/catalog/prices');if(response.ok)publicPrices=await response.json();}catch{}renderProducts();renderCart();}
const requestedGroup=new URLSearchParams(location.search).get('group');if(Object.hasOwn(CATEGORY_GROUPS,requestedGroup)){activeGroup=requestedGroup;document.querySelectorAll('[data-group]').forEach(button=>button.classList.toggle('is-active',button.dataset.group===activeGroup));}
const requested=new URLSearchParams(location.search).get('product');
const linkedCart=window.AltcamCartLink?.parse(location.search)||[];
async function resolveCartLinks(){
  if((requested&&!allProductsById.has(requested))||linkedCart.some(row=>!allProductsById.has(String(row.id)))||cart.some(row=>row.type!=='service'&&!allProductsById.has(String(row.id)))){
    await ensureFullCatalog();
    renderProducts();
  }
  if(requested&&allProductsById.has(requested)){
    if(!cart.some(entry=>entry.id===requested))add(requested);
    setTimeout(openCart,0);
  }
  if(linkedCart.length){
    const added=window.AltcamCartLink.apply(cart,linkedCart,id=>allProductsById.get(String(id)));
    if(added){saveCart();track('cart_link_opened',{items:added});setTimeout(openCart,0);}
    const params=new URLSearchParams(location.search);params.delete('cart');history.replaceState(null,'',location.pathname+(params.toString()?`?${params}`:'')+location.hash);
  }
  renderCart();
}
function startCartLinks(){
  resolveCartLinks().catch(()=>{
    const status=$('#result-count');
    status.textContent='Не вдалося завантажити дані для кошика. ';
    const retry=document.createElement('button');retry.type='button';retry.textContent='Повторити';retry.onclick=startCartLinks;status.append(retry);
  });
}
renderSolutions();renderServices();renderCart();renderProducts();startCartLinks();loadPrices();track('page_view');
if(location.hash==='#cart')openCart();
setTimeout(prefetchCatalog,12000);

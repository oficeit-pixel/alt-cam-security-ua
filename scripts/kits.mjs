import fs from 'node:fs/promises';
import {escape} from './lib/landing-md.mjs';
import {loadInstallationRates} from './product-seo.mjs';

const money=n=>n.toLocaleString('uk-UA');
const valid=n=>typeof n==='number'&&Number.isFinite(n)&&n>0;

// The owner may approve a complete kit price separately. In its absence show
// only the canonical published installation tariff, never an assumed equipment price.
export function kitPrice(kit){
 const n=kit?.price_from_with_install_uah;
 return valid(n)?`від ${money(n)} ₴ із монтажем`:'за розрахунком';
}
export function kitWorkEstimate(id,rates){
 const v=rates.video;
 const sum=(...values)=>values.every(valid)?values.reduce((a,b)=>a+b,0):null;
 const map={
  'kit-2cam':[sum(2*v.indoorCamera.two,v.recorderSetup,v.mobileAppSetup),'2 внутрішні камери, реєстратор і смартфон'],
  'kit-4cam':[sum(2*v.indoorCamera.two,2*v.outdoorCamera.two,v.recorderSetup,v.mobileAppSetup),'2 внутрішні та 2 вуличні камери, реєстратор і смартфон'],
  'kit-8cam':[sum(4*v.indoorCamera.threeToEight,4*v.outdoorCamera.threeToEight,v.recorderSetup,v.mobileAppSetup),'4 внутрішні та 4 вуличні камери, реєстратор і смартфон'],
  'kit-doorphone':[rates.intercom.analogKit,'монтаж базового аналогового комплекту'],
  'kit-ajax':[rates.ajax.starterKit,'монтаж стартового комплекту Ajax'],
 };
 const estimate=map[id];
 return estimate&&valid(estimate[0])?{amount:estimate[0],scope:estimate[1]}:null;
}
export function kitPresentation(kit,rates){
 const confirmed=kitPrice(kit);
 if(confirmed!=='за розрахунком')return {label:confirmed,note:'Кінцева сума залежить від кабельних трас, висоти монтажу, архіву та умов об’єкта.'};
 const work=kitWorkEstimate(kit.id,rates);
 if(work)return {label:`від ${money(work.amount)} ₴ за базові роботи`,note:`Орієнтир: ${work.scope}. Обладнання, кабель, матеріали та додаткові роботи — окремо.`};
 return {label:'Вартість за розрахунком',note:'Потрібні потужність навантаження, час автономності та умови підключення. Ціна обладнання й робіт — після підбору.'};
}
export async function renderKits(html){
 const kits=JSON.parse(await fs.readFile(new URL('../data/kits.json',import.meta.url),'utf8'));
 const rates=await loadInstallationRates();
 return html.replace(/<article class="package-card[^"]*">[\s\S]*?<\/article>/g,card=>{
  const kit=kits.find(k=>card.includes(`data-package="${k.id}"`));if(!kit)return card;
  const {label,note}=kitPresentation(kit,rates);
  return card.replace(/<h3>[\s\S]*?<\/h3>/,`<h3>${escape(kit.name)}</h3>`)
   .replace(/<ul class="package-list">[\s\S]*?<\/ul>/,`<ul class="package-list">${kit.composition.map(x=>`<li>${escape(x)}</li>`).join('')}</ul>`)
   .replace(/<strong class="package-price">[\s\S]*?<\/strong>(?:<small class="kit-price-note">[\s\S]*?<\/small>)?/,`<strong class="package-price">${escape(label)}</strong><small class="kit-price-note">${escape(note)}</small>`);
 });
}

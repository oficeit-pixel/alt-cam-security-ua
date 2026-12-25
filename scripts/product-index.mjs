import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {cleanProductText,productCopies} from './product-copy.mjs';

export const INDEX_LIMIT=300;
export const MIN_DESCRIPTION_LENGTH=200;
// Route remains byte-for-byte compatible with existing product URLs.
export const productPath=id=>'/products/'+createHash('sha256').update(String(id)).digest('hex').slice(0,16)+'/';
const sha=value=>createHash('sha256').update(value).digest('hex');
const clean=cleanProductText;
export const normalized=value=>clean(value).normalize('NFKC').toLocaleLowerCase('uk').replace(/[’'ʼ`]/g,'').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const words=value=>normalized(value).split(/\s+/).filter(Boolean);
const RU_WORDS=new RegExp('^(?:или|также|котор(?:ый|ая|ое|ые|ого|ой|ому|ых|ым|ыми)|может|можно|более|менее|явля(?:ется|ются)|почему|поэтому|длятого|кажд(?:ый|ая|ое|ые)|согласно|(?:настрой|оборудован|видеонаблюден|безопасност|поддержива|обеспечива|предназнач|подключен|подключает|использован|использу|позволя|удален|срабатыван|встроенн|включенн|сигнализаци|устройств|приложен|изображен|хранен|управлен|надежн|беспроводн|проводн|наружн|внутренн|оповещен|помещен|движен|питани|напряжен|работ|качеств|разрешен|производител|потреблен|размер|дальность|мощност|видеокамер|пользовател|защит|соединен|применен|совместим|установк|гарантийн|инструкци|светодиод|необходим|отсутств|наличи|комплектаци|автоматическ|электрическ|техническ|инфракрасн|черн|белый|белая|серый|прочный|прочн|устойчив|определен|измерен|значени|возможн|соответств|способн|различн|отвеча|содерж|изготов|подходит|наименование|передняя|задняя|вместо|срок|избежать|сигналов|контактов|доступа|рекомендуется|поставляется)\\p{L}*)$','iu');
// Explicitly conservative: technical identifiers and loanwords are not proof
// of language. Russian-exclusive letters/word forms and absent evidence fail.
const UK_MARKERS=/^(?:що|яка|який|які|якого|яких|їх|її|від|та|завдяки|після|перед|можна|під|дозволя\p{L}*|підтрим\p{L}*|забезпеч\p{L}*|встанов\p{L}*|використ\p{L}*|пристр\p{L}*|обладнан\p{L}*|зображен\p{L}*|налашту\p{L}*|підключ\p{L}*|живлен\p{L}*|працю\p{L}*|захист\p{L}*|оснащ\p{L}*|міст\p{L}*|вбудован\p{L}*|спостереж\p{L}*|роздільн\p{L}*|мереж\p{L}*|зберіга\p{L}*|передбач\p{L}*|сумісн\p{L}*)$/iu;
export function screenLanguage(description,other=[]){
 const source=clean(description);
 const all=[source,...other.map(clean)].join(' ');
 const tokens=words(all);
 if(/[ыэъё]/iu.test(all)||tokens.some(token=>RU_WORDS.test(token)||/(?:ющий|ющая|ющее|ющие|ющийся|ение|ениях|ость|ости)$/iu.test(token)))return 'russian_indicators';
 const evidence=new Set(words(source).filter(token=>UK_MARKERS.test(token)));
 if((source.match(/[іїєґ]/giu)||[]).length<5||evidence.size<3)return 'insufficient_ukrainian_evidence';
 return null;
}
export function descriptionShingles(value){
 const terms=words(value).map(token=>/^\p{N}+$/u.test(token)?'#':token);
 const result=new Set();
 for(let i=0;i+2<terms.length;i++)result.add(terms.slice(i,i+3).join(' '));
 return result;
}
export function nearSets(a,b){
 if(!a.size||!b.size)return false;
 const [small,large]=a.size<=b.size?[a,b]:[b,a];
 let overlap=0;for(const t of small)if(large.has(t))overlap++;
 return overlap/(a.size+b.size-overlap)>=0.72 || (small.size>=15&&overlap/small.size>=0.92&&small.size/large.size>=0.45);
}
export function nearDuplicate(a,b){return nearSets(descriptionShingles(a),descriptionShingles(b));}
export function contentHash(item,copy){
 // The primary image and membership of the gallery are substantive; order of
 // secondary gallery angles is not. Keep the approved identity stable on sync.
 const images=copy.images.length?[copy.images[0],...copy.images.slice(1).sort()]:[];
 return sha(JSON.stringify([clean(copy.name),clean(copy.source),clean(item.category),clean(item.brand),clean(item.sku),clean(item.model),copy.features.map(clean),images]));
}
export function approvedRecord(item,copy,reason){
 return {id:item.id,url:'https://alt-cam.net.ua'+productPath(item.id),name:copy.name,contentHash:contentHash(item,copy),reason};
}
export function screenCatalog(products,copies=productCopies(products)){
 const frequencies=new Map(), byId=new Map();
 for(const p of products){if(!p.id||!p.name)continue;const copy=copies.get(p.id);const key=normalized(copy.source);frequencies.set(key,(frequencies.get(key)||0)+1);byId.set(p.id,{p,copy,key});}
 const eligible=new Map(), excluded=new Map();
 for(const [id,{p,copy,key}] of byId){
  let reason=null;
  if(clean(copy.source).length<MIN_DESCRIPTION_LENGTH)reason='short_description';
  else if(frequencies.get(key)>1)reason='duplicate_description';
  else if((reason=screenLanguage(copy.source,[copy.name,p.category,p.brand,p.sku,p.model,...copy.features]))!==null){}
  else if(copy.reasons.length)reason='identity_or_image_review';
  if(reason)excluded.set(id,reason);else eligible.set(id,{item:p,copy});
 }
 return {eligible,excluded};
}
function validateWhitelist(list){
 if(!Array.isArray(list)||list.length>INDEX_LIMIT)throw Error('Product index whitelist must contain at most '+INDEX_LIMIT+' entries');
 const ids=new Set();
 for(const row of list){
  if(!row||typeof row.id!=='string'||!row.id||ids.has(row.id)||row.url!=='https://alt-cam.net.ua'+productPath(row.id)||
    typeof row.name!=='string'||!row.name||typeof row.reason!=='string'||!row.reason||!/^[a-f0-9]{64}$/.test(row.contentHash||''))throw Error('Invalid product index whitelist entry');
  ids.add(row.id);
 }
 return list;
}
export function readWhitelist(){
 return validateWhitelist(JSON.parse(readFileSync(new URL('../data/product-index-whitelist.json',import.meta.url),'utf8')));
}
export function selectIndexReport(products,copies=productCopies(products),whitelist=readWhitelist()){
 const approved=validateWhitelist(whitelist),{eligible,excluded}=screenCatalog(products,copies),indexed=new Set(),accepted=[],withheld=[];
 const acceptedTrigrams=[];
 for(const row of approved){
  const found=eligible.get(row.id);
  let reason=!found?(excluded.get(row.id)||'missing_product'):null;
  if(!reason&&row.contentHash!==contentHash(found.item,found.copy))reason='content_changed';
  if(!reason&&row.name!==found.copy.name)reason='name_changed';
  if(!reason){
   const grams=descriptionShingles(found.copy.source);
   if(acceptedTrigrams.some(g=>nearSets(grams,g)))reason='near_duplicate';
   else acceptedTrigrams.push(grams);
  }
  if(reason)withheld.push({id:row.id,url:row.url,reason});
  else{indexed.add(row.id);accepted.push(row);}
 }
 const exclusions={};for(const reason of excluded.values())exclusions[reason]=(exclusions[reason]||0)+1;
 return {indexed,accepted,withheld,exclusions,eligible:eligible.size,whitelistCount:approved.length};
}
export function selectIndexedProducts(products,whitelist){return selectIndexReport(products,productCopies(products),whitelist).indexed;}

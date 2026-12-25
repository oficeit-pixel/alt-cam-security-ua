import {readFileSync} from 'node:fs';
import {localizeCatalog} from './localize-catalog.mjs';
import {productCopies} from './product-copy.mjs';
import {INDEX_LIMIT,approvedRecord,screenCatalog,selectIndexReport,nearSets,descriptionShingles} from './product-index.mjs';
const raw=readFileSync(new URL('../catalog-data.js',import.meta.url),'utf8').match(/^\s*window\.ALTCAM_CATALOG\s*=\s*([\s\S]*?);?\s*$/)?.[1];
if(!raw)throw Error('Unexpected catalog');
const products=localizeCatalog(JSON.parse(raw.replace(/;\s*$/,''))),copies=productCopies(products);
const {eligible,excluded}=screenCatalog(products,copies);
const groups=new Map(),score=({copy,item})=>Math.min(1800,copy.source.length)+(item.available===true?100:0);
for(const candidate of eligible.values()){
 const category=candidate.item.category||'Інше';
 const list=groups.get(category)||[];list.push(candidate);groups.set(category,list);
}
const ordered=[...groups].sort(([a],[b])=>a.localeCompare(b,'uk'));
for(const [,list] of ordered)list.sort((a,b)=>score(b)-score(a)||a.item.id.localeCompare(b.item.id));
const manifest=[],chosen=[],brands=new Map();
let step=0;
while(manifest.length<INDEX_LIMIT&&ordered.some(([,list])=>list.length)){
 for(const [category,list] of ordered){
  while(list.length){
   const {item,copy}=list.shift(),brand=item.brand||'';
   if((brands.get(brand)||0)>=35)continue;
   const grams=descriptionShingles(copy.source);
   if(chosen.some(entry=>nearSets(entry,grams)))continue;
   chosen.push(grams);brands.set(brand,(brands.get(brand)||0)+1);
   manifest.push(approvedRecord(item,copy,`Опис ${copy.source.length} знаків; українські мовні ознаки, унікальний текст, модель і фото з каталогу; категорія: ${category}`));
   break;
  }
  if(manifest.length===INDEX_LIMIT)break;
 }
 step++;if(step>INDEX_LIMIT)break;
}
const result=selectIndexReport(products,copies,manifest);
if(result.indexed.size!==manifest.length)throw Error('Proposal validation mismatch');
console.error(JSON.stringify({total:products.length,eligible:eligible.size,excluded:excluded.size,selected:manifest.length,groups:ordered.map(([category])=>({category,count:manifest.filter(r=>r.reason.endsWith(category)).length})),brands:[...brands]},null,2));
// Review stdout and explicitly replace the tracked manifest if approved.
console.log(JSON.stringify(manifest,null,2));

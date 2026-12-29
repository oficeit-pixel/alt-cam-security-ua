import {createHash} from 'node:crypto';
import fs from 'node:fs/promises';

// Existing public codes are immutable, even while a product is archived.
// Never let a newly imported ID change an older product's assigned code.
export function legacyProductCode(id){
 let hash=2166136261;
 for(const char of String(id)){hash^=char.charCodeAt(0);hash=Math.imul(hash,16777619);}
 const digits=String(100000+(hash>>>0)%900000);
 return digits.slice(0,3)+'-'+digits.slice(3);
}
export async function readPublicCodeRegistry(){
 return JSON.parse(await fs.readFile(new URL('../data/product-public-codes.json',import.meta.url),'utf8'));
}
export function productCodeMap(products,archivedIds=[],registry={codes:{},aliases:{}}){
 const ids=products.filter(p=>p.id&&p.name).map(p=>String(p.id));
 if(new Set(ids).size!==ids.length)throw Error('Duplicate product ID in public code map');
 const entries=new Map(Object.entries(registry.codes)),used=new Set();
 function reserve(id,code){
  if(!/^\d{3}-\d{3}(?:-[A-F0-9]{6,64})?$/.test(code)||!code.startsWith(legacyProductCode(id)))throw Error('Invalid reserved public code');
  if(used.has(code))throw Error('Duplicate reserved public product code');
  used.add(code);
 }
 for(const [id,code] of entries)reserve(id,code);
 for(const [id,aliases] of Object.entries(registry.aliases)){
  if(!entries.has(id)||!Array.isArray(aliases))throw Error('Invalid public code alias');
  for(const code of aliases)reserve(id,code);
 }
 const output=new Map();
 for(const id of new Set([...ids,...archivedIds])){
  const known=entries.get(id);
  // All genuinely new IDs use a fixed hash suffix independent of other IDs.
  // A collision must fail the build rather than silently mutate a code.
  const code=known??legacyProductCode(id)+'-'+createHash('sha256').update(id).digest('hex').slice(0,12).toUpperCase();
  if(!known)reserve(id,code);
  output.set(id,code);
 }
 return output;
}

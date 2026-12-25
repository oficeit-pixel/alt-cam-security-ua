import {createHash} from 'node:crypto';

// Preserve the original six-digit lookup for all existing codes. When it is
// ambiguous, show a deterministic suffix, including historical IDs so removing
// one variant cannot silently reassign a code. No supplier identifier is shown.
export function legacyProductCode(id){
 let hash=2166136261;
 for(const char of String(id)){hash^=char.charCodeAt(0);hash=Math.imul(hash,16777619);}
 const digits=String(100000+(hash>>>0)%900000);
 return digits.slice(0,3)+'-'+digits.slice(3);
}
export function productCodeMap(products,archivedIds=[]){
 const ids=products.filter(p=>p.id&&p.name).map(p=>String(p.id));
 if(new Set(ids).size!==ids.length)throw Error('Duplicate product ID in public code map');
 const groups=new Map(),output=new Map(),used=new Set();
 for(const id of new Set([...ids,...archivedIds])){
  const legacy=legacyProductCode(id),group=groups.get(legacy)||[];
  group.push(id);groups.set(legacy,group);
 }
 for(const [legacy,group] of groups){
  const hashes=group.map(id=>createHash('sha256').update(id).digest('hex').toUpperCase());
  // Use the shortest fixed suffix which is unique for the whole group.
  let n=6;while(new Set(hashes.map(h=>h.slice(0,n))).size!==group.length&&n<64)n+=2;
  for(let i=0;i<group.length;i++){
   const code=group.length===1?legacy:legacy+'-'+hashes[i].slice(0,n);
   if(used.has(code))throw Error('Duplicate public product code');
   used.add(code);output.set(group[i],code);
  }
 }
 return output;
}

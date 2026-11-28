import {createHash} from 'node:crypto';
// Keep source records and product pages intact. Only the listing preview is short.
export function catalogPayload(products) {
  const descriptions=JSON.stringify(products.map(p=>[p.id,p.description||'']));
  const file=`catalog-descriptions-${createHash('sha256').update(descriptions).digest('hex').slice(0,12)}.json`;
  const listing=products.map(p=>({...p,description:String(p.description||'').slice(0,500)}));
  return {file,descriptions,listing,script:`window.ALTCAM_CATALOG=${JSON.stringify(listing)};\nwindow.ALTCAM_CATALOG_DESCRIPTIONS=${JSON.stringify('/data/'+file)};`};
}

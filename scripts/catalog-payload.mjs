import {createHash} from 'node:crypto';
const fingerprint=text=>createHash('sha256').update(text).digest('hex').slice(0,12);
const preferredGroups=['Камери відеоспостереження','Домофони та викличні панелі','Ajax та охоронна сигналізація',
  'Аварійне електроживлення','Мережеве обладнання','Відеореєстратори та накопичувачі'];
// Keep source records and product pages intact. Only the listing preview is short.
export function catalogPayload(products) {
  const descriptions=JSON.stringify(products.map(p=>[p.id,p.description||'']));
  const file=`catalog-descriptions-${createHash('sha256').update(descriptions).digest('hex').slice(0,12)}.json`;
  const listing=products.map(p=>({...p,description:String(p.description||'').slice(0,500)}));
  const script=`window.ALTCAM_CATALOG=${JSON.stringify(listing)};\nwindow.ALTCAM_CATALOG_DESCRIPTIONS=${JSON.stringify('/data/'+file)};`;
  // The legacy catalog-data.js URL remains byte-compatible; the interactive listing
  // uses a smaller card summary. Dedicated product pages and full search retain the
  // original descriptions. Preview remains unchanged.
  const compactListing=listing.map(p=>({...p,description:String(p.description||'').slice(0,240)}));
  const fullScript=`window.ALTCAM_CATALOG=${JSON.stringify(compactListing)};\nwindow.ALTCAM_CATALOG_DESCRIPTIONS=${JSON.stringify('/data/'+file)};`;
  const fullFile=`catalog-listing-${fingerprint(fullScript)}.js`;
  const eligible=listing.filter(p=>!/^(?:viatec|югторг|yugtorg|nadzor)$/i.test(p.brand||''));
  const seen=new Set(), featured=[];
  for(const category of preferredGroups){
    let count=0;
    for(const p of eligible){
      const key=String(p.sku||p.id).trim().toLowerCase();
      if(p.category!==category||!(p.price>0)||!p.image||!key||seen.has(key))continue;
      featured.push(p);seen.add(key);
      if(++count===2)break;
    }
  }
  for(const p of eligible){
    if(featured.length===12)break;
    const key=String(p.sku||p.id).trim().toLowerCase();
    if(key&&!seen.has(key)){featured.push(p);seen.add(key);}
  }
  const counts={categories:Object.create(null),brands:Object.create(null)};
  for(const p of eligible){
    if(p.category)counts.categories[p.category]=(counts.categories[p.category]||0)+1;
    if(p.brand)counts.brands[p.brand]=(counts.brands[p.brand]||0)+1;
  }
  const preview=`window.ALTCAM_CATALOG_PREVIEW=${JSON.stringify({featured,counts,count:listing.length,
    maxPrice:eligible.reduce((max,p)=>Math.max(max,Number(p.price)||0),0),src:'/data/'+fullFile})};`;
  return {file,descriptions,listing,script,fullScript,fullFile,preview,previewFile:`catalog-preview-${fingerprint(preview)}.js`};
}

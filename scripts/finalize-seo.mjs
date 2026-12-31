import fs from 'node:fs/promises';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {regionalLinks} from './regional-links.mjs';
import {organizationSchema} from './build-homepage.mjs';

export function enhanceHead(html) {
  if (!/<head\b/i.test(html)) return html;
  // Keep consent handling local, but do not block HTML parsing on its download.
  html = html.replace(/<script\b([^>]*\bsrc=["']\/?analytics\.js(?:\?[^"']*)?["'][^>]*)>/gi,
    (tag, attributes) => /\bdefer\b/i.test(attributes) ? tag : `<script defer${attributes}>`);
  html = html.replace(/<link\b[^>]*rel=["'](?:icon|shortcut icon|apple-touch-icon)["'][^>]*>/gi, '');
  const additions = [
    '<link rel="icon" type="image/png" sizes="96x96" href="/assets/favicon-96.png">',
    '<link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png">',
  ];
  const title = html.match(/<title>([^<]*)<\/title>/i)?.[1];
  const canonical = html.match(/<link\b[^>]*rel="canonical"[^>]*href="([^"]+)"/i)?.[1];
  const description = html.match(/<meta\b[^>]*name="description"[^>]*content="([^"]*)"/i)?.[1];
  const safe = s => s.replace(/"/g, '&quot;');
  // Social previews must use the same current price conditions as search metadata.
  html = html.replace(/<meta\b[^>]*(?:property|name)=["'](?:og:title|og:description|og:url|twitter:title|twitter:description|twitter:image)["'][^>]*>/gi, '');
  if (title) additions.push(`<meta name="twitter:title" content="${safe(title)}">`);
  if (description) additions.push(`<meta name="twitter:description" content="${safe(description)}">`);
  for (const [key, value] of Object.entries({'og:site_name':'ALT-CAM Security UA','og:locale':'uk_UA','og:type':'website','og:title':title,'og:description':description,'og:url':canonical,'og:image':'https://alt-cam.net.ua/assets/alt-cam-mark.png'})) {
    if (value && !html.includes(`property="${key}"`)) additions.push(`<meta property="${key}" content="${safe(value)}">`);
  }
  const image = html.match(/<meta\b[^>]*property="og:image"[^>]*content="([^"]+)"/i)?.[1] || 'https://alt-cam.net.ua/assets/alt-cam-mark.png';
  html = html.replace(/<meta\b[^>]*property="og:image"[^>]*content=""/gi, '');
  if (!html.includes('property="og:image"') && !additions.some(x=>x.includes('property="og:image"'))) additions.push(`<meta property="og:image" content="${safe(image)}">`);
  additions.push(`<meta name="twitter:image" content="${safe(image)}">`);
  if (!html.includes('name="twitter:card"')) additions.push('<meta name="twitter:card" content="summary">');
  return html.replace(/<\/head>/i, additions.join('\n') + '\n</head>');
}

const origin = 'https://alt-cam.net.ua';
const xml = value => value.replace(/&/g, '&amp;').replace(/</g, '&lt;');
const escapeHtml=value=>String(value).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

// Keep approved product routes crawlable by ordinary HTML links, not only
// search/filter JS or the XML sitemap. Catalog layout and first paint stay
// unchanged: the human-visible disclosure sits after the existing catalog.
export async function addIndexedProductLinks(directory) {
  const reportPath=path.join(directory,'product-seo-report.json');
  const file=path.join(directory,'catalog.html');
  const optionalRead=async source=>fs.readFile(source,'utf8').catch(error=>{if(error.code==='ENOENT')return null;throw error;});
  const [reportText,html]=await Promise.all([optionalRead(reportPath),optionalRead(file)]);
  // Some generator tests build one page family only; the full website build
  // is additionally checked by test-sitemaps.mjs.
  if(reportText===null||html===null)return;
  const report=JSON.parse(reportText);
  if(!Array.isArray(report.paths)||report.paths.length>300||new Set(report.paths).size!==report.paths.length)throw Error('Invalid indexed product routes');
  if(!report.paths.length)return;
  const groups=new Map();
  for(const route of report.paths){
    if(!/^\/products\/[a-f0-9]{16}\/$/.test(route))throw Error('Invalid indexed product route');
    const page=await fs.readFile(path.join(directory,route.slice(1),'index.html'),'utf8');
    if(/<meta[^>]+name="robots"[^>]+content="[^"]*noindex/i.test(page))throw Error('Non-indexable route in browse list');
    const ld=page.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
    const product=JSON.parse(ld?.[1]||'{}');
    if(product['@type']!=='Product'||!product.name||product.url!==origin+route)throw Error('Missing product metadata for browse list');
    const category=product.category||'Інше обладнання';
    const rows=groups.get(category)||[];rows.push({route,name:product.name});groups.set(category,rows);
  }
  const sorted=[...groups].sort(([a],[b])=>a.localeCompare(b,'uk'));
  const links=sorted.map(([category,rows])=>`<h3>${escapeHtml(category)}</h3><ul>${rows.sort((a,b)=>a.name.localeCompare(b.name,'uk')).map(({route,name})=>`<li><a href="${route}">${escapeHtml(name)}</a></li>`).join('')}</ul>`).join('');
  const section=`<section id="product-model-index" style="max-width:1280px;margin:auto;padding:24px;overflow-wrap:anywhere"><h2>Характеристики та моделі обладнання</h2><p>Перегляньте окремі картки з описом та орієнтовною ціною, згруповані за категоріями.</p><details><summary>Перелік моделей з докладними описами</summary>${links}</details></section>`;
  if(!html.includes('</main>'))throw Error('Catalog main section missing');
  await fs.writeFile(file,html.replace('</main>',section+'</main>'));
}
export async function finalizeSeo(directory) {
  const maps = {pages: [], products: []}, dates = new Map();
  const landingSources = new Map();
  for (const name of await fs.readdir(new URL('../content/',import.meta.url)).catch(()=>[])) {
    if (!/^landing-.*\.md$/.test(name)) continue;
    const source = await fs.readFile(new URL('../content/'+name,import.meta.url),'utf8');
    const slug = source.match(/^slug:\s*([a-z0-9-]+)\s*$/m)?.[1];
    if (slug) landingSources.set(slug+'/index.html','content/'+name);
  }
  function modified(relative) {
    if(relative==='zona-vyizdu/vartist-vyizdu/index.html'){
      const key='travel-fee';
      if(!dates.has(key)){
        let date='';
        try{date=execFileSync('git',['log','-1','--format=%cI','--','data/areas.json','data/travel-fee.mjs','scripts/build-travel-pages.mjs'],{encoding:'utf8',stdio:['ignore','pipe','ignore']}).trim();}catch{}
        dates.set(key,date);
      }
      return dates.get(key);
    }
    const source = relative.startsWith('blog/') ? 'content/blog/'+relative.split('/')[1]+'.md' : landingSources.get(relative) || (relative.startsWith('products/') ? 'catalog-data.js' : /^(videosposterezhennia|videodomofony|rezervne-zhyvlennia)\//.test(relative) ? 'scripts/build-seo-pages.mjs' : relative.includes('/') ? 'scripts/build-local-pages.mjs' : relative);
    if (!dates.has(source)) {
      let date = '';
      const legalSource={'privacy-policy.html':'legal-privacy-uk.md','terms-of-service.html':'legal-terms-uk.md','data-deletion.html':'legal-data-deletion-uk.md'}[relative];
      const sources = relative.startsWith('dlia-') ? ['content/audience-segments.mjs','scripts/audience-landings.mjs','scripts/build-local-pages.mjs','data/kits.json'] : relative==='index.html' ? ['index.html','content/homepage.md','scripts/build-homepage.mjs','contacts.js','data/service-rates.js','data/kits.json'] : legalSource ? [relative,'content/'+legalSource,'scripts/build-legal-pages.mjs','contacts.js'] : relative.startsWith('products/') ? [source,'scripts/build-product-pages.mjs','scripts/product-seo.mjs','scripts/product-copy.mjs','scripts/localize-catalog.mjs'] : [source];
      try { date = execFileSync('git', ['log', '-1', '--format=%cI', '--', ...sources], {encoding:'utf8', stdio:['ignore','pipe','ignore']}).trim(); } catch {}
      dates.set(source, date);
    }
    return dates.get(source);
  }
  async function walk(folder) {
    for (const entry of await fs.readdir(folder, {withFileTypes:true})) {
      const file = path.join(folder, entry.name);
      if (entry.isDirectory()) {
        if (entry.name !== 'assets') await walk(file);
      } else if (entry.name.endsWith('.html')) {
        const relative = path.relative(directory, file).replaceAll('\\', '/');
        const route = '/' + relative.replace(/(^|\/)index\.html$/, '$1');
        const url = origin + route;
        let html = await fs.readFile(file, 'utf8');
        const privatePage = /^(admin(?:\/|\.html$)|blanks\/|social-posts\/|.*oauth.*\.html$)/i.test(relative);
        const redirect = /http-equiv=["']refresh["']/i.test(html);
        if (!privatePage && !redirect) html = regionalLinks(html);
        if (!privatePage && !redirect && !html.includes('"@type":"BreadcrumbList"') && relative.startsWith('products/')) {
          const name=html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/)?.[1]?.replace(/&amp;/g,'&').replace(/&quot;/g,'"').replace(/&#39;/g,"'")||'Товар';
          const breadcrumb={'@context':'https://schema.org','@type':'BreadcrumbList',itemListElement:[['Головна',origin+'/'],['Каталог',origin+'/catalog.html'],[name,url]].map(([name,item],i)=>({'@type':'ListItem',position:i+1,name,item}))};
          html=html.replace('</head>',`<script type="application/ld+json">${JSON.stringify(breadcrumb).replace(/</g,'\\u003c')}</script></head>`);
        }
        if (/^(videosposterezhennia|videodomofony|rezervne-zhyvlennia)\/index.html$/.test(relative)) {
          const name=html.match(/<h1>([^<]+)<\/h1>/)?.[1];
          const schema={'@context':'https://schema.org','@type':'Service',name,provider:{'@id':origin+'/#business'},url,areaServed:['Київ','Вишгород','Київська область']};
          html=html.replace('</head>',`<script type="application/ld+json">${JSON.stringify(schema)}</script></head>`);
        }
        if (!privatePage && !redirect && !html.includes('href="/blog/"')) {
          const link='<nav aria-label="Корисні матеріали"><a href="/blog/">Блог — корисне про системи безпеки</a></nav>';
          html=html.includes('</footer>')?html.replace('</footer>',link+'</footer>'):html.replace('</main>',link+'</main>');
        }
        if (!privatePage && !redirect && !html.includes('"@type":"HomeAndConstructionBusiness"')) {
          html = html.replace('</head>', `<script type="application/ld+json">${JSON.stringify(organizationSchema()).replace(/</g,'\\u003c')}</script></head>`);
        }
        if (privatePage) {
          html = html.replace(/<meta\b[^>]*name=["']robots["'][^>]*>/gi, '');
          html = html.replace(/<\/head>/i, '<meta name="robots" content="noindex,nofollow"></head>');
        }
        if (!redirect) {
          html = html.replace(/<link\b[^>]*rel=["']canonical["'][^>]*>/gi, '');
          html = html.replace(/<\/head>/i, `<link rel="canonical" href="${url}"></head>`);
        }
        html = html.replace(/href=(["'])(?:\.\/)?index\.html#/g, 'href=$1/#');
        // The root document remains accessible at /index.html, but internal
        // root navigation should consistently point to its canonical URL.
        if (!relative.includes('/')) html = html.replace(/href=(["'])(?:\.\/|\/)?index\.html(?=["'])/g,'href=$1/');
        html = enhanceHead(html);
        await fs.writeFile(file, html);
        if (!privatePage && !redirect && !/<meta[^>]+content=["'][^"']*noindex/i.test(html)) {
          if (!/<title>[^<]+<\/title>/i.test(html) || !/<meta[^>]+name="description"[^>]+content="[^"]+"/i.test(html)) throw new Error(`Missing SEO metadata: ${relative}`);
          maps[relative.startsWith('products/') ? 'products' : 'pages'].push({url, date:modified(relative)});
        }
      }
    }
  }
  await addIndexedProductLinks(directory);
  await walk(directory);
  for (const [name, entries] of Object.entries(maps)) {
    entries.sort((a,b) => a.url.localeCompare(b.url));
    await fs.writeFile(path.join(directory, `sitemap-${name}.xml`), '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + entries.map(({url,date})=>`<url><loc>${xml(url)}</loc>${date?`<lastmod>${date}</lastmod>`:""}</url>`).join('') + '</urlset>');
  }
  await fs.writeFile(path.join(directory, 'sitemap.xml'), '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + Object.keys(maps).map(name=>`<sitemap><loc>${origin}/sitemap-${name}.xml</loc></sitemap>`).join('') + '</sitemapindex>');
  console.log(`Sitemap: ${maps.pages.length} pages, ${maps.products.length} products`);
}

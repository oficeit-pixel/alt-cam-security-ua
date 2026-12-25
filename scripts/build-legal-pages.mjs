import fs from 'node:fs/promises';
import path from 'node:path';
import {contacts} from './contacts.mjs';
import {markdown,escape} from './lib/landing-md.mjs';
const pages=[
 ['privacy-policy.html','legal-privacy-uk.md','Політика конфіденційності ALT-CAM','Обробка персональних даних, аналітика за згодою, права користувачів та контакти ALT-CAM.'],
 ['terms-of-service.html','legal-terms-uk.md','Умови використання та послуги ALT-CAM','Порядок замовлення обладнання й монтажу ALT-CAM, погодження вартості, доставка та права клієнтів.'],
 ['data-deletion.html','legal-data-deletion-uk.md','Видалення персональних даних','Як звернутися до ALT-CAM щодо видалення персональних даних, відкликання згоди та очищення даних браузера.'],
];
export function prepareLegal(source){
 let s=source.replace(/\r/g,'').split('\n---\n').slice(1).join('\n---\n');
 const title=s.match(/^# (.+)$/m)?.[1];if(!title)throw Error('Missing legal title');
 s=s.replace(/^# .+$/m,'');
 const omitted=[];
 const html=s.split(/^## /m).map((part,i)=>{
  const [heading,...lines]=part.split('\n');
  if(!i)return markdown(part,{omitted});
  const body=markdown(lines.join('\n'),{omitted});
  return body?`<h2>${escape(heading)}</h2>${body}`:'';
 }).join('');
 return {title,html,omitted};
}
export async function buildLegalPages(out){
 const withheld=[];
 if(!contacts.legalName||!contacts.legalAddress)withheld.push({source:'contacts.js',text:'Підтвердити юридичне найменування й адресу оператора персональних даних; не вигадувати реквізити. Узгодити строки зберігання та фактичні договори із сервісами.'});
 for(const [file,source,title,description] of pages){
  const original=await fs.readFile(new URL('../'+file,import.meta.url),'utf8');
  const content=prepareLegal(await fs.readFile(new URL('../content/'+source,import.meta.url),'utf8'));
  withheld.push(...content.omitted.map(text=>({source,text})));
  const contact=`<p>ALT-CAM · <a href="mailto:${escape(contacts.email)}">${escape(contacts.email)}</a> · <a href="tel:${escape(contacts.phone)}">${escape(contacts.phoneLabel)}</a></p>`;
  const identity=contacts.legalName&&contacts.legalAddress?`<p>${[contacts.legalName,contacts.legalCode,contacts.legalAddress].filter(Boolean).map(escape).join(' · ')}</p>`:'';
  const html=original.replace(/<title>[\s\S]*?<\/title>/,`<title>${title}</title>`).replace(/<meta name="description" content="[^"]*">/,`<meta name="description" content="${description}">`)
   .replace('</head>','<link rel="stylesheet" href="/legal.css"></head>')
   .replace(/<main[^>]*>[\s\S]*?<\/main>/,`<main><nav aria-label="Навігація"><a href="/">← На головну ALT-CAM</a></nav><section id="uk" lang="uk"><h1>${escape(content.title)}</h1>${content.html}<h2>Зв’язок з ALT-CAM</h2>${identity}${contact}<p><a href="/privacy-policy.html">Конфіденційність</a> · <a href="/terms-of-service.html">Умови</a> · <a href="/delivery-and-returns.html">Доставка й повернення</a> · <a href="/data-deletion.html">Видалення даних</a></p></section></main>`);
  if(/\[(?:ЗАПОВНИТИ|ПІДТВЕРДИТИ)/.test(html))throw Error('Legal placeholder leak');
  await fs.writeFile(path.join(out,file),html);
 }
 await fs.writeFile(path.join(out,'..','legal-withheld.json'),JSON.stringify(withheld,null,2));
}

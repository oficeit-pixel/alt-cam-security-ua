import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {buildLegalPages} from './build-legal-pages.mjs';
const parent=await fs.mkdtemp(path.join(os.tmpdir(),'altcam-legal-')),out=path.join(parent,'site');
try{
 await fs.mkdir(out);await buildLegalPages(out);
 for(const file of ['privacy-policy.html','terms-of-service.html','data-deletion.html']){
  const html=await fs.readFile(path.join(out,file),'utf8');
  assert.equal((html.match(/<h1>/g)||[]).length,1);
  assert(html.includes('id="uk" lang="uk"'));assert(!html.includes('id="en"'));assert(!html.includes('lang="en"'));
  assert(html.includes('25 грудня 2026 року'));assert(!/Last updated|Your choices|What happens next/.test(html));
  assert(html.includes('mailto:altcam.ua@gmail.com'));assert(html.includes('href="tel:+380630607088"'));
  assert(!/\[(ЗАПОВНИТИ|ПІДТВЕРДИТИ)/.test(html));assert(!html.includes('Для Codex'));
 }
 const privacy=await fs.readFile(path.join(out,'privacy-policy.html'),'utf8');
 assert(privacy.includes('Neon Postgres'));assert(privacy.includes('Ваші права'));
 const terms=await fs.readFile(path.join(out,'terms-of-service.html'),'utf8');
 assert(terms.includes('Менеджер визначає продавця після отримання заявки'));
 assert(terms.includes('повторне погодження клієнта'));
 assert(terms.includes('винагороду ALT-CAM виплачує партнер'));
 assert(terms.includes('ALT-CAM координує звернення клієнта'));
 assert(terms.includes('Окрема комісія ALT-CAM з клієнта за цю модель не стягується'));
 assert(privacy.includes('лише якщо ви погодилися'));assert(privacy.includes('GitHub Pages'));assert(privacy.includes('Google Gemini'));assert(privacy.includes('WhatsApp'));assert(privacy.includes('https://zakon.rada.gov.ua/laws/show/2297-17'));assert(!privacy.includes('знеособлена статистика'));
 console.log('Legal pages passed: Ukrainian-only release, stable URLs, contacts, no placeholders');
}finally{await fs.rm(parent,{recursive:true,force:true});}

/** Execute real mobile widget with synthetic localhost API. Never opens t.me/wa.me. */
const assert=require('node:assert/strict'),fs=require('node:fs'),http=require('node:http'),path=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const token='A'.repeat(43),ref='R'.repeat(16),events=[],mutations=[];
 let consent=false, verified=false, retry=true;
 const server=http.createServer(async(req,res)=>{
  const u=new URL(req.url,'http://127.0.0.1');
  const json=(x,n=200)=>{res.writeHead(n,{'Content-Type':'application/json'});res.end(JSON.stringify(x));};
  if(u.pathname==='/'){res.writeHead(200,{'Content-Type':'text/html'});res.end('<meta charset=utf-8><script>window.ALTCAM_CONTACTS={apiBase:location.origin}</script><body><script src="/ai-chat.js"></script>');return;}
  if(u.pathname==='/ai-chat.js'){res.writeHead(200,{'Content-Type':'application/javascript'});res.end(fs.readFileSync(path.resolve(__dirname,'../ai-chat.js')));return;}
  if(u.pathname==='/api/ai/status')return json({enabled:false,manager_chat:true,whatsapp_preference:true});
  if(u.pathname==='/api/web-chat/start')return json({ok:true,token});
  if(!u.pathname.startsWith('/api/web-chat/'))return json({ok:false},404);
  assert.equal(req.headers.authorization,'Bearer '+token);assert.equal(req.url.includes(token),false);
  const op=u.pathname.split('/').at(-1);
  if(op==='inbox')return json({ok:true,handed_off:events.length>0,closed:false,telegram_linked:false,whatsapp_opted_in:consent,
   whatsapp_url:verified ? 'https://wa.me/12025550107?text='+ref : null,
   messages:events.filter(x=>Number(x.id)>Number(u.searchParams.get('after')))});
  let raw='';for await(const b of req)raw+=b;const input=JSON.parse(raw);mutations.push({op,input});
  if(op==='messages'){
   if(retry){retry=false;return json({ok:false},503);}
   events.push({id:'1',role:'user',text:input.message},{id:'2',role:'manager',text:'QA reply <b>plain</b>'});
  }
  if(op==='telegram'){assert.equal(input.consent,true);return json({ok:true,url:'https://t.me/AltCamSecurityUaBot?start=w'+'T'.repeat(43)});}
  if(op==='whatsapp'){consent=input.consent;if(consent)assert.equal(input.phone,'+12025550123');else assert.equal(input.phone,undefined);}
  return json({ok:true});
 });
 await new Promise(r=>server.listen(0,'127.0.0.1',r));let browser;
 try {
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_BIN||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
  const p=await browser.newPage({viewport:{width:390,height:844}});
  await p.goto('http://127.0.0.1:'+server.address().port);
  const widget=p.getByRole('button',{name:'💬 Чат із менеджером'});
  const input=p.getByRole('textbox',{name:'Ваше запитання'});
  await widget.click();await input.fill('Synthetic site inquiry');await input.press('Enter');
  await p.getByText('Не вдалося підтвердити збереження.',{exact:false}).waitFor();
  await input.press('Enter');
  await p.getByText('Менеджер: QA reply <b>plain</b>',{exact:true}).waitFor();
  const msg=mutations.filter(x=>x.op==='messages');
  assert.equal(msg.length,2);assert.equal(msg[0].input.request_id,msg[1].input.request_id);
  assert.equal(await p.locator('.aic-msg b').count(),0);
  const company=p.getByRole('link',{name:'Відкрити WhatsApp ALT-CAM'});assert.equal(await company.count(),0);
  const phone=p.getByRole('textbox',{name:'Номер WhatsApp'});
  const save=p.getByRole('button',{name:'Зберегти дозвіл WhatsApp'});
  await phone.fill('+12025550123');await save.click();assert.equal(mutations.some(x=>x.op==='whatsapp'),false);
  await p.getByRole('checkbox',{name:/Погоджуюсь/}).check();await save.click();
  await p.getByText('WhatsApp дозволено для ручної відповіді менеджера.').waitFor();
  await p.getByRole('button',{name:'Скасувати дозвіл WhatsApp'}).click();await phone.waitFor();
  verified=true;await p.reload();await widget.click();await p.getByText('Менеджер: QA reply <b>plain</b>',{exact:true}).waitFor();
  assert.equal(await company.getAttribute('href'),'https://wa.me/12025550107?text='+ref);
  assert.equal(mutations.some(x=>x.op==='telegram'),false);
  await p.getByRole('button',{name:'Погоджуюсь підключити Telegram'}).click();
  assert.match(await p.getByRole('link',{name:'Відкрити Telegram і натиснути Start'}).getAttribute('href'),/start=wT{43}$/);
  console.log('WEB_CHANNELS_UI_OK mobile, same-thread retry/reload, explicit WhatsApp consent/revoke, company URL absent unless verified, opaque ref only, Telegram explicit');
 } finally {if(browser)await browser.close();server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

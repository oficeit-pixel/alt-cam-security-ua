// Authenticated admin entry-point tests with a synthetic CRM, no external mutations.
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
const root=path.resolve('_site');
const hardware={id:'viatec-123',type:'product',name:'QA camera',price:1000,quantity:1};
const orders=[
 {id:1,order_number:'QA-SERVICE',customer:{name:'QA Замовник',phone:'+380000000000'},delivery:{city:'QA',comment:'Монтаж камери'},tracking_provider:'ukrposhta',tracking_number:'QA-TRACK',items:[hardware,{id:'service-video',type:'service',name:'Монтаж камер',quantity:1,price:0}],status:'new',subtotal:1000,status_history:[]},
 {id:2,order_number:'QA-HARDWARE',customer:{name:'QA Товар',phone:'+380000000001'},delivery:{city:'QA'},items:[hardware],status:'new',subtotal:1000,status_history:[]}
];
const leads=[{id:121,type:'chat_widget',name:'QA Клієнт',phone:'+380000000002',email:'',telegram:'',message:'Уже установленные камеры подключить к телефону и отремонтировать видеодомофон COMMAX.',telegram_sent:true,created_at:'2026-12-29T10:00:00Z'},{id:122,type:'catalog_consultation',name:'QA Товар',phone:'+380000000003',message:'Ціна камери?',created_at:'2026-12-29T10:00:00Z'}];
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_BIN?{executablePath:process.env.CHROMIUM_BIN,args:['--no-sandbox']}:{channel:process.env.PW_CHANNEL||undefined})});
 try {for(const width of [390,1440]){
  const context=await browser.newContext({viewport:{width,height:844}}),errors=[],requests=[],writes=[];let failDashboard=true,failUsers=true,failAudit=false,loginStatus=503;
  await context.addInitScript(()=>{sessionStorage.setItem('altcam-admin-token','QA-TOKEN');window.print=()=>{window.__qaPrinted=true;};});
  await context.route('**/*',async route=>{
   const r=route.request(),u=new URL(r.url());
   if(u.hostname==='alt-cam-crm-api.onrender.com'){
    const headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'GET,OPTIONS'};
    if(r.method()==='OPTIONS')return route.fulfill({status:204,headers});
    requests.push(u.pathname);
    if(u.pathname==='/api/admin/dashboard'&&failDashboard){failDashboard=false;return route.fulfill({status:503,headers,json:{error:'temporary'}});}
    if(u.pathname==='/api/admin/users'&&r.method()==='GET'&&failUsers){failUsers=false;return route.fulfill({status:503,headers,json:{error:'temporary'}});}
    if(u.pathname==='/api/admin/audit'&&failAudit)return route.fulfill({status:401,headers,json:{error:'unauthorized'}});
    if(u.pathname==='/api/admin/login')return route.fulfill({status:loginStatus,headers,json:{error:loginStatus===401?'invalid_credentials':'temporary'}});

    if(r.method()!=='GET'){writes.push([r.method(),u.pathname]);if(/^\/api\/admin\/orders\/1\/(drive-folder|tracking\/refresh|supplier-message\/approve|customer-data)$/.test(u.pathname)){await new Promise(resolve=>setTimeout(resolve,200));return route.fulfill({headers,json:{ok:true,raw_status:'QA',recipient:'@QA',telegram_url:'https://t.me/QA'}});}if(['/api/admin/users','/api/admin/change-password','/api/admin/integrations/email/sync'].includes(u.pathname))return route.fulfill({headers,json:{ok:true,messages_found:0,orders_updated:0}});return route.abort();}
    if(u.pathname==='/api/admin/orders/1')await new Promise(resolve=>setTimeout(resolve,120));
    const data={
     '/api/admin/me':{user:{id:1,name:'QA Менеджер',role:'chief'}},
     '/api/admin/dashboard':{orders:2,new_orders:2,revenue:2000,events_30d:0,popular:[],attention_orders:[],recent_orders:[]},
     '/api/admin/orders':{orders,total:2},'/api/admin/orders/1':{order:orders[0]},'/api/admin/orders/2':{order:orders[1]},
     '/api/admin/assignees':{admins:[]},'/api/admin/leads':{leads},'/api/admin/users':{admins:[]}
    }[u.pathname];
    return route.fulfill({status:data?200:404,headers,json:data||{error:'mock_missing'}});
   }
   if(u.origin!=='http://work-act.test')return route.abort();
   const name=decodeURIComponent(u.pathname.endsWith('/')?u.pathname+'index.html':u.pathname),file=path.resolve(root,'.'+name);
   if(!file.startsWith(root+path.sep))return route.abort();
   try{return await route.fulfill({path:file});}catch{return route.abort();}
  });
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error'&&/Content Security Policy|violates the following/i.test(m.text()))errors.push(m.text());});
  await page.goto('http://work-act.test/'+(width===390?'admin/':'admin.html'),{waitUntil:'domcontentloaded'});
  await page.locator('#app').waitFor({state:'visible'});
  await page.locator('#admin-load-status').waitFor({state:'visible'});
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('altcam-admin-token')),'QA-TOKEN');
  await page.locator('[data-view="dashboard"]').click();await page.locator('#admin-load-status').waitFor({state:'hidden'});
  await page.locator('#metrics .metric').first().waitFor();
  await page.locator('[data-view="users"]').click();await page.locator('#admin-load-status').waitFor({state:'visible'});
  await page.locator('[data-view="users"]').click();await page.locator('#admin-load-status').waitFor({state:'hidden'});

  await page.locator('[data-view="orders"]').click();
  await page.evaluate(()=>Promise.all([openOrder(1),openOrder(2)]));
  assert.equal(await page.locator('#drawer-number').innerText(),'QA-HARDWARE');
  await page.locator('[data-close-order]').last().click();
  // Simulate delayed mutation then switch order. No actual supplier message or deletion.
  for(const [selector,confirm,path] of [
   ['[data-create-drive]',false,'drive-folder'],['[data-refresh-tracking]',false,'tracking/refresh'],
   ['[data-supplier-message][data-supplier-event="order_to_supplier"]',true,'supplier-message/approve'],
   ['#delete-customer-data',true,'customer-data']]){
    await page.evaluate(()=>openOrder(1));const before=writes.length;
    if(confirm)page.once('dialog',d=>d.accept());
    const button=page.locator(selector);await button.first().click();
    await page.evaluate(()=>openOrder(2));
    await page.waitForTimeout(300);
    assert.equal(await page.locator('#drawer-number').innerText(),'QA-HARDWARE');
    assert.equal(await page.locator('#order-integration-status').innerText(),'');
    assert.equal(await page.locator('#order-save-status').innerText(),'');
    assert.deepEqual(writes.slice(before),[[path==='customer-data'?'DELETE':'POST','/api/admin/orders/1/'+path]]);
    await page.locator('[data-close-order]').last().click();
  }
  writes.length=0;
  await page.locator('[data-id="2"]').click();await page.locator('#order-drawer').waitFor({state:'visible'});
  assert.equal(await page.locator('#order-details .wa-open').count(),0);
  await page.locator('[data-close-order]').last().click();
  await page.locator('[data-id="1"]').click();await page.locator('#order-details .wa-open').click();
  const dialog=page.locator('#work-act-dialog');
  assert.equal(await dialog.getByLabel('Напрям робіт',{exact:true}).inputValue(),'cctv');
  assert.equal(await dialog.getByLabel('Вид робіт',{exact:true}).inputValue(),'new');
  assert.equal(await dialog.getByLabel('№ заявки / замовлення',{exact:true}).inputValue(),'QA-SERVICE');
  assert.equal(await dialog.getByLabel('Замовник / ПІБ',{exact:true}).inputValue(),'QA Замовник');
  assert.equal(await dialog.getByLabel('Точна адреса (уточнити на об’єкті)',{exact:true}).inputValue(),'');
  // A travel-only amount is valid arithmetic, but cannot print as a final work act.
  const fillHeader=async()=>{
   for(const [label,value] of [['Точна адреса (уточнити на об’єкті)','QA адреса'],['Виконавець / інженер','QA інженер'],['Дата виконання','2026-12-30'],['Погодження ціни та обсягу (дата / ким / №)','QA погоджено'],['Фактичний результат / перевірки','QA діагностика']])await dialog.getByLabel(label,{exact:true}).fill(value);
   await dialog.getByLabel('Виїзд, грн (0, якщо не застосовується)').fill('1000');
   await dialog.getByLabel('Знижка, грн (0, якщо немає)').fill('0');
   await dialog.getByLabel('Аванс / сплачено, грн (0, якщо немає)').fill('0');
   await dialog.locator('#wa-confirm input').check();
  };
  const verifyDraft=async()=>{
   assert.equal(await dialog.locator('#wa-print-button').innerText(),'Друк чернетки / PDF');
   assert.match(await dialog.locator('#wa-errors').innerText(),/Додайте фактично виконану роботу/);
   await dialog.locator('#wa-print-button').click();
   assert.match(await page.locator('#work-act-print').textContent(),/ЧЕРНЕТКА/);
   if(process.env.WORK_ACT_PDF&&width===1440)await page.pdf({path:process.env.WORK_ACT_PDF.replace(/\.pdf$/,'-draft.pdf'),format:'A4',printBackground:true});
   await page.evaluate(()=>window.dispatchEvent(new Event('afterprint')));
  };
  await fillHeader();await verifyDraft();
  await dialog.getByLabel('Вид робіт',{exact:true}).selectOption('repair');
  await dialog.getByLabel('Погоджена повна ціна РОБІТ без обладнання, грн').fill('10000');
  for(let i=1;i<=7;i++){await dialog.getByLabel('Справне до нас, % '+i,{exact:true}).fill([2,3].includes(i)?'100':'0');await dialog.getByLabel('Виконано нами, % '+i,{exact:true}).fill([2,3].includes(i)?'0':'100');}
  await dialog.getByLabel('Виїзд, грн (0, якщо не застосовується)').fill('1000');
  await dialog.getByLabel('Знижка, грн (0, якщо немає)').fill('0');
  await dialog.getByLabel('Аванс / сплачено, грн (0, якщо немає)').fill('2000');
  assert.match(await dialog.locator('#wa-total').innerText(),/7\s*000,00/);assert.match(await dialog.locator('#wa-balance').innerText(),/5\s*000,00/);
  assert.equal(await dialog.locator('#wa-print-button').innerText(),'Друк чернетки / PDF');
  await dialog.getByLabel('Точна адреса (уточнити на об’єкті)',{exact:true}).fill('QA адреса');
  await dialog.getByLabel('Виконавець / інженер',{exact:true}).fill('QA інженер');
  await dialog.getByLabel('Дата виконання',{exact:true}).fill('2026-12-30');
  await dialog.getByLabel('Погодження ціни та обсягу (дата / ким / №)',{exact:true}).fill('QA погоджено');
  await dialog.getByLabel('Фактичний результат / перевірки',{exact:true}).fill('QA результат');
  await dialog.locator('#wa-confirm input').check();
  assert.equal(await dialog.locator('#wa-print-button').innerText(),'Друк акта / PDF');
  assert.ok(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+2),'dialog fits viewport');
  await dialog.locator('#wa-print-button').click();assert.equal(await page.evaluate(()=>window.__qaPrinted),true);
  assert.match(await page.locator('#work-act-print').textContent(),/QA-SERVICE/);assert.doesNotMatch(await page.locator('#work-act-print').textContent(),/ЧЕРНЕТКА/);
  if(process.env.WORK_ACT_PDF&&width===1440)await page.pdf({path:process.env.WORK_ACT_PDF,format:'A4',printBackground:true});
  await page.evaluate(()=>window.dispatchEvent(new Event('afterprint')));
  assert.equal(await page.locator('#work-act-print').textContent(),'');
  page.once('dialog',d=>d.dismiss());await dialog.getByRole('button',{name:'Закрити',exact:true}).first().click();assert.equal(await dialog.isVisible(),true);assert.match(await dialog.locator('#wa-total').innerText(),/7\s*000,00/);
  page.once('dialog',d=>d.accept());await dialog.getByRole('button',{name:'Закрити',exact:true}).first().click();await dialog.waitFor({state:'hidden'});assert.equal(await dialog.textContent(),'');
  await page.locator('[data-close-order]').last().click();
  await page.locator('[data-view="site-leads"]').click();await page.locator('#site-leads-list article').first().waitFor();
  assert.equal(await page.locator('#site-leads-list .wa-open').count(),1);
  await page.locator('#site-leads-list .wa-open').click();
  assert.equal(await dialog.getByLabel('Напрям робіт',{exact:true}).inputValue(),'');
  assert.equal(await dialog.getByLabel('№ заявки / замовлення',{exact:true}).inputValue(),'Заявка №121');
  await dialog.getByLabel('Напрям робіт',{exact:true}).selectOption('intercom');
  await dialog.getByLabel('Вид робіт',{exact:true}).selectOption('service');
  await dialog.getByLabel('Режим оплати сервісу',{exact:true}).selectOption('hourly');
  await fillHeader();await verifyDraft();
  await dialog.getByLabel('Кількість 1',{exact:true}).first().fill('0');
  await dialog.getByLabel('Ціна / од., грн 1',{exact:true}).first().fill('0');
  await dialog.locator('#wa-confirm input').check();await verifyDraft();
  await dialog.getByLabel('Кількість 1',{exact:true}).first().fill('1');
  await dialog.locator('#wa-confirm input').check();
  assert.equal(await dialog.locator('#wa-print-button').innerText(),'Друк акта / PDF');
  await dialog.locator('#wa-print-button').click();assert.doesNotMatch(await page.locator('#work-act-print').textContent(),/ЧЕРНЕТКА/);
  if(process.env.WORK_ACT_PDF&&width===1440)await page.pdf({path:process.env.WORK_ACT_PDF.replace(/\.pdf$/,'-free.pdf'),format:'A4',printBackground:true});
  await page.evaluate(()=>window.dispatchEvent(new Event('afterprint')));
  await dialog.getByLabel('Кількість 1',{exact:true}).first().fill('1.5');
  await dialog.getByLabel('Ціна / од., грн 1',{exact:true}).first().fill('1000');
  await dialog.getByLabel('Виїзд, грн (0, якщо не застосовується)').fill('1000');await dialog.getByLabel('Знижка, грн (0, якщо немає)').fill('0');await dialog.getByLabel('Аванс / сплачено, грн (0, якщо немає)').fill('0');
  assert.match(await dialog.locator('#wa-total').innerText(),/2\s*500,00/);
  page.once('dialog',d=>d.dismiss());await page.keyboard.press('Escape');assert.equal(await dialog.isVisible(),true);
  page.once('dialog',d=>d.accept());await page.keyboard.press('Escape');assert.equal(await dialog.textContent(),'');
  await page.locator('[data-view="dashboard"]').click();await page.getByRole('button',{name:'Новий бланк акта'}).click();
  assert.equal(await dialog.getByLabel('Замовник / ПІБ',{exact:true}).inputValue(),'');
  await page.keyboard.press('Escape');
  await page.locator('#email-sync').click();await page.getByText(/Знайдено листів: 0/).waitFor();await page.waitForFunction(()=>!document.querySelector('#email-sync').disabled);
  await page.locator('[data-view="users"]').click();
  await page.locator('#user-form [name="name"]').fill('QA user');await page.locator('#user-form [name="email"]').fill('qa@example.invalid');await page.locator('#user-form [name="password"]').fill('MockPassword123');
  await page.locator('#user-form button').click();await page.getByText('Адміністратора створено.').waitFor();assert.equal(await page.locator('#user-form [name="password"]').inputValue(),'');
  await page.locator('[data-view="security"]').click();for(const field of ['current_password','new_password','new_password_confirm'])await page.locator('#change-password-form [name="'+field+'"]').fill('MockPassword123');
  await page.locator('#change-password-form button').click();await page.getByText('Пароль успішно змінено.').waitFor();assert.equal(await page.locator('#change-password-form [name="new_password"]').inputValue(),'');
  failAudit=true;await page.locator('[data-view="audit"]').click();await page.locator('#app').waitFor({state:'hidden'});await page.getByText('Сеанс завершився. Увійдіть знову.').waitFor();
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('altcam-admin-token')),null);
  const login=async()=>{await page.locator('#login-form [name="email"]').fill('qa@example.invalid');await page.locator('#login-form [name="password"]').fill('MockPassword123');await page.locator('#login-form button:not([type])').click();};
  await login();await page.getByText('Не вдалося з’єднатися із сервером. Спробуйте ще раз.').waitFor();
  loginStatus=401;await login();await page.getByText('Невірний email або пароль.').waitFor();
  assert.equal(await page.locator('#app').isHidden(),true);
  assert.equal(await page.locator('#site-leads-list').textContent(),'');
  assert.equal(await page.locator('#order-list').textContent(),'');assert.deepEqual(writes,[['POST','/api/admin/integrations/email/sync'],['POST','/api/admin/users'],['POST','/api/admin/change-password']]);assert.deepEqual(errors,[]);
  assert.ok(requests.includes('/api/admin/leads'));console.log('Work act authenticated flows, calculation, print, cleanup PASS',width);
  await context.close();
 }}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

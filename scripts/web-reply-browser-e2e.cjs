const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const origin='http://127.0.0.1:'+process.env.QA_HTTP_PORT;
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_BIN,args:['--no-sandbox']});
 try{
  const first=await browser.newContext({viewport:{width:390,height:844}});
  const second=await browser.newContext();
  for(const c of [first,second]) await c.route('**/*',r=>r.request().url().startsWith(origin+'/')?r.continue():r.abort());
  const p=await first.newPage();
  await p.goto(origin);
  const openChat=async page=>{
   await page.getByRole('button',{name:'Напишіть нам',exact:true}).click();
   await page.getByRole('button',{name:'Чат із менеджером',exact:true}).click();
   await page.getByRole('textbox',{name:'Ваше запитання'}).waitFor();
  };
  const msg='QA: потрібне підключення камери до телефону.';
  const reply='Менеджер: QA: це відповідь у вихідному чаті.';
  await openChat(p);
  const input=p.getByRole('textbox',{name:'Ваше запитання'});
  await input.fill(msg);
  // Let both requests hit the real HTTP server but hide the first response from the browser.
  // The fixture then checks the database and chat transport for exactly one actual send.
  let sends=0;const requestIds=[];
  await p.route('**/api/web-chat/messages',async route=>{
    const data=route.request().postDataJSON();
    requestIds.push(data.request_id);
    const actual=await route.fetch();
    assert.equal(actual.status(),200);
    if(++sends===1) return route.fulfill({status:503,body:'{}',contentType:'application/json'});
    return route.fulfill({response:actual});
  });
  await input.press('Enter');
  await p.getByText('Не вдалося підтвердити збереження.',{exact:false}).waitFor();
  await input.press('Enter');
  await p.getByText(msg,{exact:true}).waitFor();
  assert.equal(sends,2);assert.equal(requestIds[0],requestIds[1]);
  const managed=await p.request.post(origin+'/__local_qa_manager');
  assert.equal(managed.status(),200);
  await p.getByText(reply,{exact:true}).waitFor();
  assert.equal(await p.getByText(reply,{exact:true}).count(),1);
  await p.reload();
  await openChat(p);
  await p.getByText(reply,{exact:true}).waitFor();
  const other=await second.newPage();await other.goto(origin);await openChat(other);
  assert.equal(await other.getByText(reply,{exact:true}).count(),0);
  console.log('ALT_CAM_REAL_BROWSER_FLOW_OK: 1 lead, 1 manager card, double-click safe, 1 visible reply, isolated second browser, no external Telegram.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

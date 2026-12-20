const assert = require('node:assert/strict');
const {chromium} = require('playwright');

(async () => {
  const origin = 'http://127.0.0.1:' + process.env.QA_HTTP_PORT;
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_BIN,args:['--no-sandbox']});
  try {
    const context = await browser.newContext({viewport:{width:390,height:844}});
    const other = await browser.newContext();
    for (const x of [context,other]) await x.route('**/*',r=>r.request().url().startsWith(origin+'/')?r.continue():r.abort());
    const page = await context.newPage();
    const open = async p => {
      await p.getByRole('button',{name:'Напишіть нам',exact:true}).click();
      await p.getByRole('button',{name:'Чат із менеджером',exact:true}).click();
    };
    await page.goto(origin);
    const out = await page.evaluate(async () => {
      const token = await window.AltcamLead.checkoutThread();
      const result = await window.AltcamLead.post('/api/orders',{
        customer:{name:'Олена',phone:'05012'}, delivery:{type:'branch',city:'Тестове місто',place:''},
        items:[{id:'yugtorg-40769',quantity:2}]
      },token);
      window.AltcamLead.rememberCheckoutThread(token);
      return result;
    });
    assert.equal(out.web_chat_linked,true);
    await open(page);
    const form = page.getByRole('form',{name:'Уточнення доставки'});
    const input = form.getByRole('textbox');
    const save = form.getByRole('button',{name:'Зберегти для доставки'});
    await form.getByText(/ім’я та прізвище/).waitFor();
    await input.fill('Олена Тестова');
    await save.click();
    await form.getByText(/повний номер телефону/).waitFor();
    await input.fill('05012'); await save.click();
    await form.getByRole('status').getByText(/повний номер телефону/).waitFor();
    await input.fill('0501234567'); await save.click();
    await form.getByText(/номер відділення/).waitFor();
    await page.reload(); await open(page);
    await form.getByText(/номер відділення/).waitFor();
    await input.fill('12'); await save.click();
    await page.getByText(/Дані доставки збережено/).waitFor();
    assert.equal(await form.count(),0);
    const outsider = await other.newPage();
    await outsider.goto(origin); await open(outsider);
    assert.equal(await outsider.getByText(/Дані доставки збережено/).count(),0);
    assert.equal(await outsider.getByRole('form',{name:'Уточнення доставки'}).count(),0);
    console.log('ALT_CAM_WEB_DELIVERY_BROWSER_OK');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});

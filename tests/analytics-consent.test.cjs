const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function setup(consent, storage=new Map()){
 const events=[],clicks={};
 const element=()=>({setAttribute(){},append(){},querySelector(){return {}},hidden:false});
 const document={head:element(),body:element(),referrer:'',title:'Test',createElement:element,addEventListener:(name,fn)=>clicks[name]=fn};
 const window={};
 vm.runInNewContext(fs.readFileSync('analytics.js','utf8'),{window,document,
 location:{search:'',origin:'https://example.test',pathname:'/',reload(){}},
 localStorage:{getItem:()=>consent,setItem(){}},sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},URL,URLSearchParams});
 // Replace GA sink only after consent initialization.
 window.gtag=(...args)=>events.push(args);
 const click=(href,channelCta)=>clicks.click({target:{closest:()=>({href,dataset:{channelCta}})}});
 return {window,events,click};
}
test('no analytics without consent, including direct named events',()=>{
 for(const consent of [null,'no']){
  const {window,events,click}=setup(consent);
  for(const name of ['form_submit','quiz_complete','cart_submit','click_telegram','widget_open','widget_submit'])window.altcamAnalytics(name);
  click('https://t.me/altcam_security_ua/344','local_block');
  assert.equal(events.length,0);
 }
});
test('successful lead events preserve aliases and emit one recommended event without personal fields',()=>{
 const {window,events}=setup('yes');
 const mappings=[
  ['submit_lead','form_submit','contact'],['submit_quiz','quiz_complete','quiz'],
  ['submit_calculator','calc_confirm','calculator'],['checkout_completed','cart_submit','order'],
  ['consultation_sent','form_submit','consultation'],['widget_submit','widget_submit','widget'],['ai_chat_lead','form_submit','consultation']
 ];
 for(const [i,[event,alias,type]] of mappings.entries()){
  window.altcamAnalytics(event,{lead_receipt:event==='checkout_completed'?'order:WEB-20261221-ABC123':'lead:'+(99+i),phone:'private-phone',name:'private-name',email:'private-email',order_number:'private-order'});
  assert.deepEqual(events.splice(0).map(([,name,params])=>[name,params.lead_type,JSON.stringify(params).includes('private-')]),
    [[alias,type,false],['generate_lead',type,false]]);
 }
 for(const event of ['form_submit','quiz_complete','calc_confirm','cart_submit','widget_open','lead_fallback_shown']){
  window.altcamAnalytics(event,{phone:'private-phone'});
  assert.deepEqual(events.splice(0).map(([,name,params])=>[name,JSON.stringify(params).includes('private-')]),[[event,false]]);
 }
});
test('Telegram channel and post clicks preserve placement and do not send link details',()=>{
 for(const url of ['https://t.me/altcam_security_ua/','https://t.me/altcam_security_ua/344?start=private-token','https://t.me/s/ALTCAM_SECURITY_UA/344']){
  const {events,click}=setup('yes');
  click(url,'local_block');
  assert.deepEqual(events.map(([,name])=>name),['telegram_channel_click']);
  assert.equal(events[0][2].link_placement,'local_block');
  assert.equal(events[0][2].page_location,'https://example.test/');
  assert.equal(JSON.stringify(events).includes('private-token'),false);
 }
 for(const url of ['https://t.me/AltCamSecurityUaBot?start=secret','https://t.me/altcam_security_ua_other/344','https://t.me/altcam_security_ua/not-a-post','https://example.test/altcam_security_ua/344']){
  const {events,click}=setup('yes');
  click(url);
  assert.equal(events.some(([,name])=>name==='telegram_channel_click'),false);
 }
});
test('mapped messenger clicks preserve old aliases without duplicate clicks',()=>{
 const {window,events}=setup('yes');
 for(const event of ['click_whatsapp','click_whatsapp','click_viber'])window.altcamAnalytics(event);
 assert.deepEqual(events.map(([,name,params])=>[name,params.method]),
  [['click_whatsapp','whatsapp'],['contact_click','whatsapp'],['contact_click','viber']]);
});

test('one conversion per confirmed receipt including retries and same-tab reload',()=>{
 const storage=new Map(), first=setup('yes',storage), other=setup('yes',storage);
 for(const event of ['submit_lead','widget_submit','checkout_completed','ai_chat_lead'])
  first.window.altcamAnalytics(event,{lead_receipt:'lead:411'});
 assert.equal(first.events.filter(([,name])=>name==='generate_lead').length,1);
 for(const candidate of ['', 'lead:0', 'lead:380-number', 'private@example.test', undefined, 'lead:411'])
  other.window.altcamAnalytics('submit_lead',{lead_receipt:candidate});
 assert.equal(other.events.length,0);
 other.window.altcamAnalytics('submit_lead',{lead_receipt:'lead:412'});
 assert.equal(other.events.filter(([,name])=>name==='generate_lead').length,1);
 assert(!JSON.stringify(other.events).includes('lead:412'));
});

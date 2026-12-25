const assert=require('node:assert/strict');
const test=require('node:test');
const vm=require('node:vm');
const fs=require('node:fs');
const src=fs.readFileSync(require('node:path').join(__dirname,'../google-apps-script/Code.gs'),'utf8');
test('relay rejects unauthorized and unknown writes before locking or touching Sheets/Drive',()=>{
  let locks=0, writes=0;
  const ctx={PropertiesService:{getScriptProperties:()=>({getProperty:()=> 'QA_ONLY'})},
    ContentService:{createTextOutput:body=>({setMimeType:()=>JSON.parse(body)}),MimeType:{JSON:'json'}},
    LockService:{getScriptLock:()=>{locks++;return {waitLock(){},hasLock:()=>true,releaseLock(){}};}},
    SpreadsheetApp:{getActiveSpreadsheet:()=>({getSheetByName:()=>({appendRow(){writes++;}})})},
    Utilities:{getUuid:()=> 'TEST-ONLY'}};
  vm.runInNewContext(src,ctx);
  const post=data=>ctx.doPost({postData:{contents:JSON.stringify(data)}});
  for(const data of [{name:'test'}, {kind:'lead_backup'}, {kind:'order_sheet',secret:'wrong'}, {kind:'email'}, {kind:'drive_folder'}]){
    assert.equal(post(data).status,'error');
  }
  assert.equal(post({secret:'QA_ONLY',kind:'bogus'}).message,'unsupported_kind');
  assert.equal(locks,0);assert.equal(writes,0);
  assert.equal(post({secret:'QA_ONLY',kind:'order_sheet',name:'Test'}).status,'success');
  assert.equal(locks,1);assert.equal(writes,1);
});

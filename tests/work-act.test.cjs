const test=require('node:test'),assert=require('node:assert/strict');
const c=require('../blanks/work-act-core.js');
function data(direction,mode){return {direction,mode,base:'10000',rows:c.rowsFor(direction,mode),extras:[],visit:'0',discount:'0',paid:'0',servicePricing:'fixed'};}
test('all eight directions have three distinct templates, with 100% editable weights',()=>{
 assert.equal(Object.keys(c.templates).length,8);
 for(const d of Object.keys(c.templates)){
  assert.equal(c.rowsFor(d,'repair').reduce((sum,x)=>sum+x.weight,0),100);
  for(const m of ['new','service'])assert.ok(c.rowsFor(d,m).length>=4);
  const s=data(d,'repair');s.rows.forEach(x=>{x.prior=0;x.done=100;});assert.equal(c.calculate(s).total,1000000,d);
 }
});
test('25% mounted cameras and 15% cable already done => 60% remaining labor; partial work and advance',()=>{
 const s=data('cctv','repair');s.rows.forEach((r,i)=>{r.prior=[1,2].includes(i)?100:0;r.done=[1,2].includes(i)?0:100;});
 assert.equal(c.calculate(s).work,600000);
 s.visit='1000';s.paid='2000';assert.equal(c.calculate(s).total,700000);assert.equal(c.calculate(s).balance,500000);
 s.rows[2].prior=50;s.rows[2].done=25;assert.equal(c.calculate(s).work,662500);assert.equal(c.calculate(s).rows[2].remaining,25);
 s.rows[2].done=51;assert.equal(c.calculate(s).total,null);s.rows[2].done=25;s.rows[0].weight=11;assert.equal(c.calculate(s).total,null);
});
test('unknown inputs, tampered weights, negative and excessive discount never become a final amount',()=>{
 const s=data('electrical','repair');assert.equal(c.calculate(s).total,null);s.rows.forEach(r=>{r.prior=0;r.done=100;});
 for(const v of ['', 'NaN','-2','2e3','999999999999999','1.001']){s.base=v;assert.equal(c.calculate(s).total,null,v);}
 s.base='10000';s.discount='10001';assert.equal(c.calculate(s).total,null);
 s.discount='100';s.paid='10500';assert.equal(c.calculate(s).balance,-60000);
});
test('new montage itemized quantity, material and visit; unfilled rate blocks totals',()=>{
 const s=data('intercom','new');Object.assign(s.rows[0],{quantity:'2',rate:'600'});Object.assign(s.rows[1],{quantity:'1',rate:'400'});s.extras=[{label:'Кабель',unit:'м',quantity:'12.5',rate:'4.20'}];s.visit='500';s.discount='50';s.paid='200';
 assert.equal(c.calculate(s).total,210250);assert.equal(c.calculate(s).balance,190250);
 s.rows[1].rate='';assert.equal(c.calculate(s).total,null);s.rows[1].rate='0';assert.equal(c.calculate(s).total,170250);
});
test('service mode blocks double counting and supports distinct hourly and fixed work',()=>{
 const s=data('electronics','service');s.servicePricing='hourly';Object.assign(s.rows[0],{quantity:'1.5',rate:'1000'});s.visit='1000';assert.equal(c.calculate(s).total,250000);
 Object.assign(s.rows[1],{quantity:'1',rate:'500'});assert.equal(c.calculate(s).total,null);
 s.servicePricing='mixed';assert.equal(c.calculate(s).total,null);s.distinct=true;assert.equal(c.calculate(s).total,300000);
 s.servicePricing='fixed';assert.equal(c.calculate(s).total,null);
});
test('structured service orders get action, hardware-only and canceled orders do not',()=>{
 const product={id:'viatec-1',type:'product',name:'Камера'};
 assert.equal(c.makeContext('order',{items:[product],delivery:{comment:'Монтаж не потрібен'}}).eligible,false);
 const order={order_number:'QA-01',customer:{name:'QA',phone:'+380000000000'},items:[product,{id:'service-intercom-ip',type:'service',name:'Монтаж IP домофона'}]};
 const x=c.makeContext('order',order,'QA менеджер');assert.equal(x.eligible,true);assert.equal(x.suggested,'intercom');assert.equal(x.mode,'new');assert.equal(x.reference,'QA-01');assert.equal(x.name,'QA');assert.ok(!('address'in x));assert.ok(!('base'in x));
 assert.equal(c.makeContext('order',{...order,status:'canceled'}).eligible,false);
 assert.equal(c.makeContext('order',{items:[product],delivery:{electrical_installation_requested:true}}).suggested,'electrical');
 assert.equal(c.makeContext('order',{items:[product],delivery:{installation:{count:4}}}).suggested,'cctv');
});
test('multidirection lead is a choice, not a guessed price or mode; purchase-only and negation excluded',()=>{
 const x=c.makeContext('lead',{id:1,type:'chat_widget',message:'Уже установленные камеры подключить к телефону, отремонтировать видеодомофон COMMAX. Не работает.'});
 assert.equal(x.eligible,true);assert.deepEqual(x.directions,['cctv','intercom']);assert.equal(x.suggested,'');assert.equal(x.mode,'');
 assert.equal(c.makeContext('lead',{message:'Купити камеру без монтажу'}).eligible,false);
 assert.equal(c.makeContext('lead',{message:'Ціна камери?'}).eligible,false);
 assert.equal(c.makeContext('lead',{type:'quote_confirmation',message:'Кошторис'}).eligible,true);
 assert.equal(c.makeContext('lead',{message:'Налаштування розумного дому'}).suggested,'smart');
});

test('new and service drafts need actual positive quantity; explicit zero rate is valid',()=>{
 for(const mode of ['new','service']){
  const s=data('cctv',mode),i=mode==='service'?1:0;
  s.visit='1000';
  assert.equal(c.calculate(s).total,100000);
  assert.equal(c.calculate(s).recordedWork,false);
  s.extras=[{label:'Матеріали',unit:'шт.',quantity:'1',rate:'200'}];
  assert.equal(c.calculate(s).recordedWork,false);
  Object.assign(s.rows[i],{quantity:'0',rate:'1000'});
  assert.equal(c.calculate(s).recordedWork,false);
  Object.assign(s.rows[i],{quantity:'1',rate:''});
  assert.equal(c.calculate(s).recordedWork,false);
  assert.equal(c.calculate(s).total,null);
  s.rows[i].rate='0';
  assert.equal(c.calculate(s).recordedWork,true);
  assert.equal(c.calculate(s).total,120000);
  s.rows[i].label='';
  assert.equal(c.calculate(s).recordedWork,false);
 }
});

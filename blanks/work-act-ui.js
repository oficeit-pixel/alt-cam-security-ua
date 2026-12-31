(function(){
'use strict';
const core=window.AltcamWorkActCore;
if(!core)return;
const $=(root,sel)=>root.querySelector(sel);
const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
const formatter=new Intl.NumberFormat('uk-UA',{minimumFractionDigits:2,maximumFractionDigits:2});
const money=c=>c===null||c===undefined?'—':formatter.format(c/100)+' ₴';
let dialog,printRoot,state,opener,initialState;
function button(label,action,secondary=false){const b=el('button',label,secondary?'secondary':'');b.type='button';b.addEventListener('click',action);return b;}
function field(label,value,fn,{textarea=false,number=false,percent=false,required=false,max=4000,type='text'}={}){
 const wrapper=el('label',undefined,'wa-field'),caption=el('span',label),input=el(textarea?'textarea':'input');
 if(!textarea)input.type=number?'text':type;
 if(number){input.inputMode='decimal';input.autocomplete='off';input.maxLength=16;}
 else input.maxLength=max;
 if(required)input.required=true;input.value=value??'';input.setAttribute('aria-label',label);
 input.addEventListener('input',()=>fn(input.value));wrapper.append(caption,input);return wrapper;
}
function select(label,values,value,fn){
 const wrap=el('label',undefined,'wa-field'),input=el('select');wrap.append(el('span',label),input);
 input.setAttribute('aria-label',label);input.append(new Option('Оберіть…',''));
 Object.entries(values).forEach(([k,v])=>input.append(new Option(v,k)));input.value=value||'';
 input.addEventListener('change',()=>fn(input.value,input));return wrap;
}
function checked(label,value,fn){const wrap=el('label',undefined,'wa-check'),input=el('input');input.type='checkbox';input.checked=!!value;input.addEventListener('change',()=>fn(input.checked));wrap.append(input,el('span',label));return wrap;}
function make(){
 dialog=el('dialog',undefined,'wa-dialog');dialog.id='work-act-dialog';dialog.setAttribute('aria-labelledby','work-act-title');
 printRoot=el('section',undefined,'wa-print');printRoot.id='work-act-print';printRoot.hidden=true;document.body.append(dialog,printRoot);
 dialog.addEventListener('close',()=>{if(!dialog.open)clear();});
 dialog.addEventListener('cancel',e=>{e.preventDefault();requestClose();});
 window.addEventListener('afterprint',clearPrint);
}
function clearPrint(){document.body.classList.remove('wa-printing');if(printRoot){printRoot.replaceChildren();printRoot.hidden=true;}}
function clear(){clearPrint();if(dialog)dialog.replaceChildren();state=null;initialState=null;if(opener?.isConnected)opener.focus();opener=null;}
function close(){if(dialog?.open)dialog.close();clear();}
function requestClose(){if(state&&JSON.stringify(state)!==initialState&&!window.confirm('Внесені зміни буде втрачено. Закрити акт без збереження чернетки?'))return false;close();return true;}
function open(context){
 if(!dialog)make();
 if(dialog.open&&!requestClose())return;
 const c=context||{};opener=document.activeElement;
 state={direction:c.suggested||'',mode:c.mode||'',reference:c.reference||'',name:c.name||'',phone:c.phone||'',description:c.description||'',operator:c.operator||'',address:'',executor:'',date:'',approval:'',result:'',remaining:'',warranty:'',visit:'',discount:'',paid:'',base:'',servicePricing:'',distinct:false,confirmed:false,rows:[],extras:[{label:'Демонтаж / додаткові роботи',unit:'послуга',quantity:'',rate:'',note:''},{label:'Матеріали / обладнання',unit:'',quantity:'',rate:'',note:''},{label:'Інші погоджені витрати',unit:'',quantity:'',rate:'',note:''}],suggestions:c.directions||[]};
 state.rows=core.rowsFor(state.direction,state.mode);render();initialState=JSON.stringify(state);dialog.showModal();
}
function changed(){return state.rows.some(r=>['prior','done','quantity','rate','note'].some(k=>String(r[k]??'').trim()!=='')||r.initialLabel!==undefined&&r.initialLabel!==r.label);}
function changeTemplate(key,value,input){
 const old=state[key];if(value===old)return;
 if(changed()&&!window.confirm('Зміна напряму або виду робіт замінить рядки робіт. Продовжити?')){input.value=old;return;}
 state[key]=value;state.rows=core.rowsFor(state.direction,state.mode);state.servicePricing='';state.distinct=false;state.confirmed=false;state.base='';render();
}
function set(key){return v=>{state[key]=v;if(key!=='confirmed'){state.confirmed=false;const ack=dialog.querySelector('#wa-confirm input');if(ack)ack.checked=false;}refresh();};}
function inputCell(row,key,label,section,index,kind='text'){
 const td=el('td');td.dataset.label=label;
 const text=kind==='number';const f=field(label,row[key],v=>{row[key]=v;state.confirmed=false;const ack=dialog.querySelector('#wa-confirm input');if(ack)ack.checked=false;refresh();},{number:text,max:key==='note'?500:180});f.querySelector('input').setAttribute('aria-label',label+' '+(index+1));td.append(f);return td;
}
function outputCell(label,kind,index,section){const td=el('td','—','wa-value');td.dataset.label=label;td.dataset.output=kind;td.dataset.index=String(index);td.dataset.section=section;return td;}
function workTable(rows,section,repair=false){
 const box=el('div',undefined,'wa-table-wrap'),table=el('table',undefined,'wa-table'),thead=el('thead'),tr=el('tr');
 const headers=repair?['Етап','Вага, %','Справне до нас, %','Виконано нами, %','Залишок, %','Сума','Примітка']:['Робота / позиція','Од.','Кількість','Ціна / од., грн','Сума','Примітка'];
 headers.forEach(h=>{const th=el('th',h);th.scope='col';tr.append(th);});thead.append(tr);table.append(thead);
 const body=el('tbody');
 rows.forEach((row,i)=>{
  const tr=el('tr');row.initialLabel??=row.label;
  tr.append(inputCell(row,'label',headers[0],section,i));
  if(repair){tr.append(inputCell(row,'weight',headers[1],section,i,'number'),inputCell(row,'prior',headers[2],section,i,'number'),inputCell(row,'done',headers[3],section,i,'number'),outputCell(headers[4],'remaining',i,section),outputCell(headers[5],'cents',i,section));}
  else tr.append(inputCell(row,'unit',headers[1],section,i),inputCell(row,'quantity',headers[2],section,i,'number'),inputCell(row,'rate',headers[3],section,i,'number'),outputCell(headers[4],'cents',i,section));
  const note=inputCell(row,'note','Примітка',section,i);
  if(!repair&&section==='extras'&&i>=3)note.append(button('Прибрати',()=>{rows.splice(i,1);state.confirmed=false;render();},true));
  tr.append(note);body.append(tr);
 });table.append(body);box.append(table);return box;
}
function addRow(section){
 const rows=section==='extras'?state.extras:state.rows;
 if(rows.length>=12)return;
 rows.push({label:'',unit:'',quantity:'',rate:'',note:'',...(state.mode==='service'&&section==='rows'?{kind:'fixed'}:{})});state.confirmed=false;render();
}
function render(){
 if(!state)return;
 dialog.replaceChildren();
 const head=el('div',undefined,'wa-head'),title=el('h2','Акт виконаних робіт');title.id='work-act-title';
 head.append(title,button('Закрити',requestClose,true));dialog.append(head);
 const body=el('div',undefined,'wa-body'),controls=el('div',undefined,'wa-grid');
 body.append(el('p','Чернетка прив’язана до вибраної заявки або замовлення. Дані не надсилаються, не зберігаються на сервері та не змінюють статус замовлення. Збережіть PDF перед закриттям.','wa-note'));
 if(state.suggestions.length>1)body.append(el('p','У заявці кілька напрямів: '+state.suggestions.map(k=>core.templates[k]?.label).filter(Boolean).join(', ')+'. Оберіть напрям цього акта. Для іншого напряму зробіть окремий акт. Не дублюйте витрати.','wa-note'));
 controls.append(select('Напрям робіт',Object.fromEntries(Object.entries(core.templates).map(([k,t])=>[k,t.label])),state.direction,(v,i)=>changeTemplate('direction',v,i)),
 select('Вид робіт',core.modeLabels,state.mode,(v,i)=>changeTemplate('mode',v,i)));
 body.append(controls);
 const identity=el('div',undefined,'wa-grid');
 for(const [key,label,opts] of [
  ['reference','№ заявки / замовлення',{max:100}],['name','Замовник / ПІБ',{max:140}],['phone','Телефон',{type:'tel',max:40}],['address','Точна адреса (уточнити на об’єкті)',{max:500}],['operator','Менеджер',{max:140}],['executor','Виконавець / інженер',{max:140}],['date','Дата виконання',{type:'date'}],['approval','Погодження ціни та обсягу (дата / ким / №)',{max:200}]
 ])identity.append(field(label,state[key],set(key),opts));
 body.append(identity,field('Запит / початкові дефекти',state.description,set('description'),{textarea:true}));
 if(!core.templates[state.direction]||!core.modeLabels[state.mode]){body.append(el('p','Оберіть напрям і вид робіт, щоб відкрити потрібний бланк.','wa-note'));dialog.append(body);return;}
 const t=core.templates[state.direction];
 if(state.mode==='repair'){
  body.append(el('p','Ваги етапів — запропонована схема (не тариф). Узгодьте її до початку робіт. Вкажіть 0 явно; справний чужий монтаж не оплачується повторно. Сума = повна ціна × вага етапу × наша частка. Кожен етап: справне до нас + виконано нами + залишок = 100%.','wa-note'),field('Погоджена повна ціна РОБІТ без обладнання, грн',state.base,set('base'),{number:true}));
 }else if(state.mode==='service'){
  body.append(select('Режим оплати сервісу',{hourly:'Погодинний',fixed:'Фіксований',mixed:'Комбінований — різні роботи'},state.servicePricing,v=>{state.servicePricing=v;state.confirmed=false;render();}));
  if(state.servicePricing==='mixed')body.append(checked('Підтверджую: погодинні та фіксовані роботи не дублюються.',state.distinct,set('distinct')));
  body.append(el('p','Фіксовані рядки заповнюйте тільки за окремі погоджені роботи. Не включайте ту саму дію у відпрацьовані години.','wa-note'));
 }else body.append(el('p','Кількість × погоджена ціна. Обладнання та матеріали вносьте окремо; невикористані рядки залиште порожніми.','wa-note'));
 body.append(el('h3',core.modeLabels[state.mode]+' · '+t.label),workTable(state.rows,'rows',state.mode==='repair'));
 if(state.mode!=='repair')body.append(button('Додати роботу',()=>addRow('rows'),true));
 const workSum=el('p','—','wa-subtotal');workSum.id='wa-work-sum';body.append(workSum);
 body.append(el('h3','Матеріали та окремі погоджені витрати'),workTable(state.extras,'extras'),button('Додати позицію',()=>addRow('extras'),true));
 const fees=el('div',undefined,'wa-grid');
 for(const [k,label] of [['visit','Виїзд, грн (0, якщо не застосовується)'],['discount','Знижка, грн (0, якщо немає)'],['paid','Аванс / сплачено, грн (0, якщо немає)']])fees.append(field(label,state[k],set(k),{number:true}));
 body.append(fees);
 const totals=el('div',undefined,'wa-totals');
 for(const [id,label] of [['wa-additional','Матеріали / додаткові'],['wa-total','Загальна вартість'],['wa-balance','Залишок (+ до сплати / − переплата)']]){const box=el('div');const strong=el('strong','—');strong.id=id;box.append(el('span',label),strong);totals.append(box);}body.append(totals);
 const errors=el('p','', 'wa-errors');errors.id='wa-errors';errors.setAttribute('role','status');body.append(errors);
 body.append(el('p','Контроль результату: '+t.check,'wa-note'),field('Фактичний результат / перевірки',state.result,set('result'),{textarea:true}),field('Що залишилось / зауваження замовника',state.remaining,set('remaining'),{textarea:true}),field('Гарантія — погоджений строк та умови (не вигадувати)',state.warranty,set('warranty'),{textarea:true}));
 const ack=checked('Перевірив фактичні обсяги, згоди та відсутність подвійної оплати.',state.confirmed,set('confirmed'));ack.id='wa-confirm';body.append(ack);
 const actions=el('div',undefined,'wa-actions');const print=button('Друк / PDF',()=>preparePrint());print.id='wa-print-button';actions.append(print,button('Закрити',requestClose,true));body.append(actions,el('p','Підпис замовника та виконавця — на друкованому бланку. Незавершений розрахунок друкується як чернетка.','wa-note'));
 dialog.append(body);refresh();
}
function finalized(calc){
 return !calc.errors.length&&calc.recordedWork&&state.confirmed&&['reference','name','phone','address','executor','date','approval','result'].every(k=>String(state[k]||'').trim());
}
function refresh(){
 if(!state||!dialog)return;
 const calc=core.calculate(state);
 dialog.querySelectorAll('[data-output]').forEach(td=>{
  const result=calc[td.dataset.section][Number(td.dataset.index)]||{};
  const key=td.dataset.output;td.textContent=result.error?'Уточнити':key==='remaining'?(result.remaining==null?'—':result.remaining+'%'):(result.empty?'—':money(result.cents));
 });
 const work=$(dialog,'#wa-work-sum');if(!work)return;
 work.textContent='Роботи за фактом: '+(calc.errors.length?'—':money(calc.work))+(state.mode==='repair'?' · Вага етапів: '+calc.weightTotal+'%':'');
 $(dialog,'#wa-additional').textContent=calc.errors.length?'—':money(calc.additional);
 $(dialog,'#wa-total').textContent=money(calc.total);$(dialog,'#wa-balance').textContent=money(calc.balance);
 $(dialog,'#wa-errors').textContent=calc.errors.join(' ')||(!calc.recordedWork?'Додайте фактично виконану роботу: кількість більша за 0 та погоджена ставка (0, якщо безоплатно).':!finalized(calc)?'Розрахунок готовий. Заповніть дані, погодження й результат, підтвердьте перед друком акта.':'Розрахунок та обов’язкові поля заповнені.');
 $(dialog,'#wa-print-button').textContent=finalized(calc)?'Друк акта / PDF':'Друк чернетки / PDF';
}
function printTable(rows,results,repair=false){
 const table=el('table'),head=el('thead'),hr=el('tr');
 (repair?['Етап','Вага','До нас','Наші','Залишок','Сума','Примітка']:['Позиція','Од.','К-сть','Ціна, грн','Сума','Примітка']).forEach(h=>hr.append(el('th',h)));head.append(hr);table.append(head);
 const body=el('tbody');
 rows.forEach((r,i)=>{const result=results[i]||{},tr=el('tr');const values=repair?[r.label,String(r.weight??'')+'%',r.prior===''?'':r.prior+'%',r.done===''?'':r.done+'%',result.remaining==null?'':result.remaining+'%',result.cents==null?'':money(result.cents),r.note]:[r.label,r.unit,r.quantity,r.rate,result.empty||result.cents==null?'':money(result.cents),r.note];values.forEach(v=>tr.append(el('td',String(v??''))));body.append(tr);});
 table.append(body);return table;
}
function preparePrint(){
 if(!state||!core.templates[state.direction]||!core.modeLabels[state.mode])return;
 const calc=core.calculate(state),ready=finalized(calc);
 printRoot.replaceChildren();printRoot.append(el('h1','ALT-CAM SECURITY UA'),el('h2','АКТ ВИКОНАНИХ РОБІТ · '+core.modeLabels[state.mode]),el('p',core.templates[state.direction].label+(ready?'':' · ЧЕРНЕТКА (потребує уточнення)')));
 const fields=el('div',undefined,'wa-print-fields');
 const kv=(label,value)=>{const p=el('p');p.append(el('b',label+': '),document.createTextNode(String(value||'________________')));return p;};
 for(const [k,l] of [['reference','№ заявки / замовлення'],['name','Замовник'],['phone','Телефон'],['address','Точна адреса'],['executor','Виконавець'],['operator','Менеджер'],['date','Дата'],['approval','Погодження']])fields.append(kv(l,state[k]));
 printRoot.append(fields,kv('Запит / дефекти',state.description));
 if(state.mode==='repair')printRoot.append(kv('Повна погоджена вартість робіт, грн',state.base),el('p','Оплата лише виконаних нами етапів. Справні попередні роботи не нараховуються повторно.'));
 if(state.mode==='service')printRoot.append(kv('Режим оплати',{hourly:'Погодинний',fixed:'Фіксований',mixed:'Комбінований'}[state.servicePricing]));
 printRoot.append(printTable(state.rows,calc.rows,state.mode==='repair'),el('h3','Матеріали та додаткові витрати'),printTable(state.extras,calc.extras),kv('Роботи',calc.errors.length?'':money(calc.work)),kv('Матеріали / додаткові',calc.errors.length?'':money(calc.additional)),kv('Виїзд, грн',state.visit),kv('Знижка, грн',state.discount),kv('Загальна вартість',calc.total===null?'':money(calc.total)),kv('Сплачено, грн',state.paid),kv('Залишок (+ до сплати / − переплата)',calc.balance===null?'':money(calc.balance)),kv('Фактичний результат / перевірки',state.result),kv('Що залишилось / зауваження',state.remaining),kv('Гарантія за погодженими умовами',state.warranty));
 const signatures=el('div',undefined,'wa-print-fields');signatures.append(kv('Виконавець / підпис',''),kv('Замовник / підпис',''));printRoot.append(signatures,el('small','Акт фіксує фактичні роботи й зауваження. Умови гарантії та звернень — за погодженим договором і законом.'));
 printRoot.hidden=false;document.body.classList.add('wa-printing');window.print();
}
function action(context){const b=button('Підготувати акт робіт',()=>open(context),true);b.classList.add('wa-open');return b;}
window.AltcamWorkAct={open,close,action,context:core.makeContext};
})();

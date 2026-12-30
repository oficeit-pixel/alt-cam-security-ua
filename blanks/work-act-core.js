/* Work-act templates and arithmetic. No network, storage, tariffs or client inference. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.AltcamWorkActCore=api;})(typeof globalThis==='object'?globalThis:this,function(){
'use strict';
const phase=(label,weight)=>({label,weight});
const item=(label,unit)=>({label,unit});
const base=(first,wire,mount,power,setup,test,final)=>[phase(first,10),phase(wire,15),phase(mount,25),phase(power,15),phase(setup,20),phase(test,10),phase(final,5)];
const finish='Інструктаж та передача системи';
const templates={
 cctv:{label:'Відеоспостереження',phases:base('Огляд і узгодження рішення','Прокладання та окінцювання кабелю','Монтаж камер / пристроїв','Живлення, мережа, реєстратор','Налаштування запису та доступу','Перевірка зображення, архіву',finish),items:[item('Монтаж камери (тип / місце)','шт.'),item('Прокладання кабелю','м'),item('Окінцювання / конектори','шт.'),item('Монтаж NVR / мережі / живлення','шт.'),item('Налаштування запису та смартфона','послуга'),item('Тестування та передача','послуга')],service:[item('Діагностика камер, архіву, живлення','послуга'),item('Відновлення запису / доступу','послуга'),item('Ремонт / заміна пристрою','шт.')],check:'Зображення, нічний режим, запис та архів, доступ — фактичний результат і обмеження.'},
 intercom:{label:'Домофонія',phases:base('Огляд і узгодження рішення','Прокладання та окінцювання ліній','Монтаж монітора та викличної панелі','Живлення, замок та комутація','Налаштування виклику й доступу','Перевірка звуку, відео, відкривання',finish),items:[item('Монтаж викличної панелі','шт.'),item('Монтаж внутрішнього монітора','шт.'),item('Кабель / окінцювання','м'),item('Монтаж замка / блока живлення','шт.'),item('Налаштування домофона / застосунку','послуга'),item('Тестування виклику та відкривання','послуга')],service:[item('Діагностика монітора / панелі','послуга'),item('Відновлення живлення / виклику','послуга'),item('Ремонт / заміна модуля','шт.')],check:'Виклик, звук, відео, відкривання, застосунок (якщо передбачено).'},
 access:{label:'Контроль доступу (СКУД)',phases:base('Огляд і узгодження точок доступу','Кабельні лінії та окінцювання','Монтаж контролера, зчитувача, замка','Живлення та комутація точок','Налаштування прав і сценаріїв','Перевірка входу й безпечного виходу',finish),items:[item('Монтаж контролера / зчитувача','шт.'),item('Монтаж замка / кнопки виходу','шт.'),item('Кабель / окінцювання','м'),item('Монтаж блока живлення','шт.'),item('Програмування прав доступу','послуга'),item('Приймальні перевірки точки','послуга')],service:[item('Діагностика точки доступу','послуга'),item('Відновлення керування / прав','послуга'),item('Ремонт / заміна компонента','шт.')],check:'Робота дозволених прав, вихід, відмови живлення, журнал подій (якщо передбачено).'},
 electrical:{label:'Електрика / резервне живлення',phases:[phase('Огляд і узгодження обсягу',10),phase('Кабельні траси та окінцювання',20),phase('Монтаж щита, захисту та кріплень',25),phase('Підключення погодженого обладнання',20),phase('Маркування та налаштування',10),phase('Вимірювання та приймальні перевірки',10),phase('Передача документації',5)],items:[item('Прокладання кабельної лінії','м'),item('Монтаж щита / модуля / захисту','шт.'),item('Монтаж обладнання живлення','шт.'),item('Підключення погодженого обладнання','послуга'),item('Маркування та налаштування','послуга'),item('Вимірювання / протокол перевірки','послуга')],service:[item('Діагностика електроживлення','послуга'),item('Ремонт / заміна погодженого вузла','шт.'),item('Вимірювання / контроль роботи','послуга')],check:'Фактичні вимірювання та протокол кваліфікованого виконавця; зафіксувати невиконані перевірки.'},
 electronics:{label:'Електроніка',phases:[phase('Огляд і діагностика',20),phase('Доступ / демонтаж вузла',10),phase('Відновлення / заміна компонентів',25),phase('Збирання / монтаж',15),phase('Налаштування та підключення',15),phase('Функціональне тестування',10),phase('Передача пристрою',5)],items:[item('Монтаж електронного пристрою','шт.'),item('Підключення / комутація','шт.'),item('Монтаж модуля / аксесуара','шт.'),item('Конфігурація пристрою','послуга'),item('Функціональна перевірка','послуга'),item('Передача пристрою','послуга')],service:[item('Діагностика пристрою','послуга'),item('Ремонт / заміна компонента','шт.'),item('Збирання та функціональна перевірка','послуга')],check:'Модель / серійний номер (за потреби), ознаки дефекту, функціональні тести, залишкові обмеження.'},
 smart:{label:'Розумний дім',phases:[phase('Огляд і узгодження сценаріїв',10),phase('Прокладання ліній',15),phase('Монтаж датчиків, контролерів, реле',25),phase('Живлення та мережа',10),phase('Налаштування автоматизацій',25),phase('Тестування сценаріїв',10),phase(finish,5)],items:[item('Монтаж датчика / пристрою','шт.'),item('Монтаж контролера / шлюзу','шт.'),item('Монтаж модуля / реле','шт.'),item('Кабельні роботи','м'),item('Налаштування сценаріїв','послуга'),item('Перевірка та інструктаж','послуга')],service:[item('Діагностика контролера / датчиків','послуга'),item('Відновлення зв’язку та інтеграцій','послуга'),item('Коригування сценаріїв','послуга')],check:'Які сценарії перевірено, ручне керування, сповіщення та обмеження.'},
 network:{label:'Мережі, Wi-Fi та кабелі',phases:base('Огляд і узгодження топології','Прокладання та окінцювання ліній','Монтаж мережевих пристроїв','Живлення, шафа, комутація','Налаштування мережі','Перевірка ліній та зв’язку',finish),items:[item('Прокладання кабелю','м'),item('Окінцювання / розетка','шт.'),item('Монтаж точки Wi-Fi / комутатора','шт.'),item('Монтаж шафи / комутація','послуга'),item('Налаштування мережі','послуга'),item('Вимірювання та передача','послуга')],service:[item('Діагностика доступу / ліній','послуга'),item('Відновлення мережі / Wi-Fi','послуга'),item('Заміна мережевого пристрою','шт.')],check:'Фактичні результати перевірки ліній, покриття та зв’язку.'},
 alarm:{label:'Охоронні системи / Ajax',phases:base('Огляд і узгодження зон','Лінії та підготовка місць','Монтаж хаба, датчиків, сирен','Живлення та зв’язок','Налаштування зон і сповіщень','Перевірка погоджених сценаріїв',finish),items:[item('Монтаж хаба / контролера','шт.'),item('Монтаж датчика','шт.'),item('Монтаж сирени / аксесуара','шт.'),item('Кабельні роботи','м'),item('Налаштування зон / сповіщень','послуга'),item('Тестування та інструктаж','послуга')],service:[item('Діагностика датчиків / хаба','послуга'),item('Відновлення зв’язку / сповіщень','послуга'),item('Ремонт / заміна пристрою','шт.')],check:'Перевірені зони, сповіщення, відмови та невиконані сценарії.'}
};
const modeLabels={repair:'Доопрацювання / переробка',new:'Новий монтаж',service:'Сервіс / діагностика'};
const serviceIds={'service-video':'cctv','calculated-installation':'cctv','service-intercom-analog':'intercom','service-intercom-ip':'intercom','service-access':'access','service-ajax':'alarm','service-cabling':'network','service-network':'network','service-power':'electrical'};
const serviceWords=/монтаж|установ|встанов|підключ|подключ|ремонт|налаштув|настро|діагност|диагност|сервіс|сервис|обслугов|обслуж|доопрац|додел|дороб|перероб|передел|віднов|восстанов|не працю|не работ|несправ|неисправ|обстеж|обслед|пусконалад|запуст/iu;
const negative=/без\s+(?:монтаж|встанов|установ|підключ|подключ)|(?:тільки|только)\s+(?:товар|обладнан|оборудован|купить|купити)/iu;
const domainPatterns={cctv:/камер|відеоспостереж|видеонаблюд|cctv|\bnvr\b|реєстратор|регистратор/iu,intercom:/домофон|commax|slinex|викличн.*панел|вызывн.*панел/iu,access:/скуд|контрол[ьяю].*доступ|контроль доступ|зчитувач|считывател|електрозам|электрозам/iu,electrical:/електрик|электрик|електроживлен|электропитан|інвертор|инвертор|щит[а-яіїєґ]|\bups\b|\bавр\b|дбж|ибп|резервн.*живлен|резервн.*питан/iu,electronics:/електронік|электроник|плат[ауые]|електронн.*пристр|электронн.*устрой/iu,smart:/розумн.*дім|розумн.*будин|умн.*дом|smart\s*home|автоматизаці|автоматизаци/iu,network:/wi[-‑ ]?fi|мереж|сет[ьи]|оптоволок|комутатор|коммутатор|кабельн.*робіт|кабельн.*работ/iu,alarm:/ajax|сигналізаці|сигнализаци|охоронн.*систем|охранн.*систем/iu};
function domains(text){return Object.keys(domainPatterns).filter(k=>domainPatterns[k].test(text));}
function guessMode(text){
 const repair=/доопрац|додел|дороб|перероб|передел|вже\s+встанов|уже\s+установ|чуж.*монтаж|після.*монтаж|после.*монтаж/iu.test(text);
 const service=/ремонт|діагност|диагност|не працю|не работ|віднов|восстанов|несправ|неисправ|сервіс|сервис/iu.test(text);
 if(repair&&service)return '';
 if(repair)return 'repair';if(service)return 'service';
 return /монтаж|встанов|установ|підключ|подключ/iu.test(text)?'new':'';
}
function makeContext(kind,record,operator=''){
 const r=record||{}, order=kind==='order', delivery=r.delivery||{}, items=Array.isArray(r.items)?r.items:[];
 const work=items.filter(x=>x&&x.type==='service'), text=order?[...work.map(x=>x.name||''),delivery.comment||'',r.problem_note||''].join('\n'):String(r.message||'');
 const explicit=order?(work.length>0||delivery.electrical_installation_requested===true||!!(delivery.installation&&typeof delivery.installation==='object')||(serviceWords.test(String(delivery.comment||''))&&!negative.test(String(delivery.comment||''))&&domains(String(delivery.comment||'')).length>0)):r.type==='quote_confirmation'||(serviceWords.test(text)&&!negative.test(text));
 let keys=order?[...work.map(x=>serviceIds[x.id]).filter(Boolean),...(delivery.electrical_installation_requested===true?['electrical']:[]),...(delivery.installation&&typeof delivery.installation==='object'?['cctv']:[])]:domains(text);
 // General lead terms such as phone access/network do not override a structured service.
 if(order&&!keys.length&&explicit)keys=domains(text);
 keys=[...new Set(keys)];
 const reference=order?String(r.order_number||''):kind==='lead'?'Заявка №'+String(r.id??''):'';
 return {eligible:explicit&&r.status!=='canceled',directions:keys,suggested:keys.length===1?keys[0]:'',mode:order?(work.some(x=>x.id==='service-support')?'service':guessMode(text)) :guessMode(text),reference,name:String((order?r.customer?.name:r.name)||''),phone:String((order?r.customer?.phone:r.phone)||''),description:text.trim(),operator:String(operator||'')};
}
const blank=v=>v===null||v===undefined||String(v).trim()==='';
function number(v,max,precision=2){
 if(blank(v))return null;
 const raw=String(v).trim().replace(',','.');
 if(!/^\d+(?:\.\d+)?$/.test(raw)||raw.split('.')[1]?.length>precision)return NaN;
 const n=Number(raw);return Number.isFinite(n)&&n>=0&&n<=max?n:NaN;
}
const currency=(v)=>number(v,1e9,2);
const cents=n=>Math.round((n+Number.EPSILON)*100);
function lineTotal(row){
 if(blank(row.quantity)&&blank(row.rate))return {cents:0,empty:true};
 const q=number(row.quantity,1e6,3),r=currency(row.rate);
 if(!String(row.label||'').trim()||!String(row.unit||'').trim()||q===null||r===null||!Number.isFinite(q)||!Number.isFinite(r)||q*r>1e9)return {error:'Уточніть позицію, одиницю, кількість та ціну.'};
 return {cents:cents(q*r)};
}
function calculate(data){
 const errors=[],rows=[],extras=[];
 let work=0,additional=0,weightTotal=0;
 if(!templates[data.direction]||!modeLabels[data.mode])errors.push('Оберіть напрям та вид робіт.');
 if(data.mode==='repair'){
  const price=currency(data.base);
  if(price===null||!Number.isFinite(price))errors.push('Вкажіть погоджену повну вартість робіт.');
  for(const row of data.rows||[]){
   const w=number(row.weight,100),prior=number(row.prior,100),done=number(row.done,100);
   if(w===null||prior===null||done===null||![w,prior,done].every(Number.isFinite)||!String(row.label||'').trim()||Math.round((prior+done)*100)>10000){rows.push({error:'Перевірте частки етапу (0–100%).'});errors.push('Заповніть частки кожного етапу; справне до нас + виконано нами ≤ 100%.');continue;}
   weightTotal+=Math.round(w*100);
   const remaining=(10000-Math.round((prior+done)*100))/100;
   const rowCents=price!==null&&Number.isFinite(price)?cents(price*w*done/10000):null;
   rows.push({remaining,cents:rowCents});if(rowCents!==null)work+=rowCents;
  }
  if(weightTotal!==10000)errors.push('Сума ваг усіх етапів має дорівнювати 100%.');
 }else{
  for(const row of data.rows||[]){const result=lineTotal(row);rows.push(result);if(result.error)errors.push(result.error);else work+=result.cents;}
  if(data.mode==='service'){
   const hourly=(data.rows||[]).some((r,i)=>r.kind==='hourly'&&!rows[i]?.empty&&!rows[i]?.error);
   const fixed=(data.rows||[]).some((r,i)=>r.kind==='fixed'&&!rows[i]?.empty&&!rows[i]?.error);
   if(!['hourly','fixed','mixed'].includes(data.servicePricing))errors.push('Оберіть режим оплати сервісу.');
   if((hourly&&data.servicePricing==='fixed')||(fixed&&data.servicePricing==='hourly'))errors.push('Роботи не відповідають вибраному режиму оплати.');
   if(data.servicePricing==='mixed'&&hourly&&fixed&&!data.distinct)errors.push('Підтвердьте, що погодинні й фіксовані роботи не дублюються.');
  }
 }
 for(const row of data.extras||[]){const result=lineTotal(row);extras.push(result);if(result.error)errors.push(result.error);else additional+=result.cents;}
 const fees=[data.visit,data.discount,data.paid].map(currency);
 if(fees.some(v=>v===null||!Number.isFinite(v)))errors.push('Вкажіть виїзд, знижку та аванс (0, якщо не застосовується).');
 const [visit,discount,paid]=fees.map(v=>v===null||!Number.isFinite(v)?0:cents(v));
 if(discount>work+additional+visit)errors.push('Знижка перевищує погоджену суму.');
 if(work+additional+visit>1e11)errors.push('Перевірте загальну вартість.');
 const total=work+additional+visit-discount;
 // Empty templates/zero quantities may be previewed, but are not recorded work.
 const recordedWork=data.mode==='repair'||(data.rows||[]).some((r,i)=>!rows[i]?.empty&&!rows[i]?.error&&number(r.quantity,1e6,3)>0);
 return {rows,extras,errors:[...new Set(errors)],recordedWork,work,additional,weightTotal:weightTotal/100,total:errors.length?null:total,balance:errors.length?null:total-paid};
}
function rowsFor(direction,mode){
 const t=templates[direction];if(!t||!modeLabels[mode])return [];
 return mode==='repair'?t.phases.map(p=>({...p,prior:'',done:'',note:''})):mode==='new'?t.items.map(p=>({...p,quantity:'',rate:'',note:''})): [item('Робота інженера погодинно','год'),...t.service,item('Інша погоджена робота','послуга')].map((p,i)=>({...p,kind:i===0?'hourly':'fixed',quantity:'',rate:'',note:''}));
}
return {templates,modeLabels,makeContext,calculate,rowsFor};
});

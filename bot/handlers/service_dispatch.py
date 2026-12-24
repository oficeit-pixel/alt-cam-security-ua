"""Manager-only service plan; release gated. No customer or installer message without the bound flow."""
from __future__ import annotations
import re
from aiogram import Router,F
from aiogram.filters import Command,CommandObject
from aiogram.types import Message,CallbackQuery,InlineKeyboardMarkup,InlineKeyboardButton,BufferedInputFile
from sqlalchemy import select
from bot.db.base import SessionLocal
from bot.db.models import Inquiry,User,InstallerProfile,UserRole
from bot.handlers.admin import is_admin
from bot.pipeline import dispatch_state as ds, service, notify
from bot.pipeline.service_dispatch import new_sheet,create_pdf,clean,validated,MARKER
from bot.pipeline.statuses import TERMINAL

router=Router(name='service_dispatch')

async def assigned(session,i,owner):
    q=await session.get(Inquiry,i,with_for_update=True)
    return q if q and q.taken_by==owner and q.status not in TERMINAL else None

async def installers(session):
    result=await session.execute(select(User.id,User.telegram_id,User.full_name).join(InstallerProfile,InstallerProfile.user_id==User.id).where(
        InstallerProfile.is_verified.is_(True),User.role==UserRole.installer,User.accepted_terms.is_(True),User.telegram_id>0).distinct().order_by(User.id).limit(50))
    return list(result.all())

def btn(label,data):return InlineKeyboardButton(text=label,callback_data=data)
def kb(rows):return InlineKeyboardMarkup(inline_keyboard=rows)

@router.callback_query(F.data.startswith('sd:'))
async def panel(cb:CallbackQuery):
    if not ds.enabled() or not is_admin(cb.from_user.id):return await cb.answer('Недоступно',show_alert=True)
    parts=(cb.data or '').split(':')
    if len(parts) not in (3,4) or not parts[1].isdigit():return await cb.answer('Некоректна дія',show_alert=True)
    i=int(parts[1]); action=parts[2]; arg=parts[3] if len(parts)==4 else ''; owner=cb.from_user.id
    async with SessionLocal() as session:
        q=await assigned(session,i,owner)
        if not q:return await cb.answer('Тільки відповідальний менеджер відкритої заявки',show_alert=True)
        sheet=await ds.load(session,i)
        if action!='open' and (not cb.message or cb.message.chat.id!=owner):return await cb.answer('Відкрийте приватний чат з ботом',show_alert=True)
        if action=='open':
            if not sheet:
                text=f'Лист виїзду №{i}. Вкажіть погоджений менеджером тариф: /serviceplan {i} 1000 1000 (виїзд, година; числа — приклад, відредагуйте за заявкою).'
                rows=[]
            else:
                text=f'Лист виїзду №{i}. '+('Передано виконавцю.' if sheet.sent else 'Надсилання вже розпочато; повтор заблоковано.' if sheet.attempt else ('Очікуємо: '+', '.join(sheet.missing())+f'. Якщо поточне поле не обов’язкове: /servicedefer {i}' if sheet.missing() else ('Потрібна згода клієнта' if not sheet.consent else f'Дані підтверджено. Укажіть час, погоджений з клієнтом: /servicewhen {i} ДД.ММ.РРРР ГГ:ХХ або /servicewhen {i} уточнити.')))
                rows=[[btn('Оновити стан',f'sd:{i}:open')]]
                if sheet.consent and not sheet.attempt: rows.append([btn('Обрати виконавця',f'sd:{i}:choose')])
            try:await cb.bot.send_message(owner,text,parse_mode=None,reply_markup=kb(rows) if rows else None,protect_content=True)
            except Exception:return await cb.answer('Спочатку відкрийте приватний чат із ботом',show_alert=True)
            return await cb.answer('Лист у приватному чаті')
        if not sheet or not sheet.consent or sheet.missing() or sheet.attempt:return await cb.answer('Лист не готовий або вже переданий',show_alert=True)
        choices=await installers(session)
        if action=='choose':
            if not choices:return await cb.answer('Немає перевірених виконавців. Додайте й перевірте контакт у боті.',show_alert=True)
            rows=[[btn(f"{str(name or 'Виконавець')[:38]} (#{uid})",f'sd:{i}:pick:{uid}')] for uid,_,name in choices]
            await cb.message.answer('Оберіть одного перевіреного виконавця:',reply_markup=kb(rows));return await cb.answer()
        if action=='pick' and arg.isdigit():
            match=next((x for x in choices if x[0]==int(arg)),None)
            if not match or match[1]==q.client_chat_id:return await cb.answer('Контакт недоступний',show_alert=True)
            if not sheet.schedule:return await cb.answer('Спочатку зазначте погоджений час або уточнення через /servicewhen',show_alert=True)
            uid,tg,name=match;sheet.selected=uid;sheet.selected_chat=tg;sheet.selected_label=f"{str(name or 'Виконавець')[:85]} (#{uid})";await ds.save(session,q,sheet,'owner');await session.commit()
            raw=create_pdf(i,sheet)
            await cb.bot.send_document(owner,BufferedInputFile(raw,filename=f'ALT-CAM-service-{i}.pdf'),caption='Перевірте повний лист та обраного виконавця. До натискання нічого не надсилаємо.',reply_markup=kb([[btn('Підтвердити надсилання',f'sd:{i}:send:{sheet.fingerprint()}')]]),protect_content=True)
            return await cb.answer('Чернетка PDF готова')
        if action=='send':
            match=next((x for x in choices if x[0]==sheet.selected),None)
            if not match or match[1]!=sheet.selected_chat or match[1]==q.client_chat_id or not sheet.ready() or arg!=sheet.fingerprint():return await cb.answer('Картка застаріла або контакт недоступний',show_alert=True)
            raw=create_pdf(i,sheet)
            sheet.attempt=arg;await ds.save(session,q,sheet,'owner');await session.commit()  # persist BEFORE network; ambiguous failure is never automatically retried
            try:await cb.bot.send_document(match[1],BufferedInputFile(raw,filename=f'ALT-CAM-service-{i}.pdf'),caption='ALT-CAM: вам призначено погоджений лист виїзду. Дані лише для виконання заявки.',protect_content=True)
            except Exception:return await cb.answer('Не підтверджено доставку. Не повторюйте, перевірте вручну.',show_alert=True)
            await session.refresh(q,with_for_update=True);sheet=await ds.load(session,i);sheet.sent=True;await ds.save(session,q,sheet,'system');await session.commit()
            return await cb.answer('Лист надіслано обраному виконавцю',show_alert=True)
        await cb.answer('Невідома дія',show_alert=True)

@router.message(Command('serviceplan'),F.chat.type=='private')
async def start_plan(message:Message,command:CommandObject):
    if not ds.enabled() or not is_admin(message.from_user.id):return
    parts=(command.args or '').split()
    if len(parts)!=3 or not parts[0].isdigit():return await message.answer('Формат /serviceplan НОМЕР ВИЇЗД ГОДИНА')
    async with SessionLocal() as session:
        q=await assigned(session,int(parts[0]),message.from_user.id)
        if not q:return await message.answer('Заявка недоступна')
        if await ds.load(session,q.id):return await message.answer('Лист уже створено. Скористайтеся кнопкою стану; повтор заблоковано.')
        r=await ds.route(session,q)
        if not r:return await message.answer('Немає підтвердженого чату клієнта. Спочатку прив’яжіть Telegram або вебчат; за номером не шукаємо.')
        try:sheet=new_sheet(parts[1],parts[2],r)
        except ValueError:return await message.answer('Некоректні тарифи')
        for field,raw in (('name',q.client_name),('phone',q.phone)):
            if value:=validated(field,raw):sheet.values[field]=value
        if not await ds.ask(message.bot,session,q,sheet):return await message.answer('Питання не доставлено. Перевірте канал вручну.')
        await ds.save(session,q,sheet,'owner');await session.commit()
        await message.answer(f'Питання для заявки №{q.id} надіслано у вихідний чат. Бот послідовно збере й підтвердить поля.',reply_markup=kb([[btn('Статус листа',f'sd:{q.id}:open')]]))

@router.message(Command('servicedefer'),F.chat.type=='private')
async def defer_field(message:Message,command:CommandObject):
    if not ds.enabled() or not is_admin(message.from_user.id):return
    i=(command.args or '').strip()
    if not i.isdigit():return await message.answer('Формат /servicedefer НОМЕР')
    async with SessionLocal() as session:
        q=await assigned(session,int(i),message.from_user.id);sheet=await ds.load(session,int(i)) if q else None
        if not sheet or sheet.attempt or sheet.consent or not sheet.defer_current():return await message.answer('Це поле обов’язкове або лист уже погоджено. Ім’я, телефон, опис і згоду не пропускаємо.')
        if not await ds.ask(message.bot,session,q,sheet):return await message.answer('Питання не доставлено; стан не змінено.')
        await ds.save(session,q,sheet,'owner');await session.commit()
        await message.answer('Поле позначено для уточнення інженером; клієнту надіслано наступне питання.')

@router.message(Command('servicewhen'),F.chat.type=='private')
async def when(message:Message,command:CommandObject):
    if not ds.enabled() or not is_admin(message.from_user.id):return
    i,_,raw=(command.args or '').partition(' ');schedule=clean(raw,100)
    if not i.isdigit() or not schedule or not (schedule.casefold()=='уточнити' or re.fullmatch(r'\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}',schedule)):return await message.answer('Формат /servicewhen НОМЕР ДД.ММ.РРРР ГГ:ХХ (погоджений час Києва) або /servicewhen НОМЕР уточнити')
    from datetime import datetime
    deferred=schedule.casefold()=='уточнити'
    if not deferred:
        try:datetime.strptime(schedule,'%d.%m.%Y %H:%M')
        except ValueError:return await message.answer('Некоректна дата або час')
    async with SessionLocal() as session:
        q=await assigned(session,int(i),message.from_user.id);sheet=await ds.load(session,int(i)) if q else None
        if not sheet or not sheet.consent or sheet.attempt:return await message.answer('Спочатку отримайте підтвердження клієнта')
        sheet.schedule='Не погоджено. Інженер телефонує до виїзду.' if deferred else schedule+' (Київ)';sheet.selected=None;sheet.selected_chat=None;sheet.selected_label='';await ds.save(session,q,sheet,'owner');await session.commit()
    await message.answer('Час не погоджено; інженер має зателефонувати.' if deferred else 'Час зафіксовано як погоджений менеджером.',reply_markup=kb([[btn('Обрати виконавця',f'sd:{i}:choose')]]))

@router.message(F.chat.type=='private',F.reply_to_message.text.startswith(MARKER),F.text)
async def telegram_answer(message:Message):
    if not ds.enabled():return
    reply=message.reply_to_message
    m=re.match(r'^Лист виїзду №(\d+)\n',reply.text or '')
    if not m or not reply.from_user or reply.from_user.id!=message.bot.id:return
    async with SessionLocal() as session:
        q=await session.get(Inquiry,int(m[1]),with_for_update=True)
        if not q or q.status in TERMINAL or q.client_tg_id!=message.from_user.id or q.client_chat_id!=message.chat.id or q.business_connection_id:return
        sheet=await ds.load(session,q.id)
        if not sheet or sheet.route!='telegram' or sheet.prompt_message!=reply.message_id or not sheet.next_field() or sheet.attempt:return
        if not sheet.accept(message.text):return await message.answer('Не вдалося перевірити поле. Відповідайте на попереднє питання; пароль не потрібен.')
        sheet.prompt_message=None;await ds.save(session,q,sheet,'client');await session.commit()
        await session.refresh(q,with_for_update=True)
        if await ds.ask(message.bot,session,q,sheet):await ds.save(session,q,sheet);await session.commit()

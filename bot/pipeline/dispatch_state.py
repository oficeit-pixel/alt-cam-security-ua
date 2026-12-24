"""Async adapter for service sheet, using the existing inquiry audit journal."""
from aiogram.types import ForceReply
from sqlalchemy import select
from bot.config import get_settings
from bot.db.models import InquiryEvent
from bot.pipeline import service, web_channels
from bot.pipeline.service_dispatch import EVENT, MARKER, Sheet
from bot.pipeline.statuses import TERMINAL


def enabled():return getattr(get_settings(),'service_dispatch_enabled',False) and get_settings().pipeline_enabled

async def load(session,inquiry_id):
    raw=await session.scalar(select(InquiryEvent.text).where(InquiryEvent.inquiry_id==inquiry_id,InquiryEvent.kind==EVENT).order_by(InquiryEvent.id.desc()).limit(1))
    return Sheet.restore(raw) if raw else None

async def save(session,q,sheet,actor='system'):
    await service.add_event(session,q.id,EVENT,actor,sheet.serialize())

async def route(session,q):
    if await web_channels.for_inquiry(session,q):return 'web'
    if q.client_chat_id and q.client_chat_id>0 and q.client_chat_id==q.client_tg_id and not q.business_connection_id and q.source!='telegram_business':return 'telegram'
    return None

async def ask(bot,session,q,sheet):
    if q.status in TERMINAL or not enabled():return False
    if sheet.route=='web':
        if not await web_channels.for_inquiry(session,q):return False
        text=f'{MARKER}{q.id}\nАвтоматичне уточнення ALT-CAM.\n{sheet.prompt()}'
        await service.add_event(session,q.id,'web_owner','system',text)
        return True
    if sheet.route=='telegram' and await route(session,q)=='telegram' and bot:
        try:
            msg=await bot.send_message(q.client_chat_id,f'{MARKER}{q.id}\nАвтоматичне уточнення ALT-CAM.\n{sheet.prompt()}',parse_mode=None,
                reply_markup=ForceReply(input_field_placeholder='Відповідь на це питання') if sheet.next_field() else None)
        except Exception:return False
        sheet.prompt_message=msg.message_id if sheet.next_field() else None
        return True
    return False

async def web_answer(session,q,text):
    """Caller owns the inquiry row lock and request receipt, same bearer thread."""
    if not enabled() or q.status in TERMINAL:return False
    sheet=await load(session,q.id)
    if not sheet or sheet.route!='web' or not sheet.next_field() or sheet.attempt:return False
    ok=sheet.accept(text)
    if not ok:await service.add_event(session,q.id,'web_owner','system','Не вдалося підтвердити поле. Будь ласка, дайте відповідь на питання; пароль не потрібен.')
    await ask(None,session,q,sheet)
    await save(session,q,sheet,'client' if ok else 'system')
    return True

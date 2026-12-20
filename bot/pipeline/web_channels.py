"""Possession-authenticated website handoff and optional manual contact channels."""
import hashlib
import re
from datetime import timedelta
from secrets import token_urlsafe
from urllib.parse import urlencode

from sqlalchemy import func, select

from bot.config import get_settings
from bot.db.models import Inquiry, InquiryEvent, WebChatThread
from bot.pipeline import service
from bot.pipeline.statuses import TERMINAL

WEB_SOURCE = "web_chat"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,64}")
TTL = timedelta(days=7)
PHONE = re.compile(r"\+[1-9][0-9]{7,14}")
REF = re.compile(r"[A-Za-z0-9_-]{16}")


def enabled():
    s = get_settings()
    return getattr(s, "web_manager_chat_enabled", False) and getattr(s, "pipeline_enabled", False)


def whatsapp_enabled():
    return enabled() and getattr(get_settings(), "whatsapp_manual_enabled", False)


def international_phone(value):
    if not isinstance(value, str) or len(value) > 32:
        return None
    normalized = re.sub(r"[ ()-]", "", value)
    return normalized if PHONE.fullmatch(normalized) else None


def whatsapp_recipient(thread):
    if whatsapp_enabled() and thread is not None and thread.whatsapp_consented_at is not None:
        return international_phone(thread.whatsapp_phone)


def company_whatsapp():
    s = get_settings()
    if whatsapp_enabled() and getattr(s, "whatsapp_company_verified", False):
        return international_phone(getattr(s, "whatsapp_company_e164", ""))


def company_url(reference):
    phone = company_whatsapp()
    if phone and isinstance(reference, str) and REF.fullmatch(reference):
        return "https://wa.me/" + phone[1:] + "?" + urlencode({"text": reference})


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


async def start(session):
    token = token_urlsafe(32)
    thread = WebChatThread(token_hash=digest(token), expires_at=service.utcnow() + TTL,
                           whatsapp_reference=token_urlsafe(12))
    session.add(thread)
    return token, thread


async def auth(session, secret, lock=False):
    if not TOKEN.fullmatch(secret):
        return None
    query = select(WebChatThread).where(WebChatThread.token_hash == digest(secret),
                                       WebChatThread.expires_at > service.utcnow())
    return await session.scalar(query.with_for_update() if lock else query)


async def for_inquiry(session, inquiry):
    if not enabled() or inquiry.source != WEB_SOURCE or inquiry.status in TERMINAL:
        return None
    return await session.scalar(select(WebChatThread).where(WebChatThread.inquiry_id == inquiry.id,
                                WebChatThread.expires_at > service.utcnow()))


async def owner_options(session, inquiry):
    thread = await for_inquiry(session, inquiry)
    return bool(thread), bool(whatsapp_recipient(thread))


async def owner_reply(session, inquiry_id, owner, message_id, text):
    inquiry = await session.get(Inquiry, inquiry_id, with_for_update=True)
    if not inquiry or inquiry.taken_by != owner or not await for_inquiry(session, inquiry):
        return "unavailable", inquiry
    receipt = digest(f"{owner}:{message_id}")
    prior = await session.scalar(select(InquiryEvent.id).where(InquiryEvent.inquiry_id == inquiry.id,
                 InquiryEvent.kind == "web_owner_receipt", InquiryEvent.text == receipt).limit(1))
    if prior:
        return "duplicate", inquiry
    await service.record_owner_reply(session, inquiry, text, owner, kind="web_owner")
    await service.add_event(session, inquiry.id, "web_owner_receipt", "owner", receipt, owner_chat_id=owner)
    return "saved", inquiry


async def issue_telegram(thread, inquiry):
    if not inquiry or inquiry.status in TERMINAL or inquiry.client_chat_id:
        return None
    code = token_urlsafe(32)
    thread.telegram_code_hash = digest(code)
    thread.telegram_code_expires_at = service.utcnow() + timedelta(minutes=10)
    return "w" + code


async def claim_telegram(session, raw, chat, user):
    if (not enabled() or not user or user.is_bot or user.id != chat.id or chat.type != "private"
            or not raw.startswith("w") or not TOKEN.fullmatch(raw[1:])):
        return None
    now = service.utcnow()
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"web-tg:{user.id}", 0))))
    thread = await session.scalar(select(WebChatThread).where(WebChatThread.telegram_code_hash == digest(raw[1:]),
              WebChatThread.expires_at > now, WebChatThread.telegram_code_expires_at > now).with_for_update())
    if not thread or not thread.inquiry_id:
        return None
    inquiry = await session.get(Inquiry, thread.inquiry_id, with_for_update=True)
    if not inquiry or inquiry.status in TERMINAL or inquiry.client_chat_id or await linked_for_user(session, user.id):
        return None
    thread.telegram_code_hash = thread.telegram_code_expires_at = None
    inquiry.client_chat_id = chat.id
    inquiry.client_tg_id = user.id
    inquiry.client_username = (user.username or "")[:64] or None
    await service.add_event(session, inquiry.id, "web_tg_bound", "client")
    return inquiry


async def linked_for_user(session, user_id):
    if not enabled():
        return None
    return await session.scalar(select(Inquiry).join(WebChatThread, WebChatThread.inquiry_id == Inquiry.id).where(
        Inquiry.source == WEB_SOURCE, Inquiry.status.not_in(TERMINAL), Inquiry.client_chat_id == user_id,
        Inquiry.client_tg_id == user_id, WebChatThread.expires_at > service.utcnow()).limit(1))


async def bind_checkout(session, token, order):
    """Bind this order to one proven browser conversation in the save transaction."""
    if not enabled() or not token:
        return None
    thread = await auth(session, token, lock=True)
    if not thread:
        return None
    q = await session.get(Inquiry, thread.inquiry_id, with_for_update=True) if thread.inquiry_id else None
    if q and (q.source != WEB_SOURCE or q.status not in {"new", "taken", "stock_checked", "offer_sent", "confirmed"} or q.web_order_id):
        return None
    customer = order.customer or {}
    if q:
        q.web_order_id = order.id
        q.client_name = customer.get("name") or q.client_name
        q.phone = customer.get("phone") or q.phone
    else:
        q = await service.create_inquiry(session, source=WEB_SOURCE, web_order_id=order.id,
            client_name=customer.get("name"), phone=customer.get("phone"))
        thread.inquiry_id = q.id
    await service.add_event(session, q.id, "checkout_linked", "client", order.order_number)
    await service.add_event(session, q.id, "web_checkout", "system",
        f"Замовлення {order.order_number} отримано. Якщо бракує даних доставки, запитаємо їх тут.")
    return q


def delivery_field(inquiry, order):
    from bot.pipeline import order_details
    if not inquiry or not order or not order_details.can_clarify(inquiry, order):
        return None
    if inquiry.status in {"supplier_ordered", "supplier_paid"} or order.supplier_order_number:
        return None
    if not any(isinstance(item, dict) and item.get("type") == "product" for item in (order.items or [])):
        return None
    return next(iter(order_details.needs(order.customer or {}, order.delivery or {})), None)

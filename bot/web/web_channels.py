"""Site handoff API. The anonymous conversation bearer is not a contact identifier."""
import logging
from html import escape
from time import monotonic

from aiohttp import web
from sqlalchemy import select

from bot.config import get_settings
from bot.db.base import SessionLocal
from bot.db.models import Inquiry, InquiryEvent
from bot.pipeline import notify, service, web_channels as channels
from bot.pipeline.statuses import TERMINAL

log = logging.getLogger(__name__)


def headers(request):
    from bot.web.site_leads import _cors_headers
    return {**_cors_headers(request), "Cache-Control": "no-store", "Vary": "Origin, Authorization"}


def result(request, status=200, **value):
    return web.json_response({"ok": status < 400, **value}, status=status, headers=headers(request))


def secret(request):
    bearer = request.headers.get("Authorization", "")
    return bearer[7:] if bearer.startswith("Bearer ") else ""


def gate(request):
    origin = request.headers.get("Origin")
    if not channels.enabled() or origin and origin != headers(request)["Access-Control-Allow-Origin"]:
        return result(request, 404, error="unavailable")
    key = f"webchannel:{request.path}:{request.remote}"
    store = request.app["rate_limits"]
    now = monotonic()
    if len(store) > 2048:
        for item, stamps in list(store.items()):
            if not stamps or stamps[-1] < now - 60:
                store.pop(item, None)
        if key not in store and len(store) > 2048:
            return result(request, 429, error="rate_limit")
    last = [x for x in store.get(key, []) if x >= now - 60]
    if len(last) >= (180 if request.method == "GET" else 60):
        return result(request, 429, error="rate_limit")
    store[key] = last + [now]


async def payload(request):
    try:
        value = await request.json()
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


async def card(request, session, inquiry, title):
    bot = request.app["bot"]
    if bot is None:
        return
    try:
        await session.refresh(inquiry, with_for_update=True)
        await notify.refresh_order_cards(bot, session, inquiry, None, header=title, create_if_missing=True)
        await session.commit()
    except Exception as exc:
        log.warning("web_channel_card_failed (%s)", type(exc).__name__)


async def open_thread(request):
    if (blocked := gate(request)) is not None:
        return blocked
    async with SessionLocal() as session:
        token, thread = await channels.start(session)
        await session.commit()
    return result(request, token=token)


async def inbox(request):
    if (blocked := gate(request)) is not None:
        return blocked
    marker = request.query.get("after", "0")
    if not marker.isascii() or not marker.isdecimal() or len(marker) > 18:
        return result(request, 400, error="invalid_cursor")
    async with SessionLocal() as session:
        t = await channels.auth(session, secret(request))
        if not t:
            return result(request, 401, error="invalid_thread")
        q = await session.get(Inquiry, t.inquiry_id) if t.inquiry_id else None
        events = []
        if q:
            rows = await session.scalars(select(InquiryEvent).where(InquiryEvent.inquiry_id == q.id,
                InquiryEvent.kind.in_(("web_client", "web_owner")), InquiryEvent.id > int(marker))
                .order_by(InquiryEvent.id).limit(60))
            events = [{"id": str(e.id), "role": "manager" if e.kind == "web_owner" else "user", "text": e.text} for e in rows]
        closed = bool(q and q.status in TERMINAL)
        return result(request, handed_off=bool(q), closed=closed, telegram_linked=bool(q and q.client_chat_id),
                      whatsapp_opted_in=bool(q and channels.whatsapp_recipient(t)),
                      whatsapp_url=channels.company_url(t.whatsapp_reference) if q and not closed else None, messages=events)


async def send(request):
    if (blocked := gate(request)) is not None:
        return blocked
    data = await payload(request)
    key, text = data.get("request_id"), data.get("message")
    if (not isinstance(key, str) or not channels.KEY.fullmatch(key) or not isinstance(text, str)
            or not 0 < len(text.strip()) <= 1500):
        return result(request, 400, error="invalid_message")
    text = text.strip()
    identity = channels.digest(key) + ":"
    receipt = identity + channels.digest(text)
    async with SessionLocal() as session:
        t = await channels.auth(session, secret(request), lock=True)
        if not t:
            return result(request, 401, error="invalid_thread")
        q = await session.get(Inquiry, t.inquiry_id, with_for_update=True) if t.inquiry_id else None
        if q and q.status in TERMINAL:
            return result(request, 409, error="closed")
        if not q:
            q = await service.create_inquiry(session, source=channels.WEB_SOURCE, summary="")
            t.inquiry_id = q.id
        seen = await session.scalar(select(InquiryEvent.text).where(InquiryEvent.inquiry_id == q.id,
               InquiryEvent.kind == "web_client_receipt", InquiryEvent.text.startswith(identity)).limit(1))
        if seen:
            return result(request, 200 if seen == receipt else 409)
        q.last_client_msg_at = service.utcnow()
        if q.awaiting_since is None:
            q.awaiting_since, q.reminder_level = q.last_client_msg_at, 0
        await service.add_event(session, q.id, "web_client", "client", text)
        await service.add_event(session, q.id, "web_client_receipt", "client", receipt)
        await session.commit()
        await card(request, session, q, "💬 <b>Повідомлення з вебчату</b>\n" + escape(text[:420]))
        return result(request)


async def contact(request):
    if (blocked := gate(request)) is not None:
        return blocked
    if not channels.whatsapp_enabled():
        return result(request, 404, error="unavailable")
    data = await payload(request)
    choice = data.get("consent")
    phone = channels.international_phone(data.get("phone")) if choice is True else None
    if not isinstance(choice, bool) or (choice and not phone):
        return result(request, 400, error="valid_phone_and_consent_required")
    async with SessionLocal() as session:
        t = await channels.auth(session, secret(request), lock=True)
        if not t:
            return result(request, 401, error="invalid_thread")
        q = await session.get(Inquiry, t.inquiry_id, with_for_update=True) if t.inquiry_id else None
        if not q or q.status in TERMINAL:
            return result(request, 409, error="no_open_inquiry")
        if t.whatsapp_phone != phone or bool(t.whatsapp_consented_at) != choice:
            t.whatsapp_phone = phone
            t.whatsapp_consented_at = service.utcnow() if choice else None
            await service.add_event(session, q.id, "web_wa_opt_in" if phone else "web_wa_opt_out", "client")
            await session.commit()
            await card(request, session, q, "💬 Налаштування каналу відповіді оновлено")
    return result(request, whatsapp_opted_in=choice)


async def telegram(request):
    if (blocked := gate(request)) is not None:
        return blocked
    if (await payload(request)).get("consent") is not True:
        return result(request, 400, error="consent_required")
    async with SessionLocal() as session:
        t = await channels.auth(session, secret(request), lock=True)
        if not t:
            return result(request, 401, error="invalid_thread")
        q = await session.get(Inquiry, t.inquiry_id, with_for_update=True) if t.inquiry_id else None
        code = await channels.issue_telegram(t, q)
        if not code:
            return result(request, 409, error="not_available")
        await session.commit()
        return result(request, url=f"https://t.me/{get_settings().bot_username}?start={code}")


def register(app):
    app.router.add_post("/api/web-chat/start", open_thread)
    app.router.add_get("/api/web-chat/inbox", inbox)
    app.router.add_post("/api/web-chat/messages", send)
    app.router.add_post("/api/web-chat/whatsapp", contact)
    app.router.add_post("/api/web-chat/telegram", telegram)

"""Client side of the order pipeline: capture every private message, instant auto-reply, FAQ buttons.

Router order matters: `deeplink_router` goes before `start.router`, `router` (catch-all) goes last.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandObject, CommandStart, StateFilter
from aiogram.types import CallbackQuery, Message, ReplyParameters
from sqlalchemy import func, select

from bot.config import get_settings
from bot.db.base import SessionLocal
from bot.db.models import Inquiry, InquiryEvent, SiteLead, WebOrder
from bot.handlers.admin import is_admin
from bot.pipeline import links, notify, order_details, service, texts, web_channels
from bot.pipeline.statuses import can_transition
from bot.states.states import CaptchaState, TermsState

logger = logging.getLogger("altcam.pipeline.client")
deeplink_router = Router(name="pipeline_deeplink")
router = Router(name="pipeline_client")
AUTO_REPLY_REPEAT = timedelta(hours=6)
CARD_REPEAT = timedelta(minutes=10)  # follow-up messages within 10 min: copy only, no new card
SITE_START_PREFIXES = ("site", "order", "buy", "consult")


async def safe_ack(message: Message, text: str, *, compact: bool = False) -> bool:
    """A failed acknowledgement must not prevent owner notification."""
    try:
        keyboard = notify.client_faq_keyboard()
        if compact:
            keyboard.inline_keyboard = keyboard.inline_keyboard[-1:]
        await message.answer(text, reply_markup=keyboard, disable_web_page_preview=True)
        return True
    except TelegramAPIError as exc:
        logger.warning("client_ack_failed (%s)", type(exc).__name__)
        return False


def _message_summary(message: Message) -> str:
    text = message.text or message.caption or ""
    if getattr(message, "voice", None):
        return "[голосове повідомлення]"
    if message.photo:
        text = "[фото] " + text
    elif message.document:
        text = f"[файл {message.document.file_name or ''}] " + text
    elif message.contact:
        text = f"[контакт] {message.contact.phone_number}"
    elif message.location:
        text = "[геолокація]"
    return text.strip()[:3000] or "[повідомлення]"


async def _copy_to_owner(message: Message, session, inquiry: Inquiry, header: str | None, force_card: bool = False,
                         *, attach_to_card: bool = False) -> int:
    delivered = 0
    for owner in notify.escalation_targets(1):
        extra = {}
        if attach_to_card:
            card_query = select(InquiryEvent.owner_message_id).where(
                InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind == "owner_notified",
                InquiryEvent.owner_chat_id == owner, InquiryEvent.owner_message_id.is_not(None),
            ).order_by(InquiryEvent.id.desc()).limit(1)
            card_id = await session.scalar(card_query)
            if card_id is None:
                if not await notify.send_owner_card(message.bot, session, inquiry, header=header, targets=[owner]):
                    continue
                card_id = await session.scalar(card_query)
            if card_id is None:
                continue
            extra["reply_parameters"] = ReplyParameters(message_id=card_id)
        elif header and (force_card or await service.card_is_stale(session, inquiry.id, owner, CARD_REPEAT)):
            await notify.send_owner_card(message.bot, session, inquiry, header=header, targets=[owner])
        try:
            copied = await message.bot.copy_message(owner, message.chat.id, message.message_id, **extra)
            await service.add_event(session, inquiry.id, "owner_copy", "system", None, owner_chat_id=owner,
                                    owner_message_id=copied.message_id)
            delivered += 1
        except Exception as exc:
            logger.warning("owner_copy_failed inquiry=%s (%s)", inquiry.id, type(exc).__name__)
    return delivered


async def _capture_voice_for_manager(message: Message) -> Inquiry:
    """Telegram-only voice intake. Persist one receipt before any external side effect."""
    user = message.from_user
    now = service.utcnow()
    receipt = hashlib.sha256(f"{message.bot.id}:{message.chat.id}:{message.message_id}".encode()).hexdigest()
    async with SessionLocal() as session:
        # Serialize voice intake per private chat, including the first inquiry creation.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(
            f"altcam-voice:{message.bot.id}:{message.chat.id}", 0))))
        existing = await session.scalar(select(InquiryEvent.inquiry_id).where(
            InquiryEvent.kind == "voice_intake", InquiryEvent.text == receipt).limit(1))
        if existing is not None:
            return await session.get(Inquiry, existing)
        inquiry = await web_channels.linked_for_user(session, user.id) or await service.find_open_for_client(session, user.id, now)
        if inquiry is None:
            inquiry = await service.create_inquiry(
                session, source="bot", summary="[Голосове для менеджера · без розшифрування]",
                client_tg_id=user.id, client_chat_id=message.chat.id, client_username=user.username,
                client_name=user.full_name, now=now)
        else:
            # An audio caption is not structured order data or a prompt for the AI.
            inquiry.last_client_msg_at = now
            if inquiry.awaiting_since is None:
                inquiry.awaiting_since = now
                inquiry.reminder_level = 0
            inquiry.business_connection_id = None
        await service.add_event(session, inquiry.id, "voice_intake", "client", receipt)
        inquiry_id = inquiry.id
        await session.commit()
    async with SessionLocal() as session:
        # Distinct notes can arrive at once. Only one may create a missing manager card.
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=True)
        sent = await _copy_to_owner(message, session, inquiry, "🎙️ <b>Голосове для менеджера</b>",
                                   attach_to_card=True)
        if not sent:
            await service.add_event(session, inquiry.id, "voice_delivery_failed", "system")
        await session.commit()
    if sent:
        answer = f"Голосове отримано й передано менеджеру в запиті №{inquiry_id}. Автоматично його не розшифровуємо."
    else:
        answer = (f"Голосове отримано в запиті №{inquiry_id}, але не вдалося підтвердити передачу менеджеру. "
                  "Напишіть, будь ласка, коротко текстом.")
    await safe_ack(message, answer, compact=True)
    return inquiry


async def capture_client_message(message: Message) -> Inquiry:
    if getattr(message, "voice", None) is not None or getattr(message, "audio", None) is not None:
        return await _capture_voice_for_manager(message)
    settings = get_settings()
    user = message.from_user
    now = service.utcnow()
    voice = getattr(message, "voice", None)
    spoken = None
    if voice and settings.ai_active and settings.ai_voice_enabled:
        from bot.ai import runtime as ai_runtime
        from bot.ai.transcription import transcription
        async with SessionLocal() as check_session:
            paused = await ai_runtime.is_paused(check_session, user.id)
        if not paused:
            spoken = await transcription(message.bot, voice, settings)
    summary = spoken or _message_summary(message)
    async with SessionLocal() as session:
        inquiry = await web_channels.linked_for_user(session, user.id) or await service.find_open_for_client(session, user.id, now)
        is_new = inquiry is None
        new_wait = is_new or inquiry.awaiting_since is None
        if is_new:
            inquiry = await service.create_inquiry(
                session, source="bot", summary=summary, client_tg_id=user.id, client_chat_id=message.chat.id,
                client_username=user.username, client_name=user.full_name, now=now,
            )
        else:
            await service.record_client_message(session, inquiry, summary, now)
            inquiry.business_connection_id = None  # latest message came to the bot: answer in the bot chat
        if message.contact and not inquiry.phone:
            inquiry.phone = message.contact.phone_number[:32]
        need_auto_reply = is_new or inquiry.auto_reply_at is None or (
            inquiry.auto_reply_at is not None and now - inquiry.auto_reply_at > AUTO_REPLY_REPEAT
            and (inquiry.last_owner_msg_at is None or inquiry.last_owner_msg_at < inquiry.auto_reply_at)
        )
        await session.commit()
        ai_state = "disabled"
        if settings.ai_active and (not voice or spoken):
            from bot.ai import runtime as ai_runtime

            ai_state = await ai_runtime.respond(message.bot, session, inquiry, now=now)
        if voice and not spoken:
            if await safe_ack(message, "Голосове отримано. Автоматично не вдалося розпізнати. "
                                       "Можете написати питання текстом або скористатися кнопкою «Покликати менеджера».",
                              compact=True):
                inquiry.auto_reply_at = now
        elif ai_state in {"replied", "handoff"}:
            if need_auto_reply:
                inquiry.auto_reply_at = now  # the consultant already answered: it counts as the acknowledgement
        elif need_auto_reply:
            if await safe_ack(message, texts.auto_reply(inquiry.id, now)):
                inquiry.auto_reply_at = now
        elif ai_state == "failed":  # AI down mid-conversation: never leave the client without an answer
            from bot.ai import runtime as ai_runtime

            try:
                await message.answer(ai_runtime.handoff_client_text(
                    now, ai_runtime.detect_language(message.text or message.caption or "")))
            except TelegramAPIError as exc:
                logger.warning("client_ack_failed (%s)", type(exc).__name__)
        header = "🆕 <b>Новий запит у боті</b>" if is_new else f"💬 Нове повідомлення у запиті №{inquiry.id}"
        if voice and not spoken:
            header = f"🎙 Голосове без розшифровки · запит №{inquiry.id}"
        if ai_state == "replied":
            header += " · 🤖 AI відповів"
        await _copy_to_owner(message, session, inquiry, None if ai_state == "handoff" else header,
                             force_card=ai_state != "handoff" and (is_new or (new_wait and ai_state != "replied")))
        await session.commit()
    return inquiry


async def _start_site(message: Message) -> None:
    """Site button -> bot: greet immediately, capture as an inquiry (no captcha wall for sales)."""
    user = message.from_user
    now = service.utcnow()
    async with SessionLocal() as session:
        inquiry = await web_channels.linked_for_user(session, user.id) or await service.find_open_for_client(session, user.id, now)
        if inquiry is None:
            inquiry = await service.create_inquiry(
                session, source="bot", summary="Перейшов із сайту (кнопка Telegram)", client_tg_id=user.id,
                client_chat_id=message.chat.id, client_username=user.username, client_name=user.full_name, now=now,
            )
            inquiry.awaiting_since = None  # no escalation until the client actually writes
            await session.commit()
            is_new = True
        else:
            is_new = False
        greeting = ("Вітаю! Я ШІ-консультант ALT-CAM. Що потрібно: обладнання чи монтаж? "
                    "Напишіть завдання, а для монтажу — місто й тип об’єкта.")
        if get_settings().capture_before_terms:
            from html import escape
            greeting += f'\n\n<a href="{escape(get_settings().privacy_url)}">Політика конфіденційності</a>.'
        from bot.ai import runtime as ai_runtime
        if not get_settings().ai_active or await ai_runtime.is_paused(session, user.id):
            greeting = texts.auto_reply(inquiry.id, now)
        if await safe_ack(message, greeting, compact=True):
            inquiry.auto_reply_at = now
            await service.add_event(session, inquiry.id, "ai_welcome", "system", greeting)
        await session.commit()
        if is_new:
            await notify.send_owner_card(message.bot, session, inquiry, header="👋 Клієнт відкрив бота з сайту (ще не писав)",
                                         targets=notify.escalation_targets(1))
            await session.commit()


@deeplink_router.message(CommandStart(), F.chat.type == "private", F.text.regexp(r"^/start(@\w+)?$"),
                         lambda m: get_settings().pipeline_enabled and get_settings().capture_before_terms
                         and _contact_role(m) is None and not is_admin(m.from_user.id))
async def start_private_consultation(message: Message) -> None:
    """Bare /start from the public contact link; signed links and staff menus stay separate."""
    await _start_site(message)


ROLE_LABELS = {"owner": "власник (основні сповіщення)", "second": "другий контакт (нагадування з 2-го рівня)"}


def _contact_role(message: Message) -> str | None:
    user = message.from_user
    return get_settings().contact_role_for_username(user.username) if user else None


@deeplink_router.message(CommandStart(), F.chat.type == "private", F.text.regexp(r"^/start(@\w+)?$"),
                         lambda message: _contact_role(message) is not None)
async def register_contact(message: Message) -> None:
    """OWNER_USERNAMES / SECOND_CONTACT_USERNAMES pressing /start: remember their chat id for notifications."""
    from bot.pipeline import contacts

    settings = get_settings()
    role = _contact_role(message)
    env_id = (settings.admin_chat_id or (settings.admin_ids[0] if settings.admin_ids else None)) if role == "owner" \
        else settings.second_contact_chat_id
    async with SessionLocal() as session:
        result = await contacts.register(session, role, message.chat.id, message.from_user.username)
        await session.commit()
    if result == "already":
        from aiogram.dispatcher.event.bases import SkipHandler
        raise SkipHandler()  # already registered: show the usual /start menu
    if result == "taken":
        await message.answer("Ця роль уже закріплена за іншим акаунтом. Щоб змінити — задайте ID у змінних середовища "
                             "або видаліть запис у таблиці pipeline_contacts.")
        return
    lines = [f"✅ Вас зареєстровано як: <b>{ROLE_LABELS[role]}</b>.", f"Ваш chat_id: <code>{message.chat.id}</code>"]
    if env_id and env_id != message.chat.id:
        lines.append(f"⚠️ У змінних середовища вже задано інший ID ({env_id}) — сповіщення йдуть туди.")
    else:
        lines.append("Сюди надходитимуть картки запитів з кнопками та нагадування (5/15/60 хв).")
    lines.append("Команди: /sla — зведення, /inq &lt;номер&gt; — картка запиту.")
    await message.answer("\n".join(lines))


@router.message(F.chat.type == "private", F.reply_to_message.text.startswith(order_details.MARKER), F.text)
async def receive_order_detail(message: Message) -> None:
    if not get_settings().pipeline_enabled or message.from_user is None:
        return
    reply = message.reply_to_message
    if (not reply or not reply.from_user or reply.from_user.id != message.bot.id
            or not message.text or message.text.startswith("/")):
        return
    match = order_details.PROMPT_PATTERN.match(reply.text or "")
    if not match:
        return
    async with SessionLocal() as session:
        inquiry = await session.scalar(select(Inquiry).join(WebOrder, Inquiry.web_order_id == WebOrder.id)
            .where(WebOrder.order_number == match[1], Inquiry.client_tg_id == message.from_user.id,
                   Inquiry.client_chat_id == message.chat.id).with_for_update(of=Inquiry))
        if inquiry is None:
            return
        order = await session.get(WebOrder, inquiry.web_order_id, with_for_update=True)
        if order is None or not order_details.can_clarify(inquiry, order):
            return
        customer, delivery = dict(order.customer or {}), dict(order.delivery or {})
        prompt = delivery.get(order_details.PROMPT_KEY)
        missing = order_details.needs(customer, delivery)
        if (not isinstance(prompt, dict) or prompt.get("chat") != message.chat.id
                or prompt.get("message") != reply.message_id or not missing or prompt.get("field") != missing[0]):
            return  # Ignore retries, copied links and stale prompts without changing another order.
        field = missing[0]
        if not order_details.apply_answer(customer, delivery, field, message.text):
            await message.answer(f"Не вдалося перевірити відповідь. {order_details.QUESTIONS[field]} "
                                 "Відповідайте на попереднє повідомлення з питанням.")
            return
        delivery.pop(order_details.PROMPT_KEY, None)
        order.customer, order.delivery = customer, delivery
        if field == "name":
            inquiry.client_name = customer["name"]
        if field == "phone":
            inquiry.phone = customer["phone"]
        await service.add_event(session, inquiry.id, "delivery_detail_updated", "client", field)
        await session.commit()  # Persist the accepted field even if Telegram is briefly unavailable.
        await session.refresh(inquiry, with_for_update=True)
        await session.refresh(order, with_for_update=True)
        if not order_details.can_clarify(inquiry, order):
            return
        missing = order_details.needs(order.customer or {}, order.delivery or {})
        await notify.refresh_order_cards(message.bot, session, inquiry, order)
        if missing:
            await order_details.ask_field(message.bot, message.chat.id, order, missing)
        else:
            await safe_ack(message, "Дякуємо! Дані доставки збережено в цьому замовленні.")
        await session.commit()


PIPELINE_START = r"^/start(@\w+)? ((site|order|buy|consult)[\w-]*|[ol]\d{1,12}_[A-Za-z0-9]{10}|w[A-Za-z0-9_-]{43})$"


@deeplink_router.message(CommandStart(deep_link=True), F.chat.type == "private", F.text.regexp(PIPELINE_START))
async def start_deeplink(message: Message, command: CommandObject) -> None:
    if not get_settings().pipeline_enabled:
        from aiogram.dispatcher.event.bases import SkipHandler
        raise SkipHandler()
    args = (command.args or "").strip()
    if args.startswith("w"):
        async with SessionLocal() as session:
            inquiry = await web_channels.claim_telegram(session, args, message.chat, message.from_user)
            if not inquiry:
                await safe_ack(message, "Не вдалося прив’язати чат. Створіть нове посилання на сайті або продовжіть там.")
                return
            await session.commit()
            await session.refresh(inquiry, with_for_update=True)
            await notify.refresh_order_cards(message.bot, session, inquiry, None,
                header="🔗 Клієнт підключив Telegram до вебчату", create_if_missing=True)
            await session.commit()
        await safe_ack(message, "Telegram підключено до вашого запиту. Чат на сайті теж доступний.")
        return
    parsed = links.parse_start_param(args)
    if parsed is None:
        if args.startswith(SITE_START_PREFIXES):
            await _start_site(message)
        else:
            await message.answer("Посилання недійсне. Просто напишіть нам тут — менеджер відповість.",
                                 reply_markup=notify.client_faq_keyboard())
        return
    kind, object_id = parsed
    user = message.from_user
    async with SessionLocal() as session:
        order = None
        if kind == "o":
            order = await session.get(WebOrder, object_id)
            inquiry = await service.inquiry_for_web_order(session, object_id) if order else None
            title = order.order_number if order else None
        else:
            lead = await session.get(SiteLead, object_id)
            inquiry = await service.inquiry_for_site_lead(session, object_id) if lead else None
            title = f"Заявка №{object_id}" if lead else None
        if inquiry is None or title is None:
            await message.answer("Посилання застаріло. Просто напишіть нам тут — менеджер відповість.",
                                 reply_markup=notify.client_faq_keyboard())
            return
        await session.refresh(inquiry, with_for_update=True)
        if inquiry.client_tg_id is not None and inquiry.client_tg_id != user.id:
            await safe_ack(message, "Цей запит уже прив’язаний до іншого акаунта. Зверніться до менеджера.")
            return
        was_bound = inquiry.client_tg_id is not None
        service.bind_client(inquiry, tg_id=user.id, chat_id=message.chat.id, username=user.username, full_name=user.full_name)
        if not was_bound:
            await service.add_event(session, inquiry.id, "client_bound", "client", f"tg:{user.id}")
        await session.commit()
        await session.refresh(inquiry, with_for_update=True)
        if order is not None:
            await session.refresh(order, with_for_update=True)
        # The website usually created the manager card. Link the chat on that card rather than
        # posting another one; only send if the manager never received it or it was deleted.
        await notify.refresh_order_cards(message.bot, session, inquiry, order,
            header="🔗 Клієнт підключив Telegram до запиту", create_if_missing=True)
        asked = kind == "o" and order_details.can_clarify(inquiry, order) and await order_details.ask_field(
            message.bot, message.chat.id, order, order_details.needs(order.customer or {}, order.delivery or {}))
        await session.commit()
    if not asked:
        await message.answer(texts.site_order_bound_text(title), reply_markup=notify.client_faq_keyboard())


FAQ = {"pay": texts.faq_payment, "dlv": texts.faq_delivery, "war": texts.faq_warranty}


@router.callback_query(F.data.startswith("faq:"))
async def faq(callback: CallbackQuery) -> None:
    key = callback.data.split(":", 1)[1]
    if key in FAQ:
        await callback.message.answer(FAQ[key](), disable_web_page_preview=True)
        await callback.answer()
        return
    if key == "human":
        async with SessionLocal() as session:
            inquiry = await service.find_open_for_client(session, callback.from_user.id)
            if inquiry is None:
                inquiry = await service.create_inquiry(
                    session, source="bot", summary="Клієнт натиснув «Покликати менеджера»", client_tg_id=callback.from_user.id,
                    client_chat_id=callback.message.chat.id, client_username=callback.from_user.username,
                    client_name=callback.from_user.full_name,
                )
            else:
                await service.record_client_message(session, inquiry, "🙋 Покликати менеджера")
            from bot.ai import runtime as ai_runtime
            await ai_runtime.set_paused(session, inquiry.client_tg_id, True, "client_requested_manager")
            await session.commit()
            await notify.send_owner_card(callback.bot, session, inquiry, header="🙋 <b>Клієнт кличе менеджера</b>", level=2)
            await session.commit()
        await callback.message.answer(texts.faq_human())
    await callback.answer()


@router.callback_query(F.data.startswith("cli:"))
async def client_decision(callback: CallbackQuery) -> None:
    if callback.message is None or callback.message.chat.type != "private" or callback.message.chat.id != callback.from_user.id:
        await callback.answer("Відкрийте особистий чат із ботом", show_alert=True)
        return
    _, raw_id, action = (callback.data.split(":") + ["", ""])[:3]
    if not raw_id.isdigit():
        await callback.answer()
        return
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, int(raw_id))
        if inquiry is None or inquiry.client_tg_id != callback.from_user.id:
            await callback.answer("Запит не знайдено", show_alert=True)
            return
        if action == "ok":
            if can_transition(inquiry.status, "confirmed"):
                await service.transition(session, inquiry, "confirmed", actor="client")
            await service.record_client_message(session, inquiry, "✅ Клієнт підтвердив замовлення")
            header, reply = "✅ <b>Клієнт підтвердив замовлення</b>", "Дякуємо! Замовлення підтверджено ✅ Менеджер надішле реквізити/деталі оплати."
        elif action == "no":
            if can_transition(inquiry.status, "rejected"):
                await service.transition(session, inquiry, "rejected", actor="client", note="Клієнт: неактуально")
            header, reply = "❌ Клієнт відмовився (неактуально)", "Зрозуміло, дякуємо за відповідь! Якщо знадобиться — пишіть сюди."
        else:
            await service.record_client_message(session, inquiry, "❓ У клієнта є питання")
            header, reply = "❓ <b>У клієнта є питання</b>", "Напишіть, будь ласка, ваше питання — менеджер відповість."
        await session.commit()
        await notify.send_owner_card(callback.bot, session, inquiry, header=header,
                                     targets=notify.escalation_targets(1))
        await session.commit()
    await callback.message.answer(reply)
    await callback.answer()


@router.message(F.chat.type == "private",
                StateFilter(None, CaptchaState.waiting_for_captcha, TermsState.waiting_for_accept),
                ~F.text.startswith("/"))
async def capture(message: Message) -> None:
    settings = get_settings()
    if not settings.pipeline_enabled or message.from_user is None or is_admin(message.from_user.id):
        return
    await capture_client_message(message)

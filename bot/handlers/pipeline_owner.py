"""Owner side: one-tap buttons on inquiry cards, templated replies, relay, TTN, stock, /sla."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from secrets import token_hex
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from sqlalchemy import select

from bot.db.base import SessionLocal
from bot.db.models import Inquiry, InquiryEvent, WebOrder
from bot.handlers.admin import is_admin
from bot.integrations import nova_poshta_tracking as np
from bot.integrations.supplier_stock import check_items
from bot.pipeline import delivery, manager_workflow as mw, notify, service, supplier_requests as sr, texts, web_channels
from bot.pipeline.statuses import PAYMENT_METHODS, STATUS_ORDER, STATUSES, TERMINAL, can_transition, label, next_actions
from bot.states.states import OwnerPipelineSG

logger = logging.getLogger("altcam.pipeline.owner")
router = Router(name="pipeline_owner")
# Templated reply -> status it implies (applied only when it is a forward move).
TEMPLATE_STATUS = {"chk": "taken", "yes": "stock_checked", "no": "stock_checked", "cnf": "offer_sent"}
PAYMENT_FROM = {"confirmed", "offer_sent"}
NEW_ACTIONS = {"contact", "dialogue", "webreply", "wadraft", "ordconfirm", "invprep", "invsend", "supdraft", "supview", "supedit", "supwait", "supgot"}
MAX_INVOICE_PDF_BYTES = 8 * 1024 * 1024
TTN_FROM = {"paid", "supplier_ordered", "supplier_paid"}
MANUAL_STATUS_RESULTS = {
    "stock_checked": "Позначено: наявність перевірено. Автоперевірку не запускали.",
    "offer_sent": "Позначено: рахунок або умови надіслано. Бот нічого не надсилав.",
    "supplier_ordered": "Позначено: замовлено у постачальника. Бот замовлення не робив.",
    "supplier_paid": "Позначено: оплачено постачальнику. Бот оплату не проводив.",
    "shipped": "Позначено: відправлено. Бот не оформлював доставку.",
}


def _forward(current: str, target: str) -> bool:
    return (current in STATUS_ORDER and target in STATUS_ORDER
            and STATUS_ORDER.index(target) > STATUS_ORDER.index(current) and can_transition(current, target))


async def _refresh_card(callback: CallbackQuery, session, inquiry: Inquiry, header: str | None = None) -> bool:
    order = await session.get(WebOrder, inquiry.web_order_id) if inquiry.web_order_id else None
    workflow = await mw.Workflow().load(session, inquiry.id) if inquiry.taken_by and order is not None else None
    thread = await web_channels.for_inquiry(session, inquiry)
    try:
        await callback.message.edit_text(notify.owner_card(inquiry, order, header, workflow=workflow, web_thread=thread),
                                         reply_markup=notify.owner_keyboard(inquiry, order, workflow=workflow, web_thread=thread),
                                         disable_web_page_preview=True)
        return True
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return True
        if not any(reason in str(exc).lower() for reason in ("message can't be edited", "message to edit not found")):
            raise
        return bool(await notify.send_owner_card(callback.bot, session, inquiry, header=header, targets=[callback.message.chat.id]))


async def send_to_client(bot, session, inquiry: Inquiry, text: str, owner_id: int | None, *, kind: str = "owner_reply",
                         reply_markup=None, keep_lock: bool = False) -> bool:
    if inquiry.client_tg_id:
        from bot.ai import runtime as ai_runtime
        await ai_runtime.pause_from_owner(session, inquiry, True, "owner_reply")
        if not keep_lock:
            await session.commit()
    if not await delivery.send_client_text(bot, inquiry, text, reply_markup=reply_markup):
        return False
    await service.record_owner_reply(session, inquiry, text, owner_id, kind=kind)
    if kind.startswith("template:"):
        await service.add_event(session, inquiry.id, "manager_" + kind, "owner", owner_chat_id=owner_id)
    if inquiry.status == "new" and can_transition("new", "taken"):
        await service.transition(session, inquiry, "taken", actor="owner", owner_id=owner_id)
    return True


@router.callback_query(F.data.startswith("inq:"))
async def owner_action(callback: CallbackQuery, state: FSMContext) -> None:
    try:
        await _apply_owner_action(callback, state)
    except Exception as exc:
        logger.warning("manager_button_failed (%s)", type(exc).__name__)
        try:
            await callback.answer("Не вдалося підтвердити дію. Перевірте картку перед повтором.", show_alert=True)
        except TelegramBadRequest:
            if callback.message:
                await callback.message.answer("⚠️ Не вдалося підтвердити дію. Оновіть картку та перевірте її статус перед повтором.")


async def _apply_owner_action(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Тільки для менеджера", show_alert=True)
        return
    parts = callback.data.split(":")
    if len(parts) not in {3, 4} or not parts[1].isdigit():
        await callback.answer("Кнопка недійсна. Оновіть картку.", show_alert=True)
        return
    inquiry_id, action, arg = int(parts[1]), parts[2], (parts[3] if len(parts) > 3 else "")
    owner_id = callback.from_user.id
    async with SessionLocal() as session:
        # Both rapid clicks and callbacks from different bot workers must see the same committed state.
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=action in ({"take", "st", "stock", "tpl", "pm", "ai", "reply"} | NEW_ACTIONS))
        if inquiry is None:
            await callback.answer("Запит не знайдено", show_alert=True)
            return
        if action in NEW_ACTIONS and (inquiry.taken_by != owner_id or inquiry.status in TERMINAL):
            await callback.answer("Дія доступна лише відповідальному менеджеру відкритої заявки.", show_alert=True)
            return
        if action == "reply" and (inquiry.status in TERMINAL or not inquiry.client_chat_id or (
                inquiry.taken_by and inquiry.taken_by != owner_id)):
            await callback.answer("Діалог недоступний. Перевірте прив’язку Telegram та відповідального.", show_alert=True)
            return
        note = None
        if action == "take" and inquiry.status != "new":
            already = "Ви вже взяли цей запит у роботу." if inquiry.taken_by == owner_id else "Інший менеджер уже опрацьовує цей запит."
            await callback.answer(f"{already} Поточний статус: {label(inquiry.status)}.", show_alert=True)
            return
        if action in {"reply", "ttn"}:
            wanted = OwnerPipelineSG.reply_text if action == "reply" else OwnerPipelineSG.ttn
            if await state.get_state() == wanted.state and (await state.get_data()).get("inquiry_id") == inquiry_id:
                await callback.answer("Цей режим уже відкрито. Введіть дані або натисніть /cancel.")
                return
        if action == "reply" and inquiry.client_tg_id:
            from bot.ai import runtime as ai_runtime
            await ai_runtime.pause_from_owner(session, inquiry, True, "owner_takeover")
            await session.commit()
        if action in NEW_ACTIONS:
            if action in {"webreply", "wadraft"}:
                thread = await web_channels.for_inquiry(session, inquiry)
                if not thread:
                    await callback.answer("Вебчат недоступний. Оновіть картку.", show_alert=True)
                    return
                if action == "wadraft":
                    await _whatsapp_draft(callback, session, inquiry, thread, owner_id)
                else:
                    await _open_web_reply(callback, state, inquiry, owner_id)
                return
            if action == "contact":
                phone = str(inquiry.phone or "")
                if re.fullmatch(r"[+()0-9 -]{9,24}", phone) and 10 <= len(re.sub(r"\D", "", phone)) <= 15:
                    await callback.answer(f"Телефон клієнта: {phone}. Номер також можна скопіювати з картки.", show_alert=True)
                elif inquiry.client_chat_id:
                    await callback.answer("Повного номера немає. Скористайтеся кнопкою «Відкрити діалог».", show_alert=True)
                else:
                    await callback.answer("Немає повного номера або прив’язаного Telegram клієнта.", show_alert=True)
                return
            if action == "dialogue":
                await _open_dialogue(callback, state, session, inquiry, owner_id)
                return
            note = await _workflow_action(action, arg, callback, state, session, inquiry, owner_id)
            if note is None:
                return
        elif action == "take":
            await service.transition(session, inquiry, "taken", actor="owner", owner_id=owner_id)
            if inquiry.client_tg_id:
                from bot.ai import runtime as ai_runtime
                await ai_runtime.pause_from_owner(session, inquiry, True, "owner_takeover")
            # Persist the winning claim before any customer notification. A stale callback cannot
            # send again, overwrite the manager, or re-pause the assistant.
            await session.commit()
            # Business chat: no automatic "taken" message on behalf of the owner (he answers himself).
            sent = False if delivery.is_business(inquiry) else await send_to_client(
                callback.bot, session, inquiry, texts.taken_text(inquiry.id), owner_id, kind="auto_taken")
            if not sent:  # site lead without Telegram: taking still stops the escalation
                await service.record_owner_reply(session, inquiry, "taken (no client chat)", owner_id, kind="taken")
            if sent:
                note = "Взято в роботу · клієнту надіслано повідомлення"
            elif await web_channels.for_inquiry(session, inquiry):
                note = "Взято в роботу · можна відповісти у вебчаті"
            elif inquiry.phone:
                note = "Взято в роботу · зателефонуйте клієнту"
            else:
                note = "Взято в роботу · канал клієнта недоступний"
        elif action == "reply":
            await state.set_state(OwnerPipelineSG.reply_text)
            await state.update_data(inquiry_id=inquiry.id)
            await callback.message.answer(f"✍️ Напишіть відповідь клієнту по запиту №{inquiry.id} (текст/фото). /cancel — скасувати.")
            await callback.answer("Режим відповіді відкрито. Клієнту ще нічого не надіслано.")
            return
        elif action == "tpl":
            if inquiry.status in TERMINAL:
                await callback.answer("Запит закрито. Шаблон не надіслано.", show_alert=True)
                return
            prior = await session.scalar(select(InquiryEvent.id).where(
                InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind == f"manager_template:{arg}",
                InquiryEvent.owner_chat_id == owner_id,
            ).limit(1))
            if prior is not None:
                await callback.answer("Ви вже надсилали цей шаблон. Повторно не надіслано.", show_alert=True)
                return
            text = texts.template_text(arg, business=delivery.is_business(inquiry))
            if text is None:
                await callback.answer("Невідомий шаблон", show_alert=True)
                return
            markup = notify.client_confirm_keyboard(inquiry.id) if arg == "cnf" else None
            if not await send_to_client(callback.bot, session, inquiry, text, owner_id, kind=f"template:{arg}", reply_markup=markup, keep_lock=True):
                await callback.answer("Не вдалося надіслати шаблон. Зв’яжіться з клієнтом вручну.", show_alert=True)
                return
            target = TEMPLATE_STATUS.get(arg)
            if target and _forward(inquiry.status, target):
                await service.transition(session, inquiry, target, actor="owner", owner_id=owner_id)
            note = f"Надіслано шаблон: {texts.TEMPLATES[arg][0]}"
        elif action == "st":
            if arg not in next_actions(inquiry.status):
                await callback.answer("Дію вже виконано або картка застаріла. Оновіть картку.", show_alert=True)
                return
            order = await session.get(WebOrder, inquiry.web_order_id) if arg == "rejected" and inquiry.web_order_id else None
            will_cancel = order is not None and order.status not in {"completed", "canceled"}
            await service.transition(session, inquiry, arg, actor="owner", owner_id=owner_id)
            note = MANUAL_STATUS_RESULTS.get(arg, f"Статус → {STATUSES.get(arg, arg)}")
            if arg == "rejected":
                note = "Запит відхилено. Замовлення на сайті скасовано." if will_cancel else "Запит відхилено. Клієнту повідомлення не надсилали."
        elif action == "pm" and arg in PAYMENT_METHODS:
            if inquiry.status not in PAYMENT_FROM:
                await callback.answer(f"Оплату вже позначено або дія недоступна. Статус: {label(inquiry.status)}.", show_alert=True)
                return
            inquiry.payment_method = arg
            await service.transition(session, inquiry, "paid", actor="owner", owner_id=owner_id, note=PAYMENT_METHODS[arg])
            note = f"Позначено: {PAYMENT_METHODS[arg]}. Бот оплату не проводив."
            if arg == "prepay":
                # Commit the status first; subsequent clicks are stale even if notification fails.
                await session.commit()
                sent = await send_to_client(callback.bot, session, inquiry, texts.template_text("thx"), owner_id, kind="paid_ack")
                note += " Клієнту надіслано повідомлення." if sent else " Клієнту не надіслано; зв’яжіться вручну."
        elif action == "ttn":
            if inquiry.status not in TTN_FROM:
                await callback.answer(f"Введення ТТН недоступне. Статус: {label(inquiry.status)}.", show_alert=True)
                return
            await state.set_state(OwnerPipelineSG.ttn)
            await state.update_data(inquiry_id=inquiry.id)
            await callback.message.answer(f"🚚 Надішліть номер ТТН Нової пошти (14 цифр) для запиту №{inquiry.id}. /cancel — скасувати.")
            await callback.answer("Чекаю номер ТТН. Відправлення ще не позначено.")
            return
        elif action == "stock":
            if inquiry.status in TERMINAL:
                await callback.answer("Запит закрито. Оновіть картку.", show_alert=True)
                return
            checked = await session.scalar(select(InquiryEvent.id).where(
                InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind == "stock_check_button",
                InquiryEvent.owner_chat_id == owner_id,
            ).limit(1))
            if checked is not None:
                await callback.answer("Ви вже перевірили наявність для цього запиту.", show_alert=True)
                return
            await callback.answer("Перевіряю фіди постачальників…")
            order = await session.get(WebOrder, inquiry.web_order_id) if inquiry.web_order_id else None
            try:
                rows = await check_items(order.items if order else [])
            except Exception as exc:
                logger.warning("stock_button_failed inquiry=%s (%s)", inquiry.id, type(exc).__name__)
                await callback.message.answer(f"⚠️ Запит №{inquiry.id}: наявність не вдалося перевірити. Спробуйте пізніше або уточніть у постачальника.")
                return
            lines = [f"<b>Наявність по запиту №{inquiry.id}</b> (дані постачальника, не резерв)"] + [
                f"• {escape(r['name'])} <code>{escape(r['id'])}</code>: <b>{escape(r['stock'])}</b>"
                + (f" — <a href=\"{escape(r['url'])}\">сайт постачальника</a>" if r["url"] else "")
                for r in rows
            ]
            await service.add_event(session, inquiry.id, "stock_check", "owner", "; ".join(f"{r['id']}={r['stock']}" for r in rows))
            await callback.message.answer("\n".join(lines) if rows else "У замовленні немає товарів постачальників — перевірте вручну.",
                                          disable_web_page_preview=True)
            await service.add_event(session, inquiry.id, "stock_check_button", "owner", owner_chat_id=owner_id)
            await session.commit()
            if rows:
                try:
                    await _refresh_card(callback, session, inquiry,
                                        "✔️ Фіди перевірено. Підтвердьте потрібну кількість і ціну вручну.")
                    await session.commit()
                except Exception as exc:
                    logger.warning("manager_stock_card_update_failed inquiry=%s (%s)", inquiry.id, type(exc).__name__)
                    await callback.message.answer("Наявність перевірено. Щоб побачити нові дії, оновіть картку.")
            return
        elif action == "ai" and inquiry.client_tg_id:
            from bot.ai import runtime as ai_runtime

            if inquiry.status in TERMINAL or arg not in {"off", "on"}:
                await callback.answer("Дія недоступна. Оновіть картку.", show_alert=True)
                return
            paused = arg == "off"
            if await ai_runtime.is_paused(session, inquiry.client_tg_id) == paused:
                await callback.answer("AI уже вимкнено в цьому чаті." if paused else "AI уже увімкнено в цьому чаті.")
                return
            await ai_runtime.pause_from_owner(session, inquiry, paused, "owner_button")
            note = "🤖 AI вимкнено в цьому чаті" if paused else "🤖 AI увімкнено в цьому чаті"
        elif action != "card":
            await callback.answer("Дія недоступна. Оновіть картку.", show_alert=True)
            return
        await session.commit()
        try:
            updated = await _refresh_card(callback, session, inquiry, f"✔️ {escape(note)}" if note else None)
            await session.commit()
        except Exception as exc:
            logger.warning("manager_card_update_failed inquiry=%s (%s)", inquiry.id, type(exc).__name__)
            updated = False
    if not updated:
        msg = f"{note} Картку не оновлено." if note else "Картку не вдалося оновити. Спробуйте ще раз."
        await callback.answer(msg[:200], show_alert=True)
        return
    await callback.answer((note or "Картку оновлено.")[:200])


async def _whatsapp_draft(callback, session, inquiry, thread, owner_id):
    phone = web_channels.whatsapp_recipient(thread)
    if not phone:
        await callback.answer("Клієнт не погодився на WhatsApp або контакт недоступний.", show_alert=True)
        return
    consent_version = web_channels.digest(thread.whatsapp_consented_at.isoformat())
    prior = await session.scalar(select(InquiryEvent.id).where(
        InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind == "web_wa_draft",
        InquiryEvent.owner_chat_id == owner_id, InquiryEvent.text == consent_version).limit(1))
    if prior:
        await callback.answer("Чернетку для цієї згоди вже підготовлено в приватному чаті. У WhatsApp нічого не надіслано.")
        return
    ref = escape(thread.whatsapp_reference or f"#{inquiry.id}")
    draft = (f"💬 <b>WhatsApp · лише приватна чернетка</b>\nНомер, який надав клієнт: <code>{escape(phone)}</code>\n\n"
             f"Вітаю! Пишу щодо вашого звернення до ALT-CAM, код {ref}. Чи зручно продовжити тут?\n\n"
             "У WhatsApp нічого не надіслано. Якщо доречно, надішліть вручну з робочого акаунта.")
    try:
        await callback.bot.send_message(owner_id, draft, protect_content=True)
    except TelegramAPIError:
        await callback.answer("Відкрийте приватний чат із ботом, щоб отримати чернетку.", show_alert=True)
        return
    await service.add_event(session, inquiry.id, "web_wa_draft", "owner", consent_version, owner_chat_id=owner_id)
    await session.commit()
    await callback.answer("Чернетка в приватному чаті. Повідомлення клієнту не надсилали.")


async def _open_web_reply(callback, state, inquiry, owner_id):
    private = FSMContext(storage=state.storage, key=replace(state.key, chat_id=owner_id, user_id=owner_id, thread_id=None))
    if await private.get_state() is not None:
        await callback.answer("Завершіть попередню дію у приватному чаті або натисніть /cancel.", show_alert=True)
        return
    try:
        await callback.bot.send_message(owner_id, f"Напишіть текст для вебчату запиту №{inquiry.id}. /cancel — скасувати.")
    except TelegramAPIError:
        await callback.answer("Відкрийте приватний чат із ботом і натисніть Start.", show_alert=True)
        return
    await private.set_state(OwnerPipelineSG.web_reply_text)
    await private.set_data({"inquiry_id": inquiry.id})
    await callback.answer("Режим відповіді відкрито у приватному чаті.")


async def _open_dialogue(callback, state, session, inquiry, owner_id):
    if not inquiry.client_chat_id or delivery.business_blocked(inquiry):
        await callback.answer("Клієнт не підключений до доступного чату. Скористайтеся телефоном.", show_alert=True)
        return
    private_state = FSMContext(storage=state.storage, key=replace(state.key, chat_id=owner_id, user_id=owner_id, thread_id=None))
    if ((await private_state.get_state()) == OwnerPipelineSG.reply_text.state
            and (await private_state.get_data()).get("inquiry_id") == inquiry.id):
        await callback.answer("Діалог уже відкрито в приватному чаті з ботом.")
        return
    if (await private_state.get_state()) == OwnerPipelineSG.invoice_pdf.state:
        await callback.answer("Спершу завершіть прикріплення PDF або натисніть /cancel у приватному чаті.", show_alert=True)
        return
    history = (await session.execute(select(InquiryEvent.actor, InquiryEvent.text).where(
        InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind.in_({"client_message", "owner_reply"}),
        InquiryEvent.text.is_not(None)).order_by(InquiryEvent.id.desc()).limit(4))).all()
    snippets = []
    for actor, text in reversed(history):
        snippets.append(f"{'Клієнт' if actor == 'client' else 'Менеджер'}: {escape(text[:220])}")
    body = f"<b>Діалог із клієнтом · запит №{inquiry.id}</b>\n" + "\n".join(snippets)
    body += "\n\nНапишіть повідомлення тут, бот передасть клієнту. /cancel — вийти."
    try:
        private_message = await callback.bot.send_message(owner_id, body)
    except TelegramBadRequest:
        await callback.answer("Спершу відкрийте приватний чат із ботом і натисніть Start.", show_alert=True)
        return
    await service.add_event(session, inquiry.id, "mgr_dialogue", "owner", owner_chat_id=owner_id,
                            owner_message_id=private_message.message_id)
    await session.commit()
    await private_state.set_state(OwnerPipelineSG.reply_text)
    await private_state.update_data(inquiry_id=inquiry.id, expected_recipient=mw.recipient(inquiry))
    await callback.answer("Діалог відкрито в приватному чаті з ботом. Клієнту ще нічого не надіслано.")


async def _workflow_action(action, arg, callback, state, session, inquiry, owner_id):
    order = await session.get(WebOrder, inquiry.web_order_id, with_for_update=True) if inquiry.web_order_id else None
    flow = await mw.Workflow().load(session, inquiry.id)
    current = mw.order_snapshot(order)
    if action.startswith("sup"):
        original = mw.supplier_items(order, arg)
        previous = flow.suppliers.get(arg)
        if (not mw.format_supplier_items(original) or inquiry.status not in mw.SUPPLIER_ACTION_STATUSES
                or getattr(order, "status", None) in {"canceled", "completed"}):
            await callback.answer("Для цього постачальника немає доступних артикулів і кількості.", show_alert=True)
            return None
        items = sr.current_items(original, flow.supplier_draft_items.get(arg))
        if action == "supedit":
            if (previous != "draft" or callback.message.chat.type != "private"
                    or callback.message.chat.id != owner_id):
                await callback.answer("Правки доступні лише в приватній чернетці до надсилання запиту.", show_alert=True)
                return None
            if await state.get_state() is not None:
                await callback.answer("Завершіть попередню дію або натисніть /cancel.", show_alert=True)
                return None
            example = next(iter(items))
            await callback.message.answer(
                f"Вкажіть потрібну кількість у форматі <code>{escape(example)}={items[example]}</code>."
                " Один артикул на рядок. Зазначайте лише позиції з цієї чернетки."
                " Кількості в замовленні клієнта не зміняться. /cancel — скасувати.")
            await state.set_state(OwnerPipelineSG.supplier_edit)
            await state.set_data({"inquiry_id": inquiry.id, "vendor": arg, "base": sr.fingerprint(original),
                                  "edit_base": sr.fingerprint(items), "preview_id": callback.message.message_id})
            await callback.answer("Введіть нову кількість у приватному чаті.")
            return None
        if action in {"supdraft", "supview"}:
            if (action == "supdraft" and previous) or (action == "supview" and previous != "draft"):
                await callback.answer("Чернетку вже підготовлено або запит позначено надісланим.", show_alert=True)
                return None
            recent = await session.scalar(select(InquiryEvent.id).where(
                InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind == "mgr_supplier_preview",
                InquiryEvent.owner_chat_id == owner_id, InquiryEvent.text == arg,
                InquiryEvent.created_at >= service.utcnow() - timedelta(seconds=20)).limit(1))
            if recent is not None:
                await callback.answer("Чернетка вже в приватному чаті з ботом.")
                return None
            body, keys = sr.preview(inquiry.id, arg, items)
            try:
                await callback.bot.send_message(owner_id, body, reply_markup=keys, disable_web_page_preview=True)
            except TelegramAPIError:
                await callback.answer("Відкрийте приватний чат із ботом і натисніть Start.", show_alert=True)
                return None
            await service.add_event(session, inquiry.id, "mgr_supplier_preview", "owner", arg, owner_chat_id=owner_id)
            if action == "supview":
                await session.commit()
                await callback.answer("Чернетка в приватному чаті. Лист не надіслано.")
                return None
            target = "draft"
        elif action == "supwait" and previous == "draft":
            target = "waiting"
        elif action == "supgot" and previous == "waiting":
            target = "received"
        else:
            await callback.answer("Дію вже виконано або вона недоступна.", show_alert=True)
            return None
        await service.add_event(session, inquiry.id, "mgr_supplier", "owner", f"{arg}:{target}", owner_chat_id=owner_id)
        if target == "draft":
            return f"{mw.SUPPLIERS[arg]}: чернетку надіслано вам у приватний чат. Постачальнику не надсилали."
        return f"{mw.SUPPLIERS[arg]}: {mw.SUPPLIER_STATUS[target]}. Бот нічого не надсилав і не оплачував."

    if inquiry.status not in mw.INVOICE_ACTION_STATUSES or not current or flow.attempt:
        await callback.answer("Дія недоступна: перевірте кількість, повну ціну та статус рахунку.", show_alert=True)
        return None
    digest, amount = current
    if action == "ordconfirm":
        if inquiry.status == "taken" and not flow.stock_reviewed:
            await callback.answer("Спершу перевірте наявність у фіді або позначте ручну перевірку.", show_alert=True)
            return None
        if flow.approved == digest:
            await callback.answer("Кількість і ціну вже підтверджено.")
            return None
        await service.add_event(session, inquiry.id, "mgr_order_confirmed", "owner", digest, owner_chat_id=owner_id)
        if inquiry.status == "taken":
            await service.transition(session, inquiry, "stock_checked", actor="owner", owner_id=owner_id,
                                     note="Менеджер підтвердив наявність потрібної кількості та ціну")
        return f"Підтверджено кількість і вартість: {amount} грн. Клієнту нічого не надіслано."
    if flow.approved != digest:
        await callback.answer("Заявку змінено. Спершу підтвердьте наявність та ціну ще раз.", show_alert=True)
        return None
    if action == "invprep":
        private_state = FSMContext(storage=state.storage, key=replace(state.key, chat_id=owner_id, user_id=owner_id, thread_id=None))
        if ((await private_state.get_state()) == OwnerPipelineSG.invoice_pdf.state
                and (await private_state.get_data()).get("inquiry_id") == inquiry.id):
            await callback.answer("У приватному чаті вже очікую цей PDF.")
            return None
        if flow.invoice.get("snapshot") == digest and flow.invoice.get("recipient") == mw.recipient(inquiry):
            await callback.answer("PDF уже прикріплено. Скористайтеся кнопкою надсилання.")
            return None
        try:
            await callback.bot.send_message(owner_id, f"🧾 Чернетка для запиту №{inquiry.id}, замовлення {escape(order.order_number)}. "
                f"Підтверджена сума: {amount} грн. Прикріпіть як документ офіційний PDF із реквізитами продавця, "
                "цим номером замовлення, позиціями та погодженими послугами. Перевірте деталі перед прикріпленням. "
                "/cancel — скасувати. Клієнту нічого не надіслано.")
        except TelegramBadRequest:
            await callback.answer("Спочатку відкрийте приватний чат із ботом і натисніть Start.", show_alert=True)
            return None
        await private_state.set_state(OwnerPipelineSG.invoice_pdf)
        await private_state.update_data(inquiry_id=inquiry.id, snapshot=digest, card_chat=callback.message.chat.id,
                                        card_message=callback.message.message_id)
        return "Чернетка готова. PDF очікую в приватному чаті менеджера."
    if (action != "invsend" or flow.invoice.get("key") != arg or flow.invoice.get("snapshot") != digest
            or flow.invoice.get("recipient") != mw.recipient(inquiry)):
        await callback.answer("Цей PDF не прикріплено або картка застаріла.", show_alert=True)
        return None
    if (not inquiry.client_chat_id or delivery.business_blocked(inquiry)
            or (delivery.is_business(inquiry) and not inquiry.business_connection_id)):
        await callback.answer("Немає доступного чату клієнта. Рахунок не надіслано.", show_alert=True)
        return None
    if inquiry.client_tg_id:
        from bot.ai import runtime as ai_runtime
        await ai_runtime.pause_from_owner(session, inquiry, True, "owner_invoice")
    chat_id = inquiry.client_chat_id
    business = {"business_connection_id": inquiry.business_connection_id} if inquiry.business_connection_id else {}
    await service.add_event(session, inquiry.id, "mgr_invoice_attempt", "owner", arg, owner_chat_id=owner_id)
    # Commit reservation before dispatch. An ambiguous Telegram timeout must never trigger a duplicate.
    await session.commit()
    try:
        await callback.bot.send_document(chat_id, flow.invoice["file"], caption=f"Рахунок для замовлення {escape(order.order_number)}.", **business)
    except Exception as exc:
        logger.warning("manager_invoice_dispatch_unconfirmed inquiry=%s (%s)", inquiry.id, type(exc).__name__)
        return "Telegram не підтвердив надсилання. Перевірте чат клієнта; повтор заблоковано."
    await service.add_event(session, inquiry.id, "mgr_invoice_sent", "owner", arg, owner_chat_id=owner_id)
    # Reload under lock: a concurrent rejection must not be reversed by the successful send event.
    await session.refresh(inquiry, with_for_update=True)
    if _forward(inquiry.status, "offer_sent"):
        await service.transition(session, inquiry, "offer_sent", actor="owner", owner_id=owner_id, note="PDF рахунок надіслано")
    return "Рахунок надіслано клієнту. Оплату не позначено."


@router.message(Command("cancel"), StateFilter(OwnerPipelineSG.reply_text, OwnerPipelineSG.ttn, OwnerPipelineSG.invoice_pdf, OwnerPipelineSG.web_reply_text, OwnerPipelineSG.supplier_edit))
async def owner_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Скасовано.")


@router.message(StateFilter(OwnerPipelineSG.supplier_edit), F.chat.type == "private")
async def supplier_edit(message: Message, state: FSMContext) -> None:
    if not message.from_user or not is_admin(message.from_user.id) or message.chat.id != message.from_user.id:
        return
    owner_id = message.from_user.id
    data = await state.get_data()
    inquiry_id, vendor = data.get("inquiry_id"), data.get("vendor")
    if not isinstance(inquiry_id, int) or vendor not in mw.SUPPLIERS:
        await state.clear()
        return
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=True)
        if not inquiry or inquiry.taken_by != owner_id or inquiry.status not in mw.SUPPLIER_ACTION_STATUSES:
            await state.clear()
            await message.answer("Запит недоступний або змінився відповідальний. Зміни не збережено.")
            return
        order = await session.get(WebOrder, inquiry.web_order_id, with_for_update=True) if inquiry.web_order_id else None
        flow = await mw.Workflow().load(session, inquiry_id)
        original = mw.supplier_items(order, vendor)
        items = sr.current_items(original, flow.supplier_draft_items.get(vendor))
        base = sr.fingerprint(original)
        if (not original or getattr(order, "status", None) in {"canceled", "completed"}
                or flow.suppliers.get(vendor) != "draft" or base != data.get("base")
                or sr.fingerprint(items) != data.get("edit_base")):
            await state.clear()
            await message.answer("Чернетка або замовлення змінилися. Відкрийте актуальну картку.")
            return
        revised = sr.parse_edits(message.text or "", items)
        if revised is None or not mw.format_supplier_items(revised):
            await message.answer("Не збережено. Вкажіть наявні артикули як КОД=КІЛЬКІСТЬ або натисніть /cancel.")
            return
        if revised == items:
            await state.clear()
            await message.answer("Кількість не змінилася. Нічого не надіслано.")
            return
        await service.add_event(session, inquiry_id, "mgr_supplier_draft_items", "owner",
                                json.dumps({"vendor": vendor, "base": base, "items": revised}), owner_chat_id=owner_id)
        await session.commit()
    await state.clear()
    body, keys = sr.preview(inquiry_id, vendor, revised)
    old_id = data.get("preview_id")
    if isinstance(old_id, int):
        try:
            await message.bot.edit_message_text(body, chat_id=owner_id, message_id=old_id,
                                                reply_markup=keys, disable_web_page_preview=True)
            await message.answer("Чернетку скориговано. Замовлення клієнта не змінено, лист не надіслано.")
            return
        except TelegramAPIError:
            pass
    await message.answer(body, reply_markup=keys, disable_web_page_preview=True)


@router.message(StateFilter(OwnerPipelineSG.web_reply_text), F.chat.type == "private")
async def owner_web_reply(message: Message, state: FSMContext) -> None:
    if not message.from_user or not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if not text or len(text) > 1500 or text.startswith("/"):
        await message.answer("Надішліть текст до 1500 символів або натисніть /cancel.")
        return
    inquiry_id = (await state.get_data()).get("inquiry_id")
    if not isinstance(inquiry_id, int):
        await state.clear()
        return
    async with SessionLocal() as session:
        result, inquiry = await web_channels.owner_reply(session, inquiry_id, message.from_user.id, message.message_id, text)
        await session.commit()
        if result == "saved":
            try:
                await session.refresh(inquiry, with_for_update=True)
                await notify.refresh_order_cards(message.bot, session, inquiry, None,
                                                 header="✔️ Відповідь збережено у вебчаті")
                await session.commit()
            except Exception as exc:
                logger.warning("web_reply_card_refresh_failed (%s)", type(exc).__name__)
    await state.clear()
    if result == "saved":
        await message.answer(f"✅ Відповідь збережено у вебчаті №{inquiry_id}. Прочитання не підтверджено.")
    elif result == "duplicate":
        await message.answer("Цю відповідь уже збережено.")
    else:
        await message.answer("Не надіслано: відповідальний або доступність вебчату змінилися.")


@router.message(StateFilter(OwnerPipelineSG.invoice_pdf), F.chat.type == "private")
async def owner_invoice_document(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    doc = message.document
    if (not doc or doc.mime_type != "application/pdf" or not (doc.file_name or "").lower().endswith(".pdf")
            or not doc.file_size or doc.file_size > MAX_INVOICE_PDF_BYTES):
        await message.answer("Прикріпіть рахунок як документ PDF до 8 МБ або натисніть /cancel.")
        return
    data = await state.get_data()
    inquiry_id = data.get("inquiry_id")
    try:
        buffer = BytesIO()
        await message.bot.download(doc, destination=buffer, timeout=15)
        content = buffer.getvalue()
        if len(content) > MAX_INVOICE_PDF_BYTES or not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
            raise ValueError("Invalid PDF header or size")
    except Exception:
        await message.answer("Не вдалося перевірити цей PDF. Прикріпіть інший; рахунок не надіслано.")
        return
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=True) if inquiry_id else None
        if not inquiry or inquiry.taken_by != message.from_user.id or inquiry.status not in mw.INVOICE_ACTION_STATUSES:
            await state.clear()
            await message.answer("Ви не відповідальний менеджер активної заявки.")
            return
        order = await session.get(WebOrder, inquiry.web_order_id, with_for_update=True) if inquiry.web_order_id else None
        snapshot = mw.order_snapshot(order)
        flow = await mw.Workflow().load(session, inquiry.id)
        if (not snapshot or snapshot[0] != data.get("snapshot") or flow.approved != snapshot[0]
                or flow.attempt or (flow.invoice.get("snapshot") == snapshot[0]
                and flow.invoice.get("recipient") == mw.recipient(inquiry))):
            await state.clear()
            await message.answer("Заявка змінилася або PDF вже прикріплено. Оновіть картку.")
            return
        flow.invoice = {"file": doc.file_id, "key": token_hex(6), "snapshot": snapshot[0], "recipient": mw.recipient(inquiry)}
        await service.add_event(session, inquiry.id, "mgr_invoice_ready", "owner", json.dumps(flow.invoice),
                                owner_chat_id=message.from_user.id)
        await session.commit()
        await state.clear()
        try:
            await message.bot.edit_message_text(
                chat_id=data["card_chat"], message_id=data["card_message"],
                text=notify.owner_card(inquiry, order, "✔️ PDF прикріплено. Клієнту ще нічого не надіслано.", workflow=flow),
                reply_markup=notify.owner_keyboard(inquiry, order, workflow=flow))
        except Exception:
            await message.answer("PDF прикріплено. Якщо картка не змінилася, натисніть «Оновити картку» перед надсиланням.")
        else:
            await message.answer("PDF прикріплено. Після перевірки документа надішліть його з картки.")


@router.message(StateFilter(OwnerPipelineSG.reply_text))
async def owner_reply_text(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    state_data = await state.get_data()
    inquiry_id = state_data.get("inquiry_id")
    if message.reply_to_message:
        async with SessionLocal() as session:
            quoted = await service.inquiry_by_owner_message(
                session, message.chat.id, message.reply_to_message.message_id)
        if quoted is None or quoted.id != inquiry_id:
            await state.clear()
            await message.answer("Не надіслано: цитата не відповідає обраному запиту. Натисніть «Відповісти» на потрібній картці.")
            return
    await state.clear()
    await relay_owner_message(message, inquiry_id, expected_recipient=state_data.get("expected_recipient"))


async def relay_owner_message(message: Message, inquiry_id: int | None, *, expected_recipient=None) -> None:
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=True) if inquiry_id else None
        if inquiry is None or not inquiry.client_chat_id:
            await message.answer("Не вдалося: клієнт не підключений до бота.")
            return
        if (inquiry.status in TERMINAL or (inquiry.taken_by and inquiry.taken_by != message.from_user.id)
                or (expected_recipient is not None and (inquiry.taken_by != message.from_user.id
                    or expected_recipient != mw.recipient(inquiry)))):
            await message.answer("Не надіслано: заявка, відповідальний або контакт клієнта змінилися.")
            return
        if inquiry.client_tg_id:
            from bot.ai import runtime as ai_runtime
            await ai_runtime.pause_from_owner(session, inquiry, True, "owner_relay")
        try:
            if delivery.is_business(inquiry):
                if not message.text:
                    await message.answer("Медіа у бізнес-чат надішліть напряму з вашого акаунта; тут — лише текст.")
                    return
                if not await delivery.send_client_text(message.bot, inquiry, message.html_text):
                    raise RuntimeError("business_send_failed")
            else:
                await message.bot.copy_message(inquiry.client_chat_id, message.chat.id, message.message_id)
        except Exception as exc:
            await message.answer(f"Не вдалося надіслати ({type(exc).__name__}).")
            return
        await service.record_owner_reply(session, inquiry, message.text or message.caption or "[медіа]", message.from_user.id)
        if inquiry.status == "new":
            await service.transition(session, inquiry, "taken", actor="owner", owner_id=message.from_user.id)
        await session.commit()
    await message.answer(f"✅ Надіслано клієнту (запит №{inquiry_id}).")


@router.message(StateFilter(OwnerPipelineSG.ttn))
async def owner_ttn(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    ttn = np.normalize_ttn(message.text or "")
    if ttn is None:
        await message.answer("ТТН має містити 14 цифр. Спробуйте ще раз або /cancel.")
        return
    inquiry_id = (await state.get_data()).get("inquiry_id")
    await state.clear()
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=True) if inquiry_id else None
        if inquiry is None:
            await message.answer("Запит не знайдено.")
            return
        if inquiry.status not in TTN_FROM:
            await message.answer("ТТН не збережено: дію вже виконано або статус змінився. Оновіть картку.")
            return
        inquiry.ttn = ttn
        if can_transition(inquiry.status, "shipped"):
            await service.transition(session, inquiry, "shipped", actor="owner", owner_id=message.from_user.id)
        sent = await send_to_client(message.bot, session, inquiry, texts.shipped_text(ttn), message.from_user.id, kind="ttn", keep_lock=True)
        await session.commit()
        await notify.send_owner_card(message.bot, session, inquiry, header="🚚 ТТН збережено" + (" і надіслано клієнту" if sent else ""),
                                     targets=[message.chat.id])
        await session.commit()


@router.message(F.reply_to_message, StateFilter(None), ~F.text.startswith("/"))
async def owner_reply_by_quote(message: Message) -> None:
    """Owner just replies (swipe-reply) to a card or a copied client message -> relay to the client."""
    if message.from_user is None or not is_admin(message.from_user.id):
        from aiogram.dispatcher.event.bases import SkipHandler
        raise SkipHandler()
    async with SessionLocal() as session:
        inquiry = await service.inquiry_by_owner_message(session, message.chat.id, message.reply_to_message.message_id)
    if inquiry is None:
        from aiogram.dispatcher.event.bases import SkipHandler
        raise SkipHandler()
    await relay_owner_message(message, inquiry.id)


@router.message(Command("sla"))
async def sla(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    now = service.utcnow()
    async with SessionLocal() as session:
        items = await service.open_inquiries(session, limit=30)
    summary = service.sla_summary(items, now)
    lines = [
        "<b>SLA — відкриті запити</b>",
        f"Відкритих: {summary['open']} · чекають відповіді: {summary['waiting']} "
        f"(>15 хв: {summary['waiting_over_15m']}, >1 год: {summary['waiting_over_1h']}) · нових не взято: {summary['new_not_taken']}",
        "",
    ]
    buttons = []
    for inquiry in items[:20]:
        wait = f"⏱{int((now - inquiry.awaiting_since).total_seconds() // 60)}хв " if inquiry.awaiting_since else ""
        who = inquiry.client_name or inquiry.client_username or inquiry.phone or "—"
        lines.append(f"№{inquiry.id} {wait}{escape(label(inquiry.status))} · {escape(who[:40])}")
        buttons.append(InlineKeyboardButton(text=f"№{inquiry.id}", callback_data=f"inq:{inquiry.id}:card"))
    rows = [buttons[i:i + 5] for i in range(0, len(buttons), 5)]
    await message.answer("\n".join(lines) if items else "Відкритих запитів немає 🎉",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@router.message(Command("inq"))
async def inquiry_card(message: Message, command: CommandObject) -> None:
    if not is_admin(message.from_user.id):
        return
    if not (command.args or "").strip().isdigit():
        await message.answer("Використання: /inq 123")
        return
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, int(command.args.strip()))
        if inquiry is None:
            await message.answer("Запит не знайдено.")
            return
        await notify.send_owner_card(message.bot, session, inquiry, targets=[message.chat.id])
        await session.commit()


async def _inquiry_from_command(message: Message, command: CommandObject, session) -> Inquiry | None:
    arg = (command.args or "").strip().lstrip("№#")
    if arg.isdigit():
        return await session.get(Inquiry, int(arg))
    if message.reply_to_message:
        return await service.inquiry_by_owner_message(session, message.chat.id, message.reply_to_message.message_id)
    return None


@router.message(Command("ai_off", "ai_on"))
async def ai_toggle(message: Message, command: CommandObject) -> None:
    """/ai_off 123 (or reply to a card / copied message) — pause the AI consultant for that client chat."""
    if message.from_user is None or not is_admin(message.from_user.id):
        return
    from bot.ai import runtime as ai_runtime

    paused = command.command == "ai_off"
    async with SessionLocal() as session:
        inquiry = await _inquiry_from_command(message, command, session)
        if inquiry is None or not inquiry.client_tg_id:
            await message.answer(f"Використання: /{command.command} 123 або відповіддю на картку запиту.")
            return
        await ai_runtime.pause_from_owner(session, inquiry, paused, f"/{command.command}")
        await session.commit()
    who = inquiry.client_name or inquiry.client_username or inquiry.client_tg_id
    await message.answer(f"🤖 AI {'вимкнено' if paused else 'увімкнено'} для чату клієнта {escape(str(who))} (запит №{inquiry.id}).")

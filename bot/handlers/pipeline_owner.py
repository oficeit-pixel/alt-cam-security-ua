"""Owner side: one-tap buttons on inquiry cards, templated replies, relay, TTN, stock, /sla."""
from __future__ import annotations

import logging
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from sqlalchemy import select

from bot.db.base import SessionLocal
from bot.db.models import Inquiry, InquiryEvent, WebOrder
from bot.handlers.admin import is_admin
from bot.integrations import nova_poshta_tracking as np
from bot.integrations.supplier_stock import check_items
from bot.pipeline import delivery, notify, service, texts
from bot.pipeline.statuses import PAYMENT_METHODS, STATUS_ORDER, STATUSES, TERMINAL, can_transition, label, next_actions
from bot.states.states import OwnerPipelineSG

logger = logging.getLogger("altcam.pipeline.owner")
router = Router(name="pipeline_owner")
# Templated reply -> status it implies (applied only when it is a forward move).
TEMPLATE_STATUS = {"chk": "taken", "yes": "stock_checked", "no": "stock_checked", "cnf": "offer_sent"}
PAYMENT_FROM = {"confirmed", "offer_sent"}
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
    try:
        await callback.message.edit_text(notify.owner_card(inquiry, order, header), reply_markup=notify.owner_keyboard(inquiry, order),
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
        inquiry = await session.get(Inquiry, inquiry_id, with_for_update=action in {"take", "st", "stock", "tpl", "pm", "ai"})
        if inquiry is None:
            await callback.answer("Запит не знайдено", show_alert=True)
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
        if action == "take":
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
            note = "Взято в роботу" + (" · клієнту надіслано повідомлення" if sent else " · зателефонуйте клієнту")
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


@router.message(Command("cancel"), StateFilter(OwnerPipelineSG.reply_text, OwnerPipelineSG.ttn))
async def owner_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Скасовано.")


@router.message(StateFilter(OwnerPipelineSG.reply_text))
async def owner_reply_text(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    inquiry_id = (await state.get_data()).get("inquiry_id")
    if message.reply_to_message:
        async with SessionLocal() as session:
            quoted = await service.inquiry_by_owner_message(
                session, message.chat.id, message.reply_to_message.message_id)
        if quoted is None or quoted.id != inquiry_id:
            await state.clear()
            await message.answer("Не надіслано: цитата не відповідає обраному запиту. Натисніть «Відповісти» на потрібній картці.")
            return
    await state.clear()
    await relay_owner_message(message, inquiry_id)


async def relay_owner_message(message: Message, inquiry_id: int | None) -> None:
    async with SessionLocal() as session:
        inquiry = await session.get(Inquiry, inquiry_id) if inquiry_id else None
        if inquiry is None or not inquiry.client_chat_id:
            await message.answer("Не вдалося: клієнт не підключений до бота.")
            return
        if inquiry.client_tg_id:
            from bot.ai import runtime as ai_runtime
            await ai_runtime.pause_from_owner(session, inquiry, True, "owner_relay")
            await session.commit()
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

"""Telegram rendering for the pipeline: owner cards, keyboards, escalation fan-out."""
from __future__ import annotations

import logging
from html import escape

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import get_settings
from bot.db.models import Inquiry, InquiryEvent, WebOrder
from bot.pipeline import manager_workflow as mw, order_details, service, web_channels
from bot.pipeline.statuses import PAYMENT_METHODS, STATUSES, TERMINAL, label, next_actions
from bot.pipeline.texts import TEMPLATES

logger = logging.getLogger("altcam.pipeline")
SOURCE_LABELS = {"bot": "Telegram-бот", "site_lead": "Заявка з сайту", "site_order": "Кошик на сайті", "web_chat": "Чат на сайті", "business": "Особистий Telegram",
                 "telegram_business": "Особистий Telegram (Business)"}
LEVEL_LABELS = {1: "⏰ Нагадування", 2: "⚠️ Клієнт чекає", 3: "🚨 КЛІЄНТ ЧЕКАЄ ДОВГО"}


def supplier_codes(order: WebOrder | None) -> list[str]:
    codes: list[str] = []
    for item in (order.items if order else None) or []:
        code = str(item.get("id", "")).partition("-")[0].casefold() if isinstance(item, dict) else ""
        if code in {"viatec", "yugtorg"} and code not in codes:
            codes.append(code)
    return codes


def owner_card(inquiry: Inquiry, order: WebOrder | None = None, header: str | None = None, now=None, *, workflow: mw.Workflow | None = None, web_thread=None) -> str:
    now = now or service.utcnow()
    lines = [header] if header else []
    lines.append(f"<b>Запит №{inquiry.id}</b> · {escape(SOURCE_LABELS.get(inquiry.source, inquiry.source))}")
    lines.append(f"Статус: <b>{escape(label(inquiry.status))}</b>")
    who = " ".join(filter(None, [
        escape(inquiry.client_name or ""),
        f"@{escape(inquiry.client_username)}" if inquiry.client_username else "",
        f"<code>{escape(inquiry.phone)}</code>" if inquiry.phone else "",
    ]))
    if who:
        lines.append(f"Клієнт: {who}")
    if web_thread:
        lines.append("💬 Доступна відповідь у вебчаті.")
        if web_channels.company_whatsapp() and web_thread.whatsapp_reference:
            lines.append("Код звернення: <code>" + escape(web_thread.whatsapp_reference) + "</code>")
        if web_channels.whatsapp_recipient(web_thread):
            lines.append("WhatsApp: клієнт погодився на ручний контакт.")
    if inquiry.client_chat_id:
        lines.append("🔗 Telegram підключено.")
    elif not web_thread:
        lines.append("☎️ Відповідь телефоном." if inquiry.phone else "Канал відповіді не підключено.")
    if order is not None:
        amount = f"{float(order.subtotal or 0):.2f} ₴"
        if (order.delivery or {}).get("price_breakdown", {}).get("quote_required"):
            amount = (amount + " + за розрахунком") if order.subtotal else "за розрахунком"
        lines.append(f"Замовлення: <b>{escape(order.order_number)}</b> · {amount}")
        if (order.delivery or {}).get("electrical_installation_requested") is True:
            lines.append("⚡ Потрібне підключення або налаштування обладнання · за погодженням")
        for index, item in enumerate((order.items or [])[:10], 1):
            if isinstance(item, dict):
                lines.append(f"  {index}. {escape(str(item.get('name', ''))[:120])} × {item.get('quantity', 1)} <code>{escape(str(item.get('id', '')))}</code>")
        delivery = order.delivery or {}
        if delivery.get("label"):
            lines.append(f"Доставка: {escape(str(delivery.get('label'))[:200])}")
        missing = order_details.needs(getattr(order, "customer", None) or {}, delivery)
        if missing:
            lines.append("⚠️ Уточнити перед відправкою: " + ", ".join(order_details.LABELS[key] for key in missing))
    if inquiry.payment_method:
        lines.append(f"Оплата: {escape(PAYMENT_METHODS.get(inquiry.payment_method, inquiry.payment_method))}")
    if inquiry.ttn:
        lines.append(f"ТТН: <code>{escape(inquiry.ttn)}</code>")
    if inquiry.awaiting_since:
        lines.append(f"⏱ Чекає відповіді: {int((now - inquiry.awaiting_since).total_seconds() // 60)} хв")
    if workflow:
        snapshot = mw.order_snapshot(order)
        if snapshot and workflow.approved == snapshot[0]:
            lines.append("✔️ Кількість і ціна підтверджені менеджером.")
        if workflow.sent:
            lines.append("🧾 Рахунок надіслано клієнту.")
        elif workflow.attempt:
            lines.append("⚠️ Результат надсилання рахунку не підтверджено. Перевірте чат; повтор заблоковано.")
        elif workflow.invoice and snapshot and workflow.invoice.get("snapshot") == snapshot[0]:
            lines.append("🧾 Рахунок PDF прикріплено. Очікує підтвердження надсилання.")
        for vendor, state in workflow.suppliers.items():
            if vendor in mw.SUPPLIERS and state in mw.SUPPLIER_STATUS:
                lines.append(f"🏭 {mw.SUPPLIERS[vendor]}: {mw.SUPPLIER_STATUS[state]}.")
    if inquiry.summary:
        lines.extend(["", escape(inquiry.summary[:1500])])
    return "\n".join(lines)[:4000]


def owner_keyboard(inquiry: Inquiry, order: WebOrder | None = None, *, workflow: mw.Workflow | None = None, web_thread=None) -> InlineKeyboardMarkup:
    p = f"inq:{inquiry.id}"
    rows: list[list[InlineKeyboardButton]] = []
    first = []
    if inquiry.status == "new":
        first.append(InlineKeyboardButton(text="👤 Взяти в роботу", callback_data=f"{p}:take"))
    assigned = bool(getattr(inquiry, "taken_by", None)) and inquiry.status not in TERMINAL
    if assigned and getattr(inquiry, "phone", None):
        first.append(InlineKeyboardButton(text="📞 Зв’язатися з клієнтом", callback_data=f"{p}:contact"))
    if assigned and web_thread:
        first.append(InlineKeyboardButton(text="💬 Надіслати повідомлення", callback_data=f"{p}:webreply"))
    if inquiry.client_chat_id and inquiry.status not in TERMINAL:
        first.append(InlineKeyboardButton(text="✍️ Відкрити діалог" if assigned else "✍️ Відповісти", callback_data=f"{p}:dialogue" if assigned else f"{p}:reply"))
    if first:
        rows.append(first)
    if assigned and getattr(get_settings(), "service_dispatch_enabled", False):
        rows.append([InlineKeyboardButton(text="📋 Лист виїзду інженера", callback_data=f"sd:{inquiry.id}:open")])
    if assigned and web_thread and web_channels.whatsapp_recipient(web_thread):
        rows.append([InlineKeyboardButton(text="WhatsApp · приватна чернетка", callback_data=f"{p}:wadraft")])
    if inquiry.client_chat_id and inquiry.status not in {"closed", "rejected"}:
        keys = list(TEMPLATES)
        for start in range(0, len(keys), 2):
            rows.append([InlineKeyboardButton(text=TEMPLATES[key][0], callback_data=f"{p}:tpl:{key}") for key in keys[start:start + 2]])
    tools = []
    if supplier_codes(order) and inquiry.status not in {"closed", "rejected"}:
        tools.append(InlineKeyboardButton(text="🔎 Наявність у постачальника", callback_data=f"{p}:stock"))
    if inquiry.status in {"paid", "supplier_ordered", "supplier_paid"}:
        tools.append(InlineKeyboardButton(text="🚚 Ввести ТТН", callback_data=f"{p}:ttn"))
    if tools:
        rows.append(tools)
    if inquiry.status in {"confirmed", "offer_sent"}:
        rows.append([
            InlineKeyboardButton(text="💳 Оплачено (передоплата)", callback_data=f"{p}:pm:prepay"),
            InlineKeyboardButton(text="📮 НП (накладений)", callback_data=f"{p}:pm:cod"),
        ])
    if assigned and order is not None:
        flow = workflow or mw.Workflow()
        snap = mw.order_snapshot(order)
        if (inquiry.status in mw.INVOICE_ACTION_STATUSES and (flow.stock_reviewed or inquiry.status != "taken")
                and snap and not flow.attempt):
            if flow.approved != snap[0]:
                rows.append([InlineKeyboardButton(text="✔️ Підтвердити кількість і ціну", callback_data=f"{p}:ordconfirm")])
            elif (flow.invoice.get("snapshot") == snap[0] and inquiry.client_chat_id
                  and flow.invoice.get("recipient") == mw.recipient(inquiry)):
                rows.append([InlineKeyboardButton(text="🧾 Надіслати рахунок", callback_data=f"{p}:invsend:{flow.invoice['key']}")])
            else:
                rows.append([InlineKeyboardButton(text="🧾 Підготувати рахунок клієнту", callback_data=f"{p}:invprep")])
        if inquiry.status in mw.SUPPLIER_ACTION_STATUSES:
            for vendor in supplier_codes(order):
                if not mw.supplier_draft(order, vendor):
                    continue
                label_vendor = mw.SUPPLIERS[vendor]
                state = flow.suppliers.get(vendor)
                if not state:
                    rows.append([InlineKeyboardButton(text=f"🏭 Запит рахунку: {label_vendor}", callback_data=f"{p}:supdraft:{vendor}")])
                if state == "draft":
                    rows.append([InlineKeyboardButton(text=f"🏭 Чернетка: {label_vendor}", callback_data=f"{p}:supview:{vendor}")])
                    rows.append([InlineKeyboardButton(text=f"✓ Запит надіслано вручну: {label_vendor}", callback_data=f"{p}:supwait:{vendor}")])
                elif state == "waiting":
                    rows.append([InlineKeyboardButton(text=f"✓ Рахунок отримано: {label_vendor}", callback_data=f"{p}:supgot:{vendor}")])
    status_buttons = [
        InlineKeyboardButton(text="Умови надіслано вручну" if s == "offer_sent" else STATUSES[s], callback_data=f"{p}:st:{s}")
        for s in next_actions(inquiry.status) if s != "paid" and not (s == "taken" and inquiry.status == "new")
    ]
    for start in range(0, len(status_buttons), 2):
        rows.append(status_buttons[start:start + 2])
    last = [InlineKeyboardButton(text="🔄 Оновити картку", callback_data=f"{p}:card")]
    if get_settings().ai_active and inquiry.client_tg_id and inquiry.status not in {"closed", "rejected"}:
        rows.append([
            InlineKeyboardButton(text="🤖 Вимкнути AI", callback_data=f"{p}:ai:off"),
            InlineKeyboardButton(text="▶️ Увімкнути AI", callback_data=f"{p}:ai:on"),
        ])
    rows.append(last)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def client_faq_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплата", callback_data="faq:pay"),
         InlineKeyboardButton(text="🚚 Доставка", callback_data="faq:dlv"),
         InlineKeyboardButton(text="🛡 Гарантія", callback_data="faq:war")],
        [InlineKeyboardButton(text="🙋 Покликати менеджера", callback_data="faq:human")],
    ])


def client_confirm_keyboard(inquiry_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Підтверджую замовлення", callback_data=f"cli:{inquiry_id}:ok")],
        [InlineKeyboardButton(text="❓ Є питання", callback_data=f"cli:{inquiry_id}:q"),
         InlineKeyboardButton(text="❌ Неактуально", callback_data=f"cli:{inquiry_id}:no")],
    ])


def escalation_targets(level: int) -> list[int]:
    settings = get_settings()
    targets: list[int] = []
    for chat_id, min_level in ((getattr(settings, "managers_chat_id", None), 1), (settings.owner_chat_id, 1), (settings.second_contact_target, 2), (settings.site_lead_group_id, 3)):
        if chat_id and level >= min_level and chat_id not in targets:
            targets.append(chat_id)
    return targets


async def send_owner_card(bot, session: AsyncSession, inquiry: Inquiry, *, header: str | None = None, level: int = 1,
                          targets: list[int] | None = None) -> int:
    """Send the card with action buttons; log owner message ids so plain replies map back to the inquiry."""
    if bot is None:
        return 0
    order = await session.get(WebOrder, inquiry.web_order_id) if inquiry.web_order_id else None
    workflow = await mw.Workflow().load(session, inquiry.id) if inquiry.taken_by and order is not None else None
    web_thread = await web_channels.for_inquiry(session, inquiry)
    text = owner_card(inquiry, order, header, workflow=workflow, web_thread=web_thread)
    keyboard = owner_keyboard(inquiry, order, workflow=workflow, web_thread=web_thread)
    sent = 0
    for chat_id in targets if targets is not None else escalation_targets(level):
        try:
            message = await bot.send_message(chat_id, text, reply_markup=keyboard, disable_web_page_preview=True)
        except Exception as exc:  # never break capture because Telegram failed
            logger.warning("owner_notify_failed inquiry=%s chat=%s (%s)", inquiry.id, chat_id, type(exc).__name__)
            continue
        await service.add_event(session, inquiry.id, "owner_notified", "system", header, owner_chat_id=chat_id,
                                owner_message_id=message.message_id)
        sent += 1
    return sent


async def refresh_order_cards(bot, session: AsyncSession, inquiry: Inquiry, order: WebOrder | None, *,
                              header: str | None = None, create_if_missing: bool = False) -> None:
    """Edit one existing manager card per destination. Call with the inquiry locked when creating."""
    workflow = await mw.Workflow().load(session, inquiry.id) if inquiry.taken_by and order is not None else None
    web_thread = await web_channels.for_inquiry(session, inquiry)
    text = owner_card(inquiry, order, header, workflow=workflow, web_thread=web_thread)
    keyboard = owner_keyboard(inquiry, order, workflow=workflow, web_thread=web_thread)
    for chat_id in escalation_targets(1):
        message_id = await session.scalar(select(InquiryEvent.owner_message_id).where(
            InquiryEvent.inquiry_id == inquiry.id, InquiryEvent.kind == "owner_notified",
            InquiryEvent.owner_chat_id == chat_id, InquiryEvent.owner_message_id.is_not(None),
        ).order_by(InquiryEvent.id.desc()).limit(1))
        if message_id is not None:
            try:
                await bot.edit_message_text(text=text, chat_id=chat_id, message_id=message_id,
                                            reply_markup=keyboard, disable_web_page_preview=True)
                continue
            except TelegramBadRequest as exc:
                desc = str(exc).lower()
                if "message is not modified" in desc:
                    continue
                if "message to edit not found" not in desc:
                    logger.warning("manager_card_refresh_failed inquiry_id=%s (%s)", inquiry.id, type(exc).__name__)
                    continue
            except Exception as exc:
                logger.warning("manager_card_refresh_failed inquiry_id=%s (%s)", inquiry.id, type(exc).__name__)
                continue
        if create_if_missing:
            await send_owner_card(bot, session, inquiry, header=header, targets=[chat_id])


async def mirror_manager_text(bot, session, inquiry: Inquiry, text: str, label: str) -> bool:
    """Mirror only approved pipeline conversations to the explicitly configured team chat."""
    target = getattr(get_settings(), "managers_chat_id", None)
    if bot is None or not target:
        return False
    body = f"<b>{escape(label)} · Запит №{inquiry.id}</b>\n{escape(text[:2800])}"
    try:
        message = await bot.send_message(target, body, reply_markup=owner_keyboard(inquiry),
                                         disable_web_page_preview=True)
    except Exception as exc:
        logger.warning("manager_mirror_failed inquiry=%s (%s)", inquiry.id, type(exc).__name__)
        return False
    await service.add_event(session, inquiry.id, "owner_copy", "system", None,
                            owner_chat_id=target, owner_message_id=message.message_id)
    return True

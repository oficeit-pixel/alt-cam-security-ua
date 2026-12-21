"""QA-only, client-confirmed voice drafts. The original always follows the existing intake path."""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    CallbackQuery, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, Message, ReplyParameters,
)
from sqlalchemy import Integer, cast, func, select, update

from bot.config import get_settings
from bot.db.base import SessionLocal
from bot.db.models import Inquiry, InquiryEvent
from bot.pipeline import service, voice_cloudflare

router = Router(name="voice_draft_qa")
log = logging.getLogger(__name__)
KIND = "voice_draft_review"
MARKER = "✏️ Виправлення голосового #"
TTL = timedelta(hours=1)
MAX_TEXT = 1200
MAX_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 45
QA_BOT = "altcam_qa_oficeitbot"
RESERVED = "voice_qa_seconds"
QA_SECONDS_PER_UTC_DAY = 600
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def enabled(message: Message) -> bool:
    settings = get_settings()
    return bool(
        settings.pipeline_enabled and settings.voice_qa_only and settings.voice_qa_chat_id and voice_cloudflare.configured(settings)
        and message.chat.type == "private" and message.chat.id == settings.voice_qa_chat_id
    )


def eligible(message: Message) -> bool:
    audio = message.voice
    return bool(audio and 0 < audio.duration <= MAX_SECONDS and audio.file_size is not None
                and 0 < audio.file_size <= MAX_BYTES)


async def is_qa_bot(bot) -> bool:
    return ((await bot.me()).username or "").lower() == QA_BOT


def save(row: InquiryEvent, state: dict) -> None:
    row.text = json.dumps(state, ensure_ascii=False)


def key(row_id: int, rev: int, action: str) -> str:
    return f"vd:{row_id}:{rev}:{action}"


def keyboard(row_id: int, rev: int, *buttons: tuple[str, str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=title, callback_data=key(row_id, rev, action))]
        for action, title in buttons
    ])


def normalized(text: str) -> str:
    return " ".join(text.split())


async def offer(message: Message, inquiry: Inquiry, original: tuple[int, int]) -> bool:
    if not enabled(message) or not eligible(message):
        return False
    if not await is_qa_bot(message.bot):
        return False
    async with SessionLocal() as session:
        now = service.utcnow()
        # Unconfirmed text is never part of the sales history. Remove expired review payloads on intake.
        await session.execute(update(InquiryEvent).where(
            InquiryEvent.kind == KIND, InquiryEvent.created_at <= now - TTL, InquiryEvent.text.is_not(None),
        ).values(text=None))
        row = await service.add_event(session, inquiry.id, KIND, "system")
        state = {"bot": message.bot.id, "chat": message.chat.id, "user": message.from_user.id,
                 "source": message.message_id, "manager": list(original), "rev": 0, "phase": "consent"}
        consent_text = (
            "Тестовий стенд підставить приклад. Запис нікуди не передається. "
            if get_settings().voice_qa_simulated else
            "Якщо погодитеся, цей запис буде передано Cloudflare Workers AI для розпізнавання. "
        )
        prompt = await message.answer(
            "Голосове передано менеджеру. Хочете отримати чернетку розшифрування? "
            + consent_text + "Без згоди менеджер отримає лише оригінал.",
            reply_parameters=ReplyParameters(message_id=message.message_id),
            reply_markup=keyboard(row.id, 0, ("start", "Погоджуюсь, розшифрувати"), ("skip", "Залишити тільки запис")),
            parse_mode=None,
        )
        state["prompt"] = prompt.message_id
        save(row, state)
        await session.commit()
    return True


async def load_review(session, row_id: int, message: Message, user_id: int):
    row = await session.scalar(select(InquiryEvent).where(
        InquiryEvent.id == row_id, InquiryEvent.kind == KIND,
        InquiryEvent.created_at > service.utcnow() - TTL,
    ).with_for_update())
    if row is None or row.text is None:
        return None, None
    state = json.loads(row.text)
    if (state["bot"], state["chat"], state["user"]) != (message.bot.id, message.chat.id, user_id):
        return None, None
    return row, state


async def show_draft(message: Message, row: InquiryEvent, state: dict, text: str) -> None:
    state["phase"] = "draft"
    state["text"] = text
    state["rev"] += 1
    prompt = await message.answer(
        f"Чернетка голосового\n\n{text}\n\n"
        "Звірте артикул, кількість, одиниці та ціну. Лише підтверджений текст отримає менеджер. "
        "Це не оформлює та не змінює замовлення.",
        reply_parameters=ReplyParameters(message_id=state["source"], allow_sending_without_reply=True),
        reply_markup=keyboard(row.id, state["rev"], ("confirm", "Підтвердити текст"),
                              ("edit", "Виправити"), ("skip", "Лише оригінал")),
        parse_mode=None, link_preview_options=NO_PREVIEW,
    )
    state["prompt"] = prompt.message_id
    save(row, state)


async def _stop(message: Message, text: str) -> None:
    await message.answer(text, parse_mode=None)


async def reserve_qa_seconds(session, inquiry_id: int, duration: int) -> bool:
    # Shared, fail-closed daily cap, including unsuccessful attempts. Quota never delays order intake.
    utc_day = service.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    await session.execute(select(func.pg_advisory_xact_lock(48392710)))
    used = await session.scalar(select(func.coalesce(func.sum(cast(InquiryEvent.text, Integer)), 0)).where(
        InquiryEvent.kind == RESERVED, InquiryEvent.created_at >= utc_day,
    ))
    if duration < 1 or duration > MAX_SECONDS or used + duration > QA_SECONDS_PER_UTC_DAY:
        return False
    await service.add_event(session, inquiry_id, RESERVED, "system", str(duration))
    return True


@router.callback_query(F.data.startswith("vd:"))
async def callback_review(callback: CallbackQuery) -> None:
    message = callback.message
    if not isinstance(message, Message) or not enabled(message) or not await is_qa_bot(callback.bot):
        await callback.answer("Розшифрування недоступне.")
        return
    parts = (callback.data or "").split(":")
    if len(parts) != 4 or not all(p.isascii() and p.isdecimal() and len(p) <= 18 for p in parts[1:3]):
        await callback.answer("Недійсна кнопка.")
        return
    _, id_str, rev_str, action = parts
    row_id, rev = int(id_str), int(rev_str)
    source, delivery = None, None
    async with SessionLocal() as session:
        row, state = await load_review(session, row_id, message, callback.from_user.id)
        if (row is None or state["rev"] != rev or state["prompt"] != message.message_id
                or state["phase"] not in {"consent", "draft"}):
            await callback.answer("Ця дія вже виконана або чернетка застаріла.")
            return
        phase = state["phase"]
        if action == "skip":
            row.text = None
            await session.commit()
            await callback.answer("Без розшифрування. Оригінал уже в менеджера.")
            return
        if action == "start" and phase == "consent":
            source = message.reply_to_message
            if not (source and source.message_id == state["source"] and eligible(source)
                    and source.from_user and source.from_user.id == callback.from_user.id):
                row.text = None
                await session.commit()
                await callback.answer("Запис недоступний. Оригінал уже в менеджера.", show_alert=True)
                return
            if not await reserve_qa_seconds(session, row.inquiry_id, source.voice.duration):
                row.text = None
                await session.commit()
                await callback.answer("Ліміт тестового розшифрування вичерпано. Оригінал уже в менеджера.",
                                      show_alert=True)
                return
            state["phase"] = "processing"
            save(row, state)
        elif action == "edit" and phase == "draft":
            prompt = await message.answer(
                f"{MARKER}{row_id}: надішліть повний виправлений текст відповіддю на це повідомлення.",
                reply_markup=ForceReply(selective=True, input_field_placeholder="Повний виправлений текст"),
                parse_mode=None,
            )
            state["phase"], state["edit"] = "editing", prompt.message_id
            save(row, state)
        elif action == "confirm" and phase == "draft":
            delivery = (*state["manager"], state["text"], row.inquiry_id)
            # Claim before Telegram send. An ambiguous delivery must never be retried from this button.
            row.text = None
            await service.add_event(session, row.inquiry_id, "voice_confirm_attempt", "client", str(row_id))
        else:
            await callback.answer("Ця дія недоступна.")
            return
        await session.commit()
    try:
        await callback.answer("Розпізнаю…" if source else ("Передаю…" if delivery else None))
    except TelegramAPIError:
        pass
    if source:
        try:
            raw = await voice_cloudflare.transcribe(callback.bot, source.voice, get_settings())
            transcript = normalized(raw)
        except Exception as exc:
            log.warning("voice_qa_recognition_failed %s", type(exc).__name__)
            transcript = ""
        async with SessionLocal() as session:
            row, state = await load_review(session, row_id, message, callback.from_user.id)
            if row is None or state["phase"] != "processing":
                return
            if transcript and len(transcript) <= MAX_TEXT:
                await show_draft(message, row, state, transcript)
            else:
                row.text = None
                await _stop(message, "Не вдалося надійно розпізнати голосове. Оригінал уже в менеджера. "
                                     "За бажанням надішліть текст окремим повідомленням.")
            await session.commit()
    elif delivery:
        owner, owner_copy, text, inquiry_id = delivery
        try:
            posted = await message.bot.send_message(
                owner, f"✅ Текст голосового підтверджено клієнтом · запит №{inquiry_id}\n\n{text}",
                parse_mode=None, link_preview_options=NO_PREVIEW,
                reply_parameters=ReplyParameters(message_id=owner_copy),
            )
        except Exception as exc:
            log.warning("voice_qa_delivery_unconfirmed %s", type(exc).__name__)
            await _stop(message, "Не вдалося підтвердити доставку тексту. Оригінал уже в менеджера.")
            return
        async with SessionLocal() as session:
            await service.add_event(session, inquiry_id, "voice_confirmed", "client", text,
                                    owner_chat_id=owner, owner_message_id=posted.message_id)
            await session.commit()
        await _stop(message, "Підтверджений текст передано менеджеру в тому самому запиті.")


@router.message(F.chat.type == "private", F.reply_to_message.text.startswith(MARKER), F.text)
async def receive_edit(message: Message) -> None:
    reply = message.reply_to_message
    user = message.from_user
    if not (enabled(message) and user and reply and reply.from_user and reply.from_user.id == message.bot.id
            and await is_qa_bot(message.bot)):
        return
    row_str = ((reply.text or "")[len(MARKER):]).split(":", 1)[0]
    if not row_str.isascii() or not row_str.isdecimal() or len(row_str) > 18:
        return
    async with SessionLocal() as session:
        row, state = await load_review(session, int(row_str), message, user.id)
        if row is None or state["phase"] != "editing" or state.get("edit") != reply.message_id:
            await _stop(message, "Це виправлення вже прийняте або прострочене.")
            return
        text = normalized(message.text or "")
        if not text or text.startswith("/") or len(text) > MAX_TEXT:
            await _stop(message, f"Відповідайте на запит на виправлення текстом до {MAX_TEXT} символів.")
            return
        await show_draft(message, row, state, text)
        await session.commit()

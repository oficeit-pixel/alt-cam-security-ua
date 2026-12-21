from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy import select

from bot.db.base import SessionLocal
from bot.db.models import User
from bot.db.requests import get_or_create_user
from bot.keyboards.common import accept_terms_keyboard, captcha_keyboard
from bot.states.states import CaptchaState, TermsState

PUBLIC_COMMANDS = {"/start", "/help", "/delete_me", "/id"}
PUBLIC_CALLBACK_PREFIXES = ("captcha:", "terms:", "guide:")
# Order pipeline: sales conversations must never hit a captcha wall (clients drop off).
PIPELINE_CALLBACK_PREFIXES = ("faq:", "cli:", "inq:")


def is_public_command(text: str | None) -> bool:
    # Telegram group commands include @bot_username; Command filters below
    # still validate the recipient. Deep-link arguments must not hit the gate.
    if not text or not text.strip():
        return False
    return text.split(maxsplit=1)[0].split("@", 1)[0] in PUBLIC_COMMANDS


def pipeline_bypass(event: TelegramObject, current_state: str | None, user_id: int) -> bool:
    """True when the event belongs to the order pipeline and may skip captcha/terms."""
    from bot.config import get_settings
    from bot.handlers.admin import is_admin

    settings = get_settings()
    if not (settings.pipeline_enabled and settings.capture_before_terms):
        return False
    if is_admin(user_id):
        return True  # owner actions/replies never blocked
    if current_state and current_state.startswith("OwnerPipelineSG"):
        return True
    if isinstance(event, CallbackQuery):
        if event.data and event.data.startswith("vd:"):
            return bool(isinstance(event.message, Message) and settings.voice_qa_only and settings.voice_qa_chat_id
                        and settings.voice_qa_cf_account and settings.voice_qa_cf_token
                        and event.message.chat.type == "private"
                        and event.message.chat.id == settings.voice_qa_chat_id == user_id)
        return bool(event.data and event.data.startswith(PIPELINE_CALLBACK_PREFIXES))
    gate_states = {CaptchaState.waiting_for_captcha.state, TermsState.waiting_for_accept.state, None}
    if isinstance(event, Message) and event.chat.type == "private" and current_state in gate_states:
        text = event.text or ""
        if text.startswith("/start "):
            return True  # deep links: site buttons, signed order links and existing intents
        return not text.startswith("/")
    return False


class TermsMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if not user:
            return await handler(event, data)

        text = event.text if isinstance(event, Message) else None
        callback_data = event.data if isinstance(event, CallbackQuery) else None
        if isinstance(event, Message) and event.new_chat_members:
            return await handler(event, data)
        if is_public_command(text) or (
            callback_data and callback_data.startswith(PUBLIC_CALLBACK_PREFIXES)
        ):
            return await handler(event, data)

        state = data.get("state")
        current_state = await state.get_state() if state else None
        bypass = pipeline_bypass(event, current_state, user.id)
        if current_state in {
            CaptchaState.waiting_for_captcha.state,
            TermsState.waiting_for_accept.state,
        }:
            return await handler(event, data)

        async with SessionLocal() as session:
            db_user = await get_or_create_user(
                session, telegram_id=user.id, full_name=user.full_name
            )
            await session.commit()
            data["session"] = session
            data["db_user"] = db_user
            accepted = await session.scalar(
                select(User.accepted_terms).where(User.telegram_id == user.id)
            )

        if not accepted and not bypass:
            if state:
                await state.set_state(TermsState.waiting_for_accept)
            target = event.message if isinstance(event, CallbackQuery) else event
            await target.answer(
                "Перед продовженням потрібно погодитися з публічною офертою "
                "та обробкою персональних даних.",
                reply_markup=accept_terms_keyboard(),
            )
            if isinstance(event, CallbackQuery):
                await event.answer()
            return None

        async with SessionLocal() as session:
            db_user = await get_or_create_user(
                session, telegram_id=user.id, full_name=user.full_name
            )
            data["session"] = session
            data["db_user"] = db_user
            result = await handler(event, data)
            await session.commit()
            return result

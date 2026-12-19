"""QA only: genuine Telegram API; synthetic voice, inquiry, and isolated DB."""
from __future__ import annotations

import asyncio, base64, hashlib, logging, os, tempfile, time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

logging.disable(logging.CRITICAL)
QA_BOT = "altcam_qa_oficeitbot"
APPROVED_USERNAME_HASHES = {"619b477d09e62e41f7ad92dc4f80717fcd6485a928bafbd3549f52f45451d785", "72f77ba5473a1e80b862bfbc13f3a336a9070f24b6bd10f8712c41d832a1ed65"}


def note(stage):
    print("VOICE_QA " + stage, flush=True)


SYNTHETIC_OGG = "T2dnUwACAAAAAAAAAABP0k5pAAAAANEblKgBE09wdXNIZWFkAQE4AYA+AAAAAABPZ2dTAAAAAAAAAAAAAE/STmkBAAAA+qNefgE9T3B1c1RhZ3MMAAAATGF2ZjYxLjcuMTAzAQAAAB0AAABlbmNvZGVyPUxhdmM2MS4xOS4xMDEgbGlib3B1c09nZ1MABDg9AAAAAAAAT9JOaQIAAADe6ObaERcWExAQEhAQExESExYQEg8QCIMQJdAc/fyK5AN7h/goHSxXa+VSmxAIo0Dn/y/8jyiI8xyJimtk9n+BUHH4CJ1frvwGRj2j/WusGBaxo5MI5AidX7B3MqpcS5k5XCeTteEInV+wdzKqXpAEOlKbyxSZCJ1fsHcssfYsrKQ/zYtmb1CACJ1fsHcyqlaba85hNK4/TwidAEzyCcWVkBdmMzajus0InJAr405aeByh9PVIVSwUo5QgCJyQK+NOWnr7CSCsn3TcgKgInJd44IdWfSdOtWReIOQ/03YInJAr405aeBF+xEGEuVQpdviACJyXeOCHVn0ZqTIzyWBTYbcgUIY9wAickCvjTlp6JpL4pfL3ij4InJAr405aevsIMM3YDWmPYwgInJAr400dELWnHwREwwIIBms+QUyrm92f7BEd3nhA"


async def run():
    if os.getenv("ALT_CAM_QA_ONLY") != "1":
        note("GUARD_REFUSED")
        return
    token = os.getenv("QA_TELEGRAM_TOKEN", "")
    from aiogram import Bot
    from aiogram.client.default import DefaultBotProperties
    from aiogram.client.session.aiohttp import AiohttpSession
    from aiogram.enums import ParseMode
    from aiogram.methods import CopyMessage, EditMessageText, GetFile, SendMessage, SendVoice
    from aiogram.types import BufferedInputFile, User
    from sqlalchemy import select
    import pgserver

    class Watch(AiohttpSession):
        target = None
        calls = []

        async def make_request(self, bot, method, timeout=None):
            if isinstance(method, (CopyMessage, SendMessage, EditMessageText, SendVoice)):
                assert self.target is not None and method.chat_id == self.target
            assert not isinstance(method, GetFile)
            result = await super().make_request(bot, method, timeout=timeout)
            self.calls.append((method, result))
            return result

    async with Bot(token, session=Watch(), default=DefaultBotProperties(parse_mode=ParseMode.HTML)) as bot:
        assert (await bot.get_me()).username.lower() == QA_BOT
        assert not (await bot.get_webhook_info()).url
        note("BOT_OK_NO_WEBHOOK_WAITING_OWNER")
        manager = None
        latest_voice = None
        offset = None
        expires = time.monotonic() + 180
        while manager is None and time.monotonic() < expires:
            for update in await bot.get_updates(offset=offset, timeout=4, allowed_updates=["message"]):
                offset = update.update_id + 1
                msg = update.message
                user = msg.from_user if msg else None
                if not user or user.is_bot or user.id != msg.chat.id or msg.chat.type != "private" or (
                        user.username or "").lower() not in OWNERS or time.time() - msg.date.timestamp() > 6 * 3600:
                    continue
                if msg.voice or msg.audio:
                    latest_voice = msg
                    manager = user.id
                    break
                if msg.text in {"/start", "/start@" + QA_BOT}:
                    manager = user.id
                    break
        if manager is None:
            note("OWNER_START_OR_VOICE_NOT_FOUND")
            return
        bot.session.target = manager
        note("VERIFIED_OWNER_ONLY")
        with tempfile.TemporaryDirectory(prefix="voice78-qa-") as wd:
            path = Path(wd)
            (path / "postgres").mkdir()
            database = pgserver.get_server(str(path / "postgres"))
            try:
                os.environ.update(DATABASE_URL=database.get_uri(), BOT_TOKEN=token, BOT_USERNAME=QA_BOT,
                                  ADMIN_IDS=str(manager), ADMIN_CHAT_ID=str(manager), OWNER_CHAT_ID=str(manager),
                                  SITE_LEAD_GROUP_ID="", MANAGERS_CHAT_ID="", SECOND_CONTACT_CHAT_ID="",
                                  OWNER_USERNAMES="", SECOND_CONTACT_USERNAMES="", INSTALLER_GROUP_ID="", CLIENT_GROUP_ID="",
                                  BUSINESS_ENABLED="false", PIPELINE_ENABLED="true", AI_CONSULTANT_ENABLED="true",
                                  GEMINI_API_KEY="fixture-not-sent", LLM_API_KEY="fixture-not-sent",
                                  ENABLE_BOT_POLLING="false", PIPELINE_SCHEDULER_ENABLED="false",
                                  TELEGRAM_WEBHOOK_URL="", SITE_PUBLIC_ORIGIN="https://qa.invalid", PORT=os.getenv("PORT","10000"))
                from bot.ai import runtime
                from bot.db.base import SessionLocal, create_db_schema, engine
                from bot.db.models import Inquiry, InquiryEvent, WebOrder
                from bot.handlers.pipeline_client import capture_client_message
                from bot.pipeline import notify, service
                synth = 7101 if manager != 7101 else 7102
                await create_db_schema()
                async with SessionLocal() as s:
                    customer = {"name": "QA Test", "phone": "+380000000019"}
                    delivery = {"method": "branch", "city": "QA", "branch_number": "21"}
                    order = WebOrder(order_number="WEB-VOICE-QA-78", customer=customer, delivery=delivery,
                                     subtotal=11, status="new", items=[{"id":"viatec-1","name":"QA","price":11,"quantity":1}])
                    s.add(order)
                    await s.flush()
                    row = await service.create_inquiry(s, source="site_order", summary="Це закритий тест. Не обробляти.",
                                                        client_chat_id=manager, client_tg_id=synth, web_order_id=order.id)
                    iid, oid = row.id, order.id
                    assert await notify.send_owner_card(bot, s, row, header="🧪 QA #78 · не замовлення", targets=[manager]) == 1
                    card = await s.scalar(select(InquiryEvent.owner_message_id).where(
                        InquiryEvent.inquiry_id == iid, InquiryEvent.kind == "owner_notified"))
                    await s.commit()
                if latest_voice:
                    real_msg = latest_voice
                    note("SOURCE_LIVE_OWNER_AUDIO")
                else:
                    real_msg = await bot.send_voice(manager, BufferedInputFile(base64.b64decode(SYNTHETIC_OGG), filename="qa-tone.ogg"),
                                                    caption="QA #78 · синтетичний сигнал")
                    note("SOURCE_LIVE_BOT_GENERATED_TONE")
                assert real_msg.voice or real_msg.audio
                message = real_msg.model_copy(update={"from_user": User(id=synth, is_bot=False, first_name="QA")}).as_(bot)
                bot.session.calls.clear()
                async def no_ai(*a, **kw):
                    raise AssertionError("AI prohibited")
                with patch.object(runtime, "respond", no_ai):
                    results = await asyncio.gather(capture_client_message(message), capture_client_message(message))
                    assert all(r.id == iid for r in results)
                    assert (await capture_client_message(message)).id == iid
                audit = [m for m, result in bot.session.calls]
                assert Counter(type(m).__name__ for m in audit) == {"CopyMessage": 1, "SendMessage": 1}
                copy = next(m for m in audit if isinstance(m, CopyMessage))
                ack = next(m for m in audit if isinstance(m, SendMessage))
                assert copy.message_id == real_msg.message_id and copy.reply_parameters.message_id == card
                assert f"№{iid}" in ack.text and "передано менеджеру" in ack.text
                async with SessionLocal() as s:
                    order_after = await s.get(WebOrder, oid)
                    events = (await s.scalars(select(InquiryEvent).where(InquiryEvent.inquiry_id == iid))).all()
                    assert len(list(await s.scalars(select(Inquiry)))) == 1
                    assert order_after.customer == customer and order_after.delivery == delivery
                    assert Counter(e.kind for e in events) == {"created": 1, "owner_notified": 1, "voice_intake": 1, "owner_copy": 1}
                await engine.dispose()
                note("PASS_REAL_COPY_TO_SAME_CARD_ONE_ACK_NO_AI_NO_ORDER_EDITS")
            finally:
                database.cleanup()


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()

    def log_message(self, *_):
        pass


def safe_run():
    try:
        asyncio.run(run())
    except Exception as error:
        note("FAILED_" + type(error).__name__)


if __name__ == "__main__":
    Thread(target=safe_run, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT","10000"))), Health).serve_forever()


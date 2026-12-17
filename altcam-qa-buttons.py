"""Closed QA: real owner callbacks, simulated client, isolated PostgreSQL."""
from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import re
import secrets
import tempfile
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from pathlib import Path
from threading import Thread
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

# Never log exception text or upstream response bodies.
logging.disable(logging.CRITICAL)
p = Path(__file__).with_name("altcam-qa-readiness.py")
spec = importlib.util.spec_from_file_location("qa_readiness", p)
assert spec and spec.loader
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
OWNERS = {"serhii_ch_u", "serhii_net"}


def approved_dest(token):
    if not re.fullmatch(r"[0-9]{6,16}:[A-Za-z0-9_-]{30,65}", token):
        return None, "TOKEN_REJECTED"
    if probe.telegram(token) != "QA_BOT_OK_NO_WEBHOOK":
        return None, "WRONG_BOT_OR_WEBHOOK"
    url = "https://api.telegram.org/bot" + token + "/getUpdates?timeout=0&limit=100&allowed_updates=%5B%22message%22%5D"
    payload, status = probe.fetch(url)
    if status != "OK" or not payload.get("ok"):
        return None, "START_CHECK_" + status
    starts = []
    for item in payload.get("result", []):
        message = item.get("message", {})
        chat, sender = message.get("chat", {}), message.get("from", {})
        candidate = sender.get("id")
        if (chat.get("type") == "private" and isinstance(candidate, int) and candidate > 0
                and chat.get("id") == candidate and not sender.get("is_bot")
                and sender.get("username", "").lower() in OWNERS
                and message.get("text") in {"/start", "/start@altcam_qa_oficeitbot"}
                and 0 <= time.time() - message.get("date", 0) <= 6 * 3600):
            starts.append((message["date"], candidate, item["update_id"]))
    return (max(starts)[1:], "OWNER_START_CONFIRMED") if starts else (None, "OWNER_START_NOT_FOUND")


async def journey(token, manager, *, rehearsal=False, start_update=None):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from aiogram import Bot
    from aiogram.client.default import DefaultBotProperties
    from aiogram.client.session.aiohttp import AiohttpSession
    from aiogram.client.session.base import BaseSession
    from aiogram.enums import ParseMode
    from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, EditMessageText, GetUpdates, SendMessage
    from aiogram.types import CallbackQuery, Chat, InlineKeyboardButton, InlineKeyboardMarkup, Message, MessageEntity, Update, User
    from sqlalchemy import select

    from bot.ai.consultant import Consultant
    from bot.config import get_settings
    from bot.db.base import SessionLocal, create_db_schema, engine
    from bot.db.models import Inquiry, InquiryEvent, WebOrder
    from bot.web import ai_chat, site_leads
    from main import build_dispatcher

    client = 555 if manager != 555 else 556
    now = lambda: datetime.now(timezone.utc)
    fake_ids = count(50000)
    actions = []
    phase = "DB"
    mirrored = []
    qa_card = None
    live_action = None
    repeat_action = None
    live_callback = None
    live_stage = 0
    delivered_answers = 0

    def qa_keyboard():
        if not live_action or live_stage >= 2:
            return None
        repeat = [InlineKeyboardButton(text="2. Повторити те саме (тест)", callback_data=repeat_action)]
        first = [InlineKeyboardButton(text="1. Взяти в роботу (тест)", callback_data=live_action)]
        return InlineKeyboardMarkup(inline_keyboard=([first, repeat] if live_stage == 0 else [repeat]))

    class ObservedSession(BaseSession):
        def __init__(self):
            super().__init__()
            self.telegram = None if rehearsal else AiohttpSession(timeout=12)

        async def make_request(self, bot, method, timeout=None):
            nonlocal qa_card, delivered_answers
            if not isinstance(method, GetUpdates):
                actions.append(method)
            if self.telegram and isinstance(method, GetUpdates) and phase == "DOUBLE_TAP":
                return await self.telegram.make_request(bot, method, timeout)
            if self.telegram and isinstance(method, AnswerCallbackQuery) and method.callback_query_id == live_callback:
                result = await self.telegram.make_request(bot, method, timeout)
                if result:
                    delivered_answers += 1
                return result
            target = getattr(method, "chat_id", None)
            text = getattr(method, "text", "") or ""
            if isinstance(method, SendMessage) and target == manager and "Запит №" in text and not mirrored:
                # Only the isolated manager claim action is exposed in the real test chat.
                actual = method.model_copy(update={"reply_markup": qa_keyboard(), "parse_mode": None,
                    "text": "[QA · КНОПКИ · ТЕСТ, НЕ ЗАМОВЛЕННЯ]\n" + re.sub(r"</?[^>]+>", "", text)})
                if self.telegram:
                    msg = await self.telegram.make_request(bot, actual, timeout)
                else:
                    msg = Message(message_id=next(fake_ids), date=now(),
                                  chat=Chat(id=manager,type="private"), text=actual.text)
                qa_card = msg.message_id
                mirrored.append(qa_card)
                return msg
            if isinstance(method, EditMessageText) and target == manager and qa_card and method.message_id == qa_card:
                actual = method.model_copy(update={"reply_markup": qa_keyboard(), "parse_mode": None,
                    "text": "[QA · КНОПКИ · ТЕСТ, НЕ ЗАМОВЛЕННЯ]\n" + re.sub(r"</?[^>]+>", "", text)})
                if self.telegram:
                    return await self.telegram.make_request(bot, actual, timeout)
            if isinstance(method, SendMessage):
                assert target in {client, manager}
                return Message(message_id=next(fake_ids), date=now(),
                               chat=Chat(id=target,type="private"), text=text)
            return True

        async def stream_content(self, *args, **kwargs):
            yield b""

        async def close(self):
            if self.telegram:
                await self.telegram.close()

    class SyntheticStock:
        async def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "Товар є в наявності. Відправимо завтра."}

    async def stock_fixture():
        return Consultant(SyntheticStock())

    def check(condition):
        if not condition:
            raise RuntimeError("assertion")

    async def send(step, *, text, reply_to=None):
        who = User(id=client, is_bot=False, first_name="Олена")
        peer = Chat(id=client, type="private")
        ent = [MessageEntity(type="bot_command", offset=0, length=6)] if text.startswith("/start ") else None
        await dp.feed_update(bot, Update(update_id=step, message=Message(message_id=step, date=now(),
                    chat=peer, from_user=who, text=text, reply_to_message=reply_to, entities=ent)))

    async def press(step, inquiry):
        owner = User(id=manager, is_bot=False, first_name="QA")
        peer = Chat(id=manager, type="private")
        cb = CallbackQuery(id=str(step), from_user=owner, chat_instance="QA", data=f"inq:{inquiry}:take",
            message=Message(message_id=qa_card, date=now(), chat=peer, text="QA"))
        await dp.feed_update(bot, Update(update_id=step, callback_query=cb))

    async def prompt(phase_text, order_id):
        method = next((m for m in reversed(actions) if isinstance(m, SendMessage)
                       and m.chat_id == client and phase_text in m.text), None)
        check(method is not None)
        async with SessionLocal() as s:
            saved = await s.get(WebOrder, order_id)
            prompt_id = saved.delivery["_chat_clarification"]["message"]
        return Message(message_id=prompt_id, date=now(), chat=Chat(id=client,type="private"),
            from_user=User(id=bot.id,is_bot=True,first_name="QA"), text=method.text)

    bot = Bot(token, session=ObservedSession(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher()
    try:
        await create_db_schema()
        print("QA_JOURNEY ISOLATED_DB_OK", flush=True)
        app = web.Application()
        app.update(rate_limits={}, logger=logging.getLogger("qa-release"), bot=bot)
        ai_chat.register_ai_chat_routes(app)
        app.router.add_post("/api/lead", site_leads.api_lead)
        order_payload = {
            "name":"Олена", "phone":"+380501234567", "source_form":"cart",
            "cart":[{"id":"qa-sku","quantity":1}], "request_id":secrets.token_hex(16),
            "delivery":{"type":"branch","city":"Тестове місто","place":"Тестове місто, 20706",
                        "label":"Нова пошта: Тестове місто, 20706"}
        }
        phase = "HTTP_AND_AI"
        try:
            with patch.object(site_leads, "_feed_catalog", return_value={"qa-sku":("Тестова камера",100)}), \
                 patch.object(site_leads, "_post_order_notifications", AsyncMock()), \
                 patch.object(site_leads, "auto_create_order_drive_folder", AsyncMock()):
                async with TestClient(TestServer(app)) as http:
                    async def consult(question):
                        response = await http.post("/api/ai/chat", json={"messages":[{"role":"user","content":question}]})
                        return response.status, await response.json()
                    if not rehearsal:
                        status, data = await consult("Порадьте, де зазвичай розмістити камеру біля входу у приватний будинок. Дайте одну коротку пораду.")
                        check(status == 200 and not data.get("handoff") and isinstance(data.get("reply"),str) and bool(data["reply"].strip()))
                        print("QA_JOURNEY WEB_AI_RESPONSE_OK",flush=True)
                    ai_chat.set_consultant_factory(stock_fixture)
                    status, data = await consult("Камера QA-NEVER-IN-STOCK є в наявності?")
                    check(status == 200 and data.get("handoff") == "stock_unverified" and "Відправимо завтра" not in data["reply"])
                    print("QA_JOURNEY STOCK_FIXTURE_HANDOFF_OK",flush=True)
                    phase = "LEAD"
                    response = await http.post("/api/lead", json=order_payload)
                    checkout = await response.json()
                    check(response.status == 200 and bool(checkout.get("telegram_link")))
                    replay = await (await http.post("/api/lead",json=order_payload)).json()
                    check(replay.get("order_number") == checkout["order_number"])
        finally:
            ai_chat.set_consultant_factory(None)
        start_arg = parse_qs(urlsplit(checkout["telegram_link"]).query)["start"][0]
        async with SessionLocal() as s:
            order = await s.scalar(select(WebOrder).where(WebOrder.order_number == checkout["order_number"]))
            inquiry = await s.scalar(select(Inquiry).where(Inquiry.web_order_id == order.id))
            oid, iid = order.id, inquiry.id
        phase = "DELIVERY"
        if not rehearsal:
            live_action = f"inq:{iid}:take"
            repeat_action = "qa-repeat:" + secrets.token_hex(9)
        await send(201, text="/start " + start_arg)
        name = await prompt("прізвище", oid)
        await send(202, text="Олена Тестова", reply_to=name)
        branch = await prompt("номер відділення", oid)
        check(not any(isinstance(m,SendMessage) and m.chat_id == client and "номер телефону" in m.text for m in actions))
        await send(207, text="20706", reply_to=branch)
        check(any(isinstance(m,SendMessage) and m.chat_id == client and "Не вдалося" in m.text for m in actions))
        await send(208, text="12", reply_to=branch)
        async with SessionLocal() as s:
            saved = await s.get(WebOrder,oid)
            card_ids = (await s.scalars(select(InquiryEvent.owner_message_id).where(InquiryEvent.inquiry_id == iid,
                         InquiryEvent.kind == "owner_notified", InquiryEvent.owner_chat_id == manager))).all()
            check(card_ids == [qa_card] and saved.delivery["place"] == "Відділення №12" and float(saved.subtotal) == 100)
        check(any(isinstance(m,EditMessageText) and m.chat_id == manager and m.message_id == qa_card
                  and "Відділення №12" in m.text for m in actions))
        check(sum(isinstance(m,SendMessage) and m.chat_id == manager and f"Запит №{iid}" in m.text for m in actions)==1)
        print("QA_JOURNEY ONE_CARD_AND_DELIVERY_OK",flush=True)
        phase = "DOUBLE_TAP"
        actions.clear()
        if rehearsal:
            await asyncio.gather(press(210,iid),press(211,iid))
        else:
            print("QA_JOURNEY LIVE_KEYBOARD_READY", flush=True)
            offset = start_update + 1
            deadline = time.monotonic() + 12 * 60
            while live_stage < 2 and time.monotonic() < deadline:
                try:
                    updates = await bot(GetUpdates(offset=offset, timeout=6, allowed_updates=["callback_query"]))
                except Exception as exc:
                    print("QA_JOURNEY POLL_RETRY " + type(exc).__name__, flush=True)
                    await asyncio.sleep(2)
                    continue
                for update in updates:
                    offset = update.update_id + 1
                    cb = update.callback_query
                    message = cb.message if cb else None
                    if not (cb and message and cb.from_user.id == manager and message.chat.type == "private"
                            and message.chat.id == manager and message.message_id == qa_card
                            and cb.data in {live_action, repeat_action}):
                        continue
                    if live_stage >= 2:
                        break
                    if live_stage == 0 and cb.data == repeat_action:
                        await bot.session.telegram.make_request(bot, AnswerCallbackQuery(
                            callback_query_id=cb.id, text="Спочатку натисніть кнопку 1.",show_alert=True),12)
                        continue
                    event = update.model_copy(update={"callback_query": cb.model_copy(update={"data": live_action})})
                    live_stage += 1
                    live_callback = cb.id
                    try:
                        await dp.feed_update(bot, event)
                    finally:
                        live_callback = None
                    if live_stage == 1:
                        check(delivered_answers == 1)
                        check(any(isinstance(m,AnswerCallbackQuery) and "надіслано" in (m.text or "") for m in actions))
                        print("QA_JOURNEY LIVE_FIRST_CLICK_OK",flush=True)
                        if any(isinstance(m,AnswerCallbackQuery) and "Картку не оновлено" in (m.text or "") for m in actions):
                            print("QA_JOURNEY FIRST_CARD_EDIT_FAILED",flush=True)
                            try:
                                await bot.session.telegram.make_request(bot, EditMessageReplyMarkup(
                                    chat_id=manager,message_id=qa_card,reply_markup=qa_keyboard()),12)
                                print("QA_JOURNEY REPEAT_KEYBOARD_RESTORED",flush=True)
                            except Exception as exc:
                                print("QA_JOURNEY REPEAT_KEYBOARD_CHECK_" + type(exc).__name__,flush=True)
                if not updates:
                    await asyncio.sleep(0.3)
            # Never leave an active-looking keyboard on a completed or expired test.
            try:
                await bot.session.telegram.make_request(bot, EditMessageReplyMarkup(chat_id=manager,message_id=qa_card),12)
            except Exception as exc:
                print("QA_JOURNEY KEYBOARD_CLEANUP_" + type(exc).__name__,flush=True)
            if live_stage < 2:
                print("QA_JOURNEY LIVE_CALLBACK_TIMEOUT",flush=True)
                return
            check(delivered_answers == 2)
        answers = [m.text or "" for m in actions if isinstance(m,AnswerCallbackQuery)]
        check(sum(isinstance(m,SendMessage) and m.chat_id == client and "взято в роботу" in m.text for m in actions)==1)
        check(any("надіслано" in t for t in answers) and any("вже взяли" in t for t in answers))
        print("QA_JOURNEY DOUBLE_TAP_SIMULATED_OK" if rehearsal else "QA_JOURNEY DOUBLE_TAP_REAL_OK_ONE_CLIENT_INTENT",flush=True)
        print("QA_JOURNEY REHEARSAL_OK" if rehearsal else "QA_JOURNEY LIVE_CARD_AND_AI_OK",flush=True)
    except Exception as exc:
        print("QA_JOURNEY FAILED_" + phase + " " + type(exc).__name__,flush=True)
        raise
    finally:
        await bot.session.close()
        await engine.dispose()


def run(rehearsal=False):
    if not rehearsal and os.getenv("ALT_CAM_QA_ONLY") != "1":
        print("QA_JOURNEY GUARD_REFUSED",flush=True)
        return
    token = "12345:QA-only" if rehearsal else os.getenv("QA_TELEGRAM_TOKEN","")
    destination,status = ((111,0),"LOCAL_FIXTURE") if rehearsal else approved_dest(token)
    print("QA_JOURNEY " + status,flush=True)
    if not destination and not rehearsal and status == 'OWNER_START_NOT_FOUND':
        print('QA_JOURNEY WAITING_FOR_FRESH_START', flush=True)
        wait_until = time.monotonic() + 8 * 60
        while time.monotonic() < wait_until and not destination:
            time.sleep(4)
            destination,status = approved_dest(token)
            if status not in {'OWNER_START_NOT_FOUND','OWNER_START_CONFIRMED'}:
                print('QA_JOURNEY ' + status,flush=True)
                return
        print('QA_JOURNEY ' + status,flush=True)
    if not destination:
        return
    manager,start_update = destination
    try:
        import pgserver
        with tempfile.TemporaryDirectory(prefix="altcam-qa-isolated-") as path:
            db = pgserver.get_server(path)
            try:
                os.environ.update(DATABASE_URL=db.get_uri(), BOT_TOKEN=token,
                    BOT_USERNAME="altcam_qa_oficeitbot", ADMIN_IDS=str(manager), ADMIN_CHAT_ID=str(manager),
                    SITE_LEAD_GROUP_ID="", MANAGERS_CHAT_ID="", SECOND_CONTACT_CHAT_ID="",
                    OWNER_USERNAMES="", SECOND_CONTACT_USERNAMES="", INSTALLER_GROUP_ID="", CLIENT_GROUP_ID="",
                    BUSINESS_ENABLED="false", AI_BUSINESS_ENABLED="false",
                    AI_CONSULTANT_ENABLED="true", GEMINI_API_KEY=("not-used" if rehearsal else os.environ["QA_GEMINI_API_KEY"]),
                    ENABLE_BOT_POLLING="false", PIPELINE_SCHEDULER_ENABLED="false", PIPELINE_ENABLED="true",
                    PIPELINE_LINK_SECRET=secrets.token_urlsafe(32), SITE_PUBLIC_ORIGIN="https://qa.invalid",
                    SITE_URL="https://qa.invalid", CHANNEL_ID="", TELEGRAM_WEBHOOK_URL="",
                    SMTP_PASSWORD="", EMAIL_RELAY_URL="", IMAP_PASSWORD="", GOOGLE_DRIVE_FOLDER_ID="",
                    GOOGLE_CONTACTS_SPREADSHEET_ID="", NOVA_POSHTA_API_KEY="", YUGTORG_API_KEY="",
                    WORK_HOURS="00:00-23:59", WORK_DAYS="0,1,2,3,4,5,6")
                asyncio.run(journey(token,manager,rehearsal=rehearsal,start_update=start_update))
            finally:
                db.cleanup()
    except Exception as exc:
        print("QA_JOURNEY STOPPED " + type(exc).__name__,flush=True)
        if rehearsal:
            raise


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--rehearse"]:
        run(True)
    else:
        Thread(target=run,daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),probe.Health).serve_forever()

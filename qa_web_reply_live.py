"""One-shot private ALT-CAM QA; run only on the suspended free QA service."""
import asyncio
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

logging.disable(logging.CRITICAL)
BOT_NAME = "altcam_qa_oficeitbot"
OWNERS = {"serhii_ch_u", "serhii_net"}
REQUEST = "QA: перевірка заявки з вебчату. Це тест, клієнта немає."
REPLY = "QA: відповідь менеджера для перевірки, не для клієнта."
status = "not_started"


def mark(value):
    global status
    status = value
    print("WEB_REPLY_QA " + value, flush=True)


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in {"/", "/health"}:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(json.dumps({"qa": status}).encode())

    def log_message(self, *_):
        pass


async def live(token):
    from aiogram import Bot
    async with Bot(token) as probe:
        identity = await probe.get_me()
        if not identity.is_bot or (identity.username or "").lower() != BOT_NAME:
            mark("wrong_bot")
            return
        if (await probe.get_webhook_info()).url:
            mark("webhook_present_stopped")
            return
        mark("waiting_for_private_test_start")
        epoch = int(time.time()) - 900
        deadline = time.monotonic() + 480
        manager = None
        while time.monotonic() < deadline and manager is None:
            for u in await probe.get_updates(timeout=0, limit=100, allowed_updates=["message"]):
                m = u.message
                if (m and m.from_user and not m.from_user.is_bot and m.chat.type == "private"
                    and m.chat.id == m.from_user.id and (m.from_user.username or "").lower() in OWNERS
                    and m.text == "/start" and m.date.timestamp() >= epoch):
                    manager = m.from_user
            if manager is None:
                await asyncio.sleep(3)
        if manager is None:
            mark("no_private_test_start")
            return
    mark("private_test_start_confirmed")
    import pgserver
    with tempfile.TemporaryDirectory(prefix="altcam-web-qa-") as folder:
        db = pgserver.get_server(folder)
        try:
            uri = db.get_uri()
            parsed = urlsplit(uri)
            options = parse_qs(parsed.query)
            host_option = options.get("host", [])
            local_socket = (parsed.hostname in {None, "", "localhost"} and len(host_option) == 1
                            and Path(host_option[0]).is_absolute() and Path(host_option[0]).is_dir())
            local_tcp = parsed.hostname in {"127.0.0.1", "localhost", "::1"} and not host_option
            assert local_socket or local_tcp, "Embedded PostgreSQL must be local"
            await journey(token, manager, uri)
        finally:
            db.cleanup()


async def journey(token, manager, uri):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from aiogram import Bot, Dispatcher
    from aiogram.client.default import DefaultBotProperties
    from aiogram.client.session.aiohttp import AiohttpSession
    from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, EditMessageText, SendMessage
    from aiogram.types import CallbackQuery, Chat, Message, Update
    from sqlalchemy import func, select

    mid = manager.id
    os.environ.update(
        DATABASE_URL=uri, BOT_TOKEN=token, BOT_USERNAME=BOT_NAME,
        ADMIN_IDS=json.dumps([mid]), ADMIN_CHAT_ID=str(mid), OWNER_USERNAMES="",
        SITE_LEAD_GROUP_ID="", MANAGERS_CHAT_ID="", INSTALLER_GROUP_ID="", CLIENT_GROUP_ID="",
        SECOND_CONTACT_CHAT_ID="", SECOND_CONTACT_USERNAMES="", CHANNEL_ID="",
        TELEGRAM_WEBHOOK_URL="", ENABLE_BOT_POLLING="false", PIPELINE_SCHEDULER_ENABLED="false",
        PIPELINE_ENABLED="true", BUSINESS_ENABLED="false", AI_BUSINESS_ENABLED="false",
        AI_CONSULTANT_ENABLED="false", PIPELINE_LINK_SECRET=secrets.token_urlsafe(32),
        SITE_PUBLIC_ORIGIN="https://qa.invalid", SITE_URL="https://qa.invalid",
        WORK_HOURS="00:00-23:59", WORK_DAYS="0,1,2,3,4,5,6",
        WEB_MANAGER_CHAT_ENABLED="true", WHATSAPP_MANUAL_ENABLED="false",
        WHATSAPP_COMPANY_VERIFIED="false", WHATSAPP_COMPANY_E164="",
        SMTP_PASSWORD="", IMAP_PASSWORD="", EMAIL_RELAY_URL="",
    )
    from bot.db.base import SessionLocal, create_db_schema, engine
    from bot.db.models import Inquiry, InquiryEvent
    from bot.handlers import pipeline_owner
    from bot.web.web_channels import register

    records, cards, edits = [], [], []

    class PrivateTelegram(AiohttpSession):
        async def make_request(self, bot, method, timeout=None):
            records.append(method)
            if isinstance(method, AnswerCallbackQuery):
                assert method.callback_query_id.startswith("qa-fixture-")
                return True
            assert isinstance(method, (SendMessage, EditMessageText, EditMessageReplyMarkup))
            assert method.chat_id == mid
            actual = await super().make_request(bot, method, timeout=timeout)
            markup = getattr(method, "reply_markup", None)
            if isinstance(method, SendMessage) and action(markup, "take"):
                assert isinstance(actual, Message) and actual.chat.id == mid
                cards.append((actual, markup))
            if isinstance(method, EditMessageText) and action(markup, "webreply"):
                edits.append(markup)
            return actual

    def action(markup, key):
        return next((b.callback_data for row in markup.inline_keyboard for b in row
                     if b.callback_data and b.callback_data.endswith(":" + key)), None) if markup else None

    await create_db_schema()
    mark("isolated_database_ready")
    live_bot = Bot(token, session=PrivateTelegram(), default=DefaultBotProperties(parse_mode="HTML"))
    dispatcher = Dispatcher()
    dispatcher.include_router(pipeline_owner.router)
    app = web.Application()
    app["bot"], app["rate_limits"] = live_bot, {}
    register(app)
    try:
        async with TestClient(TestServer(app)) as web_client:
            async def start():
                async with web_client.post("/api/web-chat/start") as res:
                    assert res.status == 200
                    return {"Authorization": "Bearer " + (await res.json())["token"]}

            auth = await start()
            data = {"request_id": secrets.token_hex(16), "message": REQUEST}
            for _ in range(2):
                async with web_client.post("/api/web-chat/messages", headers=auth, json=data) as res:
                    assert res.status == 200
                    await res.read()
            assert len(cards) == 1
            card, markup = cards[0]
            mark("real_telegram_card_delivered_once")
            take = action(markup, "take")
            assert re.fullmatch(r"inq:[0-9]+:take", take)
            inquiry_id = int(take.split(":")[1])

            async def click(n, code):
                cb = CallbackQuery(id=f"qa-fixture-{n}", from_user=manager, message=card,
                                   chat_instance="qa_fixture", data=code)
                await dispatcher.feed_update(live_bot, Update(update_id=n, callback_query=cb))

            await click(30, take)
            await click(31, take)
            assert sum(isinstance(m, AnswerCallbackQuery) and "вже взяли" in (m.text or "") for m in records) == 1
            await click(32, action(edits[-1], "webreply"))
            reply = Message(message_id=1000000001, date=datetime.now(timezone.utc),
                            chat=Chat(id=mid, type="private"), from_user=manager, text=REPLY)
            for _ in range(2):
                await dispatcher.feed_update(live_bot, Update(update_id=33, message=reply))
            async with SessionLocal() as s:
                assert await s.scalar(select(func.count()).select_from(Inquiry)) == 1
                assert (await s.get(Inquiry, inquiry_id)).taken_by == mid
                for kind in ("web_client", "web_owner"):
                    assert await s.scalar(select(func.count()).select_from(InquiryEvent).where(
                        InquiryEvent.inquiry_id == inquiry_id, InquiryEvent.kind == kind)) == 1
            for credentials, expected in ((auth, [REQUEST, REPLY]), (await start(), [])):
                async with web_client.get("/api/web-chat/inbox", headers=credentials) as res:
                    assert res.status == 200
                    assert [m["text"] for m in (await res.json())["messages"]] == expected
            mark("verified_one_card_one_reply_private_inbox")
    finally:
        try:
            for card, _ in cards:
                await live_bot(EditMessageReplyMarkup(chat_id=mid, message_id=card.message_id))
        finally:
            await live_bot.session.close()
            await engine.dispose()


def run():
    token = os.environ.get("QA_TELEGRAM_TOKEN", "")
    if os.getenv("ALT_CAM_QA_ONLY") != "1" or os.getenv("DATABASE_URL") or not re.fullmatch(
        r"[0-9]{6,16}:[A-Za-z0-9_-]{30,65}", token
    ):
        mark("isolation_guard_refused")
        return
    try:
        asyncio.run(live(token))
    except Exception as exc:
        mark("failed_" + status + "_" + type(exc).__name__)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        print("QA runner syntax OK")
    elif not sys.argv[1:]:
        Thread(target=run, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "10000"))), Health).serve_forever()

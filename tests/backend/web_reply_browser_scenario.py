"""Local QA only: real browser + aiohttp + PostgreSQL + aiogram, fake Telegram transport."""
import asyncio
import logging
import os
import re
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from urllib.parse import urlsplit

db_url = urlsplit(os.environ["DATABASE_URL"].replace("+asyncpg", ""))
assert db_url.hostname == "127.0.0.1" and db_url.path == "/postgres", "Use disposable loopback PostgreSQL only"
os.environ.update(ADMIN_CHAT_ID="111", ADMIN_IDS="[111,222]", PIPELINE_LINK_SECRET="local-fixture-not-a-secret",
                  SITE_PUBLIC_ORIGIN=f"http://127.0.0.1:{os.environ['QA_HTTP_PORT']}",
                  WEB_MANAGER_CHAT_ENABLED="true", WHATSAPP_MANUAL_ENABLED="true")
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from sqlalchemy import func, select
from bot.db.base import SessionLocal, create_db_schema, engine
from bot.db.models import Inquiry, InquiryEvent
from bot.handlers import pipeline_owner
from bot.web.ai_chat import register_ai_chat_routes
from bot.web.web_channels import register
from bot.web import site_leads

calls, ids = [], count(100)
now = lambda: datetime.now(timezone.utc)
manager = User(id=111, first_name="QA Manager", is_bot=False)
private = Chat(id=111, type="private")
root = Path(__file__).resolve().parents[2]

class LocalTelegram(BaseSession):
    async def make_request(self, bot, method, timeout=None):
        calls.append(method)
        if isinstance(method, SendMessage):
            return Message(message_id=next(ids), date=now(), chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True
    async def stream_content(self, *args, **kwargs):
        raise RuntimeError("External downloads prohibited in QA")
        yield b""
    async def close(self):
        pass

async def main():
    await create_db_schema()
    bot, dp = Bot("123:synthetic", session=LocalTelegram()), Dispatcher()
    dp.include_router(pipeline_owner.router)
    app = web.Application()
    app["bot"], app["rate_limits"], app["logger"] = bot, {}, logging.getLogger("browser-fixture")
    app.router.add_post("/api/lead", site_leads.api_lead)
    register_ai_chat_routes(app)
    register(app)

    async def page(request):
        return web.Response(content_type="text/html", text='<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><script>window.ALTCAM_CONTACTS={apiBase:location.origin}</script><body><script src="/contact-widget.js"></script><script src="/lead-payload.js"></script>')
    async def widget(request):
        return web.FileResponse(root / "ai-chat.js")
    async def contact_widget(request):
        return web.FileResponse(root / "contact-widget.js")
    async def manager_fixture(request):
        initial_cards = [m for m in calls if isinstance(m, SendMessage) and m.chat_id == 111 and m.reply_markup]
        assert len(initial_cards) == 1
        def button(m, action):
            return next(b.callback_data for row in m.reply_markup.inline_keyboard for b in row
                        if b.callback_data and b.callback_data.endswith(":" + action))
        take = button(initial_cards[0], "take")
        inquiry_id = int(re.fullmatch(r"inq:(\d+):take", take).group(1))
        card = Message(message_id=100, date=now(), chat=private, text="Synthetic card")
        async def click(action, n):
            cb = CallbackQuery(id=f"fixture-{n}", from_user=manager, message=card, chat_instance="local",
                               data=action)
            await dp.feed_update(bot, Update(update_id=n, callback_query=cb))
        await asyncio.gather(click(take, 30), click(take, 31))
        assert sum(isinstance(c, AnswerCallbackQuery) and "вже взяли" in (c.text or "") for c in calls) == 1
        updated = [m for m in calls if isinstance(m, EditMessageText) and m.reply_markup]
        await click(button(updated[-1], "webreply"), 32)
        msg = Message(message_id=33, date=now(), chat=private, from_user=manager, text="QA: це відповідь у вихідному чаті.")
        await asyncio.gather(*(dp.feed_update(bot, Update(update_id=33, message=msg)) for _ in range(2)))
        async with SessionLocal() as s:
            assert await s.scalar(select(func.count()).select_from(Inquiry)) == 1
            assert (await s.get(Inquiry, inquiry_id)).taken_by == 111
            for kind in ("web_client", "web_owner"):
                rows = await s.scalar(select(func.count()).select_from(InquiryEvent).where(
                    InquiryEvent.inquiry_id == inquiry_id, InquiryEvent.kind == kind))
                assert rows == 1, (kind, rows)
        assert all(getattr(m, "chat_id", 111) == 111 for m in calls)
        return web.json_response({"ok":True})

    app.router.add_get("/", page)
    app.router.add_get("/ai-chat.js", widget)
    app.router.add_get("/contact-widget.js", contact_widget)
    app.router.add_get("/lead-payload.js", lambda request: web.FileResponse(root / "lead-payload.js"))
    app.router.add_post("/__local_qa_manager", manager_fixture)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", int(os.environ["QA_HTTP_PORT"])).start()
    print("LOCAL_QA_READY", flush=True)
    try: await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await engine.dispose()

asyncio.run(main())

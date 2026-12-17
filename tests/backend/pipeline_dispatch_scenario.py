"""Real aiogram Dispatcher + routers + middleware with a fake Telegram session (run by test_pipeline_db.py)."""
import asyncio
import logging
import os
from datetime import datetime, timezone
from itertools import count
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

os.environ.update(ADMIN_CHAT_ID="111", ADMIN_IDS="111", PIPELINE_LINK_SECRET="x", WORK_HOURS="00:00-23:59", WORK_DAYS="0,1,2,3,4,5,6")

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.methods import AnswerCallbackQuery, CopyMessage, SendMessage  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, MessageId, PhotoSize, Update, User  # noqa: E402
from sqlalchemy import select  # noqa: E402

from bot.config import get_settings
from bot.ai.consultant import Consultant
from bot.web import ai_chat, site_leads
from bot.db.base import SessionLocal, create_db_schema, engine  # noqa: E402
from bot.db.models import Inquiry, InquiryEvent, WebOrder
from bot.handlers import admin, auction, client_quiz, group_guide, installer, pipeline_client, pipeline_owner, service, start  # noqa: E402
from bot.middlewares import captcha  # noqa: E402
from bot.middlewares.terms import TermsMiddleware  # noqa: E402

calls = []
message_ids = count(100)


class FakeSession(BaseSession):
    async def make_request(self, bot, method, timeout=None):
        calls.append(method)
        if isinstance(method, SendMessage):
            return Message(message_id=next(message_ids), date=datetime.now(timezone.utc),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        if isinstance(method, CopyMessage):
            return MessageId(message_id=next(message_ids))
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        pass


def sent(kind=None):
    rows = [(type(c).__name__, getattr(c, "chat_id", None), getattr(c, "text", "") or "") for c in calls]
    calls.clear()
    return [r for r in rows if kind is None or r[0] == kind]


async def main():
    await create_db_schema()
    bot = Bot("123:ABC", session=FakeSession())
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.middleware(TermsMiddleware())
    dp.callback_query.middleware(TermsMiddleware())
    for router in (captcha.router, group_guide.router, pipeline_owner.router, pipeline_client.deeplink_router, start.router,
                   client_quiz.router, service.router, installer.router, auction.router, admin.router, pipeline_client.router):
        dp.include_router(router)
    client, chat = User(id=555, is_bot=False, first_name="Клієнт"), Chat(id=555, type="private")
    owner, owner_chat = User(id=111, is_bot=False, first_name="Owner"), Chat(id=111, type="private")
    now = lambda: datetime.now(timezone.utc)  # noqa: E731

    def message(i, user=client, where=chat, **kw):
        return Update(update_id=i, message=Message(message_id=i, date=now(), chat=where, from_user=user, **kw))

    # Site button: instant greeting, no captcha, owner informed
    await dp.feed_update(bot, message(1, text="/start"))
    out = sent()
    assert out[0][1] == 555 and "№1" in out[0][2], out
    assert any(chat_id == 111 for _, chat_id, _ in out)

    # First real question (terms never accepted): captured, card + copy to owner, waiting starts
    await dp.feed_update(bot, message(2, text="Є камера DS-2CD?"))
    out = sent()
    assert ("CopyMessage", 111, "") in out and any(k == "SendMessage" and c == 111 for k, c, _ in out), out
    async with SessionLocal() as s:
        assert (await s.get(Inquiry, 1)).awaiting_since is not None

    # Photo without text is captured too
    await dp.feed_update(bot, message(3, photo=[PhotoSize(file_id="f", file_unique_id="u", width=1, height=1)]))
    assert ("CopyMessage", 111, "") in sent()

    # A returning customer stays in the same consultation, not the legacy menu.
    await dp.feed_update(bot, message(4, text="/start"))
    assert "№1" in sent()[0][2]
    # Explicit questionnaire intent still uses the existing captcha flow.
    await dp.feed_update(bot, message(40, text="/start client"))
    assert "відеокамеру" in sent()[0][2]
    await dp.feed_update(bot, message(5, text="ще питання"))
    assert ("CopyMessage", 111, "") in sent()

    # FAQ works even inside captcha state
    cq = CallbackQuery(id="c1", from_user=client, chat_instance="x", data="faq:dlv",
                       message=Message(message_id=9, date=now(), chat=chat, text="x"))
    await dp.feed_update(bot, Update(update_id=6, callback_query=cq))
    assert "Доставка" in sent("SendMessage")[0][2]

    # Owner: one tap 'take' notifies the client; swipe-reply is relayed to the client
    cq = CallbackQuery(id="c2", from_user=owner, chat_instance="x", data="inq:1:take",
                       message=Message(message_id=10, date=now(), chat=owner_chat, text="card"))
    duplicate = cq.model_copy(update={"id": "c2-duplicate"})
    await asyncio.gather(dp.feed_update(bot, Update(update_id=7, callback_query=cq)),
                         dp.feed_update(bot, Update(update_id=70, callback_query=duplicate)))
    answers = [c.text for c in calls if isinstance(c, AnswerCallbackQuery)]
    assert any("клієнту надіслано" in t for t in answers) and any("вже взяли" in t for t in answers), answers
    assert sum(c == 555 and "взято в роботу" in t for _, c, t in sent("SendMessage")) == 1
    await dp.feed_update(bot, Update(update_id=71, callback_query=cq.model_copy(update={"id": "c2-old"})))
    assert not sent("SendMessage")
    async with SessionLocal() as s:
        current = await s.get(Inquiry, 1)
        assert current.taken_by == 111
        from bot.pipeline.notify import owner_keyboard
        assert not any(btn.callback_data == "inq:1:take" for row in owner_keyboard(current).inline_keyboard for btn in row)
        assert len((await s.scalars(select(InquiryEvent).where(
            InquiryEvent.inquiry_id == 1, InquiryEvent.kind == "auto_taken"))).all()) == 1
    # Refresh is repeatable; it must not send a new card if the message is unchanged.
    refresh = cq.model_copy(update={"id": "refresh", "data": "inq:1:card"})
    await dp.feed_update(bot, Update(update_id=72, callback_query=refresh))
    await dp.feed_update(bot, Update(update_id=73, callback_query=refresh.model_copy(update={"id": "refresh2"})))
    assert [c.text for c in calls if isinstance(c, AnswerCallbackQuery)] == ["Картку оновлено."] * 2
    assert not sent("SendMessage")
    stock = cq.model_copy(update={"id": "stock", "data": "inq:1:stock"})
    await asyncio.gather(dp.feed_update(bot, Update(update_id=74, callback_query=stock)),
                         dp.feed_update(bot, Update(update_id=75, callback_query=stock.model_copy(update={"id": "stock2"}))))
    answers = [c.text for c in calls if isinstance(c, AnswerCallbackQuery)]
    assert any("Перевіряю" in t for t in answers) and any("вже перевірили" in t for t in answers), answers
    assert len(sent("SendMessage")) == 1
    async with SessionLocal() as s:
        copied_id = await s.scalar(select(InquiryEvent.owner_message_id).where(InquiryEvent.kind == "owner_copy").limit(1))
    reply_to = Message(message_id=copied_id, date=now(), chat=owner_chat, text="copy")
    await dp.feed_update(bot, message(20, user=owner, where=owner_chat, text="Так, є в наявності", reply_to_message=reply_to))
    assert ("CopyMessage", 555, "") in sent()

    # A non-owner cannot press owner buttons
    cq = CallbackQuery(id="c3", from_user=client, chat_instance="x", data="inq:1:st:rejected",
                       message=Message(message_id=11, date=now(), chat=chat, text="card"))
    await dp.feed_update(bot, Update(update_id=8, callback_query=cq))
    sent()
    async with SessionLocal() as s:
        assert (await s.get(Inquiry, 1)).status == "taken"

    # A repeated status button cannot duplicate an event or turn a later status backwards.
    for update_id, status in [(80, "stock_checked"), (81, "stock_checked"), (82, "offer_sent"), (83, "stock_checked")]:
        action = cq.model_copy(update={"id": str(update_id), "from_user": owner, "data": f"inq:1:st:{status}"})
        await dp.feed_update(bot, Update(update_id=update_id, callback_query=action))
    async with SessionLocal() as s:
        assert (await s.get(Inquiry, 1)).status == "offer_sent"
        events = (await s.scalars(select(InquiryEvent).where(InquiryEvent.inquiry_id == 1, InquiryEvent.kind == "status"))).all()
        assert sum((e.text or "").endswith("->stock_checked") for e in events) == 1
    answers = [c.text for c in calls if isinstance(c, AnswerCallbackQuery)]
    assert any("Автоперевірку не запускали" in t for t in answers), answers
    assert any("Бот нічого не надсилав" in t for t in answers), answers
    assert sum("Дію вже виконано" in t for t in answers) == 2, answers
    assert not any(isinstance(c, SendMessage) and c.chat_id == 555 for c in calls)
    sent()

    # Templated answer sends once under concurrent callbacks; payment failure is distinguished.
    async def press(data, uid):
        cb = cq.model_copy(update={"id": "click-" + str(uid), "from_user": owner, "data": data, "message": cq.message.model_copy(update={"chat": owner_chat})})
        await dp.feed_update(bot, Update(update_id=uid, callback_query=cb))

    await asyncio.gather(press("inq:1:tpl:cnf", 90), press("inq:1:tpl:cnf", 91))
    assert sum(isinstance(c, SendMessage) and c.chat_id == 555 for c in calls) == 1
    assert any(isinstance(c, AnswerCallbackQuery) and "Повторно не надіслано" in c.text for c in calls)
    sent()
    await press("inq:1:reply", 92)
    await press("inq:1:reply", 93)
    assert any(isinstance(c, AnswerCallbackQuery) and "нічого не надіслано" in c.text for c in calls)
    assert any(isinstance(c, AnswerCallbackQuery) and "уже відкрито" in c.text for c in calls)
    assert len(sent("SendMessage")) == 1
    await dp.feed_update(bot, message(94, user=owner, where=owner_chat, text="/cancel"))
    sent()
    await press("inq:1:pm:cod", 95)
    await press("inq:1:pm:cod", 96)
    answers = [c.text for c in calls if isinstance(c, AnswerCallbackQuery)]
    assert any("Бот оплату не проводив" in t for t in answers) and any("вже позначено" in t for t in answers), answers
    sent()
    await press("inq:1:ttn", 97)
    assert any(isinstance(c, AnswerCallbackQuery) and "ще не позначено" in c.text for c in calls)
    await dp.feed_update(bot, message(98, user=owner, where=owner_chat, text="/cancel"))
    sent()

    # /sla dashboard
    await dp.feed_update(bot, message(21, user=owner, where=owner_chat, text="/sla"))
    assert "SLA" in sent("SendMessage")[0][2]
    # One isolated journey: public HTTP AI chat -> HTTP cart -> one card ->
    # signed Telegram start -> delivery details -> manager acknowledgement/reply.
    class MockStockClaim:
        async def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "Товар є в наявності. Відправимо завтра."}

    async def mock_consultant():
        return Consultant(MockStockClaim())

    app = web.Application()
    app.update(rate_limits={}, logger=logging.getLogger("qa-release"), bot=bot)
    ai_chat.register_ai_chat_routes(app)
    app.router.add_post("/api/lead", site_leads.api_lead)
    order_payload = {
        "name": "Олена", "phone": "+380501234567", "source_form": "cart",
        "cart": [{"id": "qa-sku", "quantity": 1}], "request_id": "a1" * 16,
        "delivery": {"type": "branch", "city": "Тестове місто", "place": "Тестове місто, 20706",
                     "label": "Нова пошта: Тестове місто, 20706"},
    }
    ai_chat.set_consultant_factory(mock_consultant)
    try:
        with patch.object(get_settings(), "ai_enabled", True), patch.object(get_settings(), "llm_api_key", "synthetic-only"), \
             patch.object(site_leads, "_feed_catalog", return_value={"qa-sku": ("Тестова камера", 100)}), \
             patch.object(site_leads, "_post_order_notifications", AsyncMock()), \
             patch.object(site_leads, "auto_create_order_drive_folder", AsyncMock()):
            async with TestClient(TestServer(app)) as http:
                ai = await (await http.post("/api/ai/chat", json={"messages": [
                    {"role": "user", "content": "Камера є в наявності?"}]})).json()
                assert ai.get("handoff") == "stock_unverified", ai
                assert "менеджер" in ai["reply"] and "Відправимо завтра" not in ai["reply"]
                resp = await http.post("/api/lead", json=order_payload)
                checkout = await resp.json()
                assert resp.status == 200, checkout
                replay = await (await http.post("/api/lead", json=order_payload)).json()
                assert replay["order_number"] == checkout["order_number"], replay
    finally:
        ai_chat.set_consultant_factory(None)
    start_arg = parse_qs(urlsplit(checkout["telegram_link"]).query)["start"][0]
    async with SessionLocal() as s:
        order = await s.scalar(select(WebOrder).where(WebOrder.order_number == checkout["order_number"]))
        inquiry = await s.scalar(select(Inquiry).where(Inquiry.web_order_id == order.id))
        oid, iid = order.id, inquiry.id

    async def prompt(field_phrase):
        assert any(isinstance(call, SendMessage) and call.chat_id == 555 and field_phrase in call.text for call in calls), sent()
        method = next(call for call in reversed(calls)
                      if isinstance(call, SendMessage) and call.chat_id == 555 and field_phrase in call.text)
        async with SessionLocal() as s:
            web_order = await s.get(WebOrder, oid)
            prompt_id = web_order.delivery["_chat_clarification"]["message"]
        return Message(message_id=prompt_id, date=now(), chat=chat, from_user=User(id=bot.id, is_bot=True, first_name="QA"),
                       text=method.text)

    await dp.feed_update(bot, message(201, text="/start " + start_arg))
    name_prompt = await prompt("прізвище")
    async with SessionLocal() as s:
        card_ids = (await s.scalars(select(InquiryEvent.owner_message_id).where(InquiryEvent.inquiry_id == iid,
                        InquiryEvent.kind == "owner_notified", InquiryEvent.owner_chat_id == 111))).all()
    assert len(card_ids) == 1, card_ids
    assert sum(isinstance(m, SendMessage) and m.chat_id == 111 and
               f"Запит №{iid}" in m.text for m in calls) == 1
    sent()
    await dp.feed_update(bot, message(202, text="Олена Тестова", reply_to_message=name_prompt))
    branch_prompt = await prompt("номер відділення")
    assert not any(isinstance(m, SendMessage) and m.chat_id == 555 and "номер телефону" in m.text for m in calls)
    sent()
    await dp.feed_update(bot, message(203, text="12", reply_to_message=name_prompt))  # stale reply ignored
    assert not sent()
    stranger = User(id=777, is_bot=False, first_name="Stranger")
    await dp.feed_update(bot, message(206, user=stranger, where=Chat(id=777, type="private"),
                                     text="88", reply_to_message=branch_prompt))
    assert not sent()
    await dp.feed_update(bot, message(207, text="20706", reply_to_message=branch_prompt))
    assert "Не вдалося" in sent("SendMessage")[0][2]
    await dp.feed_update(bot, message(208, text="12", reply_to_message=branch_prompt))
    assert any(type(m).__name__ == "EditMessageText" and m.chat_id == 111 and
               m.message_id == card_ids[0] and "Відділення №12" in m.text for m in calls)
    assert not any(isinstance(m, SendMessage) and m.chat_id == 111 for m in calls)
    sent()
    async with SessionLocal() as s:
        order, inquiry = await s.get(WebOrder, oid), await s.get(Inquiry, iid)
        assert order.customer == {"name": "Олена Тестова", "phone": "+380501234567", "email": ""}
        assert inquiry.client_name == "Олена Тестова" and inquiry.phone == "+380501234567"
        assert order.delivery["place"] == "Відділення №12" and order.delivery["_request"]["key"] == order_payload["request_id"]
        assert "_chat_clarification" not in order.delivery and order.status == "new" and float(order.subtotal) == 100
        events = (await s.scalars(select(InquiryEvent).where(InquiryEvent.inquiry_id == iid,
            InquiryEvent.kind == "delivery_detail_updated"))).all()
        assert [event.text for event in events] == ["name", "branch"]
    await dp.feed_update(bot, message(209, text="44", reply_to_message=branch_prompt))
    assert not sent()
    await asyncio.gather(press(f"inq:{iid}:take", 210), press(f"inq:{iid}:take", 211))
    out = sent()
    assert sum(k == "SendMessage" and chat_id == 555 and "взято в роботу" in txt for k, chat_id, txt in out) == 1, out
    await press(f"inq:{iid}:reply", 212)
    sent()
    await dp.feed_update(bot, message(213, user=owner, where=owner_chat, text="Умови замовлення уточню."))
    out = sent()
    assert ("CopyMessage", 555, "") in out and any(chat_id == 111 and "Надіслано клієнту" in txt for _, chat_id, txt in out), out
    await engine.dispose()
    print("PIPELINE_DISPATCH_SCENARIO_OK")


asyncio.run(main())

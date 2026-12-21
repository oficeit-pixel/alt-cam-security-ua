"""Real aiogram Dispatcher + routers + middleware with a fake Telegram session (run by test_pipeline_db.py)."""
import asyncio
import logging
import os
from datetime import datetime, timezone
from itertools import count
from unittest.mock import AsyncMock, PropertyMock, patch
from urllib.parse import parse_qs, urlsplit

os.environ.update(ADMIN_CHAT_ID="111", ADMIN_IDS="[111,222]", PIPELINE_LINK_SECRET="x", WORK_HOURS="00:00-23:59", WORK_DAYS="0,1,2,3,4,5,6", WEB_MANAGER_CHAT_ENABLED="true", WHATSAPP_MANUAL_ENABLED="true")

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.methods import AnswerCallbackQuery, CopyMessage, EditMessageText, GetFile, GetMe, SendDocument, SendMessage  # noqa: E402
from aiogram.types import Audio, CallbackQuery, Chat, Document, File, Message, MessageId, PhotoSize, Update, User, Voice  # noqa: E402
from sqlalchemy import select  # noqa: E402

from bot.config import get_settings
from pydantic import SecretStr
from bot.ai.consultant import Consultant
from bot.web import ai_chat, site_leads
from bot.db.base import SessionLocal, create_db_schema, engine  # noqa: E402
from bot.db.models import Inquiry, InquiryEvent, WebOrder
from bot.handlers import admin, auction, client_quiz, group_guide, installer, pipeline_client, pipeline_owner, service, start  # noqa: E402
from bot.pipeline import voice_draft
from bot.middlewares import captcha  # noqa: E402
from bot.middlewares.terms import TermsMiddleware  # noqa: E402

calls = []
message_ids = count(100)
send_results = {}


class FakeSession(BaseSession):
    async def make_request(self, bot, method, timeout=None):
        calls.append(method)
        if isinstance(method, SendMessage):
            result = Message(message_id=next(message_ids), date=datetime.now(timezone.utc),
                             chat=Chat(id=method.chat_id, type="private"), text=method.text)
            send_results[id(method)] = result
            return result
        if isinstance(method, GetMe):
            return User(id=bot.id, is_bot=True, first_name="Closed QA", username="altcam_qa_oficeitbot")
        if isinstance(method, GetFile):
            return File(file_id=method.file_id, file_unique_id=method.file_id, file_path="synthetic/" + method.file_id)
        if isinstance(method, SendDocument) and method.document == "ambiguous.pdf":
            raise TimeoutError("synthetic transport ambiguity")
        if isinstance(method, CopyMessage):
            if method.message_id == 1197:
                raise TimeoutError("synthetic manager delivery uncertainty")
            return MessageId(message_id=next(message_ids))
        return True

    async def stream_content(self, *args, **kwargs):
        yield b"%PDF-1.4\n%%EOF" if str(args[0] if args else kwargs.get("url", "")).endswith(".pdf") else b"not a PDF"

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
                   client_quiz.router, service.router, installer.router, auction.router, admin.router, voice_draft.router, pipeline_client.router):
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
    # Same-card manager workflow with synthetic Telegram transport and real PostgreSQL.
    from bot.pipeline import manager_workflow as mw
    from bot.pipeline import service as pipeline_service
    async with SessionLocal() as s:
        order = WebOrder(order_number="WEB-MGR-TEST", subtotal=370, status="new",
                         customer={"name": "Private Test", "phone": "+380000000001"},
                         delivery={}, items=[{"id": "yugtorg-40769", "type": "product",
                                              "name": "Synthetic product", "quantity": 2, "price": 185}])
        s.add(order)
        await s.flush()
        inquiry = await pipeline_service.create_inquiry(s, source="site_order", web_order_id=order.id, phone="+380000000001",
                                                        client_chat_id=777)
        inquiry_id, order_id = inquiry.id, order.id
        await s.commit()
    prefix = f"inq:{inquiry_id}"
    calls.clear()
    await press(prefix + ":take", 1000)
    keyboard = next(c.reply_markup for c in calls if isinstance(c, EditMessageText))
    assert {prefix + ":dialogue", prefix + ":contact"} <= {
        b.callback_data for row in keyboard.inline_keyboard for b in row}
    calls.clear()
    async with SessionLocal() as s:
        await pipeline_service.add_event(s, inquiry_id, "client_message", "client", "Synthetic client dialogue history")
        await s.commit()
    await press(prefix + ":dialogue", 10001)
    assert any(isinstance(c, SendMessage) and c.chat_id == 111 and "Synthetic client dialogue history" in c.text for c in calls)
    assert not any(isinstance(c, SendMessage) and c.chat_id == 777 for c in calls)
    async with SessionLocal() as s:
        record = await s.get(Inquiry, inquiry_id)
        record.taken_by = 222
        await s.commit()
    await dp.feed_update(bot, message(10002, user=owner, where=owner_chat, text="Synthetic stale dialog message"))
    assert not any(isinstance(c, CopyMessage) and c.chat_id == 777 for c in calls)
    async with SessionLocal() as s:
        record = await s.get(Inquiry, inquiry_id)
        record.taken_by = 111
        await s.commit()
    await press(prefix + ":contact", 1001)
    assert any(isinstance(c, AnswerCallbackQuery) and "+380000000001" in c.text for c in calls)
    unauthorized = cq.model_copy(update={"id": "other-manager", "from_user": User(id=222, is_bot=False, first_name="Other"),
                                         "data": prefix + ":supdraft:yugtorg", "message": cq.message.model_copy(update={"chat": owner_chat})})
    calls.clear()
    await dp.feed_update(bot, Update(update_id=1002, callback_query=unauthorized))
    assert any(isinstance(c, AnswerCallbackQuery) and "відповідальному" in c.text for c in calls)
    assert not any(isinstance(c, SendMessage) for c in calls)
    calls.clear()
    group = Chat(id=-10012345, type="supergroup", title="QA Managers")
    from_group = cq.model_copy(update={"id": "supplier-group", "from_user": owner,
        "data": prefix + ":supdraft:yugtorg", "message": cq.message.model_copy(update={"chat": group})})
    await dp.feed_update(bot, Update(update_id=1003, callback_query=from_group))
    await press(prefix + ":supdraft:yugtorg", 1004)
    drafts = [c for c in calls if isinstance(c, SendMessage) and "Чернетка для" in c.text]
    assert len(drafts) == 1 and drafts[0].chat_id == 111 and "40769 × 2" in drafts[0].text
    assert "+380983403034" in drafts[0].text
    assert all(x not in drafts[0].text for x in ("Private Test", "+380000000001", "370", "185"))
    email, edit, portal = (row[0] for row in drafts[0].reply_markup.inline_keyboard)
    mail = parse_qs(urlsplit(email.url).query)
    assert mail["to"] == ["trade@yugtorg.com"] and "40769 × 2" in mail["body"][0]
    assert all(x not in mail["body"][0] for x in ("Private Test", "+380000000001", "370", "185"))
    assert portal.url == "https://b2b.yugtorg.com/"
    await press(edit.callback_data, 10030)
    await press(edit.callback_data, 10031)
    assert any(isinstance(c, AnswerCallbackQuery) and "попередню дію" in c.text for c in calls)
    await dp.feed_update(bot, message(10032, user=owner, where=owner_chat, text="OTHER-40769=7"))
    assert any(isinstance(c, SendMessage) and "Не збережено" in c.text for c in calls)
    await dp.feed_update(bot, message(10033, user=owner, where=owner_chat, text="40769=3"))
    update = next(c for c in calls if isinstance(c, EditMessageText) and "40769 × 3" in c.text)
    assert update.chat_id == 111
    assert "40769 × 3" in parse_qs(urlsplit(update.reply_markup.inline_keyboard[0][0].url).query)["body"][0]
    async with SessionLocal() as s:
        row = await s.get(WebOrder, order_id)
        assert row.items[0]["quantity"] == 2
        f = await mw.Workflow().load(s, inquiry_id)
        assert f.supplier_draft_items["yugtorg"]["items"] == {"40769": 3}
        assert f.suppliers == {"yugtorg": "draft"}
    assert not any(isinstance(c, SendMessage) and c.chat_id not in {111} for c in calls)
    await press(prefix + ":supwait:yugtorg", 1005)
    await press(prefix + ":supgot:yugtorg", 1006)
    await press(prefix + ":invprep", 1007)
    assert any(isinstance(c, AnswerCallbackQuery) and "Спершу підтвердьте" in c.text for c in calls)
    calls.clear()
    await press(prefix + ":st:stock_checked", 10080)
    await press(prefix + ":ordconfirm", 1008)
    await press(prefix + ":invprep", 1009)
    await press(prefix + ":invprep", 1010)
    assert len([c for c in calls if isinstance(c, SendMessage) and c.chat_id == 111 and "WEB-MGR-TEST" in c.text]) == 1
    doc = lambda fname: Document(file_id=fname, file_unique_id=fname, file_name=fname, mime_type="application/pdf", file_size=64)
    await dp.feed_update(bot, message(1011, user=owner, where=owner_chat, document=doc("wrong.bin")))
    assert any(isinstance(c, SendMessage) and "PDF до" in c.text for c in calls)
    await dp.feed_update(bot, message(1012, user=owner, where=owner_chat, document=doc("official.pdf")))
    async with SessionLocal() as s:
        stored = await mw.Workflow().load(s, inquiry_id)
        assert stored.invoice and stored.suppliers == {"yugtorg": "received"}
        send_action = prefix + ":invsend:" + stored.invoice["key"]
    assert not any(isinstance(c, SendDocument) for c in calls)
    # Changing even a single order amount invalidates an old approved PDF.
    async with SessionLocal() as s:
        row = await s.get(WebOrder, order_id)
        row.subtotal = 372
        row.items = [{**row.items[0], "price": 186}]
        await s.commit()
    await press(send_action, 1013)
    assert not any(isinstance(c, SendDocument) for c in calls)
    await press(prefix + ":ordconfirm", 1014)
    await press(prefix + ":invprep", 1015)
    await dp.feed_update(bot, message(1016, user=owner, where=owner_chat, document=doc("official.pdf")))
    async with SessionLocal() as s:
        send_action = prefix + ":invsend:" + (await mw.Workflow().load(s, inquiry_id)).invoice["key"]
    await asyncio.gather(press(send_action, 1017), press(send_action, 1018))
    actual = [c for c in calls if isinstance(c, SendDocument)]
    assert [(c.chat_id, c.document) for c in actual] == [(777, "official.pdf")]
    async with SessionLocal() as s:
        assert (await s.get(Inquiry, inquiry_id)).status == "offer_sent"
        assert (await mw.Workflow().load(s, inquiry_id)).sent
    # An unknown Telegram send result must not cause another external send.
    async with SessionLocal() as s:
        order = WebOrder(order_number="WEB-MGR-UNCERTAIN", subtotal=70, status="new", customer={}, delivery={},
                         items=[{"id": "viatec-20", "type": "product", "name": "Test", "quantity": 1, "price": 70}])
        s.add(order)
        await s.flush()
        inquiry = await pipeline_service.create_inquiry(s, source="site_order", web_order_id=order.id, client_chat_id=778)
        inquiry_id, order_id = inquiry.id, order.id
        await s.commit()
    prefix = f"inq:{inquiry_id}"
    await press(prefix + ":take", 1020)
    await press(prefix + ":st:stock_checked", 10210)
    await press(prefix + ":ordconfirm", 1021)
    await press(prefix + ":invprep", 1022)
    await dp.feed_update(bot, message(1023, user=owner, where=owner_chat, document=doc("ambiguous.pdf")))
    async with SessionLocal() as s:
        send_action = prefix + ":invsend:" + (await mw.Workflow().load(s, inquiry_id)).invoice["key"]
    await press(send_action, 1024)
    await press(send_action, 1025)
    assert len([c for c in calls if isinstance(c, SendDocument) and c.chat_id == 778]) == 1
    async with SessionLocal() as s:
        flow = await mw.Workflow().load(s, inquiry_id)
        assert flow.attempt and not flow.sent and (await s.get(Inquiry, inquiry_id)).status == "stock_checked"

    # Voice on an existing linked order bypasses AI, preserves fields, and replies to the same card.
    from bot.pipeline import notify
    voice_user, voice_chat = User(id=4401, is_bot=False, first_name="Test"), Chat(id=4401, type="private")
    sealed_customer = {"name": "Test Delivery", "phone": "+380000000002"}
    sealed_delivery = {"method": "branch", "city": "Test City", "branch_number": "5"}
    async with SessionLocal() as session:
        web_order = WebOrder(order_number="WEB-VOICE-TEST", subtotal=10, status="new",
                             customer=sealed_customer, delivery=sealed_delivery,
                             items=[{"id": "viatec-20", "name": "Test", "quantity": 1, "price": 10}])
        session.add(web_order)
        await session.flush()
        current = await pipeline_service.create_inquiry(session, source="site_order", web_order_id=web_order.id,
                                                        client_tg_id=4401, client_chat_id=4401)
        vid, oid = current.id, web_order.id
        await notify.send_owner_card(bot, session, current)
        card_id = await session.scalar(select(InquiryEvent.owner_message_id).where(
            InquiryEvent.inquiry_id == vid, InquiryEvent.kind == "owner_notified"))
        await session.commit()
    calls.clear()
    allowed_voice = Voice(file_id="voice-file", file_unique_id="voice-unique", duration=6)
    incoming = message(1190, user=voice_user, where=voice_chat, voice=allowed_voice,
                       caption="Контакт: НЕ ПРИЙМАТИ ЯК НОВУ АДРЕСУ")
    with patch.object(type(get_settings()), "ai_active", new_callable=PropertyMock, return_value=True), \
            patch("bot.ai.runtime.respond", new_callable=AsyncMock) as ai:
        await asyncio.gather(dp.feed_update(bot, incoming), dp.feed_update(bot, incoming))
        await dp.feed_update(bot, incoming)
        ai.assert_not_awaited()
    assert not any(isinstance(c, GetFile) for c in calls)
    copies = [c for c in calls if isinstance(c, CopyMessage)]
    assert len(copies) == 1 and copies[0].reply_parameters.message_id == card_id
    assert len([c for c in calls if isinstance(c, SendMessage) and c.chat_id == 4401
                and "передано менеджеру" in c.text]) == 1
    assert not any(isinstance(c, SendMessage) and c.chat_id == 111 for c in calls)
    async with SessionLocal() as session:
        assert list(await session.scalars(select(Inquiry.id).where(Inquiry.client_tg_id == 4401))) == [vid]
        saved = await session.get(WebOrder, oid)
        assert saved.customer == sealed_customer and saved.delivery == sealed_delivery
        events = (await session.scalars(select(InquiryEvent).where(InquiryEvent.inquiry_id == vid))).all()
        assert sum(e.kind == "voice_intake" for e in events) == sum(e.kind == "owner_copy" for e in events) == 1
        assert not any(e.kind == "client_message" for e in events)
    # Audio attachments also create exactly one inquiry/card if first and are never downloaded.
    calls.clear()
    first_user, first_chat = User(id=4402, is_bot=False, first_name="Test"), Chat(id=4402, type="private")
    audio = Audio(file_id="audio-file", file_unique_id="audio-unique", duration=7)
    initial = message(1195, user=first_user, where=first_chat, audio=audio)
    await asyncio.gather(dp.feed_update(bot, initial), dp.feed_update(bot, initial))
    assert len([c for c in calls if isinstance(c, SendMessage) and c.chat_id == 111]) == 1
    assert len([c for c in calls if isinstance(c, CopyMessage)]) == 1
    calls.clear()
    failed = message(1197, user=voice_user, where=voice_chat, voice=allowed_voice)
    await dp.feed_update(bot, failed)
    await dp.feed_update(bot, failed)
    assert len([c for c in calls if isinstance(c, CopyMessage)]) == 1
    assert len([c for c in calls if isinstance(c, SendMessage) and c.chat_id == 4401
                and "не вдалося підтвердити" in c.text]) == 1

    # A dedicated QA switch is required, even if API settings were populated accidentally.
    with patch.object(get_settings(), "voice_qa_chat_id", 4401), \
         patch.object(get_settings(), "voice_qa_cf_account", "a"*32), \
         patch.object(get_settings(), "voice_qa_cf_token", SecretStr("test-not-a-key")):
        assert not voice_draft.enabled(incoming.message)

    # Editable transcript: explicit per-message opt-in; no AI, order writes or duplicate output.
    calls.clear()
    settings = get_settings()
    qa_user = await bot.me()
    qa_voice = Voice(file_id="synthetic-review-file", file_unique_id="synthetic-review", duration=6, file_size=6000)
    qa_input = message(1300, user=voice_user, where=voice_chat, voice=qa_voice)

    def latest_to(chat_id):
        method = next(c for c in reversed(calls) if isinstance(c, SendMessage) and c.chat_id == chat_id)
        return method, send_results[id(method)].model_copy(update={"from_user": qa_user})

    async def voice_press(i, data, target, who=voice_user):
        return await dp.feed_update(bot, Update(update_id=i, callback_query=CallbackQuery(
            id=str(i), from_user=who, chat_instance="voice-test", data=data, message=target,
        )))

    def payload(method, action):
        return next(btn.callback_data for line in method.reply_markup.inline_keyboard for btn in line
                    if btn.callback_data.endswith(":" + action))

    with patch.object(settings, "voice_qa_only", True), patch.object(settings, "voice_qa_chat_id", 4401), patch.object(settings, "voice_qa_cf_account", "a"*32), \
            patch.object(settings, "voice_qa_cf_token", SecretStr("test-not-a-key")), \
            patch("bot.pipeline.voice_cloudflare.transcribe", new_callable=AsyncMock) as asr, \
            patch("bot.ai.runtime.respond", new_callable=AsyncMock) as ai:
        asr.return_value = "Артикул 4769, дві штуки."
        await dp.feed_update(bot, qa_input)
        await dp.feed_update(bot, qa_input)
        asr.assert_not_awaited()
        consent, consent_msg = latest_to(4401)
        assert "передано Cloudflare" in consent.text and consent.reply_parameters.message_id == 1300
        consent_msg = consent_msg.model_copy(update={"reply_to_message": qa_input.message})
        accept = payload(consent, "start")
        assert len([c for c in calls if isinstance(c, CopyMessage)]) == 1
        await voice_press(1301, accept, consent_msg, who=client)
        asr.assert_not_awaited()
        await asyncio.gather(voice_press(1302, accept, consent_msg), voice_press(1303, accept, consent_msg))
        asr.assert_awaited_once()
        draft, draft_msg = latest_to(4401)
        assert "4769" in draft.text and "Чернетка" in draft.text
        assert not any(isinstance(c, SendMessage) and c.chat_id == 111 for c in calls)
        await voice_press(1304, payload(draft, "edit"), draft_msg)
        _, edit_msg = latest_to(4401)
        assert edit_msg.text.startswith(voice_draft.MARKER)
        await voice_press(1305, payload(draft, "confirm"), draft_msg)  # disallow old revision while editing
        edit = message(1306, user=voice_user, where=voice_chat, reply_to_message=edit_msg,
                       text="Артикул 40769, дві штуки. <не HTML>")
        await dp.feed_update(bot, edit)
        corrected, corrected_msg = latest_to(4401)
        assert "40769" in corrected.text and corrected.parse_mode is None
        await dp.feed_update(bot, edit)
        await voice_press(1307, payload(draft, "confirm"), draft_msg)  # stale revision after editing
        confirm = payload(corrected, "confirm")
        await asyncio.gather(voice_press(1308, confirm, corrected_msg), voice_press(1309, confirm, corrected_msg))
        await voice_press(1310, confirm, corrected_msg)
        result, _ = latest_to(111)
        assert "Артикул 40769, дві штуки." in result.text and result.parse_mode is None
        async with SessionLocal() as s:
            original_id = await s.scalar(select(InquiryEvent.owner_message_id).where(
                InquiryEvent.inquiry_id == vid, InquiryEvent.kind == "owner_copy",
            ).order_by(InquiryEvent.id.desc()).limit(1))
            assert result.reply_parameters.message_id == original_id
            assert len((await s.scalars(select(InquiryEvent.id).where(
                InquiryEvent.inquiry_id == vid, InquiryEvent.kind == "voice_confirmed",
            ))).all()) == 1
            order = await s.get(WebOrder, oid)
            assert order.customer == sealed_customer and order.delivery == sealed_delivery
            assert order.items[0]["quantity"] == 1
        assert len([c for c in calls if isinstance(c, SendMessage) and c.chat_id == 111]) == 1
        ai.assert_not_awaited()

        # An unrecognizable clip does not create a draft. A different account gets original-only intake.
        asr.return_value = ""
        silent = message(1311, user=voice_user, where=voice_chat, voice=qa_voice)
        await dp.feed_update(bot, silent)
        consent, consent_msg = latest_to(4401)
        consent_msg = consent_msg.model_copy(update={"reply_to_message": silent.message})
        await voice_press(1312, payload(consent, "start"), consent_msg)
        fallback, _ = latest_to(4401)
        assert "Не вдалося надійно" in fallback.text and not fallback.reply_markup
        await dp.feed_update(bot, message(1313, user=first_user, where=first_chat, voice=qa_voice))
        fallback, _ = latest_to(4402)
        assert "не розшифровуємо" in fallback.text
        assert asr.await_count == 2
        with patch.object(voice_draft, "QA_SECONDS_PER_UTC_DAY", 12):
            over = message(1314, user=voice_user, where=voice_chat, voice=qa_voice)
            await dp.feed_update(bot, over)
            consent, consent_msg = latest_to(4401)
            consent_msg = consent_msg.model_copy(update={"reply_to_message": over.message})
            await voice_press(1315, payload(consent, "start"), consent_msg)
            assert asr.await_count == 2
            assert any(isinstance(c, AnswerCallbackQuery) and c.text and "Ліміт" in c.text for c in calls)
        ai.assert_not_awaited()

    from bot.web.web_channels import register as register_web_channels
    from bot.pipeline import web_channels
    from bot.db.models import WebChatThread
    app = web.Application()
    app["bot"], app["rate_limits"] = bot, {}
    register_web_channels(app)
    async with TestClient(TestServer(app)) as browser:
        first = await (await browser.post("/api/web-chat/start")).json()
        second = await (await browser.post("/api/web-chat/start")).json()
        assert first["token"] != second["token"]
        a = {"Authorization": "Bearer " + first["token"]}
        b = {"Authorization": "Bearer " + second["token"]}
        assert (await browser.get("/api/web-chat/inbox?token=" + first["token"])).status == 401
        async with SessionLocal() as db:
            assert not await db.scalar(select(Inquiry.id).where(Inquiry.source == "web_chat"))
        calls.clear()
        send_body = {"message":"Synthetic website inquiry","request_id":"same-test-message-201000"}
        responses = await asyncio.gather(*(browser.post("/api/web-chat/messages", json=send_body, headers=a) for _ in range(2)))
        assert {r.status for r in responses} == {200}
        assert len([m for m in calls if isinstance(m, SendMessage) and m.chat_id == 111]) == 1
        assert not (await (await browser.get("/api/web-chat/inbox", headers=b)).json())["messages"]
        async with SessionLocal() as db:
            q = await db.scalar(select(Inquiry).where(Inquiry.source == "web_chat"))
            tid = await db.scalar(select(WebChatThread.id).where(WebChatThread.inquiry_id == q.id))
            q.phone = "+12025550111"  # legacy telephone is not WA consent
            t = await db.get(WebChatThread, tid)
            t.whatsapp_phone = "+12025550122"  # even separate unconsented value cannot create draft
            wid = q.id
            await db.commit()
        calls.clear()
        await press(f"inq:{wid}:take", 3010)
        assert any(isinstance(m, EditMessageText) and any(b.callback_data == f"inq:{wid}:webreply"
            for row in m.reply_markup.inline_keyboard for b in row) for m in calls)
        ignored = [b.callback_data for m in calls if isinstance(m, EditMessageText)
                   for row in m.reply_markup.inline_keyboard for b in row]
        assert f"inq:{wid}:wadraft" not in ignored
        calls.clear()
        await press(f"inq:{wid}:wadraft", 3011)
        assert not any(isinstance(m, SendMessage) for m in calls)

        bad = await browser.post("/api/web-chat/whatsapp", json={"phone":"+12025550123"}, headers=a)
        assert bad.status == 400
        bad = await browser.post("/api/web-chat/whatsapp", json={"consent":True,"phone":"123"}, headers=a)
        assert bad.status == 400
        shaped = await browser.post("/api/web-chat/whatsapp", json={"consent":True,"phone":"+12025550123"}, headers=b)
        assert shaped.status == 409
        calls.clear()
        accepted = await browser.post("/api/web-chat/whatsapp", json={"consent":True,"phone":"+1 202-555-0123"}, headers=a)
        assert accepted.status == 200
        assert all("+12025550123" not in str(getattr(m,"text","")) for m in calls)
        inbox_body = await (await browser.get("/api/web-chat/inbox", headers=a)).json()
        assert inbox_body["whatsapp_opted_in"] and inbox_body["whatsapp_url"] is None
        assert "+12025550123" not in str(inbox_body)
        with patch.dict(os.environ, {"WHATSAPP_COMPANY_E164":"+12025550107","WHATSAPP_COMPANY_VERIFIED":"true"}):
            get_settings.cache_clear()
            seeded = await (await browser.get("/api/web-chat/inbox", headers=a)).json()
            u = urlsplit(seeded["whatsapp_url"])
            assert u.hostname == "wa.me" and u.path == "/12025550107"
            assert web_channels.REF.fullmatch(parse_qs(u.query)["text"][0])
            assert "+12025550123" not in seeded["whatsapp_url"] and "Synthetic" not in seeded["whatsapp_url"]
            get_settings.cache_clear()
        get_settings.cache_clear()

        other = User(id=222,is_bot=False,first_name="Other")
        mgr_group = Chat(id=-9990100,type="supergroup")
        fake_card=Message(message_id=44000,date=now(),chat=mgr_group,text="Synthetic")
        cb = CallbackQuery(id="web-draft-other",from_user=other,chat_instance="qa",data=f"inq:{wid}:wadraft",message=fake_card)
        calls.clear()
        await dp.feed_update(bot, Update(update_id=3012, callback_query=cb))
        assert not any(isinstance(m, SendMessage) for m in calls)
        actual = cb.model_copy(update={"id":"web-draft-owner","from_user":owner})
        calls.clear()
        async with SessionLocal() as db:
            before = (await db.get(Inquiry,wid)).status
        await dp.feed_update(bot, Update(update_id=3013, callback_query=actual))
        await dp.feed_update(bot, Update(update_id=3113, callback_query=actual.model_copy(update={"id":"repeat-qa-wa-draft"})))
        drafts = [c for c in calls if isinstance(c, SendMessage)]
        assert len(drafts) == 1 and drafts[0].chat_id == 111 and drafts[0].protect_content
        assert "+12025550123" in drafts[0].text and "нічого не надіслано" in drafts[0].text
        async with SessionLocal() as db:
            assert (await db.get(Inquiry,wid)).status == before
        revoked = await browser.post("/api/web-chat/whatsapp", json={"consent":False}, headers=a)
        assert revoked.status == 200
        calls.clear()
        await dp.feed_update(bot, Update(update_id=3014, callback_query=actual.model_copy(update={"id":"after-optout"})))
        assert not any(isinstance(m, SendMessage) for m in calls)
        async with SessionLocal() as db:
            t = await db.get(WebChatThread, tid)
            assert t.whatsapp_phone is None and t.whatsapp_consented_at is None

        calls.clear()
        await press(f"inq:{wid}:webreply", 3020)
        reply = message(3021,user=owner,where=owner_chat,text="Synthetic web reply")
        await asyncio.gather(dp.feed_update(bot,reply),dp.feed_update(bot,reply))
        rows = (await (await browser.get("/api/web-chat/inbox", headers=a)).json())["messages"]
        assert [r["role"] for r in rows] == ["user","manager"] and rows[-1]["text"] == "Synthetic web reply"
        assert not (await (await browser.get("/api/web-chat/inbox", headers=b)).json())["messages"]

        assert (await browser.post("/api/web-chat/telegram", json={"consent":False}, headers=a)).status == 400
        link = await (await browser.post("/api/web-chat/telegram", json={"consent":True}, headers=a)).json()
        code = parse_qs(urlsplit(link["url"]).query)["start"][0]
        who, private = User(id=7999,is_bot=False,first_name="Test"),Chat(id=7999,type="private")
        await dp.feed_update(bot,message(3022,user=who,where=private,text="/start "+code))
        await dp.feed_update(bot,message(3023,user=who,where=private,text="/start "+code))
        async with SessionLocal() as db:
            assert (await db.get(Inquiry,wid)).client_chat_id == who.id
            assert len((await db.scalars(select(InquiryEvent.id).where(
                InquiryEvent.inquiry_id == wid, InquiryEvent.kind == "web_tg_bound"))).all()) == 1
        assert (await (await browser.get("/api/web-chat/inbox", headers=a)).json())["telegram_linked"]
        assert not (await (await browser.get("/api/web-chat/inbox", headers=b)).json())["telegram_linked"]

    # The public checkout keeps the original browser inquiry, and clarifies only missing fields.
    app = web.Application()
    app.update(rate_limits={}, logger=logging.getLogger("qa-web-delivery"), bot=bot)
    app.router.add_post("/api/lead", site_leads.api_lead)
    register_web_channels(app)
    with patch.object(site_leads, "_feed_catalog", return_value={"qa-sku": ("Тестова камера", 100)}), \
         patch.object(site_leads, "_post_order_notifications", AsyncMock()) as emails, \
         patch.object(site_leads, "auto_create_order_drive_folder", AsyncMock()) as folders:
        async with TestClient(TestServer(app)) as browser:
            start_web = await (await browser.post("/api/web-chat/start")).json()
            another = await (await browser.post("/api/web-chat/start")).json()
            origin = {"Origin": "https://alt-cam.net.ua"}
            a = {**origin, "Authorization": "Bearer " + start_web["token"]}
            b = {**origin, "Authorization": "Bearer " + another["token"]}
            assert (await browser.post("/api/web-chat/messages", headers=a, json={
                "message":"Synthetic order conversation", "request_id":"before-web-order-0001"})).status == 200
            calls.clear()
            payload = {"name":"Олена","phone":"05012","source_form":"cart",
                "request_id":"b7"*16,"cart":[{"id":"qa-sku","quantity":2}],
                "delivery":{"type":"branch","city":"Тестове місто","place":""}}
            assert (await browser.post("/api/lead", headers=origin, json=payload)).status == 400
            assert (await browser.post("/api/lead", headers={**a, "Authorization": "Bearer " + "x"*43},
                                       json=payload)).status == 422
            response = await browser.post("/api/lead", headers=a, json=payload)
            order_result = await response.json()
            assert response.status == 200 and order_result["web_chat_linked"], order_result
            assert "telegram_link" not in order_result
            replay = await (await browser.post("/api/lead", headers=a, json=payload)).json()
            assert replay == order_result
            assert (await browser.post("/api/lead", headers=b, json={**payload,"request_id":"c8"*16,
                "phone":"0501234567"})).status == 200  # independent thread may create its own order.
            assert (await (await browser.get("/api/web-chat/inbox", headers=b)).json())["messages"][0]["role"] == "system"
            calls.clear()
            async def ask(headers):
                return (await (await browser.get("/api/web-chat/inbox",headers=headers)).json())["delivery_question"]
            async def answer(field,value,headers=a):
                return (await browser.post("/api/web-chat/delivery",headers=headers,
                    json={"field":field,"answer":value})).status
            assert (await ask(a))["field"] == "name"
            assert (await ask(b))["field"] == "name"
            assert await answer("phone","0501234567") == 409
            assert await answer("name","Олена") == 422
            results=await asyncio.gather(answer("name","Олена Тестова"),answer("name","Інша Особа"))
            assert sorted(results)==[200,409]
            assert (await ask(a))["field"] == "phone"
            assert await answer("phone","05012") == 422
            assert await answer("phone","0501234567") == 200
            assert (await ask(a))["field"] == "branch"  # city was supplied already.
            assert await answer("branch","20706") == 422
            assert await answer("branch","12") == 200
            assert await ask(a) is None and (await ask(b))["field"] == "name"
            history = await (await browser.get("/api/web-chat/inbox",headers=a)).json()
            assert "Synthetic order conversation" in str(history) and "0501234567" not in str(history)
            assert "Дані доставки збережено" in history["messages"][-1]["text"]
            assert not any(isinstance(c, SendMessage) for c in calls), sent()
            assert len([c for c in calls if isinstance(c, EditMessageText)]) == 3
            assert not emails.called and not folders.called
            async with SessionLocal() as db:
                saved = await db.scalar(select(WebOrder).where(WebOrder.order_number==order_result["order_number"]))
                assert saved.customer["name"] in {"Олена Тестова","Інша Особа"} and saved.customer["phone"] == "+380501234567"
                assert saved.delivery["city"] == "Тестове місто" and saved.delivery["place"] == "Відділення №12"
                assert saved.status == "new" and saved.items[0]["quantity"] == 2 and float(saved.subtotal) == 200
                inquiries = (await db.scalars(select(Inquiry).where(Inquiry.web_order_id==saved.id))).all()
                assert len(inquiries)==1 and inquiries[0].source=="web_chat"
                event_rows = (await db.scalars(select(InquiryEvent).where(InquiryEvent.inquiry_id==inquiries[0].id,
                    InquiryEvent.kind=="delivery_detail_updated").order_by(InquiryEvent.id))).all()
                assert [e.text for e in event_rows] == ["name","phone","branch"]

    await engine.dispose()
    print("PIPELINE_DISPATCH_SCENARIO_OK")


asyncio.run(main())

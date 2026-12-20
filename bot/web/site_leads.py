import asyncio
import csv
import re
from functools import lru_cache
from html import escape
from datetime import datetime, timedelta, timezone
from pathlib import Path
from secrets import token_hex
from time import monotonic
from typing import Any

from aiohttp import ClientSession, ClientTimeout, web
from aiogram import Bot
from sqlalchemy import select, text

from bot.db.base import SessionLocal, engine
from bot.db.models import AdminAuditLog, AnalyticsEvent, Inquiry, PriceOverride, WebOrder
from bot.integrations.order_fulfillment import auto_create_order_drive_folder
from bot.pipeline.capture import capture_site_lead, capture_site_order
from bot.pipeline import order_details, web_channels as channels
from bot.web.ai_chat import register_ai_chat_routes
from bot.web.web_channels import card as browser_order_card, register as register_web_channels, secret as browser_bearer
from bot.web.shop_admin import register_shop_admin_routes

from bot.config import get_settings
from bot.web.lead_store import normalize_lead, save_lead, deliver_lead, pending_lead_ids
from bot.web.lead_api import normalize_api_lead
from bot.web.order_pricing import installation_quote
from bot.web.request_identity import request_identity, existing_request, RequestConflict


SERVICE_CATALOG = {
    "service-survey": ("Обстеження та проєктування", 0.0),
    "service-video": ("Монтаж системи відеоспостереження", 0.0),
    "service-intercom-analog": ("Аналоговий відеодомофон", 0.0),
    "service-intercom-ip": ("IP-домофон зі смартфоном", 0.0),
    "service-access": ("Контроль доступу на двері або ворота", 0.0),
    "service-ajax": ("Монтаж Ajax під ключ", 0.0),
    "service-cabling": ("Прокладання кабелю та комутація", 0.0),
    "service-network": ("Мережа, Wi‑Fi міст і серверна шафа", 0.0),
    "service-power": ("Резервне живлення систем безпеки", 0.0),
    "service-support": ("Діагностика та технічний супровід", 0.0),
}

PHONE_PATTERN = re.compile(r"^\+?[0-9()\s-]{7,24}$")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@lru_cache(maxsize=1)
def _feed_catalog() -> dict[str, tuple[str, float]]:
    feed_path = Path(__file__).resolve().parents[2] / "feeds" / "meta-catalog.csv"
    result: dict[str, tuple[str, float]] = {}
    with feed_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            product_id = str(row.get("id") or "").strip()
            price_text = str(row.get("price") or "0").split()[0].replace(",", ".")
            try:
                price = float(price_text)
            except ValueError:
                continue
            if product_id and price >= 0:
                result[product_id] = (_clean(row.get("title"), product_id)[:240], price)
    return result


def _cors_headers(request: web.Request | None = None) -> dict[str, str]:
    settings = get_settings()
    configured_origin = settings.site_public_origin.rstrip("/")
    allowed_origins = {
        configured_origin,
        "https://oficeit-pixel.github.io",
        "http://alt-cam.net.ua",
        "https://alt-cam.net.ua",
        "http://www.alt-cam.net.ua",
        "https://www.alt-cam.net.ua",
    }
    request_origin = (request.headers.get("Origin") if request else None) or ""
    response_origin = request_origin.rstrip("/") if request_origin.rstrip("/") in allowed_origins else configured_origin
    return {
        "Access-Control-Allow-Origin": response_origin,
        "Access-Control-Allow-Methods": "GET, POST, PATCH, PUT, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization",
        "Access-Control-Max-Age": "86400",
        "Vary": "Origin",
    }


def _clean(value: Any, fallback: str = "Не вказано") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text or fallback


def _rate_limited(request: web.Request, limit: int = 10, window: int = 60) -> bool:
    key = request.remote or "unknown"
    now = monotonic()
    if len(request.app["rate_limits"]) > 10000:
        request.app["rate_limits"] = {ip: values for ip, values in request.app["rate_limits"].items()
                                     if values and now - values[-1] < window}
        if len(request.app["rate_limits"]) > 10000 and key not in request.app["rate_limits"]:
            return True
    attempts = [stamp for stamp in request.app["rate_limits"].get(key, []) if now - stamp < window]
    request.app["rate_limits"][key] = attempts
    if len(attempts) >= limit:
        return True
    attempts.append(now)
    return False


async def _post_order_notifications(
    app: web.Application,
    *,
    order_number: str,
    customer: dict[str, str],
    delivery: dict[str, str],
    items: list[dict[str, Any]],
    subtotal: float,
) -> bool:
    settings = get_settings()
    if not settings.email_relay_url or not settings.email_relay_secret:
        app["logger"].warning(
            "order_notifications_not_configured order=%s", order_number
        )
        return False

    item_lines = [
        f"{index}. {item['name']} × {item['quantity']} — "
        f"{item['price'] * item['quantity']:.2f} ₴"
        for index, item in enumerate(items, 1)
    ]
    delivery_label = _clean(delivery.get("label") or delivery.get("type"), "Не вказано")
    city = _clean(delivery.get("city"), "Не вказано")
    place = _clean(delivery.get("place"), "")
    order_details = "\n".join(item_lines)
    email_text = "\n".join([
        f"Нове замовлення {order_number}",
        "",
        f"Клієнт: {customer['name']}",
        f"Телефон: {customer['phone']}",
        f"Email: {_clean(customer.get('email'), 'Не вказано')}",
        f"Місто: {city}",
        f"Доставка: {delivery_label}",
        f"Відділення / адреса: {place}",
        "",
        "Позиції:",
        order_details,
        "",
        f"Відома сума: {subtotal:.2f} ₴" + (" + за розрахунком" if delivery.get("price_breakdown", {}).get("quote_required") else ""),
    ])
    payloads = [
        {
            "name": customer["name"],
            "phone": customer["phone"],
            "city": city,
            "type": "Замовлення з сайту",
            "object": order_number,
            "cameras": str(sum(int(item["quantity"]) for item in items)),
            "comment": email_text,
            "source": "Сайт / кошик",
        },
        {
            "kind": "email",
            "secret": settings.email_relay_secret,
            "recipient": settings.admin_web_email,
            "subject": f"Нове замовлення ALT-CAM {order_number}",
            "text": email_text,
        },
    ]

    timeout = ClientTimeout(total=20)
    sent = True
    async with ClientSession(timeout=timeout) as client:
        for index, payload in enumerate(payloads):
            channel = "sheets" if index == 0 else "email"
            try:
                async with client.post(settings.email_relay_url, json=payload) as response:
                    result = await response.json(content_type=None)
                    if response.status >= 400 or result.get("status") != "success":
                        raise RuntimeError(
                            f"relay_status={response.status} result={result.get('status')}"
                        )
            except Exception as exc:
                sent = False
                app["logger"].exception(
                    "order_notification_failed order=%s channel=%s error=%s",
                    order_number,
                    channel,
                    exc,
                )
            else:
                app["logger"].info(
                    "order_notification_sent order=%s channel=%s",
                    order_number,
                    channel,
                )
    return sent


async def _backfill_latest_order_notification(app: web.Application) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    async with SessionLocal() as session:
        order = await session.scalar(
            select(WebOrder)
            .where(WebOrder.created_at >= cutoff)
            .order_by(WebOrder.created_at.desc())
            .limit(1)
        )
        if order is None:
            return
        already_sent = await session.scalar(
            select(AdminAuditLog.id).where(
                AdminAuditLog.action == "order_notification_backfill",
                AdminAuditLog.entity_type == "web_order",
                AdminAuditLog.entity_id == order.order_number,
            )
        )
        if already_sent:
            return

        sent = await _post_order_notifications(
            app,
            order_number=order.order_number,
            customer=order.customer or {},
            delivery=order.delivery or {},
            items=order.items or [],
            subtotal=float(order.subtotal or 0),
        )
        if not sent:
            return
        session.add(
            AdminAuditLog(
                admin_email="system@alt-cam.net.ua",
                action="order_notification_backfill",
                entity_type="web_order",
                entity_id=order.order_number,
                details={"channels": ["sheets", "email"]},
            )
        )
        await session.commit()
        app["logger"].info("order_notification_backfilled order=%s", order.order_number)


def _lead_text(payload: dict[str, Any]) -> str:
    lead_type = _clean(payload.get("type"))
    nested = payload.get("client") if isinstance(payload.get("client"), dict) else {}
    client = {key: nested.get(key, payload.get(key)) for key in ("name", "phone", "email", "date", "comment", "telegram")}
    quote = payload.get("quote") if isinstance(payload.get("quote"), dict) else {}
    message = _clean(payload.get("message") or "\n".join(f"{key}: {payload[key]}" for key in ("object", "cameras", "nightVision", "phoneView", "technicalNote") if payload.get(key) is not None))
    source = _clean(payload.get("source"))

    lines = [
        "<b>Нова заявка з сайту ALT-CAM</b>",
        "",
        f"Тип: <b>{escape(lead_type)}</b>",
        f"Джерело: {escape(source)}",
    ]

    if client:
        lines.extend(
            [
                "",
                "<b>Клієнт</b>",
                f"Ім'я: <b>{escape(_clean(client.get('name')))}</b>",
                f"Телефон: <code>{escape(_clean(client.get('phone')))}</code>",
                f"Email: {escape(_clean(client.get('email')))}",
                f"Telegram: {escape(_clean(client.get('telegram')))}",
                f"Бажана дата: {escape(_clean(client.get('date')))}",
                f"Коментар: {escape(_clean(client.get('comment')))}",
            ]
        )

    if quote:
        lines.extend(
            [
                "",
                "<b>Розрахунок</b>",
                f"Напрямок: <b>{escape(_clean(quote.get('type')))}</b>",
                f"Сума: <b>{escape(_clean(quote.get('total')))} грн</b>",
                f"Знижка: {escape(_clean(quote.get('discount')))} грн",
                f"Завдаток: {escape(_clean(quote.get('deposit')))} грн",
            ]
        )

    lines.extend(["", "<b>Деталі з калькулятора</b>", f"<pre>{escape(message)}</pre>"])
    return "\n".join(lines)


async def site_lead_options(_: web.Request) -> web.Response:
    return web.Response(status=204, headers=_cors_headers())


async def api_lead(request: web.Request) -> web.Response:
    if _rate_limited(request):
        return web.json_response({"ok": False, "error": "rate_limited"}, status=429, headers=_cors_headers(request))
    try:
        raw = await request.json()
        payload = normalize_api_lead(raw, allow_cart_clarification=bool(_order_browser_secret(request)))
    except (ValueError, TypeError, RecursionError):
        return web.json_response({"ok": False, "error": "invalid_lead"}, status=400, headers=_cors_headers(request))
    request["validated_lead"] = payload
    if payload["source_form"] == "cart":
        # Keep authoritative pricing, checkout authentication and order pipeline.
        request["lead_payload"] = {
            "customer": payload["client"], "items": raw.get("cart", []),
            "delivery": raw.get("delivery", {}), "consultation": raw.get("consultation"),
            "needs_installation": raw.get("needs_installation", False),
            "installation": raw.get("installation"),
            **({"request_id": raw["request_id"]} if "request_id" in raw else {}),
        }
        return await create_order(request)
    request["lead_payload"] = payload
    return await site_lead(request)


async def site_lead(request: web.Request) -> web.Response:
    if "validated_lead" not in request and _rate_limited(request):
        return web.json_response({"ok": False, "error": "rate_limited"}, status=429, headers=_cors_headers())
    try:
        payload = request["lead_payload"] if "lead_payload" in request else await request.json()
    except Exception:
        return web.json_response(
            {"ok": False, "error": "invalid_json"},
            status=400,
            headers=_cors_headers(),
        )

    try:
        payload = normalize_lead(payload)
    except ValueError as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=400, headers=_cors_headers(request))
    try:
        lead_id = await asyncio.wait_for(save_lead(payload, request.remote), timeout=10)
    except RequestConflict:
        return web.json_response({"ok": False, "error": "request_id_conflict"}, status=409, headers=_cors_headers(request))
    except Exception as exc:
        request.app["logger"].warning("Lead save failed (%s)", type(exc).__name__)
        return web.json_response({"ok": False, "error": "temporarily_unavailable"}, status=503, headers=_cors_headers(request))
    try:
        await asyncio.wait_for(_deliver_saved_lead(request.app, lead_id), timeout=25)
    except Exception as exc:
        request.app["logger"].warning("Lead notification pending id=%s (%s)", lead_id, type(exc).__name__)
    result = {"ok": True, "id": lead_id}
    try:
        telegram_link = await asyncio.wait_for(capture_site_lead(request.app["bot"], lead_id, payload), timeout=15)
    except Exception as exc:
        telegram_link = None
        request.app["logger"].warning("Lead pipeline capture failed id=%s (%s)", lead_id, type(exc).__name__)
    if telegram_link:
        result["telegram_link"] = telegram_link
    return web.json_response(result, headers=_cors_headers(request))


async def _deliver_saved_lead(app, lead_id):
    from html import unescape
    settings = get_settings()
    # With the pipeline on, the owner gets an actionable card instead (see bot/pipeline/capture.py);
    # the plain-text copy goes only to the archive group.
    targets = [settings.admin_chat_id] if settings.admin_chat_id and not settings.pipeline_enabled else []
    if settings.site_lead_group_id and settings.site_lead_group_id not in targets:
        targets.append(settings.site_lead_group_id)
    def render(payload):
        text = unescape(re.sub(r"</?(?:b|code|pre)>", "", _lead_text(payload)))
        return (f"Заявка №{lead_id}\n" + text)[:4000]
    await deliver_lead(lead_id, app["bot"], targets, render)


async def _lead_retry_context(app):
    async def retry():
        while True:
            try:
                ids = await asyncio.wait_for(pending_lead_ids(), timeout=10)
                for lead_id in ids:
                    await asyncio.wait_for(_deliver_saved_lead(app, lead_id), timeout=30)
            except Exception as exc:
                app["logger"].warning("Lead retry deferred (%s)", type(exc).__name__)
            await asyncio.sleep(300)
    task = asyncio.create_task(retry())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def api_options(_: web.Request) -> web.Response:
    return web.Response(status=204, headers=_cors_headers())


async def catalog_prices(_: web.Request) -> web.Response:
    async with SessionLocal() as session:
        rows = (await session.scalars(select(PriceOverride).where(PriceOverride.enabled.is_(True)))).all()
    return web.json_response({row.product_id: float(row.price_uah) for row in rows}, headers=_cors_headers())


async def analytics(request: web.Request) -> web.Response:
    if _rate_limited(request, limit=120, window=60):
        return web.json_response({"ok": False, "error": "rate_limited"}, status=429, headers=_cors_headers())
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400, headers=_cors_headers())
    event = _clean(payload.get("event"), "unknown")[:64]
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    if len(str(data)) > 4096:
        data = {}
    async with SessionLocal() as session:
        session.add(AnalyticsEvent(event=event, session_id=_clean(payload.get("session_id"), "")[:128] or None, page=_clean(payload.get("page"), "")[:255] or None, data=data))
        await session.commit()
    request.app["logger"].info("catalog_event event=%s", event)
    return web.json_response({"ok": True}, headers=_cors_headers())


def _order_browser_secret(request):
    incoming = getattr(request, "headers", {})
    origin = incoming.get("Origin")
    if not channels.enabled() or not origin or origin != _cors_headers(request)["Access-Control-Allow-Origin"]:
        return ""
    return browser_bearer(request)


async def _replayed_order_response(request, order, payload):
    result = {"ok": True, "order_number": order.order_number}
    async with SessionLocal() as session:
        bound_id = await session.scalar(select(Inquiry.id).where(
            Inquiry.source == channels.WEB_SOURCE, Inquiry.web_order_id == order.id).limit(1))
        if bound_id:
            token = _order_browser_secret(request)
            thread = await channels.auth(session, token) if token else None
            if not thread or thread.inquiry_id != bound_id:
                return web.json_response({"ok": False, "error": "checkout_thread_required"}, status=409,
                                         headers=_cors_headers(request))
            result["web_chat_linked"] = True
            return web.json_response(result, headers=_cors_headers(request))
    try:
        from bot.pipeline.checkout import verified_context
        context = verified_context(payload.get("consultation"), get_settings().bot_token)
        link = await asyncio.wait_for(capture_site_order(request.app["bot"], order, context=context), timeout=15)
        if link:
            result["telegram_link"] = link
    except Exception as exc:
        request.app["logger"].warning("Order replay capture pending (%s)", type(exc).__name__)
    return web.json_response(result, headers=_cors_headers(request))


async def create_order(request: web.Request) -> web.Response:
    if "validated_lead" not in request and _rate_limited(request):
        return web.json_response({"ok": False, "error": "rate_limited"}, status=429, headers=_cors_headers())
    try:
        payload = request["lead_payload"] if "lead_payload" in request else await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400, headers=_cors_headers())
    browser_token = _order_browser_secret(request)
    settings = get_settings()
    from bot.pipeline.checkout import verified_context
    context = verified_context(payload.get("consultation"), settings.bot_token)
    raw_customer = payload.get("customer") if isinstance(payload.get("customer"), dict) else {}
    try:
        identity = request_identity(payload)
    except (ValueError, TypeError):
        return web.json_response({"ok": False, "error": "invalid_request_id"}, status=400, headers=_cors_headers(request))
    if identity:
        async with SessionLocal() as session:
            try:
                existing = await existing_request(session, WebOrder, WebOrder.delivery, identity)
            except RequestConflict:
                return web.json_response({"ok": False, "error": "request_id_conflict"}, status=409, headers=_cors_headers(request))
        if existing is not None:
            return await _replayed_order_response(request, existing, payload)
    items = payload.get("items") if isinstance(payload.get("items"), list) else []
    name = _clean(raw_customer.get("name"), "")[:120]
    phone = _clean(raw_customer.get("phone"), "")[:40]
    email = _clean(raw_customer.get("email"), "")[:180]
    partial_contact = len(name) < 2 or not PHONE_PATTERN.fullmatch(phone) or len(re.sub(r"\D", "", phone)) < 7
    if (
        (partial_contact and (not browser_token or context or not re.fullmatch(r"\+?[0-9 ()-]*", phone)))
        or (email and not EMAIL_PATTERN.fullmatch(email))
        or not items
        or len(items) > 100
    ):
        return web.json_response({"ok": False, "error": "invalid_order"}, status=422, headers=_cors_headers())

    raw_delivery = payload.get("delivery") if isinstance(payload.get("delivery"), dict) else {}
    telegram_username = _clean(raw_customer.get("telegram"), "").lstrip("@")[:64]
    if browser_token and not context:
        phone = order_details.normal_phone(phone) or ""
        partial_contact = partial_contact or not phone
    customer = {"name": name, "phone": phone, "email": email}
    delivery = {key: _clean(raw_delivery.get(key), "")[:500] for key in ("type", "label", "city", "city_ref", "place", "place_ref", "comment")}
    electrical_installation = raw_delivery.get("electrical_installation_requested") is True
    if electrical_installation:
        delivery["electrical_installation_requested"] = True
    if "validated_lead" in request:
        delivery["lead_context"] = request["validated_lead"]
    delivery_type = str(delivery.get("type", ""))
    if delivery_type not in {"branch", "locker", "courier", "pickup"}:
        return web.json_response({"ok": False, "error": "invalid_delivery"}, status=422, headers=_cors_headers())
    partial_delivery = delivery_type != "pickup" and (not delivery["city"] or not delivery["place"])
    if partial_delivery and (not browser_token or context):
        return web.json_response({"ok": False, "error": "invalid_delivery"}, status=422, headers=_cors_headers())
    needs_browser = partial_contact or partial_delivery
    if needs_browser:
        order_details.update_label(delivery)
    order_number = f"WEB-{datetime.now(timezone.utc):%Y%m%d}-{token_hex(3).upper()}"
    normalized_items = []
    product_ids = [
        _clean(item.get("id"), "")[:96]
        for item in items
        if isinstance(item, dict) and _clean(item.get("type"), "product") != "service"
    ]
    async with SessionLocal() as session:
        overrides = {
            row.product_id: float(row.price_uah)
            for row in (await session.scalars(
                select(PriceOverride).where(
                    PriceOverride.enabled.is_(True),
                    PriceOverride.product_id.in_(product_ids),
                )
            )).all()
        } if product_ids else {}
    feed_catalog = _feed_catalog()
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            item_quantity = max(1, min(int(item.get("quantity") or 1), 100))
        except (TypeError, ValueError, OverflowError):
            continue
        item_id = _clean(item.get("id"), "")[:96]
        item_type = _clean(item.get("type"), "product")[:24]
        if item_type == "service":
            authoritative = SERVICE_CATALOG.get(item_id)
        else:
            authoritative = feed_catalog.get(item_id)
            if authoritative and item_id in overrides:
                authoritative = (authoritative[0], overrides[item_id])
        if not authoritative:
            return web.json_response(
                {"ok": False, "error": "unknown_catalog_item"},
                status=422,
                headers=_cors_headers(request),
            )
        item_name, item_price = authoritative
        normalized_items.append({
            "id": item_id, "type": item_type,
            "name": item_name, "price": item_price, "quantity": item_quantity,
            "quote_required": not item_price,
        })
    if not normalized_items:
        return web.json_response({"ok": False, "error": "invalid_order"}, status=422, headers=_cors_headers())
    equipment_total = sum(item["price"] * item["quantity"] for item in normalized_items)
    work_total = 0
    quote_required = electrical_installation or any(item["type"] == "service" or not item["price"] for item in normalized_items)
    if payload.get("needs_installation"):
        config = payload.get("installation")
        if config is None:
            quote_required = True  # Legacy clients: never infer work from free text.
        else:
            try:
                config, work_total = installation_quote(config)
            except ValueError:
                return web.json_response({"ok": False, "error": "invalid_installation"}, status=422, headers=_cors_headers(request))
            delivery["installation"] = config
            if not work_total:
                quote_required = True
    subtotal = equipment_total + work_total
    delivery["price_breakdown"] = {"equipment": equipment_total, "installation": work_total, "total": subtotal, "quote_required": quote_required}
    if work_total:
        normalized_items.append({"id": "calculated-installation", "type": "service", "name": "Монтаж камер за розрахунком", "price": work_total, "quantity": 1})
    async with SessionLocal() as session:
        try:
            existing = await existing_request(session, WebOrder, WebOrder.delivery, identity)
        except RequestConflict:
            return web.json_response({"ok": False, "error": "request_id_conflict"}, status=409, headers=_cors_headers(request))
        if existing is not None:
            return await _replayed_order_response(request, existing, payload)
        if identity:
            delivery["_request"] = identity
        order = WebOrder(order_number=order_number, customer=customer, delivery=delivery, items=normalized_items, subtotal=subtotal, status="new", telegram_username=telegram_username or None)
        session.add(order)
        browser_linked = None
        if browser_token and not context:
            await session.flush()
            browser_linked = await channels.bind_checkout(session, browser_token, order)
        if needs_browser and (not browser_linked or not channels.delivery_field(browser_linked, order)):
            await session.rollback()
            return web.json_response({"ok": False, "error": "delivery_chat_required"}, status=422,
                                     headers=_cors_headers(request))
        await session.commit()
        await session.refresh(order)
        order_id = order.id
        if browser_linked:
            await browser_order_card(request, session, browser_linked, "🛒 <b>Замовлення з вебчату</b>")
    if needs_browser:
        # Keep incomplete contact details inside the one CRM card.
        return web.json_response({"ok": True, "order_number": order_number, "web_chat_linked": True},
                                 headers=_cors_headers(request))
    drive_task = asyncio.create_task(auto_create_order_drive_folder(order_id))
    drive_task.add_done_callback(lambda task: request.app["logger"].error("drive_folder_auto_create_failed order=%s error=%s", order_number, task.exception()) if not task.cancelled() and task.exception() else None)
    lines = [
        f"<b>Нове замовлення {escape(order_number)}</b>", "",
        f"Клієнт: <b>{escape(name)}</b>",
        f"Телефон: <code>{escape(phone)}</code>",
        f"Email: {escape(_clean(customer.get('email')))}",
        f"Доставка: {escape(_clean(delivery.get('label') or delivery_type))}",
    ]
    if electrical_installation:
        lines.append("⚡ Потрібне підключення або налаштування обладнання · за погодженням")
    lines.extend(["", "<b>Позиції</b>"])
    for index, item in enumerate(normalized_items, 1):
        if not isinstance(item, dict):
            continue
        lines.append(f"{index}. {escape(_clean(item.get('name'))[:220])} × {max(1, int(item.get('quantity') or 1))}")
    text = "\n".join(lines)[:4096]
    settings = get_settings()
    bot: Bot | None = request.app["bot"]
    telegram_link = None
    try:
        if not browser_linked:
            telegram_link = await asyncio.wait_for(capture_site_order(bot, order, context=context), timeout=15)
    except Exception as exc:
        request.app["logger"].warning("order_pipeline_capture_failed order=%s (%s)", order_number, type(exc).__name__)
    targets = [settings.admin_chat_id] if settings.admin_chat_id and not settings.pipeline_enabled else []
    if settings.site_lead_group_id and settings.site_lead_group_id not in targets:
        targets.append(settings.site_lead_group_id)
    for chat_id in targets:
        if bot:
            try:
                await bot.send_message(chat_id, text)
            except Exception as exc:  # order is already saved; never answer 500 to the client
                request.app["logger"].warning("order_telegram_failed order=%s (%s)", order_number, type(exc).__name__)
    await _post_order_notifications(
        request.app,
        order_number=order_number,
        customer=customer,
        delivery=delivery,
        items=normalized_items,
        subtotal=subtotal,
    )
    result = {"ok": True, "order_number": order_number}
    if telegram_link:
        result["telegram_link"] = telegram_link
    if browser_linked:
        result["web_chat_linked"] = True
    return web.json_response(result, headers=_cors_headers())


async def health(_: web.Request) -> web.Response:
    async def probe():
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    try:
        await asyncio.wait_for(probe(), timeout=5)
        db = True
    except Exception:
        db = False
    return web.json_response({"ok": True, "db": db})


@web.middleware
async def cors_middleware(request: web.Request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as error:
        response = error
    if request.path.startswith("/api/") or request.path == "/site-lead":
        for key, value in _cors_headers(request).items():
            response.headers[key] = value
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if request.secure or request.headers.get("X-Forwarded-Proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.path.startswith("/api/admin/"):
        response.headers["Cache-Control"] = "no-store"
    return response


async def start_site_lead_server(bot: Bot | None, dispatcher=None) -> web.AppRunner:
    settings = get_settings()
    app = web.Application(middlewares=[cors_middleware], client_max_size=256 * 1024)
    app["bot"] = bot
    app["rate_limits"] = {}
    import logging
    app["logger"] = logging.getLogger("altcam.catalog")
    app.cleanup_ctx.append(_lead_retry_context)
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    app.router.add_options("/site-lead", site_lead_options)
    app.router.add_post("/site-lead", site_lead)
    app.router.add_post("/api/lead", api_lead)
    app.router.add_options("/api/{tail:.*}", api_options)
    app.router.add_get("/api/catalog/prices", catalog_prices)
    app.router.add_post("/api/analytics", analytics)
    app.router.add_post("/api/orders", create_order)
    register_shop_admin_routes(app)
    register_ai_chat_routes(app)
    register_web_channels(app)
    if dispatcher is not None and settings.telegram_webhook_url:
        from bot.web.telegram_webhook import register_webhook
        register_webhook(app, dispatcher, bot, settings.telegram_webhook_url)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, settings.http_host, settings.http_port)
    await site.start()
    try:
        await asyncio.wait_for(_backfill_latest_order_notification(app), timeout=10)
    except Exception as exc:
        app["logger"].warning("Order backfill unavailable (%s); web server remains running", type(exc).__name__)
    return runner

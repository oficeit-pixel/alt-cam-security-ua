"""Deterministic validation of customer details before shipment."""
from __future__ import annotations

import logging
import re

from aiogram.exceptions import TelegramAPIError
from aiogram.types import ForceReply

from bot.pipeline.statuses import TERMINAL

QUESTIONS = {
    "name": "Вкажіть, будь ласка, ім’я та прізвище отримувача.",
    "phone": "Вкажіть повний номер телефону отримувача, наприклад +380XXXXXXXXX.",
    "city": "Вкажіть місто або населений пункт доставки.",
    "branch": "Вкажіть номер відділення Нової пошти, наприклад 12. Не поштовий індекс.",
    "locker": "Вкажіть номер поштомата Нової пошти, наприклад 12345.",
    "address": "Вкажіть вулицю та номер будинку для кур’єра.",
}
LABELS = {
    "name": "ім’я та прізвище", "phone": "телефон", "city": "населений пункт",
    "branch": "номер відділення", "locker": "номер поштомата", "address": "вулиця й номер будинку",
}
ALLOWED_TYPES = {"branch", "locker", "courier", "pickup"}
NAME_WORD = re.compile(r"[^\W\d_]+(?:[’'ʼ-][^\W\d_]+)*", re.UNICODE)
NUMBER = re.compile(r"^(?:0|[1-9][0-9]*)$")
MARKER = "Дані доставки · "


def clean(value) -> str:
    return " ".join(str(value or "").split())


def normal_phone(value) -> str | None:
    value = clean(value)
    if not re.fullmatch(r"\+?[\d ()-]+", value, flags=re.ASCII):
        return None
    digits = re.sub(r"\D", "", value)
    if re.fullmatch(r"0[0-9]{9}", digits):
        return "+38" + digits
    if digits.startswith("380"):
        return "+" + digits if re.fullmatch(r"380[0-9]{9}", digits) else None
    if value.startswith("+") and re.fullmatch(r"[1-9][0-9]{7,14}", digits):
        return "+" + digits
    return None


def recipient_name(value) -> str | None:
    value = clean(value)
    words = value.split()
    return value if len(value) <= 120 and 2 <= len(words) <= 5 and all(NAME_WORD.fullmatch(w) and sum(c.isalpha() for c in w) >= 2 for w in words) else None


def pickup_number(value, kind: str, *, answer: bool = False) -> str | None:
    value = clean(value)
    max_len = 4 if kind == "branch" else 7
    noun = r"(?:відділення|відділенні|відділ\.?)" if kind == "branch" else r"(?:поштомат|поштомата|поштоматі)"
    exact_number = re.fullmatch(r"(?:№\s*)?([0-9]+)", value)
    marked = re.search(rf"\b{noun}\s*(?:№|номер|#)?\s*([0-9]+)(?![0-9])\b", value, flags=re.I)
    explicit = re.search(r"№\s*([0-9]+)\b", value) if answer else None
    match = exact_number or marked or explicit
    if match and 0 < int(match[1]) and len(match[1]) <= max_len and NUMBER.fullmatch(match[1]):
        return match[1]
    return None


def needs(customer: dict, delivery: dict) -> list[str]:
    result = [key for key, value in (("name", recipient_name(customer.get("name"))),
                                    ("phone", normal_phone(customer.get("phone")))) if not value]
    kind = delivery.get("type")
    if kind not in ALLOWED_TYPES:
        return result  # Legacy unknown delivery methods remain with a manager.
    if kind != "pickup" and not clean(delivery.get("city")):
        result.append("city")
    if kind in {"branch", "locker"} and not pickup_number(delivery.get("place"), kind):
        result.append(kind)
    if kind == "courier" and not valid_address(delivery.get("place")):
        result.append("address")
    return result


def valid_address(value) -> bool:
    value = clean(value)
    return 5 <= len(value) <= 200 and any(c.isalpha() for c in value) and bool(re.search(r"[0-9]", value))


def apply_answer(customer: dict, delivery: dict, field: str, raw) -> bool:
    value = clean(raw)
    if field == "name":
        good = recipient_name(value)
        if good:
            customer["name"] = good
            return True
    elif field == "phone":
        good = normal_phone(value)
        if good:
            customer["phone"] = good
            return True
    elif field == "city":
        if 2 <= len(value) <= 120 and any(c.isalpha() for c in value) and not any(c.isdigit() for c in value):
            delivery["city"], delivery["city_ref"], delivery["place_ref"] = value, "", ""
            update_label(delivery)
            return True
    elif field in {"branch", "locker"} and delivery.get("type") == field:
        number = pickup_number(value, field, answer=True)
        if number:
            noun = "Відділення" if field == "branch" else "Поштомат"
            delivery["place"], delivery["place_ref"] = f"{noun} №{number}", ""
            update_label(delivery)
            return True
    elif field == "address" and delivery.get("type") == "courier" and valid_address(value):
        delivery["place"], delivery["place_ref"] = value, ""
        update_label(delivery)
        return True
    return False


def update_label(delivery: dict) -> None:
    kind = delivery.get("type")
    mode = {"branch": "відділення", "locker": "поштомат", "courier": "кур’єр"}.get(kind)
    if mode:
        parts = [v for key in ("city", "place") if (v := clean(delivery.get(key)))]
        delivery["label"] = f"Нова пошта ({mode})" + (": " + ", ".join(parts) if parts else "")

PROMPT_KEY = "_chat_clarification"
PROMPT_PATTERN = re.compile(r"^Дані доставки · (WEB-\d{8}-[A-F0-9]{6})\n")
_STOP_DELIVERY_EDITS = {"shipped", "completed", "canceled"}
logger = logging.getLogger("altcam.pipeline.details")


def can_clarify(inquiry, order) -> bool:
    return inquiry.status not in TERMINAL | {"shipped"} and order.status not in _STOP_DELIVERY_EDITS


async def ask_field(bot, chat_id: int, order, missing: list[str]) -> bool:
    if not missing or not bot or not re.fullmatch(r"WEB-\d{8}-[A-F0-9]{6}", order.order_number):
        return False
    delivery = dict(order.delivery or {})
    current = delivery.get(PROMPT_KEY)
    if isinstance(current, dict) and current.get("chat") == chat_id and current.get("field") == missing[0]:
        return True
    try:
        prompt = await bot.send_message(chat_id,
            f"{MARKER}{order.order_number}\n{QUESTIONS[missing[0]]}",
            reply_markup=ForceReply(input_field_placeholder="Напишіть відповідь"),
        )
    except TelegramAPIError:
        logger.warning("order_details_prompt_failed order_id=%s", order.id)
        return False
    if not isinstance(getattr(prompt, "message_id", None), int):
        return False
    delivery[PROMPT_KEY] = {"chat": chat_id, "message": prompt.message_id, "field": missing[0]}
    order.delivery = delivery
    return True

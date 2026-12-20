"""Private purchase-request drafts. No message delivery, order, or payment APIs."""
from __future__ import annotations

import hashlib
import json
import re
from html import escape
from urllib.parse import urlencode

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import get_settings
from bot.pipeline import manager_workflow as mw

CONTACTS = {
    "viatec": ("viatec@viatec.ua", "+380443647720", "https://viatec.ua/"),
    "yugtorg": ("trade@yugtorg.com", "+380983403034", "https://b2b.yugtorg.com/"),
}


def fingerprint(items: dict[str, int]) -> str:
    return hashlib.sha256(json.dumps(items, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def current_items(original: dict[str, int], saved: dict | None) -> dict[str, int]:
    if not saved or saved.get("base") != fingerprint(original):
        return original
    values = saved.get("items")
    if (not isinstance(values, dict) or values.keys() != original.keys()
            or any(type(qty) is not int or not 1 <= qty <= 9999 for qty in values.values())):
        return original
    return values


def parse_edits(text: str, current: dict[str, int]) -> dict[str, int] | None:
    if not text or len(text) > 1800:
        return None
    revised, seen = current.copy(), set()
    for line in text.strip().splitlines():
        match = re.fullmatch(r"([A-Za-z0-9_.-]{1,80})\s*=\s*([0-9]{1,4})", line.strip())
        if not match:
            return None
        sku, raw = match.groups()
        if sku not in current or sku in seen or not 1 <= int(raw) <= 9999:
            return None
        seen.add(sku)
        revised[sku] = int(raw)
    return revised


def preview(inquiry_id: int, vendor: str, items: dict[str, int]) -> tuple[str, InlineKeyboardMarkup]:
    email, office, portal = CONTACTS[vendor]
    name = mw.SUPPLIERS[vendor]
    given = getattr(get_settings(), f"{vendor}_manager_phone") or ""
    phone = re.sub(r"[ ()-]", "", given)
    assigned = re.fullmatch(r"\+380[0-9]{9}", phone)
    contact = f"Менеджер постачальника: <code>{phone}</code>" if assigned else f"Офіційний номер постачальника: <code>{office}</code>"
    draft = mw.format_supplier_items(items)
    body = (f"<b>Чернетка для {name} · запит №{inquiry_id}</b>\n{contact}\nПошта: <code>{email}</code>\n\n"
            f"{escape(draft)}\n\nБот нічого не надіслав. У партнерському кабінеті замовлення оформлюється вручну.")
    compose = "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": "1", "to": email,
                                                           "su": "Запит рахунку ALT-CAM", "body": draft})
    if len(compose) > 1800:
        compose = "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": "1", "to": email,
                                                               "su": "Запит рахунку ALT-CAM"})
        body += "\nСкопіюйте текст у відкритий лист."
    prefix = f"inq:{inquiry_id}"
    return body, InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✉️ Відкрити лист", url=compose)],
        [InlineKeyboardButton(text="✏️ Скоригувати кількість", callback_data=f"{prefix}:supedit:{vendor}")],
        [InlineKeyboardButton(text="🏭 Партнерський кабінет", url=portal)],
    ])

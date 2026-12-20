"""Manager-only post-claim workflow backed by the inquiry's existing audit log."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from bot.db.models import InquiryEvent

SUPPLIERS = {"viatec": "VIATEC", "yugtorg": "Югторг"}
INVOICE_ACTION_STATUSES = {"taken", "stock_checked", "offer_sent"}
SUPPLIER_ACTION_STATUSES = {"taken", "stock_checked", "offer_sent", "confirmed", "paid"}
SUPPLIER_STATUS = {"draft": "Запит підготовлено", "waiting": "Очікуємо рахунок постачальника", "received": "Рахунок отримано"}
EVENTS = {"mgr_order_confirmed", "mgr_invoice_ready", "mgr_invoice_attempt", "mgr_invoice_sent", "mgr_supplier", "mgr_supplier_draft_items", "stock_check_button"}
SKU = re.compile(r"[A-Za-z0-9_.-]{1,80}")


@dataclass
class Workflow:
    stock_reviewed: bool = False
    approved: str = ""
    invoice: dict = field(default_factory=dict)
    attempt: str = ""
    sent: str = ""
    suppliers: dict = field(default_factory=dict)
    supplier_draft_items: dict = field(default_factory=dict)

    async def load(self, session, inquiry_id: int) -> Workflow:
        records = await session.execute(select(InquiryEvent.kind, InquiryEvent.text).where(
            InquiryEvent.inquiry_id == inquiry_id, InquiryEvent.kind.in_(EVENTS)).order_by(InquiryEvent.id))
        for kind, data in records:
            if kind == "stock_check_button":
                self.stock_reviewed = True
            elif kind == "mgr_order_confirmed":
                self.approved = data or ""
            elif kind == "mgr_invoice_ready":
                self.invoice = json.loads(data)
            elif kind == "mgr_invoice_attempt":
                self.attempt = data or ""
            elif kind == "mgr_invoice_sent":
                self.sent = data or ""
            elif kind == "mgr_supplier":
                vendor, _, state = (data or "").partition(":")
                if vendor in SUPPLIERS and state in SUPPLIER_STATUS:
                    self.suppliers[vendor] = state
            elif kind == "mgr_supplier_draft_items":
                try:
                    edit = json.loads(data or "{}")
                    vendor = edit["vendor"]
                    if vendor in SUPPLIERS:
                        self.supplier_draft_items[vendor] = edit
                except (TypeError, ValueError, KeyError):
                    continue
        return self


def money(value) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Invalid amount")
    return amount.quantize(Decimal("0.01"))


def positive_qty(value) -> int:
    if str(value).isdigit() and 0 < int(value) <= 9999:
        return int(value)
    raise ValueError("Invalid quantity")


def order_snapshot(order) -> tuple[str, str] | None:
    """Price snapshot; ordering facts still require explicit manager confirmation."""
    if order is None or not order.items or getattr(order, "status", None) in {"canceled", "completed"}:
        return None
    try:
        breakdown = (order.delivery or {}).get("price_breakdown", {})
        if breakdown.get("quote_required"):
            return None
        items = []
        total = money(order.subtotal)
        install = money(breakdown.get("installation", 0))
        calculated = Decimal("0.00")
        if not total:
            return None
        for item in order.items:
            unit = money(item["price"])
            if not unit or item.get("quote_required"):
                return None
            item_id = str(item["id"])
            qty = positive_qty(item["quantity"])
            if item_id == "calculated-installation":
                if item.get("type") != "service" or qty != 1 or calculated:
                    return None
                calculated += unit
            items.append((item_id, str(item.get("name", ""))[:120], qty, str(unit)))
        if calculated != install or sum(qty * money(unit) for _, _, qty, unit in items) != total:
            return None
    except (AttributeError, KeyError, TypeError, InvalidOperation, ValueError):
        return None
    raw = json.dumps([order.order_number, items, str(install), str(total)], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest(), str(total)


def recipient(inquiry) -> list:
    return [inquiry.client_chat_id, inquiry.business_connection_id]


def supplier_items(order, vendor: str) -> dict[str, int]:
    if vendor not in SUPPLIERS:
        return {}
    quantities: dict[str, int] = {}
    for item in (order.items if order else []) or []:
        if not isinstance(item, dict) or item.get("type") == "service":
            continue
        family, _, sku = str(item.get("id", "")).partition("-")
        if family != vendor:
            continue
        try:
            if not SKU.fullmatch(sku):
                return {}
            quantities[sku] = positive_qty(quantities.get(sku, 0) + positive_qty(item.get("quantity")))
        except (TypeError, ValueError):
            return {}
    return quantities


def supplier_draft(order, vendor: str) -> str:
    return format_supplier_items(supplier_items(order, vendor))


def format_supplier_items(quantities: dict[str, int]) -> str:
    if not quantities:
        return ""
    items = "\n".join(f"• Код позиції у вашому каталозі: {sku} × {qty} шт." for sku, qty in quantities.items())
    draft = (f"Вітаю! Прошу уточнити наявність та оптову ціну для дропшипінгу:\n{items}\n"
             "Якщо всі позиції доступні, надішліть, будь ласка, рахунок і зазначте строк відправки та вартість доставки окремо.")
    return draft if len(draft) <= 1800 else ""

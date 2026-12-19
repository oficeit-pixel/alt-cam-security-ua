"""Checkout service request: no price/stage effects and no real Telegram."""
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from bot.db.models import Inquiry
from bot.pipeline.notify import owner_card
from bot.web import site_leads


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("selection", "installation", "selected", "service_total"),
    [(True, None, True, 0), (False, None, False, 0),
     ("true", None, False, 0), (True, {"indoor": 2, "outdoor": 0, "nvr": False, "mobile": False}, True, 1600)],
)
async def test_service_request_passes_http_order_into_the_same_card(
    monkeypatch, selection, installation, selected, service_total,
):
    saved = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def add(self, order):
            order.id = 1
            saved.append(order)

        async def commit(self):
            return None

        async def refresh(self, order):
            return None

        async def scalars(self, *args):
            return SimpleNamespace(all=lambda: [])

    monkeypatch.setattr(site_leads, "SessionLocal", Session)
    monkeypatch.setattr(site_leads, "_feed_catalog", lambda: {"component": ("Тестовий контактор", 100)})
    monkeypatch.setattr(site_leads, "auto_create_order_drive_folder", AsyncMock())
    monkeypatch.setattr(site_leads, "capture_site_order", AsyncMock(return_value=None))
    monkeypatch.setattr(site_leads, "_post_order_notifications", AsyncMock())
    app = web.Application()
    app.update(rate_limits={}, logger=logging.getLogger("test"), bot=None)
    app.router.add_post("/api/lead", site_leads.api_lead)
    async with TestClient(TestServer(app)) as client:
        result = await client.post("/api/lead", json={
            "name": "Тестовий Клієнт", "phone": "+380630000000",
            "source_form": "cart",
            "cart": [{"id": "component", "quantity": 2}],
            "delivery": {"type": "pickup", "comment": "Оригінальний текст", "electrical_installation_requested": selection},
            "needs_installation": bool(installation), "installation": installation,
        })
        assert result.status == 200, await result.text()
    assert len(saved) == 1
    order = saved[0]
    assert site_leads.capture_site_order.await_args.args[1] is order
    assert order.delivery.get("electrical_installation_requested") is (True if selected else None)
    assert order.delivery["comment"] == "Оригінальний текст"
    assert order.delivery["price_breakdown"]["quote_required"] is selected
    assert order.subtotal == 200 + service_total
    assert len(order.items) == (2 if installation else 1)
    linked = Inquiry(id=24, source="bot", status="taken", summary="Раніше відкритий діалог")
    card = owner_card(linked, order)
    assert "Запит №24" in card and "Раніше відкритий діалог" in card
    assert ("Потрібне підключення або налаштування обладнання" in card) is selected

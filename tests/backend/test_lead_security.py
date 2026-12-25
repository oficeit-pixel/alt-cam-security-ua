"""Synthetic only: no production leads, external Telegram/Cloudflare or DB."""
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import pytest

from bot.config import get_settings
from bot.web import security, site_leads
from bot.utils.validated_photo import (MAX_PHOTO_BYTES, BoundedBuffer,
    PhotoValidationError, validate_photo_bytes, verify_telegram_photo)


def test_rate_limits_ignore_spoofed_forwarded_header_and_respect_trusted_chain(monkeypatch):
    settings = get_settings()
    req = SimpleNamespace(remote="10.0.0.2", headers={"X-Forwarded-For": "198.51.100.99, 192.0.2.2, 10.0.0.1"}, app={"rate_limits": {}})
    monkeypatch.setattr(settings, "trusted_proxy_cidrs", "")
    assert security.client_ip(req) == "10.0.0.2"
    monkeypatch.setattr(settings, "trusted_proxy_cidrs", "10.0.0.0/24")
    assert security.client_ip(req) == "192.0.2.2"
    assert not security.rate_limited(req, "lead", 1)
    assert security.rate_limited(req, "lead", 1)
    assert not security.rate_limited(req, "analytics", 1)
    req.headers["X-Forwarded-For"] = "198.51.100.44, 192.0.2.2, 10.0.0.1"
    assert security.rate_limited(req, "lead", 1)
    req.headers["X-Forwarded-For"] = "192.0.2.3, 10.0.0.1"
    assert not security.rate_limited(req, "lead", 1)


def test_rate_limiter_bounded_and_expired_entries_pruned(monkeypatch):
    monkeypatch.setattr(security, "MAX_RATE_KEYS", 2)
    clock = 100
    monkeypatch.setattr(security, "monotonic", lambda: clock)
    app = {"rate_limits": {}}
    req = SimpleNamespace(remote="192.0.2.1", headers={}, app=app)
    assert not security.rate_limited(req, "lead", 1)
    req.remote = "192.0.2.2"
    assert not security.rate_limited(req, "lead", 1)
    req.remote = "192.0.2.3"
    assert security.rate_limited(req, "lead", 1)
    assert len(app["rate_limits"]) == 2
    clock = 4001
    assert not security.rate_limited(req, "lead", 1)
    assert len(app["rate_limits"]) == 1


@pytest.mark.asyncio
async def test_http_security_headers_gate_and_turnstile(monkeypatch):
    import logging
    settings = get_settings()
    monkeypatch.setattr(settings, "lead_turnstile_required", True)
    monkeypatch.setattr(settings, "lead_turnstile_secret", "PRIVATE_TEST_ONLY")
    monkeypatch.setattr(settings, "lead_turnstile_sitekey", "PUBLIC_TEST_ONLY")
    verify = AsyncMock(return_value=True)
    monkeypatch.setattr(security, "verify_turnstile", verify)
    save = AsyncMock(return_value=42)
    monkeypatch.setattr(site_leads, "save_lead", save)
    monkeypatch.setattr(site_leads, "_deliver_saved_lead", AsyncMock())
    monkeypatch.setattr(site_leads, "capture_site_lead", AsyncMock(return_value=None))
    app = web.Application(middlewares=[site_leads.cors_middleware])
    app.update(rate_limits={}, bot=None, logger=logging.getLogger("qa"))
    app.router.add_post("/api/lead", site_leads.api_lead)
    app.router.add_post("/site-lead", site_leads.site_lead)
    app.router.add_post("/api/orders", site_leads.create_order)
    async def chat(_):
        return web.json_response({}, headers={"Vary": "Origin, Authorization"})
    app.router.add_get("/api/web-chat/test", chat)
    async with TestClient(TestServer(app)) as client:
        body = {"name":"Тест", "phone":"0630000000", "source_form":"hero"}
        origin = {"Origin":"https://alt-cam.net.ua"}
        bad = await client.post("/api/lead", json=body, headers={"Origin": "https://evil.invalid"})
        assert bad.status == 403
        assert "unsafe-inline" not in bad.headers["Content-Security-Policy"]
        assert bad.headers["X-Content-Type-Options"] == "nosniff"
        assert bad.headers["Permissions-Policy"]
        assert bad.headers["Cache-Control"] == "no-store"
        challenge = await client.post("/api/lead", json=body, headers=origin)
        assert challenge.status == 403
        assert await challenge.json() == {"ok": False, "error":"challenge_required", "sitekey":"PUBLIC_TEST_ONLY"}
        assert save.await_count == 0
        verify.assert_not_awaited()
        ok = await client.post("/api/lead", json=body, headers={**origin, security.TURNSTILE_HEADER:"token"})
        assert ok.status == 200
        assert save.await_count == 1
        assert "token" not in str(save.await_args)
        assert verify.await_count == 1
        verify.return_value = False
        replay = await client.post("/api/lead", json=body, headers={**origin, security.TURNSTILE_HEADER:"replay"})
        assert replay.status == 403 and save.await_count == 1
        legacy = await client.post("/site-lead", json={"phone":"0630000000", "website":"spam"})
        assert legacy.status == 400 and save.await_count == 1
        legacy = await client.post("/site-lead", json={"phone":"0630000000"})
        assert legacy.status == 403
        order = await client.post("/api/orders", json={"website":"spam"})
        assert order.status == 400
        data = await client.get("/api/web-chat/test")
        assert data.headers["Vary"] == "Origin, Authorization"
        assert data.headers["Cache-Control"] == "no-store"


def image_bytes(format):
    with BytesIO() as buffer:
        Image.new("RGB", (20, 20), (10, 40, 70)).save(buffer, format=format)
        return buffer.getvalue()


@pytest.mark.parametrize("fmt,mime", [("JPEG","image/jpeg"), ("PNG","image/png"), ("WEBP","image/webp")])
def test_images_validate_real_bytes(fmt, mime):
    assert validate_photo_bytes(image_bytes(fmt), mime) == fmt


@pytest.mark.parametrize("data,mime", [(b"<svg/>", "image/svg+xml"), (b"\xff\xd8\xffjunk", "image/jpeg"),
                                        (b"GIF89a", "image/gif")])
def test_reject_impostor_images(data, mime):
    with pytest.raises(PhotoValidationError):
        validate_photo_bytes(data,mime)


def test_reject_mime_mismatch_and_limit():
    with pytest.raises(PhotoValidationError):
        validate_photo_bytes(image_bytes("JPEG"), "image/png")
    with BoundedBuffer() as buffer:
        buffer.seek(MAX_PHOTO_BYTES)
        with pytest.raises(PhotoValidationError):
            buffer.write(b"x")


@pytest.mark.asyncio
async def test_photo_intake_checks_size_before_download_and_actual_content():
    async def download(_file, destination, timeout):
        destination.write(image_bytes("JPEG"))
    bot = SimpleNamespace(download=AsyncMock(side_effect=download))
    photo = SimpleNamespace(file_size=MAX_PHOTO_BYTES+1, width=20, height=20)
    msg = SimpleNamespace(photo=[photo], bot=bot)
    assert await verify_telegram_photo(msg) is False
    bot.download.assert_not_awaited()
    photo.file_size = 900
    assert await verify_telegram_photo(msg) is True
    msg = SimpleNamespace(document=SimpleNamespace(file_size=900, mime_type="image/png", file_name="x.png"), bot=bot)
    assert await verify_telegram_photo(msg) is False

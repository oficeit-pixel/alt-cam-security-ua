import asyncio
import base64
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from bot.pipeline import voice_cloudflare as cloud


def settings(account="a" * 32, token="dummy"):
    return SimpleNamespace(voice_qa_cf_account=account, voice_qa_cf_token=SecretStr(token))


class StubResponse:
    def __init__(self, status, data):
        self.status, self.data, self.content = status, data, self

    async def iter_chunked(self, _size):
        cut = len(self.data) // 2
        yield self.data[:cut]
        yield self.data[cut:]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None


def client(monkeypatch, status, data, captures):
    class StubSession:
        def __init__(self, **kwargs):
            assert kwargs["trust_env"] is False
            assert kwargs["timeout"].total == 10

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def post(self, url, **kwargs):
            captures.append((url, kwargs))
            return StubResponse(status, data)

    monkeypatch.setattr(cloud.aiohttp, "ClientSession", StubSession)


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, b'{"success":true,"result":{"text":" 40769 "}}', "40769"),
    (200, b'{"success":true,"result":{"text":""}}', ""),
    (200, b'{"success":false}', ""),
    (200, b'{"success":true,"result":{"text":40769}}', ""),
    (200, b'not-json', ""),
    (200, b'a' * (cloud.MAX_RESPONSE+1), ""),
    (429, b'{"success":false}', ""),
    (302, b'{"success":false}', ""),
])
async def test_bounded_cloudflare_http(monkeypatch, status, body, expected):
    captures = []
    client(monkeypatch, status, body, captures)
    audio = b"OggS" + b"synthetic"
    async def download(_voice, destination, **_kwargs):
        destination.write(audio)
    bot = SimpleNamespace(download=download)
    assert await cloud.transcribe(bot, object(), settings()) == expected
    (url, kw), = captures
    assert url == f"https://api.cloudflare.com/client/v4/accounts/{'a'*32}/ai/run/{cloud.MODEL}"
    assert kw["allow_redirects"] is False
    assert kw["headers"] == {"Authorization": "Bearer dummy"}
    assert kw["json"]["vad_filter"] is True
    assert base64.b64decode(kw["json"]["audio"]) == audio


@pytest.mark.asyncio
async def test_no_download_if_disabled_or_worker_busy(monkeypatch):
    bot = SimpleNamespace(download=AsyncMock())
    assert await cloud.transcribe(bot, object(), settings(account="../unexpected")) == ""
    monkeypatch.setattr(cloud, "_BUSY", asyncio.Lock())
    async with cloud._BUSY:
        assert await cloud.transcribe(bot, object(), settings()) == ""
    bot.download.assert_not_awaited()


@pytest.mark.asyncio
async def test_size_bound_precedes_cloudflare_request(monkeypatch):
    captures = []
    client(monkeypatch, 200, json.dumps({"success": True, "result": {"text": "unexpected"}}).encode(), captures)
    async def download(_voice, destination, **_kwargs):
        destination.write(b"OggS" + bytes(cloud.MAX_AUDIO))
    with pytest.raises(ValueError):
        await cloud.transcribe(SimpleNamespace(download=download), object(), settings())
    assert captures == []


@pytest.mark.asyncio
async def test_simulation_cannot_download_or_upload_even_with_provider_settings():
    config = settings()
    config.voice_qa_simulated = True
    bot = SimpleNamespace(download=AsyncMock(side_effect=AssertionError("no recordings in simulation")))
    assert await cloud.transcribe(bot, object(), config) == ""
    bot.download.assert_not_awaited()

import shutil
import subprocess
from struct import unpack_from
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.types import Chat, Message, User, Voice

from bot.ai import runtime, transcription as voice_ai
from bot.handlers import pipeline_client


@pytest.mark.asyncio
async def test_telegram_opus_reaches_transcriber_as_wav(monkeypatch):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        from imageio_ffmpeg import get_ffmpeg_exe
        ffmpeg = get_ffmpeg_exe()
    ogg = subprocess.check_output([
        ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=0.2",
        "-c:a", "libopus", "-f", "ogg", "pipe:1",
    ], timeout=8)

    async def fake_download(_voice, *, destination, timeout):
        destination.write(ogg)

    async def fake_provider(wav, key, name):
        assert wav.startswith(b"RIFF") and b"WAVE" in wav[:12]
        data_size_offset = wav.index(b"data", 12) + 4
        assert unpack_from("<I", wav, 4)[0] == len(wav) - 8
        assert unpack_from("<I", wav, data_size_offset)[0] == len(wav) - data_size_offset - 4
        assert key == "test-only" and name == "gemini-test"
        return "Потрібно 50 метрів кабелю"

    monkeypatch.setattr(voice_ai, "_recognize", fake_provider)
    settings = SimpleNamespace(ai_voice_enabled=True, ai_active=True, llm_api_key="test-only",
                               llm_base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                               llm_model="gemini-test")
    bot = SimpleNamespace(download=AsyncMock(side_effect=fake_download))
    clip = Voice(file_id="v", file_unique_id="u", duration=24, file_size=len(ogg))
    assert await voice_ai.transcription(bot, clip, settings) == "Потрібно 50 метрів кабелю"
    bot.download.reset_mock()
    assert await voice_ai.transcription(bot, clip.model_copy(update={"duration": 61}), settings) is None
    bot.download.assert_not_awaited()
    settings.llm_base_url = "https://example.invalid/openai/"
    assert await voice_ai.transcription(bot, clip, settings) is None
    bot.download.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("enabled", "result", "paused"), [(True, "Потрібно 50 метрів кабелю", False),
                                                          (True, None, False), (False, None, False),
                                                          (True, None, True)])
async def test_voice_uses_normal_inquiry_and_keeps_original(monkeypatch, enabled, result, paused):
    bot = SimpleNamespace()
    msg = Message(message_id=3, date=datetime.now(timezone.utc), chat=Chat(id=8, type="private"),
                  from_user=User(id=8, is_bot=False, first_name="Тест"),
                  voice=Voice(file_id="voice", file_unique_id="unique", duration=24),
                  ).as_(bot)
    saved = SimpleNamespace(id=42, phone=None, auto_reply_at=None, last_owner_msg_at=None)

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def commit(self):
            pass

    monkeypatch.setattr(pipeline_client, "get_settings", lambda: SimpleNamespace(ai_active=True, ai_voice_enabled=enabled))
    monkeypatch.setattr(pipeline_client, "SessionLocal", Session)
    create = AsyncMock(return_value=saved)
    search = AsyncMock(return_value=None)
    monkeypatch.setattr(pipeline_client.service, "find_open_for_client", search)
    monkeypatch.setattr(pipeline_client.service, "create_inquiry", create)
    copy = AsyncMock()
    ack = AsyncMock(return_value=True)
    monkeypatch.setattr(pipeline_client, "_copy_to_owner", copy)
    monkeypatch.setattr(pipeline_client, "safe_ack", ack)
    recognize = AsyncMock(return_value=result)
    respond = AsyncMock(return_value="replied")
    monkeypatch.setattr(voice_ai, "transcription", recognize)
    monkeypatch.setattr(runtime, "is_paused", AsyncMock(return_value=paused))
    monkeypatch.setattr(runtime, "respond", respond)
    assert await pipeline_client.capture_client_message(msg) is saved
    assert create.await_args.kwargs["summary"] == (result or "[голосове повідомлення]")
    assert copy.await_args.args[0] is msg
    assert recognize.await_count == int(enabled and not paused)
    assert respond.await_count == int(bool(result))
    if result:
        ack.assert_not_awaited()
    else:
        assert "не вдалося розпізнати" in ack.await_args.args[1]

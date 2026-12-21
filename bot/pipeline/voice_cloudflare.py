"""Small HTTP adapter for the isolated ALT-CAM voice QA bot, not a local speech model."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import re

import aiohttp

MODEL = "@cf/openai/whisper-large-v3-turbo"
MAX_AUDIO = 2 * 1024 * 1024
MAX_RESPONSE = 128 * 1024
_BUSY = asyncio.Lock()


class _BoundedAudio(io.BytesIO):
    def write(self, data: bytes) -> int:
        if self.tell() + len(data) > MAX_AUDIO:
            raise ValueError("qa audio exceeds size limit")
        return super().write(data)


def configured(settings) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{32}", settings.voice_qa_cf_account or "") and settings.voice_qa_cf_token)


async def transcribe(bot, voice, settings) -> str:
    if getattr(settings, "voice_qa_simulated", False) or not configured(settings) or _BUSY.locked():
        return ""
    async with _BUSY:
        with _BoundedAudio() as buf:
            async with asyncio.timeout(10):
                await bot.download(voice, destination=buf, timeout=9, seek=False)
            raw = buf.getvalue()
        if not raw.startswith(b"OggS"):
            return ""
        payload = {"audio": base64.b64encode(raw).decode("ascii"), "task": "transcribe", "vad_filter": True,
                   "condition_on_previous_text": False}
        url = f"https://api.cloudflare.com/client/v4/accounts/{settings.voice_qa_cf_account}/ai/run/{MODEL}"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10), trust_env=False) as session:
            async with session.post(url, json=payload,
                                    headers={"Authorization": f"Bearer {settings.voice_qa_cf_token.get_secret_value()}"},
                                    allow_redirects=False) as response:
                if response.status != 200:
                    return ""
                data = bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    if len(data) + len(chunk) > MAX_RESPONSE:
                        return ""
                    data.extend(chunk)
        try:
            result = json.loads(data)
        except (ValueError, UnicodeError):
            return ""
        if not isinstance(result, dict) or result.get("success") is not True:
            return ""
        value = result.get("result")
        text = value.get("text") if isinstance(value, dict) else None
        return text.strip() if isinstance(text, str) else ""

"""Private ALT-CAM Telegram smoke. Mock ASR only: never sends audio to Cloudflare."""
import asyncio
import json
import logging
import os
import resource
import sys
import tempfile
import time
from pathlib import Path
from aiohttp import web
from aiogram import Bot

QA_SERVICE = "srv-dchqrcqjnfac73brbmhg"
QA_HOST = "alt-cam-qa-readiness.onrender.com"
QA_BOT = "altcam_qa_oficeitbot"
OWNERS = {name.strip().lstrip("@").casefold() for name in
          os.environ.get("VOICE_QA_OWNER_USERNAMES", "").split(",") if name.strip()}
STATE = {"qa": True, "stage": "starting"}
logging.disable(logging.CRITICAL)


def metric():
    STATE["python_peak_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    memory = Path("/sys/fs/cgroup/memory.current")
    if memory.is_file():
        STATE["container_now_mib"] = round(int(memory.read_text()) / 2**20, 1)


def report(stage):
    STATE["stage"] = stage
    metric()
    print("VOICE_QA", json.dumps(STATE), flush=True)


def candidate(update):
    q = update.callback_query
    m = q.message if q else update.message
    user = q.from_user if q else (m.from_user if m else None)
    return (m, user) if (m and user and not user.is_bot and user.username
        and user.username.lower() in OWNERS and m.chat.type == "private" and m.chat.id == user.id
        and user.id > 0) else (None, None)


async def main(deadline, token):
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode
    from sqlalchemy import func, select
    from bot.config import get_settings
    from bot.db.base import SessionLocal, create_db_schema, engine
    from bot.db.models import InquiryEvent
    from bot.pipeline import notify, voice_draft
    from main import build_dispatcher

    bot = Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    async def status(_):
        metric()
        return web.json_response(STATE)

    api = web.Application()
    api.router.add_get("/", status)
    api.router.add_get("/health", status)
    runner = web.AppRunner(api, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "10000"))).start()
    try:
        if not token or ((await bot.get_me()).username or "").lower() != QA_BOT:
            report("wrong_bot")
            await asyncio.Event().wait()
        if (await bot.get_webhook_info()).url:
            report("webhook_present_stopped")
            await asyncio.Event().wait()
        await create_db_schema()
        report("waiting_owner")
        opened_at = time.time()
        armed, offset, voice_seen = None, None, False
        STATE["updates"], STATE["eligible_updates"], STATE["fresh_commands"] = 0, 0, 0
        st = get_settings()
        st.voice_qa_simulated = True
        notify.escalation_targets = lambda _: [armed] if armed else []
        async def fake_transcribe(_bot, _voice, _settings):
            await asyncio.sleep(.25)
            return "Артикул 4769. Потрібно дві штуки."
        voice_draft.voice_cloudflare.transcribe = fake_transcribe
        report("waiting_owner_mock")
        dp = build_dispatcher()
        while time.time() < deadline:
            updates = await bot.get_updates(offset=offset, timeout=5, allowed_updates=["message", "callback_query"])
            for u in updates:
                offset = u.update_id + 1
                STATE["updates"] += 1
                m, user = candidate(u)
                if not m or not user:
                    continue
                STATE["eligible_updates"] += 1
                command = (m.text or "").strip().lower()
                if (not u.callback_query and command in {"/voiceqa", f"/voiceqa@{QA_BOT}"}
                        and opened_at - 2 <= m.date.timestamp() <= time.time() + 5):
                    STATE["fresh_commands"] += 1
                    if armed is not None and armed != user.id:
                        continue
                    armed = user.id
                    st.voice_qa_chat_id = armed
                    await bot.send_message(armed, "QA ALT-CAM. Надішліть одне тестове голосове: "
                        "«Артикул 40769. Потрібно дві штуки». " +
                        "Цей прогін перевіряє кнопки; запис не надсилається в Cloudflare.")
                    report("owner_armed")
                    continue
                if user.id != armed:
                    continue
                if not u.callback_query and m.text == "/stopvoiceqa":
                    report("stopped_by_owner")
                    await asyncio.Event().wait()
                if u.callback_query:
                    if not (u.callback_query.data or "").startswith("vd:"):
                        continue
                elif m.voice:
                    if voice_seen or not voice_draft.eligible(m):
                        await bot.send_message(armed,"QA: один короткий голосовий запис, до 45 с і 2 МіБ.")
                        continue
                    voice_seen = True
                elif not (m.text and m.reply_to_message and
                          (m.reply_to_message.text or "").startswith(voice_draft.MARKER)):
                    continue
                await dp.feed_update(bot, u)
                async with SessionLocal() as s:
                    counts = dict((await s.execute(select(InquiryEvent.kind, func.count())
                        .where(InquiryEvent.kind.in_(["owner_copy","voice_confirmed","voice_confirm_attempt"]))
                        .group_by(InquiryEvent.kind))).all())
                STATE["originals"] = counts.get("owner_copy",0)
                STATE["confirmed"] = counts.get("voice_confirmed",0)
                STATE["confirmation_attempts"] = counts.get("voice_confirm_attempt",0)
                report("confirmation_recorded" if STATE["confirmed"] else "awaiting_confirmation")
        report("closed_window")
    except Exception as exc:
        STATE["error_type"] = type(exc).__name__
        report("stopped_on_error")
    finally:
        await bot.session.close()
        await engine.dispose()
    # Do not restart a finished scenario or expose an inbound API. Health remains public, metadata only.
    await asyncio.Event().wait()


if __name__ == "__main__":
    if (os.getenv("RENDER_SERVICE_ID") != QA_SERVICE or os.getenv("RENDER_EXTERNAL_HOSTNAME") != QA_HOST
        or os.getenv("ALT_CAM_QA_ONLY") != "1" or not OWNERS or len(sys.argv) != 2):
        print("VOICE_QA REFUSED_NOT_DEDICATED_SERVICE", flush=True)
        raise SystemExit(2)
    deadline = int(sys.argv[1])
    if not 0 < deadline - time.time() <= 3600:
        print("VOICE_QA REFUSED_OUTSIDE_WINDOW", flush=True)
        raise SystemExit(2)
    qa_token = os.environ.get("QA_TELEGRAM_TOKEN", "")
    from pgserver import get_server
    with tempfile.TemporaryDirectory(prefix="altcam-voice-qa-") as folder:
        pg = get_server(Path(folder) / "pg")
        try:
            for k in list(os.environ):
                if k not in {"PATH","HOME","LANG","PORT","TZ","LC_ALL"}:
                    os.environ.pop(k)
            os.environ.update(DATABASE_URL=pg.get_uri(), ENABLE_BOT_POLLING="false",
                ALT_CAM_QA_ONLY="1", PIPELINE_ENABLED="true", PIPELINE_CAPTURE_BEFORE_TERMS="true",
                VOICE_QA_CF_ACCOUNT="0"*32, VOICE_QA_CF_TOKEN="mock-no-network",
                ADMIN_IDS="[]")
            asyncio.run(main(deadline,qa_token))
        finally:
            pg.cleanup()

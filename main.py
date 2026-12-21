import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import get_settings
from bot.db.base import init_db_with_retry, engine
from bot.handlers import (admin, auction, client_quiz, group_guide, installer, pipeline_business, pipeline_client,
                          pipeline_owner, service, start)
from bot.pipeline import contacts as pipeline_contacts
from bot.pipeline import voice_draft
from bot.middlewares import captcha
from bot.middlewares.terms import TermsMiddleware
from bot.utils.cleanup import setup_cleanup_scheduler
from bot.pipeline.jobs import setup_pipeline_jobs
from bot.web.site_leads import start_site_lead_server


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = get_settings()
    if settings.auto_create_db:
        await init_db_with_retry()
    await pipeline_contacts.safe_reload()  # owner / second contact registered via /start
    scheduler = setup_cleanup_scheduler()
    bot = None
    site_lead_runner = None

    if settings.bot_token:
        bot = Bot(
            token=settings.bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
    dp = build_dispatcher() if bot and (settings.enable_bot_polling or settings.telegram_webhook_url) else None
    site_lead_runner = await start_site_lead_server(bot, dispatcher=dp)
    if setup_pipeline_jobs(scheduler, bot):
        logging.info("Order pipeline jobs scheduled (reminders, follow-ups, Nova Poshta tracking)")

    if bot is not None and settings.telegram_webhook_url:
        from bot.web.telegram_webhook import activate_webhook
        try:
            await activate_webhook(bot, dp, settings.telegram_webhook_url)
            logging.info("Telegram webhook active; polling disabled")
            await asyncio.Event().wait()
        finally:
            scheduler.shutdown(wait=False)
            await site_lead_runner.cleanup()
            await bot.session.close()
            await engine.dispose()
        return

    if bot is None or not settings.enable_bot_polling:
        logging.info("Web CRM running without Telegram polling (disabled or unconfigured)")
        try:
            await asyncio.Event().wait()
        finally:
            scheduler.shutdown(wait=False)
            await site_lead_runner.cleanup()
            await engine.dispose()
            if bot is not None:
                await bot.session.close()
        return

    await bot.delete_webhook(drop_pending_updates=False)
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        scheduler.shutdown(wait=False)
        await site_lead_runner.cleanup()
        await bot.session.close()
        await engine.dispose()


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())

    dp.message.middleware(TermsMiddleware())
    dp.callback_query.middleware(TermsMiddleware())
    dp.include_router(captcha.router)
    dp.include_router(group_guide.router)
    dp.include_router(pipeline_owner.router)
    dp.include_router(pipeline_business.router)  # Telegram Business updates (own observers, no terms middleware)
    dp.include_router(pipeline_client.deeplink_router)
    dp.include_router(start.router)
    dp.include_router(client_quiz.router)
    dp.include_router(service.router)
    dp.include_router(installer.router)
    dp.include_router(auction.router)
    dp.include_router(admin.router)
    dp.include_router(voice_draft.router)
    dp.include_router(pipeline_client.router)  # catch-all capture must stay last

    return dp


if __name__ == "__main__":
    asyncio.run(main())

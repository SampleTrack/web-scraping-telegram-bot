from __future__ import annotations

import asyncio

from pyrogram import idle

from bot.client import BotContext, create_bot_client
from bot.config import Config
from bot.database import db
from bot.handlers import register_all_handlers
from bot.handlers.premium import expiry_reminder_loop
from bot.scraper import ScraperFlow
from bot.utils.logger import get_logger, setup_logging
from bot.web import HealthServer


async def main() -> None:
    setup_logging()
    logger = get_logger("main")

    config = Config.from_env()
    setup_logging(config.log_level)

    health_server = HealthServer(port=config.port)
    scraper = ScraperFlow()
    app = create_bot_client(config)
    ctx = BotContext(config=config, scraper=scraper)
    register_all_handlers(app, ctx)

    await db.connect(config.mongo_uri, config.mongo_db_name)
    await health_server.start()

    reminder_task: asyncio.Task | None = None
    try:
        await app.start()
        me = await app.get_me()
        ctx.bot_username = me.username or ""
        logger.info("Bot started as @%s (id=%s)", me.username, me.id)
        reminder_task = asyncio.create_task(expiry_reminder_loop(app))
        await idle()
    finally:
        logger.info("Shutting down bot...")
        if reminder_task is not None:
            reminder_task.cancel()
            try:
                await reminder_task
            except asyncio.CancelledError:
                pass
        try:
            await app.stop()
        except Exception:
            pass
        await scraper.close()
        await health_server.stop()
        await db.close()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

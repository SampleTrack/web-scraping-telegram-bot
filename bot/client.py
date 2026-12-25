from __future__ import annotations

from pyrogram import Client

from bot.config import Config
from bot.scraper import ScraperFlow


def create_bot_client(config: Config) -> Client:
    """Create and configure the Pyrofork Client instance."""
    return Client(
        name="web_scraper_bot",
        api_id=config.api_id,
        api_hash=config.api_hash,
        bot_token=config.bot_token,
        in_memory=True,
    )


class BotContext:
    """Holds shared runtime dependencies for handlers."""

    def __init__(self, config: Config, scraper: ScraperFlow, bot_username: str = "") -> None:
        self.config = config
        self.scraper = scraper
        self.bot_username = bot_username

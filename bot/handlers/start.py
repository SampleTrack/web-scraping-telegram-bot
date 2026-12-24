from __future__ import annotations

import re

from pyrogram import Client, filters
from pyrogram.types import Message

from bot.client import BotContext
from bot.database import SessionRepository, SettingsRepository, UserRepository
from bot.utils.keyboards import back_home_keyboard, home_keyboard
from bot.utils.logger import get_logger

logger = get_logger(__name__)

URL_PATTERN = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)


def build_home_text(base_url: str) -> str:
    return (
        "🎬 **Welcome to SkyMovies Scraper Bot!**\n\n"
        "Browse movies, categories, and direct download/stream links "
        "right inside Telegram—without ads or popups.\n\n"
        f"🌐 **Active Site:** `{base_url}`\n"
        "Choose an option below to get started:"
    )


HELP_TEXT = (
    "❓ **How to Use This Bot**\n\n"
    "1. Tap **🔥 Most Popular Movies**, **🆕 Latest Updated Movies**, or **📁 Categories**.\n"
    "2. Select any movie to view its poster, details, and **WATCH ONLINE** link.\n"
    "3. Tap **Google Drive Direct Links**, **SERVER 01–06**, or **WEB-DL LINK** to get all final mirror links.\n\n"
    "🛠 **Admin Command:**\n"
    "`/seturl https://new-domain.com` (or simply send the new URL in chat)"
)

ABOUT_TEXT = (
    "ℹ️ **About This Bot**\n\n"
    "Built with **Python + Pyrofork**, **httpx**, **BeautifulSoup**, and **MongoDB**.\n"
    "Automatically syncs with the active website domain configured by the admin."
)


def _is_admin(user_id: int | None, ctx: BotContext) -> bool:
    return bool(user_id and user_id in ctx.config.admin_ids)


def register_start_handlers(app: Client, ctx: BotContext) -> None:
    @app.on_message(filters.command("start") & filters.private)
    async def start_cmd(_: Client, message: Message) -> None:
        user = message.from_user
        if user:
            await UserRepository.upsert_user(user.id, user.username, user.first_name)
            await SessionRepository.create_or_reset_session(user.id)

        base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
        await message.reply_text(
            build_home_text(base_url),
            reply_markup=home_keyboard(),
            disable_web_page_preview=True,
        )

    @app.on_message(filters.command("help") & filters.private)
    async def help_cmd(_: Client, message: Message) -> None:
        await message.reply_text(
            HELP_TEXT,
            reply_markup=back_home_keyboard(),
            disable_web_page_preview=True,
        )

    @app.on_message(filters.command("seturl") & filters.private)
    async def seturl_cmd(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not _is_admin(user_id, ctx):
            await message.reply_text("⛔ Only bot admins can change the website URL.")
            return

        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2 or not URL_PATTERN.match(parts[1].strip()):
            await message.reply_text(
                "Usage: `/seturl https://new-domain.com`",
                disable_web_page_preview=True,
            )
            return

        new_url = await SettingsRepository.set_base_url(parts[1].strip(), user_id)
        logger.info("Admin %s updated base_url to %s", user_id, new_url)
        await message.reply_text(
            f"✅ Active website URL updated to:\n`{new_url}`",
            reply_markup=home_keyboard(),
            disable_web_page_preview=True,
        )

    @app.on_message(filters.private & filters.text & filters.regex(r"^https?://[^\s]+$"))
    async def admin_direct_url(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not _is_admin(user_id, ctx):
            return

        new_url = await SettingsRepository.set_base_url((message.text or "").strip(), user_id)
        logger.info("Admin %s updated base_url via direct message to %s", user_id, new_url)
        await message.reply_text(
            f"✅ Active website URL updated to:\n`{new_url}`",
            reply_markup=home_keyboard(),
            disable_web_page_preview=True,
        )

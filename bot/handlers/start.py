from __future__ import annotations

from datetime import datetime, timezone
import re

from pyrogram import Client, filters
from pyrogram.types import Message

from bot.client import BotContext
from bot.database import (
    InlineCacheRepository,
    SessionRepository,
    SettingsRepository,
    UserRepository,
)
from bot.plans import PAYMENT_TERMS
from bot.utils.keyboards import (
    MOVIES_PER_PAGE,
    back_home_keyboard,
    home_keyboard,
    movie_detail_keyboard,
    movie_list_keyboard,
    premium_plans_keyboard,
)
from bot.utils.logger import LOG_FILE, get_logger

logger = get_logger(__name__)

URL_PATTERN = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)


def build_home_text(base_url: str, *, is_admin: bool = False) -> str:
    site_line = f"🌐 **Active Site:** `{base_url}`\n" if is_admin else ""
    return (
        "🎬 **Welcome to SkyMovies Scraper Bot!**\n\n"
        "Browse movies, categories, or **send any movie name** to search "
        "right inside Telegram—without ads or popups.\n\n"
        f"{site_line}"
        "Choose an option below to get started:"
    )


HELP_TEXT = (
    "❓ **How to Use This Bot**\n\n"
    "1. Tap **🔥 Most Popular Movies**, **🆕 Latest Updated Movies**, or **📁 Categories**.\n"
    "2. Or **send any movie name** directly (or use `/search <name>`) to search.\n"
    "3. Select any movie to view its poster, details, and **WATCH ONLINE** link.\n"
    "4. Tap **Google Drive Direct Links**, **SERVER 01–06**, or **WEB-DL LINK** to get mirror links.\n\n"
    "💎 **Plans:** `/plan` • `/premium`\n\n"
    "🛠 **Admin Commands:**\n"
    "• `/seturl <url>` | `/log` | `/stats`\n"
    "• `/addpremium <id> <days>` | `/removepremium <id>` | `/userinfo <id>`"
)

ABOUT_TEXT = (
    "ℹ️ **About This Bot**\n\n"
    "Built with **Python + Pyrofork**, **httpx**, **BeautifulSoup**, and **MongoDB**.\n"
    "Search or browse movies and get direct mirror links fast."
)


def is_admin_user(user_id: int | None, ctx: BotContext) -> bool:
    return bool(user_id and user_id in ctx.config.admin_ids)


async def _notify_new_user(app: Client, ctx: BotContext, message: Message) -> None:
    channel_id = ctx.config.log_channel_id
    user = message.from_user
    if not channel_id or not user:
        return

    full_name = " ".join(part for part in (user.first_name, user.last_name) if part) or "Unknown"
    username = f"@{user.username}" if user.username else "N/A"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    log_text = (
        "🆕 **New User Joined**\n\n"
        f"• **Name:** {full_name}\n"
        f"• **Username:** {username}\n"
        f"• **User ID:** `{user.id}`\n"
        f"• **Time:** `{timestamp}`"
    )
    try:
        await app.send_message(channel_id, log_text, disable_web_page_preview=True)
    except Exception as exc:
        logger.warning("Failed to send new-user log to channel %s: %s", channel_id, exc)


async def _run_search(client: Client, ctx: BotContext, message: Message, query_text: str) -> None:
    user = message.from_user
    if not user:
        return

    if len(query_text) < 2:
        await message.reply_text(
            "Please enter at least 2 characters to search.",
            quote=True,
        )
        return

    status_msg = await message.reply_text(
        f"🔍 Searching for `{query_text}`...",
        quote=True,
    )

    try:
        base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
        result, effective_query = await ctx.scraper.search_movies_smart(query_text, base_url)
        movies = result.movies
        if not movies:
            await status_msg.edit_text(
                f"❌ No movies found for `{query_text}`.",
                reply_markup=back_home_keyboard(),
            )
            return

        total_pages = max(1, (len(movies) + MOVIES_PER_PAGE - 1) // MOVIES_PER_PAGE)
        slice_movies = movies[:MOVIES_PER_PAGE]

        await SessionRepository.update_step_state(
            user.id,
            current_step=2,
            options_cache=[{"title": m.title, "url": m.url} for m in movies],
            selections={
                "back_cb": {"cb": "search:page:0"},
                "search_query": {"q": effective_query},
            },
        )

        next_cb = "search:page:1" if total_pages > 1 else None
        await status_msg.edit_text(
            f"🔍 **Search Results for:** `{effective_query}` (Page 1/{total_pages})\nSelect a movie:",
            reply_markup=movie_list_keyboard(
                slice_movies,
                start_index=0,
                next_cb=next_cb,
            ),
            disable_web_page_preview=True,
        )
    except Exception as exc:
        logger.exception("Search failed for %r: %s", query_text, exc)
        await status_msg.edit_text(
            "⚠️ **Search failed right now.** Please try again in a moment.",
            reply_markup=back_home_keyboard(),
        )


def register_start_handlers(app: Client, ctx: BotContext) -> None:
    @app.on_message(filters.command("start") & filters.private)
    async def start_cmd(client: Client, message: Message) -> None:
        user = message.from_user
        user_id = user.id if user else None
        if user:
            is_new = await UserRepository.upsert_user(
                user.id,
                user.username,
                user.first_name,
                user.last_name,
            )
            await SessionRepository.create_or_reset_session(user.id)
            if is_new:
                await _notify_new_user(client, ctx, message)

        args = (message.text or "").split(maxsplit=1)
        payload = args[1].strip() if len(args) > 1 else ""

        if payload == "premium":
            await message.reply_text(
                "💎 **Upgrade to Premium**\n\n"
                "**Premium Benefits:**\n"
                "• Unlimited daily mirror-link unlocks\n"
                "• **Inline Search (`@bot <movie>`)** in any Telegram chat\n"
                "• Priority **🤖 Telegram File** & **⚡ Direct Server** links\n\n"
                f"{PAYMENT_TERMS}\n\n"
                "Choose a plan below:",
                reply_markup=premium_plans_keyboard(),
                quote=True,
            )
            return

        if payload.startswith("mv_") and user_id:
            token = payload[3:]
            movie_url = await InlineCacheRepository.get_movie_url(token)
            if movie_url:
                try:
                    base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
                    detail = await ctx.scraper.get_movie_detail(movie_url, base_url)
                    await SessionRepository.update_step_state(
                        user_id,
                        current_step=3,
                        selections={
                            "movie_url": {"url": movie_url},
                            "movie_title": {"title": detail.title},
                            "back_cb": {"cb": "nav:home"},
                            "actions": {
                                "items": [
                                    {
                                        "label": a.label,
                                        "url": a.url,
                                        "is_direct_link": a.is_direct_link,
                                    }
                                    for a in detail.actions
                                ]
                            },
                        },
                    )
                    lines = [f"🎬 **{detail.title}**", ""]
                    for key in ("Genre", "Size", "Language", "Quality", "Format", "Release Date", "Stars", "Story"):
                        val = detail.info.get(key)
                        if val:
                            if key == "Story" and len(val) > 260:
                                val = val[:257].rstrip() + "..."
                            lines.append(f"**{key}:** {val}")
                    watch = [a for a in detail.actions if a.is_direct_link and "watch online" in a.label.lower()]
                    if watch:
                        lines.extend(["", f"▶️ **WATCH ONLINE:** {watch[0].url}"])
                    caption = "\n".join(lines)[:1020]
                    kb = movie_detail_keyboard(detail.actions, back_cb="nav:home")
                    if detail.poster_url:
                        await message.reply_photo(photo=detail.poster_url, caption=caption, reply_markup=kb, quote=True)
                    else:
                        await message.reply_text(caption, reply_markup=kb, disable_web_page_preview=True, quote=True)
                    return
                except Exception as exc:
                    logger.warning("Deep-link movie load failed for %s: %s", token, exc)

        base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
        await message.reply_text(
            build_home_text(base_url, is_admin=is_admin_user(user_id, ctx)),
            reply_markup=home_keyboard(),
            disable_web_page_preview=True,
            quote=True,
        )

    @app.on_message(filters.command("help") & filters.private)
    async def help_cmd(_: Client, message: Message) -> None:
        await message.reply_text(
            HELP_TEXT,
            reply_markup=back_home_keyboard(),
            disable_web_page_preview=True,
            quote=True,
        )

    @app.on_message(filters.command(["log", "logs"]) & filters.private)
    async def log_cmd(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not is_admin_user(user_id, ctx):
            await message.reply_text("⛔ Only bot admins can access log files.", quote=True)
            return

        if not LOG_FILE.exists() or LOG_FILE.stat().st_size == 0:
            await message.reply_text("📄 Log file is currently empty.", quote=True)
            return

        await message.reply_document(
            document=str(LOG_FILE),
            caption="📄 **Bot Log File**",
            quote=True,
        )

    @app.on_message(filters.command("seturl") & filters.private)
    async def seturl_cmd(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not is_admin_user(user_id, ctx):
            await message.reply_text("⛔ Only bot admins can change the website URL.", quote=True)
            return

        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2 or not URL_PATTERN.match(parts[1].strip()):
            await message.reply_text(
                "Usage: `/seturl https://new-domain.com`",
                disable_web_page_preview=True,
                quote=True,
            )
            return

        new_url = await SettingsRepository.set_base_url(parts[1].strip(), user_id)
        logger.info("Admin %s updated base_url to %s", user_id, new_url)
        await message.reply_text(
            f"✅ Active website URL updated to:\n`{new_url}`",
            reply_markup=home_keyboard(),
            disable_web_page_preview=True,
            quote=True,
        )

    @app.on_message(filters.command("search") & filters.private)
    async def search_cmd(client: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await message.reply_text(
                "Usage: `/search movie name`\nOr simply send any movie name directly in chat!",
                quote=True,
            )
            return
        await _run_search(client, ctx, message, parts[1].strip())

    @app.on_message(filters.private & filters.text & filters.regex(r"^https?://[^\s]+$"))
    async def admin_direct_url(_: Client, message: Message) -> None:
        user_id = message.from_user.id if message.from_user else None
        if not is_admin_user(user_id, ctx):
            return

        new_url = await SettingsRepository.set_base_url((message.text or "").strip(), user_id)
        logger.info("Admin %s updated base_url via direct message to %s", user_id, new_url)
        await message.reply_text(
            f"✅ Active website URL updated to:\n`{new_url}`",
            reply_markup=home_keyboard(),
            disable_web_page_preview=True,
            quote=True,
        )

    @app.on_message(
        filters.private
        & filters.text
        & ~filters.regex(r"^[!/]")
        & ~filters.regex(r"^https?://[^\s]+$")
    )
    async def direct_text_search(client: Client, message: Message) -> None:
        query_text = (message.text or "").strip()
        if not query_text:
            return
        await _run_search(client, ctx, message, query_text)

from __future__ import annotations

import asyncio

from pyrogram import Client
from pyrogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
)

from bot.client import BotContext
from bot.database import InlineCacheRepository, SettingsRepository, UserRepository
from bot.utils.logger import get_logger

logger = get_logger(__name__)


def register_inline_handlers(app: Client, ctx: BotContext) -> None:
    @app.on_inline_query()
    async def inline_search_handler(_: Client, inline_query: InlineQuery) -> None:
        user = inline_query.from_user
        if not user:
            return

        status = await UserRepository.get_plan_status(user.id, ctx.config.free_daily_limit)
        if not status.is_premium:
            await inline_query.answer(
                results=[],
                cache_time=5,
                is_personal=True,
                switch_pm_text="💎 Inline Search is for Premium Users — Upgrade",
                switch_pm_parameter="premium",
            )
            return

        query_text = (inline_query.query or "").strip()
        base_url = await SettingsRepository.get_base_url(ctx.config.base_url)

        try:
            if len(query_text) < 2:
                home = await ctx.scraper.get_home_data(base_url)
                movies = home.popular[:10]
                switch_text = "🔍 Type any movie name to search..."
            else:
                page, _ = await ctx.scraper.search_movies_smart(query_text, base_url)
                movies = page.movies[:15]
                switch_text = f"🔍 Open Bot ({len(movies)} results)"
        except Exception as exc:
            logger.warning("Inline search error for %r: %s", query_text, exc)
            await inline_query.answer(
                results=[],
                cache_time=5,
                is_personal=True,
                switch_pm_text="⚠️ Search failed — Open Bot",
                switch_pm_parameter="start",
            )
            return

        if not movies:
            await inline_query.answer(
                results=[],
                cache_time=5,
                is_personal=True,
                switch_pm_text=f"❌ No results for '{query_text[:25]}' — Open Bot",
                switch_pm_parameter="start",
            )
            return

        tokens = await asyncio.gather(
            *(InlineCacheRepository.save_movie_url(m.url, m.title) for m in movies)
        )

        bot_user = ctx.bot_username or "BraveWebdlBot"
        results: list[InlineQueryResultArticle] = []
        for idx, (movie, token) in enumerate(zip(movies, tokens)):
            deep_link = f"https://t.me/{bot_user}?start=mv_{token}"
            results.append(
                InlineQueryResultArticle(
                    id=f"m_{idx}_{token}",
                    title=movie.title[:80],
                    description="🎬 Tap to share or open poster & download links",
                    input_message_content=InputTextMessageContent(
                        f"🎬 **{movie.title}**\n\n"
                        "Tap below to open poster, info, and direct download links:"
                    ),
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("🎬 Get Poster & Links", url=deep_link)]]
                    ),
                )
            )

        await inline_query.answer(
            results=results,
            cache_time=30,
            is_personal=True,
            switch_pm_text=switch_text[:64],
            switch_pm_parameter="start",
        )

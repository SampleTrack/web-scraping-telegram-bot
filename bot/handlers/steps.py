from __future__ import annotations

from pyrogram import Client, filters
from pyrogram.types import CallbackQuery

from bot.client import BotContext
from bot.database import QuotaResult, SessionRepository, SettingsRepository, UserRepository
from bot.handlers.errors import (
    handle_callback_error,
    safe_answer,
    safe_delete,
    safe_edit_or_send,
)
from bot.handlers.start import ABOUT_TEXT, HELP_TEXT, build_home_text, is_admin_user
from bot.scraper.parser import ActionLink, FinalLink, MovieDetail, MovieItem
from bot.utils.keyboards import (
    MOVIES_PER_PAGE,
    back_home_keyboard,
    categories_keyboard,
    final_links_keyboard,
    home_keyboard,
    mirror_final_keyboard,
    movie_detail_keyboard,
    movie_list_keyboard,
    upgrade_prompt_keyboard,
)
from bot.utils.logger import get_logger

logger = get_logger(__name__)


def _format_movie_caption(detail: MovieDetail) -> str:
    """Format movie metadata and WATCH ONLINE link within Telegram's 1024-char caption limit."""
    lines = [f"🎬 **{detail.title}**", ""]

    ordered_keys = ["Genre", "Size", "Language", "Quality", "Format", "Release Date", "Stars", "Story"]
    for key in ordered_keys:
        val = detail.info.get(key)
        if not val:
            continue
        if key == "Story" and len(val) > 260:
            val = val[:257].rstrip() + "..."
        lines.append(f"**{key}:** {val}")

    watch_links = [
        act for act in detail.actions if act.is_direct_link and "watch online" in act.label.lower()
    ]
    if watch_links:
        lines.append("")
        lines.append(f"▶️ **WATCH ONLINE:** {watch_links[0].url}")

    caption = "\n".join(lines)
    if len(caption) > 1020:
        caption = caption[:1017].rstrip() + "..."
    return caption


def _format_final_links_text(
    movie_title: str,
    action_label: str,
    total_links: int,
    quota: QuotaResult,
) -> str:
    if quota.is_premium:
        status_line = "👑 **Premium Active** • Direct Telegram & Fast Links"
    else:
        status_line = (
            f"📊 **Free Quota:** `{quota.used}/{quota.limit}` used today "
            f"(`{quota.remaining}` left)"
        )
    return (
        f"🎬 **{movie_title}**\n\n"
        f"⚡ **Opened:** `{action_label}`\n"
        f"{status_line}\n"
        f"🔗 Choose a mirror link below ({total_links} available):"
    )


async def _send_movie_detail(
    query: CallbackQuery,
    ctx: BotContext,
    user_id: int,
    movie_url: str,
    back_cb: str,
) -> None:
    base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
    detail = await ctx.scraper.get_movie_detail(movie_url, base_url)

    await SessionRepository.update_step_state(
        user_id,
        current_step=3,
        selections={
            "movie_url": {"url": movie_url},
            "movie_title": {"title": detail.title},
            "back_cb": {"cb": back_cb},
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

    caption = _format_movie_caption(detail)
    kb = movie_detail_keyboard(detail.actions, back_cb=back_cb)
    msg = query.message

    # If already on a photo message (e.g. Back from mirror links), edit caption in place
    if msg and msg.photo:
        await safe_edit_or_send(query, caption, reply_markup=kb, prefer_caption=True)
        return

    # Transitioning from text list -> photo: send photo and delete old list message
    if detail.poster_url and msg:
        try:
            reply_target = msg.reply_to_message
            if reply_target is not None:
                await reply_target.reply_photo(
                    photo=detail.poster_url,
                    caption=caption,
                    reply_markup=kb,
                    quote=True,
                )
            else:
                await msg.reply_photo(
                    photo=detail.poster_url,
                    caption=caption,
                    reply_markup=kb,
                )
            await safe_delete(msg)
            return
        except Exception:
            pass

    await safe_edit_or_send(query, caption, reply_markup=kb)


def register_step_handlers(app: Client, ctx: BotContext) -> None:
    @app.on_callback_query(filters.regex(r"^nav:(home|about|help)$"))
    async def nav_static(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query)
        target = query.data.split(":", 1)[1]
        user_id = query.from_user.id if query.from_user else None
        if target == "home":
            base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
            await safe_edit_or_send(
                query,
                build_home_text(base_url, is_admin=is_admin_user(user_id, ctx)),
                reply_markup=home_keyboard(),
            )
        elif target == "about":
            await safe_edit_or_send(query, ABOUT_TEXT, reply_markup=back_home_keyboard())
        elif target == "help":
            await safe_edit_or_send(query, HELP_TEXT, reply_markup=back_home_keyboard())

    @app.on_callback_query(filters.regex(r"^nav:popular$"))
    async def nav_popular(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Loading popular movies...")
        user_id = query.from_user.id
        try:
            base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
            home = await ctx.scraper.get_home_data(base_url)
            if not home.popular:
                await safe_edit_or_send(
                    query,
                    "No popular movies found on the homepage.",
                    reply_markup=back_home_keyboard(),
                )
                return

            await SessionRepository.update_step_state(
                user_id,
                current_step=2,
                options_cache=[{"title": m.title, "url": m.url} for m in home.popular],
                selections={"back_cb": {"cb": "nav:popular"}},
            )
            await safe_edit_or_send(
                query,
                "🔥 **Most Popular Movies**\nSelect a movie to view details & download links:",
                reply_markup=movie_list_keyboard(home.popular),
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="nav:popular")

    @app.on_callback_query(filters.regex(r"^nav:latest:(\d+)$"))
    async def nav_latest(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Loading latest movies...")
        user_id = query.from_user.id
        page = int(query.data.split(":")[2])
        try:
            base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
            home = await ctx.scraper.get_home_data(base_url)
            movies = home.latest
            if not movies:
                await safe_edit_or_send(
                    query,
                    "No latest movies found on the homepage.",
                    reply_markup=back_home_keyboard(),
                )
                return

            total_pages = max(1, (len(movies) + MOVIES_PER_PAGE - 1) // MOVIES_PER_PAGE)
            page = max(0, min(page, total_pages - 1))
            start = page * MOVIES_PER_PAGE
            slice_movies = movies[start : start + MOVIES_PER_PAGE]

            await SessionRepository.update_step_state(
                user_id,
                current_step=2,
                options_cache=[{"title": m.title, "url": m.url} for m in movies],
                selections={"back_cb": {"cb": f"nav:latest:{page}"}},
            )

            prev_cb = f"nav:latest:{page - 1}" if page > 0 else None
            next_cb = f"nav:latest:{page + 1}" if page + 1 < total_pages else None
            await safe_edit_or_send(
                query,
                f"🆕 **Latest Updated Movies** (Page {page + 1}/{total_pages})\nSelect a movie:",
                reply_markup=movie_list_keyboard(
                    slice_movies,
                    start_index=start,
                    prev_cb=prev_cb,
                    next_cb=next_cb,
                ),
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="nav:latest")

    @app.on_callback_query(filters.regex(r"^search:page:(\d+)$"))
    async def paginate_search(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query)
        user_id = query.from_user.id
        page = int(query.data.split(":")[2])
        try:
            session = await SessionRepository.get_session(user_id)
            options = session.options_cache if session else []
            if not options:
                await safe_edit_or_send(
                    query,
                    "⚠️ Search session expired. Send the movie name again to search.",
                    reply_markup=back_home_keyboard(),
                )
                return

            movies = [MovieItem(title=m["title"], url=m["url"]) for m in options]
            query_text = (session.selections.get("search_query") or {}).get("q", "Search")

            total_pages = max(1, (len(movies) + MOVIES_PER_PAGE - 1) // MOVIES_PER_PAGE)
            page = max(0, min(page, total_pages - 1))
            start = page * MOVIES_PER_PAGE
            slice_movies = movies[start : start + MOVIES_PER_PAGE]

            await SessionRepository.update_step_state(
                user_id,
                current_step=2,
                selections={
                    "back_cb": {"cb": f"search:page:{page}"},
                    "search_query": {"q": query_text},
                },
            )

            prev_cb = f"search:page:{page - 1}" if page > 0 else None
            next_cb = f"search:page:{page + 1}" if page + 1 < total_pages else None
            await safe_edit_or_send(
                query,
                f"🔍 **Search Results for:** `{query_text}` (Page {page + 1}/{total_pages})\nSelect a movie:",
                reply_markup=movie_list_keyboard(
                    slice_movies,
                    start_index=start,
                    prev_cb=prev_cb,
                    next_cb=next_cb,
                ),
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="search:page")

    @app.on_callback_query(filters.regex(r"^nav:cats:(\d+)$"))
    async def nav_categories(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Loading categories...")
        user_id = query.from_user.id
        page = int(query.data.split(":")[2])
        try:
            base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
            home = await ctx.scraper.get_home_data(base_url)
            if not home.categories:
                await safe_edit_or_send(
                    query,
                    "No categories found on the homepage.",
                    reply_markup=back_home_keyboard(),
                )
                return

            await SessionRepository.update_step_state(
                user_id,
                current_step=2,
                selections={
                    "categories": {
                        "items": [{"name": c.name, "url": c.url} for c in home.categories]
                    },
                    "cats_page": {"page": page},
                },
            )
            await safe_edit_or_send(
                query,
                "📁 **Movie Categories**\nChoose a folder to browse:",
                reply_markup=categories_keyboard(home.categories, page=page),
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="nav:cats")

    @app.on_callback_query(filters.regex(r"^cat:(\d+)$"))
    async def select_category(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Opening folder...")
        user_id = query.from_user.id
        idx = int(query.data.split(":")[1])
        try:
            session = await SessionRepository.get_session(user_id)
            cat_items = (session.selections.get("categories") or {}).get("items", []) if session else []
            if idx < 0 or idx >= len(cat_items):
                await safe_edit_or_send(
                    query,
                    "⚠️ Session expired. Please open Categories again.",
                    reply_markup=back_home_keyboard("nav:cats:0"),
                )
                return

            cat_url = cat_items[idx]["url"]
            base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
            cat_page = await ctx.scraper.get_category_page(cat_url, base_url)

            cats_page_num = (session.selections.get("cats_page") or {}).get("page", 0)
            await SessionRepository.update_step_state(
                user_id,
                current_step=2,
                options_cache=[{"title": m.title, "url": m.url} for m in cat_page.movies],
                selections={
                    "categories": {"items": cat_items},
                    "cats_page": {"page": cats_page_num},
                    "cat_nav": {
                        "prev": cat_page.prev_page_url,
                        "next": cat_page.next_page_url,
                        "current": cat_url,
                    },
                    "back_cb": {"cb": f"cat:{idx}"},
                },
            )

            header = f"📁 **{cat_page.title}**"
            if cat_page.page_info:
                header += f" ({cat_page.page_info})"
            await safe_edit_or_send(
                query,
                f"{header}\nSelect a movie:",
                reply_markup=movie_list_keyboard(
                    cat_page.movies[:MOVIES_PER_PAGE],
                    prev_cb="catpage:prev" if cat_page.prev_page_url else None,
                    next_cb="catpage:next" if cat_page.next_page_url else None,
                    back_cb=f"nav:cats:{cats_page_num}",
                ),
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="cat:select", back_cb="nav:cats:0")

    @app.on_callback_query(filters.regex(r"^catpage:(prev|next)$"))
    async def paginate_category(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Loading page...")
        user_id = query.from_user.id
        direction = query.data.split(":")[1]
        try:
            session = await SessionRepository.get_session(user_id)
            cat_nav = session.selections.get("cat_nav", {}) if session else {}
            target_url = cat_nav.get(direction)
            if not target_url:
                await safe_answer(query, "No more pages.", alert=True)
                return

            base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
            cat_page = await ctx.scraper.get_category_page(target_url, base_url)
            cats_page_num = (session.selections.get("cats_page") or {}).get("page", 0)

            await SessionRepository.update_step_state(
                user_id,
                current_step=2,
                options_cache=[{"title": m.title, "url": m.url} for m in cat_page.movies],
                selections={
                    "categories": session.selections.get("categories", {}),
                    "cats_page": {"page": cats_page_num},
                    "cat_nav": {
                        "prev": cat_page.prev_page_url,
                        "next": cat_page.next_page_url,
                        "current": target_url,
                    },
                    "back_cb": session.selections.get("back_cb", {"cb": "nav:cats:0"}),
                },
            )

            header = f"📁 **{cat_page.title}**"
            if cat_page.page_info:
                header += f" ({cat_page.page_info})"
            await safe_edit_or_send(
                query,
                f"{header}\nSelect a movie:",
                reply_markup=movie_list_keyboard(
                    cat_page.movies[:MOVIES_PER_PAGE],
                    prev_cb="catpage:prev" if cat_page.prev_page_url else None,
                    next_cb="catpage:next" if cat_page.next_page_url else None,
                    back_cb=f"nav:cats:{cats_page_num}",
                ),
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="catpage", back_cb="nav:cats:0")

    @app.on_callback_query(filters.regex(r"^mv:(\d+)$"))
    async def select_movie(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Fetching movie details...")
        user_id = query.from_user.id
        idx = int(query.data.split(":")[1])
        try:
            session = await SessionRepository.get_session(user_id)
            options = session.options_cache if session else []
            if idx < 0 or idx >= len(options):
                await safe_edit_or_send(
                    query,
                    "⚠️ Session expired. Please select the movie again from Home.",
                    reply_markup=back_home_keyboard(),
                )
                return

            movie_url = options[idx]["url"]
            back_cb = (session.selections.get("back_cb") or {}).get("cb", "nav:home")
            await _send_movie_detail(query, ctx, user_id, movie_url, back_cb)
        except Exception as exc:
            await handle_callback_error(query, exc, context="mv:select")

    @app.on_callback_query(filters.regex(r"^nav:movie$"))
    async def back_to_movie(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query)
        user_id = query.from_user.id
        try:
            session = await SessionRepository.get_session(user_id)
            movie_url = (session.selections.get("movie_url") or {}).get("url") if session else None
            if not movie_url:
                base_url = await SettingsRepository.get_base_url(ctx.config.base_url)
                await safe_edit_or_send(
                    query,
                    build_home_text(base_url, is_admin=is_admin_user(user_id, ctx)),
                    reply_markup=home_keyboard(),
                )
                return
            back_cb = (session.selections.get("back_cb") or {}).get("cb", "nav:home")
            await _send_movie_detail(query, ctx, user_id, movie_url, back_cb)
        except Exception as exc:
            await handle_callback_error(query, exc, context="nav:movie")

    @app.on_callback_query(filters.regex(r"^act:(\d+)$"))
    async def select_action(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Extracting final links...")
        user_id = query.from_user.id
        idx = int(query.data.split(":")[1])
        try:
            session = await SessionRepository.get_session(user_id)
            raw_actions = (session.selections.get("actions") or {}).get("items", []) if session else []
            if idx < 0 or idx >= len(raw_actions):
                await safe_edit_or_send(
                    query,
                    "⚠️ Session expired. Please open the movie again.",
                    reply_markup=back_home_keyboard(),
                    prefer_caption=True,
                )
                return

            action = ActionLink(**raw_actions[idx])
            movie_title = (session.selections.get("movie_title") or {}).get("title", "Movie")

            quota = await UserRepository.consume_daily_quota(user_id, ctx.config.free_daily_limit)
            if not quota.allowed:
                await safe_edit_or_send(
                    query,
                    "⛔ **Daily Free Limit Reached!**\n\n"
                    f"📊 **Free Quota:** `{quota.used}/{quota.limit}` used today (`0` left).\n\n"
                    "💎 Upgrade to **Premium** with Telegram Stars for **unlimited unlocks** "
                    "and **direct Telegram File links**!",
                    reply_markup=upgrade_prompt_keyboard("nav:movie"),
                    prefer_caption=True,
                )
                return

            links = await ctx.scraper.get_final_links(action.url)
            if not links:
                await safe_edit_or_send(
                    query,
                    f"No mirror links found on **{action.label}**.\nDirect URL: {action.url}",
                    reply_markup=back_home_keyboard("nav:movie"),
                    prefer_caption=True,
                )
                return

            updated_selections = dict(session.selections)
            updated_selections["mirrors"] = {
                "label": action.label,
                "items": [{"label": l.label, "url": l.url} for l in links],
            }
            await SessionRepository.update_step_state(
                user_id,
                current_step=4,
                selections=updated_selections,
            )

            await safe_edit_or_send(
                query,
                _format_final_links_text(movie_title, action.label, len(links), quota),
                reply_markup=final_links_keyboard(
                    links,
                    back_cb="nav:movie",
                    is_premium=quota.is_premium,
                    show_upgrade=not quota.is_premium,
                ),
                prefer_caption=True,
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="act:select", back_cb="nav:movie")

    @app.on_callback_query(filters.regex(r"^nav:mirrors$"))
    async def back_to_mirrors(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query)
        user_id = query.from_user.id
        try:
            session = await SessionRepository.get_session(user_id)
            mirrors_data = (session.selections.get("mirrors") or {}) if session else {}
            raw_items = mirrors_data.get("items", [])
            if not raw_items:
                await safe_edit_or_send(
                    query,
                    "⚠️ Session expired. Please open the movie again.",
                    reply_markup=back_home_keyboard("nav:movie"),
                    prefer_caption=True,
                )
                return

            links = [FinalLink(**item) for item in raw_items]
            action_label = mirrors_data.get("label", "Mirrors")
            movie_title = (session.selections.get("movie_title") or {}).get("title", "Movie")
            status = await UserRepository.get_plan_status(user_id, ctx.config.free_daily_limit)
            quota = QuotaResult(
                allowed=True,
                used=status.daily_used,
                limit=status.daily_limit,
                is_premium=status.is_premium,
                premium_until=status.premium_until,
            )

            await safe_edit_or_send(
                query,
                _format_final_links_text(movie_title, action_label, len(links), quota),
                reply_markup=final_links_keyboard(
                    links,
                    back_cb="nav:movie",
                    is_premium=status.is_premium,
                    show_upgrade=not status.is_premium,
                ),
                prefer_caption=True,
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="nav:mirrors", back_cb="nav:movie")

    @app.on_callback_query(filters.regex(r"^mir:(\d+)$"))
    async def open_mirror_page(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query, "Extracting final download links...")
        user_id = query.from_user.id
        idx = int(query.data.split(":")[1])
        try:
            status = await UserRepository.get_plan_status(user_id, ctx.config.free_daily_limit)
            if not status.is_premium:
                await safe_edit_or_send(
                    query,
                    "🔒 **Premium Feature**\n\n"
                    "Extracting direct **🤖 Telegram File** & **⚡ Fast Download** links "
                    "from mirror pages is available for **Premium** users.",
                    reply_markup=upgrade_prompt_keyboard("nav:mirrors"),
                    prefer_caption=True,
                )
                return

            session = await SessionRepository.get_session(user_id)
            mirrors_data = (session.selections.get("mirrors") or {}) if session else {}
            raw_items = mirrors_data.get("items", [])
            if idx < 0 or idx >= len(raw_items):
                await safe_edit_or_send(
                    query,
                    "⚠️ Session expired. Please open the movie again.",
                    reply_markup=back_home_keyboard("nav:movie"),
                    prefer_caption=True,
                )
                return

            mirror = FinalLink(**raw_items[idx])
            movie_title = (session.selections.get("movie_title") or {}).get("title", "Movie")
            try:
                final_links = await ctx.scraper.get_mirror_page_links(mirror.url)
            except Exception as scrape_exc:
                logger.warning("Mirror scrape failed for %s: %s", mirror.url, scrape_exc)
                final_links = []

            if not final_links:
                await safe_edit_or_send(
                    query,
                    f"🎬 **{movie_title}**\n\n"
                    f"⚡ **Mirror:** `{mirror.label}`\n"
                    "🔗 Tap below to open:",
                    reply_markup=mirror_final_keyboard(
                        [FinalLink(label=f"🌐 Open {mirror.label}", url=mirror.url)],
                        back_cb="nav:mirrors",
                    ),
                    prefer_caption=True,
                )
                return

            tg_links = [
                link
                for link in final_links
                if link.label.startswith("🤖")
                or "filesgram" in link.url.lower()
                or "/tg/" in link.url.lower()
                or "t.me/" in link.url.lower()
            ]
            text_lines = [
                f"🎬 **{movie_title}**",
                "",
                f"⚡ **Mirror:** `{mirror.label}`",
                f"👑 **Final Download Links ({len(final_links)}):**",
            ]
            if tg_links:
                text_lines.append("")
                text_lines.append("🤖 **Telegram Links:**")
                for tg in tg_links:
                    clean_name = tg.label.removeprefix("🤖").strip() or "Telegram File"
                    text_lines.append(f"• **{clean_name}:** {tg.url}")

            caption_text = "\n".join(text_lines)
            if len(caption_text) > 1020:
                caption_text = caption_text[:1017].rstrip() + "..."

            await safe_edit_or_send(
                query,
                caption_text,
                reply_markup=mirror_final_keyboard(final_links, back_cb="nav:mirrors"),
                prefer_caption=True,
            )
        except Exception as exc:
            await handle_callback_error(query, exc, context="mir:open", back_cb="nav:mirrors")

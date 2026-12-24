from __future__ import annotations

from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup

from bot.utils.keyboards import back_home_keyboard
from bot.utils.logger import get_logger

logger = get_logger(__name__)


async def safe_answer(query: CallbackQuery, text: str | None = None, *, alert: bool = False) -> None:
    """Answer a callback query without raising if it already expired."""
    try:
        await query.answer(text=text, show_alert=alert)
    except Exception:
        pass


async def safe_delete(message) -> None:
    """Delete a message without raising if it cannot be deleted."""
    if message is None:
        return
    try:
        await message.delete()
    except Exception:
        pass


async def safe_edit_or_send(
    query: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    disable_web_page_preview: bool = True,
    prefer_caption: bool = False,
) -> None:
    """Edit the existing message in place (caption for photo if prefer_caption, else replace cleanly)."""
    msg = query.message
    if msg is None:
        return

    if msg.photo:
        if prefer_caption:
            try:
                await msg.edit_caption(caption=text, reply_markup=reply_markup)
                return
            except MessageNotModified:
                return
            except Exception:
                pass

        reply_target = msg.reply_to_message
        if reply_target is not None:
            await reply_target.reply_text(
                text,
                reply_markup=reply_markup,
                disable_web_page_preview=disable_web_page_preview,
                quote=True,
            )
        else:
            await msg.reply_text(
                text,
                reply_markup=reply_markup,
                disable_web_page_preview=disable_web_page_preview,
            )
        await safe_delete(msg)
        return

    try:
        await msg.edit_text(
            text,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )
    except MessageNotModified:
        pass
    except Exception:
        await msg.reply_text(
            text,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )


async def handle_callback_error(
    query: CallbackQuery,
    exc: Exception,
    *,
    context: str,
    back_cb: str = "nav:home",
) -> None:
    """Log an error and show a clean recovery message with Home/Back buttons."""
    logger.exception("Error during %s: %s", context, exc)
    await safe_answer(query, "Something went wrong. Please try again.", alert=True)
    await safe_edit_or_send(
        query,
        "⚠️ **Could not load this page right now.**\n"
        "The website may be temporarily unreachable or its domain changed.",
        reply_markup=back_home_keyboard(back_cb),
        prefer_caption=True,
    )

"""Telegram command and callback handlers."""

from pyrogram import Client

from bot.client import BotContext
from bot.handlers.inline import register_inline_handlers
from bot.handlers.premium import register_premium_handlers
from bot.handlers.start import register_start_handlers
from bot.handlers.steps import register_step_handlers


def register_all_handlers(app: Client, ctx: BotContext) -> None:
    """Register all command, message, and callback handlers on the Pyrofork client."""
    register_start_handlers(app, ctx)
    register_premium_handlers(app, ctx)
    register_inline_handlers(app, ctx)
    register_step_handlers(app, ctx)

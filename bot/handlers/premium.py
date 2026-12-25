from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from pyrogram import Client, filters
from pyrogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from bot.client import BotContext
from bot.database import PaymentRepository, UserRepository
from bot.handlers.errors import safe_answer, safe_edit_or_send
from bot.handlers.start import is_admin_user
from bot.plans import PAYMENT_TERMS, PLANS_BY_ID
from bot.utils.keyboards import (
    back_home_keyboard,
    plan_status_keyboard,
    premium_plans_keyboard,
)
from bot.utils.logger import get_logger

logger = get_logger(__name__)


def _format_plan_text(status, user_id: int) -> str:
    if status.is_premium and status.premium_until:
        until_str = status.premium_until.strftime("%Y-%m-%d %H:%M UTC")
        remaining = status.premium_until - datetime.now(timezone.utc)
        days_left = max(0, remaining.days)
        hours_left = max(0, remaining.seconds // 3600)
        return (
            "👑 **Your Plan: PREMIUM**\n\n"
            f"• **User ID:** `{user_id}`\n"
            f"• **Status:** Active\n"
            f"• **Expires On:** `{until_str}`\n"
            f"• **Time Left:** `{days_left}d {hours_left}h`\n"
            f"• **Daily Limit:** Unlimited + Direct Telegram Links\n"
            f"• **Total Unlocks:** `{status.total_unlocks}`"
        )

    return (
        "🆓 **Your Plan: FREE**\n\n"
        f"• **User ID:** `{user_id}`\n"
        f"• **Today's Usage:** `{status.daily_used}/{status.daily_limit}` "
        f"(`{status.daily_remaining}` left today)\n"
        f"• **Total Unlocks:** `{status.total_unlocks}`\n\n"
        "💎 Upgrade to **Premium** for **unlimited unlocks** and **direct Telegram / fast download links**!"
    )


def _premium_menu_text() -> str:
    return (
        "💎 **Upgrade to Premium**\n\n"
        "**Premium Benefits:**\n"
        "• Unlimited daily mirror-link unlocks\n"
        "• **Inline Search (`@BraveWebdlBot <movie>`)** in any chat\n"
        "• Auto-extracted **🤖 Telegram File** & **⚡ Direct Server** links\n"
        "• Instant activation via **Telegram Stars (⭐)**\n\n"
        "🔥 **Best Pick:** **30 Days = 100 ⭐** *(exact 100-Star pack, 4× more days than 7d for just +25 ⭐)*\n\n"
        f"{PAYMENT_TERMS}\n\n"
        "Choose a plan below:"
    )


async def _log_to_channel(app: Client, ctx: BotContext, text: str) -> None:
    channel_id = ctx.config.log_channel_id
    if not channel_id:
        return
    try:
        await app.send_message(channel_id, text, disable_web_page_preview=True)
    except Exception as exc:
        logger.warning("Failed to send log to channel %s: %s", channel_id, exc)


def register_premium_handlers(app: Client, ctx: BotContext) -> None:
    @app.on_message(filters.command(["plan", "myplan"]) & filters.private)
    async def plan_cmd(_: Client, message: Message) -> None:
        user = message.from_user
        if not user:
            return
        status = await UserRepository.get_plan_status(user.id, ctx.config.free_daily_limit)
        await message.reply_text(
            _format_plan_text(status, user.id),
            reply_markup=plan_status_keyboard(status.is_premium),
            quote=True,
        )

    @app.on_message(filters.command(["premium", "buy"]) & filters.private)
    async def premium_cmd(_: Client, message: Message) -> None:
        await message.reply_text(
            _premium_menu_text(),
            reply_markup=premium_plans_keyboard(),
            quote=True,
        )

    @app.on_callback_query(filters.regex(r"^nav:plan$"))
    async def nav_plan(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query)
        user_id = query.from_user.id
        status = await UserRepository.get_plan_status(user_id, ctx.config.free_daily_limit)
        await safe_edit_or_send(
            query,
            _format_plan_text(status, user_id),
            reply_markup=plan_status_keyboard(status.is_premium),
        )

    @app.on_callback_query(filters.regex(r"^nav:premium$"))
    async def nav_premium(_: Client, query: CallbackQuery) -> None:
        await safe_answer(query)
        await safe_edit_or_send(
            query,
            _premium_menu_text(),
            reply_markup=premium_plans_keyboard(),
        )

    @app.on_callback_query(filters.regex(r"^buy:([a-z0-9]+)$"))
    async def buy_plan(client: Client, query: CallbackQuery) -> None:
        plan_id = query.data.split(":", 1)[1]
        plan = PLANS_BY_ID.get(plan_id)
        if not plan:
            await safe_answer(query, "Plan not found.", alert=True)
            return

        await safe_answer(query, "Opening Telegram Stars checkout...")
        user_id = query.from_user.id
        try:
            await client.send_invoice(
                chat_id=user_id,
                title=f"Premium — {plan.title}",
                description=(
                    f"{plan.days} days of Unlimited unlocks & Direct Telegram Links. "
                    "Instant activation. Telegram Stars payments are non-refundable."
                ),
                payload=f"premium:{plan.plan_id}:{user_id}",
                currency="XTR",
                prices=[LabeledPrice(label=plan.title, amount=plan.stars)],
            )
        except Exception as exc:
            logger.exception("Failed to send Stars invoice to %s: %s", user_id, exc)
            await safe_edit_or_send(
                query,
                "⚠️ **Could not open Telegram Stars checkout right now.** Please try again.",
                reply_markup=back_home_keyboard("nav:premium"),
            )

    @app.on_pre_checkout_query()
    async def pre_checkout(_: Client, pre_checkout_query: PreCheckoutQuery) -> None:
        await pre_checkout_query.answer(ok=True)

    @app.on_message(filters.successful_payment & filters.private)
    async def on_successful_payment(client: Client, message: Message) -> None:
        payment = message.successful_payment
        user = message.from_user
        if not payment or not user:
            return

        payload = payment.invoice_payload or ""
        parts = payload.split(":")
        plan_id = parts[1] if len(parts) >= 2 else "custom"
        plan = PLANS_BY_ID.get(plan_id)
        days = plan.days if plan else 30
        stars = int(payment.total_amount)
        charge_id = payment.telegram_payment_charge_id or "N/A"

        new_until = await UserRepository.grant_premium(user.id, days)
        await PaymentRepository.record_payment(
            user_id=user.id,
            plan_id=plan_id,
            days=days,
            stars=stars,
            charge_id=charge_id,
        )

        until_str = new_until.strftime("%Y-%m-%d %H:%M UTC")
        await message.reply_text(
            "🎉 **Payment Successful — Premium Activated!**\n\n"
            f"• **Plan:** {plan.title if plan else f'{days} Days'}\n"
            f"• **Stars Paid:** `{stars} ⭐`\n"
            f"• **Valid Until:** `{until_str}`\n\n"
            "Enjoy unlimited unlocks and direct Telegram links!",
            reply_markup=plan_status_keyboard(True),
            quote=True,
        )

        full_name = " ".join(p for p in (user.first_name, user.last_name) if p) or "Unknown"
        username = f"@{user.username}" if user.username else "N/A"
        await _log_to_channel(
            client,
            ctx,
            "💰 **New Premium Purchase (Telegram Stars)**\n\n"
            f"• **User:** {full_name} ({username})\n"
            f"• **User ID:** `{user.id}`\n"
            f"• **Plan:** `{plan.title if plan else plan_id}` (`{days}d`)\n"
            f"• **Amount:** `{stars} ⭐ XTR`\n"
            f"• **Charge ID:** `{charge_id}`\n"
            f"• **Expires:** `{until_str}`",
        )

    # ---------------- Admin Commands ---------------- #

    @app.on_message(filters.command("addpremium") & filters.private)
    async def add_premium_cmd(client: Client, message: Message) -> None:
        admin_id = message.from_user.id if message.from_user else None
        if not is_admin_user(admin_id, ctx):
            await message.reply_text("⛔ Admin only command.", quote=True)
            return

        parts = (message.text or "").split()
        if len(parts) < 3:
            await message.reply_text("Usage: `/addpremium <user_id> <days>`", quote=True)
            return

        try:
            target_id = int(parts[1])
            days = int(parts[2])
            if days <= 0:
                raise ValueError
        except ValueError:
            await message.reply_text("Both `user_id` and `days` (> 0) must be integers.", quote=True)
            return

        new_until = await UserRepository.grant_premium(target_id, days)
        until_str = new_until.strftime("%Y-%m-%d %H:%M UTC")
        await message.reply_text(
            f"✅ Granted **{days} days** Premium to `{target_id}`.\nValid until: `{until_str}`",
            quote=True,
        )

        try:
            await client.send_message(
                target_id,
                f"👑 **Premium Activated by Admin!**\n\n"
                f"• **Added:** `{days} days`\n"
                f"• **Valid Until:** `{until_str}`",
            )
        except Exception:
            pass

        await _log_to_channel(
            client,
            ctx,
            f"👑 **Admin Granted Premium**\n\n"
            f"• **Target User:** `{target_id}`\n"
            f"• **Days Added:** `{days}`\n"
            f"• **By Admin:** `{admin_id}`\n"
            f"• **Expires:** `{until_str}`",
        )

    @app.on_message(filters.command("removepremium") & filters.private)
    async def remove_premium_cmd(_: Client, message: Message) -> None:
        admin_id = message.from_user.id if message.from_user else None
        if not is_admin_user(admin_id, ctx):
            await message.reply_text("⛔ Admin only command.", quote=True)
            return

        parts = (message.text or "").split()
        if len(parts) < 2:
            await message.reply_text("Usage: `/removepremium <user_id>`", quote=True)
            return

        try:
            target_id = int(parts[1])
        except ValueError:
            await message.reply_text("`user_id` must be an integer.", quote=True)
            return

        ok = await UserRepository.revoke_premium(target_id)
        if ok:
            await message.reply_text(f"✅ Premium revoked for `{target_id}`.", quote=True)
        else:
            await message.reply_text(f"⚠️ User `{target_id}` not found.", quote=True)

    @app.on_message(filters.command("userinfo") & filters.private)
    async def userinfo_cmd(_: Client, message: Message) -> None:
        admin_id = message.from_user.id if message.from_user else None
        if not is_admin_user(admin_id, ctx):
            await message.reply_text("⛔ Admin only command.", quote=True)
            return

        parts = (message.text or "").split()
        if len(parts) < 2:
            await message.reply_text("Usage: `/userinfo <user_id>`", quote=True)
            return

        try:
            target_id = int(parts[1])
        except ValueError:
            await message.reply_text("`user_id` must be an integer.", quote=True)
            return

        doc = await UserRepository.get_user(target_id)
        if not doc:
            await message.reply_text(f"⚠️ User `{target_id}` not found.", quote=True)
            return

        status = await UserRepository.get_plan_status(target_id, ctx.config.free_daily_limit)
        username = f"@{doc.get('username')}" if doc.get("username") else "N/A"
        name = " ".join(p for p in (doc.get("first_name"), doc.get("last_name")) if p) or "Unknown"
        expiry = status.premium_until.strftime("%Y-%m-%d %H:%M UTC") if status.premium_until else "N/A"
        await message.reply_text(
            "👤 **User Info**\n\n"
            f"• **Name:** {name} ({username})\n"
            f"• **User ID:** `{target_id}`\n"
            f"• **Plan:** `{'PREMIUM' if status.is_premium else 'FREE'}`\n"
            f"• **Expires:** `{expiry}`\n"
            f"• **Today Usage:** `{status.daily_used}/{status.daily_limit}`\n"
            f"• **Total Unlocks:** `{status.total_unlocks}`",
            quote=True,
        )

    @app.on_message(filters.command("stats") & filters.private)
    async def stats_cmd(_: Client, message: Message) -> None:
        admin_id = message.from_user.id if message.from_user else None
        if not is_admin_user(admin_id, ctx):
            await message.reply_text("⛔ Admin only command.", quote=True)
            return

        user_stats = await UserRepository.get_stats()
        rev_stats = await PaymentRepository.get_revenue_stats()
        await message.reply_text(
            "📊 **Bot Analytics & Revenue**\n\n"
            f"• **Total Users:** `{user_stats['total_users']}`\n"
            f"• **Active Premium:** `{user_stats['active_premium']}`\n"
            f"• **Free Users:** `{user_stats['free_users']}`\n"
            f"• **Today's Unlocks:** `{user_stats['today_unlocks']}`\n"
            f"• **Total Payments:** `{rev_stats['total_payments']}`\n"
            f"• **Total Stars Earned:** `{rev_stats['total_stars']} ⭐`",
            quote=True,
        )


async def expiry_reminder_loop(app: Client, interval_seconds: int = 3600) -> None:
    """Background task that reminds Premium users 24 hours before expiry."""
    while True:
        try:
            expiring = await UserRepository.get_expiring_premium_users(within_hours=24)
            for doc in expiring:
                uid = int(doc["user_id"])
                until = doc["premium_until"].strftime("%Y-%m-%d %H:%M UTC")
                try:
                    await app.send_message(
                        uid,
                        "⏳ **Premium Expiry Reminder**\n\n"
                        f"Your Premium plan expires soon on `{until}`.\n"
                        "Renew now to keep unlimited unlocks and direct Telegram links!",
                        reply_markup=plan_status_keyboard(True),
                    )
                except Exception as exc:
                    logger.debug("Could not notify user %s about expiry: %s", uid, exc)
                await UserRepository.mark_expiry_reminded(uid)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Expiry reminder loop error: %s", exc)

        await asyncio.sleep(interval_seconds)

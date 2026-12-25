from __future__ import annotations

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from bot.plans import PREMIUM_PLANS
from bot.scraper.parser import (
    ActionLink,
    CategoryItem,
    FinalLink,
    MovieItem,
    is_scrapable_mirror,
)

MOVIES_PER_PAGE = 8
CATEGORIES_PER_PAGE = 10


def _truncate(text: str, max_len: int = 48) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def home_keyboard() -> InlineKeyboardMarkup:
    """Main /start menu keyboard."""
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔥 Most Popular Movies", callback_data="nav:popular")],
            [InlineKeyboardButton("🆕 Latest Updated Movies", callback_data="nav:latest:0")],
            [InlineKeyboardButton("📁 Categories", callback_data="nav:cats:0")],
            [InlineKeyboardButton("💎 Premium / My Plan", callback_data="nav:plan")],
            [
                InlineKeyboardButton("ℹ️ About", callback_data="nav:about"),
                InlineKeyboardButton("❓ Help", callback_data="nav:help"),
            ],
        ]
    )


def back_home_keyboard(back_cb: str = "nav:home") -> InlineKeyboardMarkup:
    """Simple Back + Home keyboard."""
    buttons = []
    if back_cb != "nav:home":
        buttons.append(InlineKeyboardButton("⬅️ Back", callback_data=back_cb))
    buttons.append(InlineKeyboardButton("🏠 Home", callback_data="nav:home"))
    return InlineKeyboardMarkup([buttons])


def plan_status_keyboard(is_premium: bool) -> InlineKeyboardMarkup:
    action_text = "⭐ Renew / Extend Premium" if is_premium else "💎 Upgrade to Premium"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(action_text, callback_data="nav:premium")],
            [InlineKeyboardButton("🏠 Home", callback_data="nav:home")],
        ]
    )


def premium_plans_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for plan in PREMIUM_PLANS:
        rows.append(
            [
                InlineKeyboardButton(
                    f"{plan.badge} {plan.title} — {plan.stars} ⭐",
                    callback_data=f"buy:{plan.plan_id}",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton("📊 My Plan", callback_data="nav:plan"),
            InlineKeyboardButton("🏠 Home", callback_data="nav:home"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def upgrade_prompt_keyboard(back_cb: str = "nav:movie") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("💎 Upgrade to Premium (Telegram Stars)", callback_data="nav:premium")],
            [
                InlineKeyboardButton("⬅️ Back", callback_data=back_cb),
                InlineKeyboardButton("🏠 Home", callback_data="nav:home"),
            ],
        ]
    )


def movie_list_keyboard(
    movies: list[MovieItem],
    *,
    start_index: int = 0,
    prev_cb: str | None = None,
    next_cb: str | None = None,
    back_cb: str = "nav:home",
) -> InlineKeyboardMarkup:
    """Build inline buttons for a list of movies with optional pagination."""
    rows: list[list[InlineKeyboardButton]] = []
    for offset, movie in enumerate(movies):
        idx = start_index + offset
        rows.append(
            [
                InlineKeyboardButton(
                    f"🎬 {_truncate(movie.title, 52)}",
                    callback_data=f"mv:{idx}",
                )
            ]
        )

    nav_row: list[InlineKeyboardButton] = []
    if prev_cb:
        nav_row.append(InlineKeyboardButton("⬅️ Prev", callback_data=prev_cb))
    if back_cb != "nav:home":
        nav_row.append(InlineKeyboardButton("⬅️ Folders", callback_data=back_cb))
    nav_row.append(InlineKeyboardButton("🏠 Home", callback_data="nav:home"))
    if next_cb:
        nav_row.append(InlineKeyboardButton("Next ➡️", callback_data=next_cb))
    rows.append(nav_row)

    return InlineKeyboardMarkup(rows)


def categories_keyboard(
    categories: list[CategoryItem],
    *,
    page: int = 0,
    per_page: int = CATEGORIES_PER_PAGE,
) -> InlineKeyboardMarkup:
    """Build 2-column folder buttons for movie categories with pagination."""
    total_pages = max(1, (len(categories) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    start = page * per_page
    slice_items = categories[start : start + per_page]

    rows: list[list[InlineKeyboardButton]] = []
    current_row: list[InlineKeyboardButton] = []
    for offset, cat in enumerate(slice_items):
        idx = start + offset
        current_row.append(
            InlineKeyboardButton(
                f"📁 {_truncate(cat.name, 26)}",
                callback_data=f"cat:{idx}",
            )
        )
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)

    nav_row: list[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"nav:cats:{page - 1}"))
    nav_row.append(InlineKeyboardButton("🏠 Home", callback_data="nav:home"))
    if page + 1 < total_pages:
        nav_row.append(InlineKeyboardButton("Next ➡️", callback_data=f"nav:cats:{page + 1}"))
    rows.append(nav_row)

    return InlineKeyboardMarkup(rows)


def movie_detail_keyboard(
    actions: list[ActionLink],
    *,
    back_cb: str = "nav:home",
) -> InlineKeyboardMarkup:
    """Build buttons for Google Drive / SERVER 01..06 / WEB-DL (excluding WATCH ONLINE)."""
    rows: list[list[InlineKeyboardButton]] = []
    server_row: list[InlineKeyboardButton] = []

    for idx, action in enumerate(actions):
        if action.is_direct_link and "watch online" in action.label.lower():
            continue

        cb_data = f"act:{idx}"
        btn = (
            InlineKeyboardButton(f"🌐 {action.label}", url=action.url)
            if action.is_direct_link
            else InlineKeyboardButton(f"⚡ {action.label}", callback_data=cb_data)
        )

        if "server" in action.label.lower():
            server_row.append(btn)
            if len(server_row) == 2:
                rows.append(server_row)
                server_row = []
        else:
            if server_row:
                rows.append(server_row)
                server_row = []
            rows.append([btn])

    if server_row:
        rows.append(server_row)

    nav_row: list[InlineKeyboardButton] = []
    if back_cb != "nav:home":
        nav_row.append(InlineKeyboardButton("⬅️ Back", callback_data=back_cb))
    nav_row.append(InlineKeyboardButton("🏠 Home", callback_data="nav:home"))
    rows.append(nav_row)

    return InlineKeyboardMarkup(rows)


def final_links_keyboard(
    links: list[FinalLink],
    *,
    back_cb: str = "nav:movie",
    is_premium: bool = False,
    show_upgrade: bool = False,
) -> InlineKeyboardMarkup:
    """Build 2-column buttons for mirror links (callbacks for Premium scrapable mirrors, URLs otherwise)."""
    rows: list[list[InlineKeyboardButton]] = []
    current_row: list[InlineKeyboardButton] = []

    for idx, link in enumerate(links):
        if is_premium and is_scrapable_mirror(link.url):
            btn = InlineKeyboardButton(
                f"⚡ {_truncate(link.label, 24)}",
                callback_data=f"mir:{idx}",
            )
        elif "gdflix" in link.url.lower() and link.url.startswith("https://"):
            btn = InlineKeyboardButton(
                f"📱 {_truncate(link.label, 24)}",
                web_app=WebAppInfo(url=link.url),
            )
        else:
            label = link.label
            if not label.startswith(("🤖", "⚡", "☁️", "🌐")):
                label = f"🌐 {label}"
            btn = InlineKeyboardButton(_truncate(label, 24), url=link.url)

        current_row.append(btn)
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)

    if show_upgrade:
        rows.append(
            [InlineKeyboardButton("💎 Get Direct Telegram Links (Premium)", callback_data="nav:premium")]
        )

    rows.append(
        [
            InlineKeyboardButton("⬅️ Back to Movie", callback_data=back_cb),
            InlineKeyboardButton("🏠 Home", callback_data="nav:home"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def mirror_final_keyboard(
    links: list[FinalLink],
    *,
    back_cb: str = "nav:mirrors",
) -> InlineKeyboardMarkup:
    """Build URL buttons for final download links extracted from a mirror page."""
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(_truncate(link.label, 48), url=link.url)]
        for link in links
    ]
    rows.append(
        [
            InlineKeyboardButton("⬅️ Back to Mirrors", callback_data=back_cb),
            InlineKeyboardButton("🏠 Home", callback_data="nav:home"),
        ]
    )
    return InlineKeyboardMarkup(rows)

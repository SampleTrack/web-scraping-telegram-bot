# Changelog

All notable updates to **Web Scraping Telegram Bot** are documented here by version and date.

---

## [v1.4.0] — 2026-12-25 (Smart Search, Inline Mode & Pricing Optimization)
- **Relevance-Ranked Smart Search:** Added `clean_search_query` and `_rank_movies` in `bot/scraper/flow.py` to strip filler/quality words and rank exact title matches + matching release years first (e.g., `"King 2026"` → `"King (2026)"` at #1).
- **Premium Inline Search (`@BotUsername <movie>`):** Added `bot/handlers/inline.py` and `InlineCacheRepository` (24h TTL) with `mv_<token>` deep-links; Free users receive an upgrade prompt.
- **Psychologically Optimized Star Plans:** Updated `bot/plans.py` to align with Telegram's purchasable Star packages (`7d: 75 ⭐` decoy, `30d: 100 ⭐` Most Popular, `90d: 250 ⭐` Best Value, `365d: 750 ⭐` VIP Yearly).
- **Documentation:** Saved original architecture blueprint to `PLAN.md`, updated `README.md`, and added `CHANGELOG.md`.

## [v1.3.0] — 2026-12-25 (Mirror Auto-Resolver & Tier Filtering)
- **Tier 1 & 2 Mirror Filtering:** Restricted `howblogs.xyz` mirror output to reliable Tier 1 & 2 hosts sorted best-first (`gdflix`, `drivenext`, `hubcloud`, `gofile`, `pixeldrain`, `hubdrive`, `buzzheavier`, `vikingfile`, `send.now`, `streamtape`) and filtered out social/ad/junk links.
- **Multi-Hop Auto-Extraction (Premium):** Added automatic 4-hop resolution for `drivenext` (`POST /dl/generate_link.php`), `hubcloud` (`gamerxyt.com`), and `hubdrive`, plus `curl_cffi` Chrome TLS fallback in `bot/scraper/client.py`.
- **Telegram Links Always in Text:** Extracted Telegram bot/file links (`🤖 Telegram File`, `DL TGDL Server`) are always printed directly in the message text alongside buttons.
- **1-Tap Direct Hosts:** Configured `gdflix` and direct file hosts as 1-tap `🌐` URL buttons so Render's datacenter IP doesn't block user access.

## [v1.2.0] — 2026-12-25 (Freemium Quota & Telegram Stars Monetization)
- **Freemium Daily Quota:** Added `FREE_DAILY_LIMIT` (default `50`/day) with live usage tracking in MongoDB and live remaining count in mirror messages.
- **Telegram Stars (`⭐ XTR`) Payments:** Added `/plan`, `/premium`, `send_invoice`, `PreCheckoutQuery`, and `successful_payment` auto-activation with non-refundable terms and `LOG_CHANNEL_ID` receipts.
- **24-Hour Expiry Reminders:** Added background `expiry_reminder_loop` in `main.py` to notify Premium users 24h before expiry.
- **Admin Analytics & Granting:** Added `/stats`, `/userinfo`, `/addpremium`, and `/removepremium`.

## [v1.1.0] — 2026-12-24 (UX Polish, Search & Admin Logging)
- **Edit-in-Place Navigation:** Updated `safe_edit_or_send` and `_send_movie_detail` to edit existing messages/captions in place and clean up old list messages.
- **Quoted Replies & Privacy:** Added `quote=True` to command/text replies and hid `Active Site` on `/start` from non-admin users.
- **Keyword Search:** Added `/search <query>` and direct-text movie search.
- **Logging & Alerts:** Added rotating `logs/bot.log` (`/log` command) and new-user alerts to `LOG_CHANNEL_ID`.

## [v1.0.0] — 2026-12-24 (Core Architecture — Phases 1 to 5)
- **Phase 1:** Project setup, `.gitignore`, `.env.example`, `requirements.txt`, `bot/config.py`, `bot/utils/logger.py`.
- **Phase 2:** Async MongoDB (`motor`) connection, TTL indexes, `UserRepository`, `SessionRepository`, `SettingsRepository`.
- **Phase 3:** `httpx` + `BeautifulSoup` scrapers for Homepage, Categories, Movie Details, and Mirror Pages.
- **Phase 4:** Pyrofork client, dynamic inline keyboards, `/start`, `/help`, and admin `/seturl`.
- **Phase 5:** `aiohttp` `/health` keep-alive server, `main.py` entrypoint, and `render.yaml` blueprint.

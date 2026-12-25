# Web Scraping Telegram Bot

An async **Python + Pyrofork** Telegram bot that converts a multi-step movie/download website into a fast, ad-free inline-button experience inside Telegram—complete with smart relevance search, Premium inline search, multi-hop mirror extraction, **Telegram Stars (`⭐ XTR`)** monetization, and **Render + MongoDB + UptimeRobot** support.

> For the full folder blueprint, Mermaid architecture diagrams, and original 6-phase build roadmap, see [PLAN.md](PLAN.md). For release history, see [CHANGELOG.md](CHANGELOG.md).

---

## How the Code Works

1. **Async Entrypoint (`main.py`):** Starts the `aiohttp` health-check server (`/` and `/health`), connects to MongoDB via `motor`, launches the Pyrofork bot client, and starts the hourly 24-hour Premium expiry reminder loop.
2. **Dynamic Scraping Engine (`bot/scraper/`):**
   - `client.py` uses `httpx.AsyncClient` (with `curl_cffi` Chrome TLS fallback) and rewrites relative/old-mirror paths to the active `base_url` stored in MongoDB.
   - `parser.py` & `flow.py` scrape Homepage sections, Categories, Movie Details, `howblogs.xyz` mirror lists (filtered to Tier 1 & 2 hosts), and multi-hop mirror pages (DriveNext `POST` link generation, HubCloud `gamerxyt` follow, HubDrive).
3. **Interactive Bot UI (`bot/handlers/` & `bot/utils/keyboards.py`):**
   - Edits messages in place (including photo captions) to keep chats clean and clutter-free.
   - Replies to user commands/searches with `quote=True`.
   - Stores short-lived session state and inline deep-link tokens in MongoDB with automatic TTL cleanup.

---

## Main Features

- **3-Path Browsing:** **🔥 Most Popular Movies**, **🆕 Latest Updated Movies** (paginated), and **📁 Categories** (2-column folder grid with page navigation).
- **Smart Relevance Search (`/search` or direct text):** Strips filler/quality words (e.g., `"send me King 2026 1080p hindi download"`) and ranks exact title + matching year results at **#1**.
- **Premium Inline Search (`@BotUsername <movie>`):** Premium users can search and share movie cards in any Telegram chat with `🎬 Get Poster & Links` deep-links.
- **Movie Detail Card:** Sends the poster photo, metadata (`Genre`, `Size`, `Language`, `Quality`, `Format`, `Release Date`, `Stars`, `Story`), **`WATCH ONLINE`** link in caption, and server buttons below.
- **Tier 1 & 2 Mirror Filtering + Auto-Extraction:**
  - Shows only reliable Tier 1 & 2 hosts (`gdflix`, `drivenext`, `hubcloud`, `gofile`, `pixeldrain`, `hubdrive`, `buzzheavier`, `vikingfile`, `send.now`, `streamtape`), sorted best-first.
  - **Premium users** can click `⚡ drivenext`, `⚡ hubcloud`, and `⚡ hubdrive` inside the bot to auto-extract final **`🤖 Telegram File` / `DL TGDL Server`** links (always shown in text too) and **`⚡ Direct Server`** links.
- **Freemium + Telegram Stars (`⭐ XTR`) Monetization:**
  - Free users get **50 mirror unlocks/day** (`FREE_DAILY_LIMIT`) with a live remaining counter shown in text.
  - Automated **Telegram Stars** checkout (`7d: 75 ⭐`, `30d: 100 ⭐`, `90d: 250 ⭐`, `365d: 750 ⭐`) with instant activation, non-refundable terms, `LOG_CHANNEL_ID` payment receipts, and 24-hour pre-expiry renewal reminders.
- **Admin Controls & Observability:**
  - Dynamic domain switching (`/seturl` or sending a URL directly), `/log` file download, `/stats` analytics & Stars revenue, `/userinfo`, `/addpremium`, `/removepremium`, and automatic new-user alerts to `LOG_CHANNEL_ID`.

---

## Bot Commands

### User Commands
| Command | Description |
| :--- | :--- |
| `/start` | Open Home UI (or handle deep-link `/start mv_<token>` / `/start premium`) |
| `/search <query>` | Search movies by title/year (or send any text directly in chat) |
| `/plan` / `/myplan` | Check Free daily quota or Premium expiry countdown |
| `/premium` / `/buy` | View Telegram Stars plans and upgrade/renew |
| `/help` | Usage guide and available commands |
| `@BotUsername <query>` | *(Premium)* Inline movie search in any chat |

### Admin Commands *(Restricted to `ADMIN_IDS`)*
| Command | Description |
| :--- | :--- |
| `/seturl <url>` | Update the active website domain in MongoDB (or send URL directly) |
| `/log` / `/logs` | Download rotating `logs/bot.log` file |
| `/stats` | View total users, active Premium, today's unlocks, and Stars revenue |
| `/userinfo <user_id>` | Inspect a user's plan, expiry, and usage |
| `/addpremium <user_id> <days>` | Grant or extend Premium for a user |
| `/removepremium <user_id>` | Revoke a user's Premium plan |

---

## How to Deploy (Render + MongoDB + UptimeRobot)

### 1. MongoDB Atlas (Free Tier)
1. Create a free **M0** cluster on [MongoDB Atlas](https://www.mongodb.com/atlas).
2. Under **Network Access**, add `0.0.0.0/0` so Render can connect.
3. Copy your `mongodb+srv://...` connection string for `MONGO_URI`.

### 2. Enable Telegram Inline Mode
1. Open [@BotFather](https://t.me/BotFather) → `/setinline` → select your bot → set a placeholder (e.g., `Search movies...`).

### 3. Deploy on Render (Free Web Service)
1. Push your code to GitHub (or connect `SampleTrack/web-scraping-telegram-bot`).
2. On [Render](https://render.com), click **New + → Web Service** (or **Blueprint** using `render.yaml`).
3. Configure:
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python main.py`
   - **Health Check Path:** `/health`
4. Add Environment Variables:
   - `API_ID`, `API_HASH` (from [my.telegram.org](https://my.telegram.org))
   - `BOT_TOKEN` (from `@BotFather`)
   - `MONGO_URI`, `MONGO_DB_NAME` (e.g., `web_scraper_bot`)
   - `BASE_URL` (e.g., `https://new7.skymovieshd.clinic`)
   - `ADMIN_IDS` (comma-separated Telegram user IDs)
   - `LOG_CHANNEL_ID` (optional channel ID `-100...` with bot added as admin)
   - `FREE_DAILY_LIMIT` (default: `50`)
   - `LOG_LEVEL` (`INFO`)

### 4. UptimeRobot Keep-Alive
1. Create an **HTTP(s)** monitor in [UptimeRobot](https://uptimerobot.com) pointing to `https://<your-render-app>.onrender.com/health` every **5 minutes**.

---

## End Credits

- **Built by:** [SampleTrack](https://github.com/SampleTrack)
- **Core Stack:** [Pyrofork](https://github.com/Mayuri-Chan/pyrofork) · [httpx](https://www.python-httpx.org/) · [curl_cffi](https://github.com/lexiforest/curl_cffi) · [BeautifulSoup4](https://www.crummy.com/software/BeautifulSoup/) · [Motor (MongoDB)](https://motor.readthedocs.io/) · [aiohttp](https://docs.aiohttp.org/)
- **Hosting & Monitoring:** [Render](https://render.com) · [MongoDB Atlas](https://www.mongodb.com/atlas) · [UptimeRobot](https://uptimerobot.com)

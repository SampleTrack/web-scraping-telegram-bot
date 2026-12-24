# Web Scraping Telegram Bot

A Telegram bot built with **Python** and **Pyrofork** that turns a multi-step website workflow into an interactive inline-button flow inside Telegram—allowing users to navigate through each step via bot buttons and receive the final page/result directly in chat.

## Tech Stack

- **Bot Framework:** Python 3.11+ with `pyrofork` (async Pyrogram fork)
- **Web Scraping:** `httpx` (`AsyncClient` with cookie/session persistence) + `beautifulsoup4` + `lxml`
- **Database:** MongoDB Atlas (Free Tier) via `motor` (async driver)
- **Hosting & Keep-Alive:** Render (Free Web Service) + `aiohttp` health-check endpoint + UptimeRobot

---

## Architecture & Flow Plan

### System Architecture

```mermaid
flowchart TD
    User["Telegram User"] <-->|"Commands & Inline Buttons"| Bot["Pyrofork Bot (bot/client.py)"]
    Bot --> Handlers["Handlers (bot/handlers/)"]
    Handlers -->|"Read/Save Step State"| DB["MongoDB Free Tier (bot/database/)"]
    Handlers -->|"Run Step Action"| Flow["Scraper Flow (bot/scraper/flow.py)"]
    Flow -->|"Async HTTP + Cookies"| HttpClient["httpx AsyncClient (bot/scraper/client.py)"]
    HttpClient <-->|"Multi-Step Requests"| TargetSite["Target Website (e.g. abc.com)"]
    Flow -->|"Extract Options / Final Data"| Parser["HTML Parser (bot/scraper/parser.py)"]
    Uptime["UptimeRobot"] -->|"GET / (Every 5 min)"| WebServer["aiohttp Health Server (bot/web/server.py)"]
```

### Multi-Step User Flow

```mermaid
sequenceDiagram
    participant U as User
    participant B as Telegram Bot
    participant DB as MongoDB
    participant S as Scraper (httpx + bs4)
    participant W as Target Website

    U->>B: /start
    B->>DB: Initialize/reset user session
    B->>S: Fetch Step 1 options
    S->>W: GET /step-1
    W-->>S: HTML + Session Cookies
    S-->>B: Parsed Step 1 choices
    B-->>U: Send Step 1 Inline Buttons

    U->>B: Click Step 1 Button (callback_data)
    B->>DB: Save Step 1 selection & cookies
    B->>S: Submit Step 1 -> Fetch Step 2
    S->>W: POST/GET /step-2 (with cookies)
    W-->>S: HTML for Step 2
    S-->>B: Parsed Step 2 choices
    B-->>U: Edit message with Step 2 Inline Buttons

    U->>B: Click Final Step Button
    B->>S: Fetch Final Page
    S->>W: GET /final-page
    W-->>S: Final Page HTML/Data
    S-->>B: Extracted Final Result / Link
    B-->>U: Send Final Page Result (+ Back / Restart buttons)
```

---

## Project Folder & File Plan

```text
web-scraping-telegram-bot/
├── bot/
│   ├── __init__.py
│   ├── client.py              # Pyrofork Client initialization & plugin loading
│   ├── config.py              # Environment variables & validation (API_ID, BOT_TOKEN, MONGO_URI, etc.)
│   ├── database/
│   │   ├── __init__.py
│   │   ├── mongo.py           # Motor async MongoDB connection, ping, & TTL indexes
│   │   └── models.py          # User profile & multi-step session state CRUD helpers
│   ├── handlers/
│   │   ├── __init__.py
│   │   ├── start.py           # /start, /help, and main menu command handlers
│   │   ├── steps.py           # CallbackQuery handlers for Step 1 -> Step N -> Final Page + Back/Restart
│   │   └── errors.py          # Graceful error & session-expired handling
│   ├── scraper/
│   │   ├── __init__.py
│   │   ├── client.py          # Async httpx client factory with headers, timeouts, & cookie handling
│   │   ├── parser.py          # BeautifulSoup/lxml extractors for each page's buttons, tokens, and final output
│   │   └── flow.py            # Step-by-step orchestration connecting URLs, form payloads, and parsers
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── keyboards.py       # Dynamic InlineKeyboardMarkup builders (with pagination & Back/Home buttons)
│   │   └── logger.py          # Structured console logging configuration
│   └── web/
│       ├── __init__.py
│       └── server.py          # Lightweight aiohttp server (GET / -> 200 OK) for Render & UptimeRobot
├── main.py                    # Application entrypoint (starts aiohttp, MongoDB, and Pyrofork)
├── requirements.txt           # Pinned Python dependencies
├── render.yaml                # Render Free Web Service blueprint
├── .env.example               # Sample environment variables
├── .gitignore                 # Ignore .env, __pycache__, *.session, logs
└── README.md                  # Project documentation & development plan
```

---

## Code Writing Plan (Step-by-Step)

### Phase 1: Project Setup & Configuration
1. Create `.gitignore`, `.env.example`, and `requirements.txt` (`pyrofork`, `tgcrypto`, `httpx`, `beautifulsoup4`, `lxml`, `motor`, `aiohttp`, `python-dotenv`).
2. Implement `bot/utils/logger.py` for clean logging across bot, scraper, and web server.
3. Implement `bot/config.py` to load and validate `API_ID`, `API_HASH`, `BOT_TOKEN`, `MONGO_URI`, `BASE_URL`, and `PORT`.

### Phase 2: Database Layer (MongoDB)
1. Implement `bot/database/mongo.py` using `motor.motor_asyncio.AsyncIOMotorClient`.
2. Create a TTL index on the `sessions` collection so old user step states auto-expire.
3. Implement `bot/database/models.py` for saving/loading:
   - Current step number
   - Selected parameters from previous steps
   - Serialized cookies/tokens needed by the website between steps

### Phase 3: Web Scraper Engine
1. Implement `bot/scraper/client.py` with a reusable `httpx.AsyncClient` (browser-like `User-Agent`, redirects enabled, sensible timeouts, retry on transient network errors).
2. Implement `bot/scraper/parser.py` with dedicated functions per page (e.g., `parse_step_1`, `parse_step_2`, `parse_final_page`) using `BeautifulSoup(..., "lxml")`.
3. Implement `bot/scraper/flow.py` to tie together requests, cookies/CSRF tokens, and parsers for each step.

### Phase 4: Telegram Bot UI & Handlers
1. Implement `bot/utils/keyboards.py` to convert scraped options into Telegram inline buttons (with short callback IDs, pagination if a list is long, plus **Back** and **Restart** buttons).
2. Implement `bot/handlers/start.py` for `/start` and `/help`.
3. Implement `bot/handlers/steps.py` to handle `CallbackQuery` events, update MongoDB state, call `scraper/flow.py`, and edit the message smoothly with a "Loading..." state.
4. Implement `bot/handlers/errors.py` for user-friendly error messages if the website is down or a session expires.

### Phase 5: Render Keep-Alive & Entrypoint
1. Implement `bot/web/server.py` with `aiohttp` serving `GET /` on `0.0.0.0:$PORT`.
2. Implement `main.py` to run the `aiohttp` server, connect MongoDB, and start Pyrofork in the same `asyncio` event loop (with clean shutdown handling).
3. Add `render.yaml` for one-click Render Free Web Service deployment.

### Phase 6: Testing & Deployment
1. Test the scraper flow against the target website locally.
2. Test inline button navigation end-to-end in Telegram.
3. Deploy to Render, configure environment variables, and point UptimeRobot to the Render URL.

---

## Environment Variables

| Variable | Description |
| :--- | :--- |
| `API_ID` | Telegram API ID from [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | Telegram API Hash from [my.telegram.org](https://my.telegram.org) |
| `BOT_TOKEN` | Bot token from [@BotFather](https://t.me/BotFather) |
| `MONGO_URI` | MongoDB Atlas connection string |
| `BASE_URL` | Target website base URL (e.g., `https://abc.com`) |
| `PORT` | HTTP port for Render health check (default: `8080`) |
